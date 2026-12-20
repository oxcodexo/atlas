"""Document conversion adapters.

Docling is the local default. The adapter keeps Docling types out of the rest of
the service so ingestion, the API, and tests share a small page/block shape.
"""

from __future__ import annotations

import asyncio
import math
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from atlas.config import Settings

ProgressCallback = Callable[[int, str], None]


@dataclass
class ConvertedBlock:
    kind: str
    text: str
    markdown: str
    bbox: list[float] | None = None


@dataclass
class ConvertedPage:
    page_number: int
    markdown: str
    text: str
    width: float | None = None
    height: float | None = None
    blocks: list[ConvertedBlock] = field(default_factory=list)
    engine: str = "docling"
    quality_score: float = 0.0
    quality_status: str = "pending"
    language: str | None = None
    scan_confidence: float | None = None

    def apply_fallback(self, *, markdown: str, text: str) -> None:
        self.engine = "llamaparse"
        self.markdown = markdown
        self.text = text
        self.scan_confidence = None
        self.blocks = [ConvertedBlock(kind="text", text=text, markdown=markdown, bbox=None)]


@dataclass
class ConvertedDocument:
    pages: list[ConvertedPage]

    @property
    def page_count(self) -> int:
        return len(self.pages)


class DoclingConverter:
    """Converts PDF, DOCX, PPTX, Markdown, and image files locally with Docling."""

    def __init__(
        self,
        settings: Settings,
        *,
        formula_enrichment: bool | None = None,
    ) -> None:
        self.settings = settings
        self.formula_enrichment = (
            settings.docling_formula_enrichment
            if formula_enrichment is None
            else formula_enrichment
        )
        self._converter: Any | None = None

    async def convert(
        self, path: Path, progress: ProgressCallback | None = None
    ) -> ConvertedDocument:
        return await asyncio.to_thread(self._convert_sync, Path(path), progress)

    def _build_converter(self) -> Any:
        if self._converter is not None:
            return self._converter

        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.pipeline_options import PdfPipelineOptions
        from docling.document_converter import DocumentConverter, PdfFormatOption

        pipeline_options = PdfPipelineOptions()
        pipeline_options.do_ocr = True
        pipeline_options.do_table_structure = True
        pipeline_options.do_formula_enrichment = self.formula_enrichment
        pipeline_options.generate_page_images = False
        self._converter = DocumentConverter(
            format_options={
                InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_options),
            }
        )
        return self._converter

    def _convert_sync(self, path: Path, progress: ProgressCallback | None) -> ConvertedDocument:
        from docling.datamodel.progress import PageCompletedProgress, PhaseStartedProgress

        def on_progress(event: object) -> None:
            if progress is None:
                return
            if isinstance(event, PhaseStartedProgress):
                progress(10, "converting")
            elif isinstance(event, PageCompletedProgress):
                total = max(1, event.total_pages)
                percent = 10 + int(55 * event.completed_pages / total)
                progress(min(percent, 65), "converting")

        result = self._build_converter().convert(path, progress_callback=on_progress)
        document = result.document
        if progress is not None:
            progress(65, "converting")

        page_items = dict(document.pages)
        page_numbers = sorted(page_items)
        has_provenance_pages = bool(page_numbers)
        if not page_numbers:
            page_numbers = [1]
        scan_confidences = self._page_confidences(result.confidence)

        blocks_by_page: dict[int, list[ConvertedBlock]] = {number: [] for number in page_numbers}
        for item, _level in document.iterate_items(with_groups=False):
            page_number = self._item_page_number(item, page_numbers)
            block = self._item_block(item, document, page_number, page_items)
            if block is not None:
                blocks_by_page.setdefault(page_number, []).append(block)

        pages: list[ConvertedPage] = []
        for page_number in page_numbers:
            size = page_items.get(page_number)
            width = float(size.size.width) if size is not None else None
            height = float(size.size.height) if size is not None else None
            try:
                if has_provenance_pages:
                    markdown = document.export_to_markdown(page_no=page_number)
                    text = document.export_to_text(page_no=page_number)
                else:
                    markdown = document.export_to_markdown()
                    text = document.export_to_text()
            except Exception:
                markdown = document.export_to_markdown()
                text = document.export_to_text()
            pages.append(
                ConvertedPage(
                    page_number=page_number,
                    markdown=markdown,
                    text=text,
                    width=width,
                    height=height,
                    blocks=blocks_by_page.get(page_number, []),
                    scan_confidence=scan_confidences.get(page_number),
                )
            )
        return ConvertedDocument(pages=pages)

    @staticmethod
    def _page_confidences(confidence: object) -> dict[int, float]:
        pages = getattr(confidence, "pages", None) or {}
        result: dict[int, float] = {}
        for page_number, scores in pages.items():
            value = getattr(scores, "mean_score", None)
            if value is None:
                value = getattr(scores, "low_score", None)
            if value is None:
                continue
            score = float(value)
            if math.isnan(score):
                continue
            result[int(page_number)] = max(0.0, min(1.0, score))
        return result

    @staticmethod
    def _item_page_number(item: object, page_numbers: list[int]) -> int:
        prov = getattr(item, "prov", None) or []
        if prov:
            page_number = getattr(prov[0], "page_no", None)
            if isinstance(page_number, int) and page_number in page_numbers:
                return page_number
        return page_numbers[0]

    def _item_block(
        self,
        item: object,
        document: object,
        page_number: int,
        page_items: dict[int, Any],
    ) -> ConvertedBlock | None:
        name = type(item).__name__
        if name == "TableItem":
            markdown = self._table_markdown(item, document)
            return ConvertedBlock(
                kind="table",
                text=markdown,
                markdown=markdown,
                bbox=self._item_bbox(item, page_items.get(page_number)),
            )
        if name == "FormulaItem":
            formula = str(getattr(item, "text", "")).strip()
            if not formula:
                return None
            return ConvertedBlock(
                kind="formula",
                text=formula,
                markdown=f"$$\n{formula}\n$$",
                bbox=self._item_bbox(item, page_items.get(page_number)),
            )
        if name == "PictureItem":
            return None

        text = str(getattr(item, "text", "")).strip()
        if not text:
            return None
        return ConvertedBlock(
            kind="text",
            text=text,
            markdown=text,
            bbox=self._item_bbox(item, page_items.get(page_number)),
        )

    @staticmethod
    def _table_markdown(item: object, document: object) -> str:
        try:
            return str(item.export_to_markdown(document)).strip()  # type: ignore[attr-defined]
        except TypeError:
            return str(item.export_to_markdown()).strip()  # type: ignore[attr-defined]

    @staticmethod
    def _item_bbox(item: object, page_item: Any) -> list[float] | None:
        prov = getattr(item, "prov", None) or []
        if not prov or page_item is None:
            return None
        bbox = getattr(prov[0], "bbox", None)
        if bbox is None:
            return None
        width = float(page_item.size.width)
        height = float(page_item.size.height)
        if width <= 0 or height <= 0:
            return None
        left = float(bbox.l) / width
        right = float(bbox.r) / width
        origin = getattr(getattr(bbox, "coord_origin", None), "value", "TOPLEFT")
        if origin == "BOTTOMLEFT":
            top = (height - float(bbox.t)) / height
            bottom = (height - float(bbox.b)) / height
        else:
            top = float(bbox.t) / height
            bottom = float(bbox.b) / height
        x0, x1 = sorted((left, right))
        y0, y1 = sorted((top, bottom))
        return [
            round(max(0.0, min(1.0, x0)), 4),
            round(max(0.0, min(1.0, y0)), 4),
            round(max(0.0, min(1.0, x1)), 4),
            round(max(0.0, min(1.0, y1)), 4),
        ]
