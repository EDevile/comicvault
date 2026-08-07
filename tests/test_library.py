from pathlib import Path

from comicvault.archives import make_thumbnail, open_comic
from comicvault.comicinfo import parse, serialize
from comicvault.library import guess_metadata_from_name
from comicvault.natsort import entry_key, natural_key, parse_number


def test_natural_sort_orders_numbers_naturally():
    names = ["Saga 10", "Saga 2", "Saga 1"]
    assert sorted(names, key=natural_key) == ["Saga 1", "Saga 2", "Saga 10"]


def test_entry_key_puts_folders_first():
    entries = [(False, "3", "c.cbz"), (True, None, "zzz"), (False, "1", "a.cbz")]
    ordered = sorted(entries, key=lambda item: entry_key(*item))
    assert ordered[0][0] is True
    assert [item[2] for item in ordered[1:]] == ["a.cbz", "c.cbz"]


def test_parse_number_handles_decimals():
    assert parse_number("007") == 7.0
    assert parse_number("1.5") == 1.5
    assert parse_number(None) is None


def test_comicinfo_roundtrip():
    metadata = {"series": "Bone", "number": "1", "writer": "Jeff Smith", "year": 1991}
    parsed = parse(serialize(metadata))
    assert parsed["series"] == "Bone"
    assert parsed["year"] == 1991


def test_guess_metadata_from_name():
    metadata = guess_metadata_from_name("Saga 012 (2019).cbz")
    assert metadata["series"] == "Saga"
    assert metadata["number"] == "12"
    assert metadata["year"] == 2019


def test_open_cbz_and_thumbnail(library_root: Path):
    with open_comic(library_root / "Saga" / "Saga 001 (2012).cbz") as comic:
        assert comic.page_count == 3
        assert make_thumbnail(comic.read_page(0)).startswith(b"\xff\xd8")


def test_scan_indexes_comics_and_metadata(registry):
    library = registry.get("Test")
    stats = library.stats()
    assert stats["comics"] == 4
    bone = library.query_comics(search="Bone")[0]
    assert bone["writer"] == "Jeff Smith"
    assert bone["publisher"] == "Cartoon Books"
    assert library.cover_file(bone["id"]).exists()


def test_incremental_update_is_idempotent(registry):
    library = registry.get("Test")
    library.update()
    assert library.stats()["comics"] == 4


def test_reading_progress_and_smart_lists(registry):
    library = registry.get("Test")
    comic = library.query_comics(folder="Saga")[0]
    library.set_progress(comic["id"], 2)
    assert [c["id"] for c in library.query_comics(smart_list="reading")] == [comic["id"]]
    assert library.continue_reading()[0]["id"] == comic["id"]
    library.set_progress(comic["id"], 3)
    assert library.comic_row(comic["id"])["read"] == 1
    assert library.query_comics(smart_list="reading") == []


def test_tags_favorites_and_reading_lists(registry):
    library = registry.get("Test")
    comics = library.query_comics(folder="Saga")
    ids = [comic["id"] for comic in comics]
    library.add_tags(ids, ["sci-fi", "vertical"])
    assert {tag["name"] for tag in library.all_tags()} == {"sci-fi", "vertical"}
    assert len(library.query_comics(tag="sci-fi")) == len(ids)
    library.remove_tag([ids[0]], "sci-fi")
    assert len(library.query_comics(tag="sci-fi")) == len(ids) - 1

    library.update_metadata([ids[0]], {"favorite": 1, "rating": 5})
    assert library.query_comics(smart_list="favorites")[0]["id"] == ids[0]

    list_id = library.create_reading_list("Best of")
    library.add_to_reading_list(list_id, ids[:2])
    assert len(library.query_comics(reading_list=list_id)) == 2


def test_batch_metadata_edit_only_touches_given_fields(registry):
    library = registry.get("Test")
    ids = [comic["id"] for comic in library.query_comics(folder="Saga")]
    library.update_metadata(ids, {"publisher": "Image"})
    for comic_id in ids:
        comic = library.comic_row(comic_id)
        assert comic["publisher"] == "Image"
        assert comic["series"] == "Saga"


def test_saved_filters_and_advanced_filtering(registry):
    library = registry.get("Test")
    library.update_metadata(
        [c["id"] for c in library.query_comics(folder="Saga")], {"publisher": "Image", "rating": 4}
    )
    library.save_filter("image-4", {"publisher": "Image", "rating": {"op": "gte", "value": 4}})
    saved = library.saved_filters()[0]
    assert len(library.query_comics(filters=saved["query"])) == 3


def test_missing_issues_and_duplicates(registry, library_root: Path):
    library = registry.get("Test")
    report = library.missing_issues()
    saga = next(item for item in report if item["series"] == "Saga")
    assert 3 in saga["missing"] and 9 in saga["missing"]

    from tests.conftest import make_cbz

    make_cbz(library_root / "Copies" / "Saga 001 (2012).cbz", pages=3)
    library.update()
    assert any(len(group["comics"]) > 1 for group in library.duplicates())


def test_cover_pack_export_and_import(registry, tmp_path: Path):
    library = registry.get("Test")
    pack = library.export_covers(tmp_path / "covers.cvpack")
    assert pack.exists()
    for cover in library.covers_dir.glob("*.jpg"):
        cover.unlink()
    assert library.import_covers(pack) == 4


def test_write_comicinfo_into_cbz(registry):
    library = registry.get("Test")
    comic = library.query_comics(search="Saga 001")[0]
    library.update_metadata([comic["id"]], {"writer": "B. K. Vaughan"}, write_file=True)
    with open_comic(library.absolute(comic["path"])) as archive:
        assert b"B. K. Vaughan" in (archive.comic_info() or b"")
