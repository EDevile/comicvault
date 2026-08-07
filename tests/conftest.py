import io
import zipfile
from pathlib import Path

import pytest
from PIL import Image

from comicvault.app import create_app
from comicvault.registry import Registry


def make_page(color: str, size=(600, 900)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format="JPEG")
    return buffer.getvalue()


def make_cbz(path: Path, pages: int = 3, comic_info: str | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as archive:
        for index in range(pages):
            archive.writestr(f"{index + 1:03d}.jpg", make_page("white" if index else "navy"))
        if comic_info:
            archive.writestr("ComicInfo.xml", comic_info)
    return path


@pytest.fixture
def library_root(tmp_path: Path) -> Path:
    root = tmp_path / "collection"
    make_cbz(root / "Saga" / "Saga 001 (2012).cbz", pages=3)
    make_cbz(root / "Saga" / "Saga 002 (2012).cbz", pages=2)
    make_cbz(root / "Saga" / "Saga 010 (2013).cbz", pages=2)
    make_cbz(
        root / "Bone" / "Bone 001.cbz",
        pages=2,
        comic_info=(
            "<?xml version='1.0'?><ComicInfo><Series>Bone</Series><Number>1</Number>"
            "<Writer>Jeff Smith</Writer><Publisher>Cartoon Books</Publisher>"
            "<Summary>Bone cousins</Summary><Year>1991</Year></ComicInfo>"
        ),
    )
    return root


@pytest.fixture
def registry(tmp_path: Path, library_root: Path) -> Registry:
    registry = Registry(tmp_path / "config.json")
    registry.add("Test", library_root)
    yield registry
    registry.shutdown()


@pytest.fixture
def client(tmp_path: Path, library_root: Path):
    from fastapi.testclient import TestClient

    app = create_app(tmp_path / "config.json")
    with TestClient(app) as test_client:
        test_client.post("/api/libraries", json={"name": "Test", "path": str(library_root)})
        yield test_client
