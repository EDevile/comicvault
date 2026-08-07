"""Unified, lazy access to the comic containers supported by ComicVault.

Supported: CBZ/ZIP, CBR/RAR, CB7/7Z, CBT/TAR, ARJ, PDF, plain image folders and
single images. Pages are decoded on demand (never the whole file at once) so
very long comics do not block the reader.
"""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import tarfile
import zipfile
from pathlib import Path

from .natsort import natural_key

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tif", ".tiff", ".webp", ".avif"}
ARCHIVE_EXTENSIONS = {
    ".cbz": "zip",
    ".zip": "zip",
    ".cbr": "rar",
    ".rar": "rar",
    ".cb7": "sevenzip",
    ".7z": "sevenzip",
    ".cbt": "tar",
    ".tar": "tar",
    ".arj": "external",
}
DOCUMENT_EXTENSIONS = {".pdf"}
COMIC_EXTENSIONS = set(ARCHIVE_EXTENSIONS) | DOCUMENT_EXTENSIONS

COMIC_INFO_NAME = "comicinfo.xml"


class UnsupportedComic(Exception):
    """Raised when a file cannot be opened as a comic."""


def is_comic_file(path: str | os.PathLike) -> bool:
    return Path(path).suffix.lower() in COMIC_EXTENSIONS


def is_image_file(path: str | os.PathLike) -> bool:
    return Path(path).suffix.lower() in IMAGE_EXTENSIONS


def _sorted_images(names) -> list[str]:
    images = [n for n in names if Path(n).suffix.lower() in IMAGE_EXTENSIONS]
    return sorted(images, key=natural_key)


