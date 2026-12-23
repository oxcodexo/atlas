"""Immutable, content-addressed storage for uploaded sources."""

from __future__ import annotations

import hashlib
import os
import uuid
from pathlib import Path
from typing import BinaryIO

SUPPORTED_MEDIA_TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".md": "text/markdown",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
    ".bmp": "image/bmp",
}


class StorageError(Exception):
    pass


class UnsupportedFileType(StorageError):
    pass


class EmptyUpload(StorageError):
    pass


class UploadTooLarge(StorageError):
    pass


class SourceFileMissing(StorageError):
    pass


def safe_filename(name: str | None) -> str:
    candidate = Path(name or "document").name.strip()
    candidate = "".join(character for character in candidate if character.isprintable())
    return candidate[:255] or "document"


def media_type_for(filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    media_type = SUPPORTED_MEDIA_TYPES.get(suffix)
    if media_type is None:
        supported = ", ".join(sorted(SUPPORTED_MEDIA_TYPES))
        raise UnsupportedFileType(f"Unsupported file type ({supported}).")
    return media_type


class SourceStorage:
    """Stores files by SHA-256 so a version is immutable once written."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.files_dir = self.root / "files"
        self.temp_dir = self.root / "tmp"

    def ensure(self) -> None:
        self.files_dir.mkdir(parents=True, exist_ok=True)
        self.temp_dir.mkdir(parents=True, exist_ok=True)

    def new_temp_path(self) -> Path:
        self.ensure()
        return self.temp_dir / f"{uuid.uuid4().hex}.upload"

    def write_upload(self, stream: BinaryIO, path: Path, max_bytes: int) -> tuple[str, int]:
        self.ensure()
        stream.seek(0)
        digest = hashlib.sha256()
        size = 0
        try:
            with path.open("wb") as destination:
                while chunk := stream.read(1024 * 1024):
                    size += len(chunk)
                    if size > max_bytes:
                        raise UploadTooLarge(
                            f"The file exceeds the {max_bytes // (1024 * 1024)} MB limit."
                        )
                    digest.update(chunk)
                    destination.write(chunk)
        except Exception:
            path.unlink(missing_ok=True)
            raise
        if size == 0:
            path.unlink(missing_ok=True)
            raise EmptyUpload("The file is empty.")
        return digest.hexdigest(), size

    def commit(self, temp_path: Path, sha256: str, filename: str) -> str:
        suffix = Path(filename).suffix.lower()
        relative = Path("files") / f"{sha256}{suffix}"
        destination = self.root / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists():
            temp_path.unlink(missing_ok=True)
        else:
            os.replace(temp_path, destination)
        return relative.as_posix()

    def discard(self, temp_path: Path) -> None:
        temp_path.unlink(missing_ok=True)

    def path_for(self, relative_path: str) -> Path:
        root = self.root.resolve()
        candidate = (self.root / relative_path).resolve()
        if not candidate.is_relative_to(root):
            raise SourceFileMissing("The source file path is invalid.")
        if not candidate.is_file():
            raise SourceFileMissing("The source file is missing from disk.")
        return candidate

    def delete_blob(self, relative_path: str) -> bool:
        """Remove one stored blob, refusing paths outside the files directory."""

        files = self.files_dir.resolve()
        candidate = (self.root / relative_path).resolve()
        if candidate == files or not candidate.is_relative_to(files):
            raise SourceFileMissing("The source file path is invalid.")
        if not candidate.is_file():
            return False
        candidate.unlink()
        return True
