from __future__ import annotations

from pathlib import Path

from atlas.conversion import ConvertedDocument, ProgressCallback


class FakeConverter:
    def __init__(
        self,
        document: ConvertedDocument | None = None,
        error: Exception | None = None,
    ) -> None:
        self.document = document
        self.error = error
        self.calls: list[Path] = []

    async def convert(
        self, path: Path, progress: ProgressCallback | None = None
    ) -> ConvertedDocument:
        self.calls.append(Path(path))
        if progress is not None:
            progress(25, "Conversion Docling")
        if self.error is not None:
            raise self.error
        if self.document is None:
            self.document = ConvertedDocument(pages=[])
        return self.document