class BaseComic:
    """Common interface for every container type."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.page_names: list[str] = []

    @property
    def page_count(self) -> int:
        return len(self.page_names)

    def read_page(self, index: int) -> bytes:  # pragma: no cover - interface
        raise NotImplementedError

    def comic_info(self) -> bytes | None:
        return None

    def close(self) -> None:
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class ZipComic(BaseComic):
    def __init__(self, path: Path):
        super().__init__(path)
        self._zip = zipfile.ZipFile(path)
        self.page_names = _sorted_images(self._zip.namelist())

    def read_page(self, index: int) -> bytes:
        return self._zip.read(self.page_names[index])

    def comic_info(self) -> bytes | None:
        for name in self._zip.namelist():
            if Path(name).name.lower() == COMIC_INFO_NAME:
                return self._zip.read(name)
        return None

    def close(self) -> None:
        self._zip.close()


class TarComic(BaseComic):
    def __init__(self, path: Path):
        super().__init__(path)
        self._tar = tarfile.open(path)
        self.page_names = _sorted_images(self._tar.getnames())

    def read_page(self, index: int) -> bytes:
        member = self._tar.extractfile(self.page_names[index])
        if member is None:
            raise UnsupportedComic(f"cannot read page {index} of {self.path}")
        return member.read()

    def comic_info(self) -> bytes | None:
        for name in self._tar.getnames():
            if Path(name).name.lower() == COMIC_INFO_NAME:
                member = self._tar.extractfile(name)
                if member is not None:
                    return member.read()
        return None

    def close(self) -> None:
        self._tar.close()


class RarComic(BaseComic):
    def __init__(self, path: Path):
        super().__init__(path)
        import rarfile

        self._rar = rarfile.RarFile(path)
        self.page_names = _sorted_images(self._rar.namelist())

    def read_page(self, index: int) -> bytes:
        return self._rar.read(self.page_names[index])

    def comic_info(self) -> bytes | None:
        for name in self._rar.namelist():
            if Path(name).name.lower() == COMIC_INFO_NAME:
                return self._rar.read(name)
        return None

    def close(self) -> None:
        self._rar.close()


class SevenZipComic(BaseComic):
    def __init__(self, path: Path):
        super().__init__(path)
        import py7zr

        with py7zr.SevenZipFile(path) as archive:
            self._names = archive.getnames()
        self.page_names = _sorted_images(self._names)

    def _extract(self, targets: list[str]) -> dict[str, bytes]:
        import py7zr

        with py7zr.SevenZipFile(self.path) as archive:
            extracted = archive.read(targets) or {}
        return {name: buffer.read() for name, buffer in extracted.items()}

    def read_page(self, index: int) -> bytes:
        name = self.page_names[index]
        data = self._extract([name])
        return data[name]

    def comic_info(self) -> bytes | None:
        for name in self._names:
            if Path(name).name.lower() == COMIC_INFO_NAME:
                return self._extract([name]).get(name)
        return None


class ExternalComic(BaseComic):
    """Fallback based on the `unar`/`7z` command line tools (ARJ, exotic RAR)."""

    def __init__(self, path: Path):
        super().__init__(path)
        self._names = self._list()
        self.page_names = _sorted_images(self._names)

    def _list(self) -> list[str]:
        if shutil.which("lsar"):
            output = subprocess.run(
                ["lsar", "-json", str(self.path)], capture_output=True, check=False
            )
            if output.returncode == 0:
                try:
                    payload = json.loads(output.stdout.decode("utf-8", "replace"))
                except json.JSONDecodeError:
                    payload = {}
                names = [entry.get("XADFileName", "") for entry in payload.get("lsarContents", [])]
                if names:
                    return names
        if shutil.which("7z"):
            output = subprocess.run(
                ["7z", "l", "-slt", "-ba", str(self.path)], capture_output=True, check=False
            )
            return [
                line.split("=", 1)[1].strip()
                for line in output.stdout.decode("utf-8", "replace").splitlines()
                if line.startswith("Path =")
            ]
        raise UnsupportedComic(f"no external extractor available for {self.path}")

    def _extract(self, name: str) -> bytes:
        if shutil.which("unar"):
            result = subprocess.run(
                ["unar", "-o", "-", "-q", str(self.path), name], capture_output=True, check=False
            )
            if result.returncode == 0 and result.stdout:
                return result.stdout
        if shutil.which("7z"):
            result = subprocess.run(
                ["7z", "x", "-so", str(self.path), name], capture_output=True, check=False
            )
            if result.returncode == 0:
                return result.stdout
        raise UnsupportedComic(f"cannot extract {name} from {self.path}")

    def read_page(self, index: int) -> bytes:
        return self._extract(self.page_names[index])

    def comic_info(self) -> bytes | None:
        for name in self._names:
            if Path(name).name.lower() == COMIC_INFO_NAME:
                try:
                    return self._extract(name)
                except UnsupportedComic:
                    return None
        return None


class PdfComic(BaseComic):
    """PDF support with page rendering tuned for tall webcomic pages."""

    RENDER_WIDTH = 1600

    def __init__(self, path: Path):
        super().__init__(path)
        import pymupdf

        self._doc = pymupdf.open(path)
        self.page_names = [f"page-{i + 1:05d}.png" for i in range(self._doc.page_count)]

    def read_page(self, index: int) -> bytes:
        import pymupdf

        page = self._doc.load_page(index)
        zoom = min(4.0, max(1.0, self.RENDER_WIDTH / max(1.0, page.rect.width)))
        pixmap = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom))
        return pixmap.tobytes("png")

    def close(self) -> None:
        self._doc.close()


class FolderComic(BaseComic):
    """A folder of loose images (or a single image file) treated as one comic."""

    def __init__(self, path: Path):
        super().__init__(path)
        if self.path.is_dir():
            names = [p.name for p in self.path.iterdir() if is_image_file(p)]
            self.page_names = _sorted_images(names)
        else:
            self.page_names = [self.path.name]

    def read_page(self, index: int) -> bytes:
        name = self.page_names[index]
        target = self.path / name if self.path.is_dir() else self.path
        return target.read_bytes()


def open_comic(path: str | os.PathLike) -> BaseComic:
    """Open any supported comic container, falling back to external tools."""
    target = Path(path)
    if not target.exists():
        raise UnsupportedComic(f"{target} does not exist")
    if target.is_dir() or is_image_file(target):
        return FolderComic(target)
    kind = ARCHIVE_EXTENSIONS.get(target.suffix.lower())
    if target.suffix.lower() in DOCUMENT_EXTENSIONS:
        return PdfComic(target)
    builders = {
        "zip": [ZipComic, ExternalComic],
        "rar": [RarComic, ExternalComic],
        "sevenzip": [SevenZipComic, ExternalComic],
        "tar": [TarComic, ExternalComic],
        "external": [ExternalComic],
    }.get(kind or "", [])
    if not builders:
        raise UnsupportedComic(f"unsupported comic format: {target.suffix}")
    last_error: Exception | None = None
    for builder in builders:
        try:
            return builder(target)
        except Exception as error:  # noqa: BLE001 - try the next extractor
            last_error = error
    raise UnsupportedComic(f"cannot open {target}: {last_error}")


def make_thumbnail(data: bytes, width: int = 480) -> bytes:
    """Downscale a page to a JPEG cover thumbnail."""
    from PIL import Image

    with Image.open(io.BytesIO(data)) as image:
        image = image.convert("RGB")
        ratio = width / float(image.width)
        if ratio < 1:
            image = image.resize((width, max(1, int(image.height * ratio))), Image.LANCZOS)
        output = io.BytesIO()
        image.save(output, format="JPEG", quality=85)
        return output.getvalue()
