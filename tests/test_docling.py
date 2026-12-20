from __future__ import annotations

from pathlib import Path

import pytest

from atlas.conversion import ConvertedDocument, DoclingConverter
from atlas.db import Database
from atlas.worker import Worker
from tests.test_sources import authenticate, upload_source

FIXTURES = Path(__file__).parent / "fixtures"

pytestmark = pytest.mark.slow


@pytest.fixture(scope="session")
def docling_converter(settings) -> DoclingConverter:
    return DoclingConverter(settings)


async def convert(converter: DoclingConverter, name: str) -> ConvertedDocument:
    return await converter.convert(FIXTURES / name)


async def test_docling_extracts_pdf_pages_text_tables_and_bboxes(
    docling_converter: DoclingConverter,
) -> None:
    document = await convert(docling_converter, "ada_sample.pdf")

    assert [page.page_number for page in document.pages] == [1, 2]
    first = document.pages[0]
    assert "Complexité des structures" in first.text
    assert "liste chainee" in first.text
    assert "f(n)" in first.text
    assert first.width and first.height
    assert first.scan_confidence is not None
    assert first.scan_confidence > 0.5
    assert any(block.kind == "table" for block in first.blocks)
    assert any(block.kind == "text" for block in first.blocks)
    bboxes = [block.bbox for block in first.blocks if block.bbox is not None]
    assert bboxes
    assert all(0.0 <= value <= 1.0 for bbox in bboxes for value in bbox)

    second = document.pages[1]
    assert "Récursion" in second.text
    assert "recursive" in second.text


async def test_docling_extracts_docx_text_and_tables(
    docling_converter: DoclingConverter,
) -> None:
    document = await convert(docling_converter, "ada_td.docx")

    assert len(document.pages) == 1
    page = document.pages[0]
    assert "Boucles" in page.text
    assert "boucle for" in page.text
    table = next(block for block in page.blocks if block.kind == "table")
    assert "Liste" in table.markdown
    assert "O(n)" in table.markdown


async def test_docling_extracts_markdown_text_and_table(
    docling_converter: DoclingConverter,
) -> None:
    document = await convert(docling_converter, "ada_notes.md")

    assert len(document.pages) == 1
    page = document.pages[0]
    assert "Récursion" in page.text
    assert "récursive" in page.text
    table = next(block for block in page.blocks if block.kind == "table")
    assert "Cas" in table.markdown
    assert "f(n - 1)" in table.markdown


async def test_docling_extracts_pptx_slides_and_bboxes(
    docling_converter: DoclingConverter,
) -> None:
    document = await convert(docling_converter, "ada_slides.pptx")

    assert [page.page_number for page in document.pages] == [1, 2]
    assert "Dictionnaires" in document.pages[0].text
    assert "Complexité" in document.pages[1].text
    first_block = next(block for block in document.pages[0].blocks if block.text)
    assert first_block.bbox is not None


async def test_docling_ocrs_image_fixture(docling_converter: DoclingConverter) -> None:
    document = await convert(docling_converter, "ada_scan.png")

    assert len(document.pages) == 1
    page = document.pages[0]
    assert "Recursion" in page.text
    assert "recursive" in page.text
    assert any(block.bbox is not None for block in page.blocks)


async def test_real_docling_ingestion_through_the_worker(
    client, login, settings, database: Database, docling_converter: DoclingConverter
) -> None:
    headers = await authenticate(client, login)
    created = (await upload_source(client, headers, title="ADA — vrai PDF")).json()

    worker = Worker(
        settings,
        database,
        worker_id="docling-test",
        converter=docling_converter,
    )
    assert await worker.run_once() is True

    detail = (await client.get(f"/api/sources/{created['id']}")).json()
    assert detail["status"] == "ready"
    assert detail["page_count"] == 2
    page = (await client.get(f"/api/sources/{created['id']}/pages/2")).json()
    assert "recursive" in page["text"]
    assert page["width"] > 0
    assert page["blocks"]


async def test_real_docling_ingests_markdown_through_the_worker(
    client, login, settings, database: Database, docling_converter: DoclingConverter
) -> None:
    headers = await authenticate(client, login)
    created = (
        await upload_source(
            client,
            headers,
            filename="ada_notes.md",
            title="ADA — notes Markdown",
            kind="notes",
        )
    ).json()
    assert created["media_type"] == "text/markdown"
    assert created["format"] == "md"

    worker = Worker(
        settings,
        database,
        worker_id="docling-md-test",
        converter=docling_converter,
    )
    assert await worker.run_once() is True

    detail = (await client.get(f"/api/sources/{created['id']}")).json()
    assert detail["status"] == "ready"
    assert detail["format"] == "md"
    assert detail["page_count"] == 1
    page = (await client.get(f"/api/sources/{created['id']}/pages/1")).json()
    assert "Récursion" in page["text"]
    assert any(block["kind"] == "table" for block in page["blocks"])
