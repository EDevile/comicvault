def test_status_lists_supported_formats(client):
    payload = client.get("/api/status").json()
    assert "cbr" in payload["supported_formats"]
    assert payload["libraries"] == ["Test"]


def test_folder_navigation(client):
    root = client.get("/api/libraries/Test/folder", params={"path": ""}).json()
    assert {folder["name"] for folder in root["folders"]} == {"Saga", "Bone"}
    saga = client.get("/api/libraries/Test/folder", params={"path": "Saga"}).json()
    assert [comic["file_name"] for comic in saga["comics"]] == [
        "Saga 001 (2012).cbz",
        "Saga 002 (2012).cbz",
        "Saga 010 (2013).cbz",
    ]


def test_search_endpoint(client):
    results = client.get("/api/libraries/Test/comics", params={"search": "bone"}).json()
    assert len(results) == 1
    assert results[0]["series"] == "Bone"


def test_page_streaming_and_filters(client):
    comic = client.get("/api/libraries/Test/comics", params={"search": "Saga 001"}).json()[0]
    plain = client.get(f"/api/libraries/Test/comics/{comic['id']}/page/1")
    assert plain.status_code == 200 and plain.content[:2] == b"\xff\xd8"
    filtered = client.get(
        f"/api/libraries/Test/comics/{comic['id']}/page/1",
        params={"width": 200, "brightness": 10, "contrast": 5, "gamma": 1.2, "crop": True},
    )
    assert filtered.status_code == 200
    assert client.get(f"/api/libraries/Test/comics/{comic['id']}/page/99").status_code == 404


def test_panels_endpoint(client):
    comic = client.get("/api/libraries/Test/comics", params={"search": "Saga 001"}).json()[0]
    payload = client.get(f"/api/libraries/Test/comics/{comic['id']}/panels/1").json()
    assert payload["panels"] and 0 <= payload["panels"][0]["w"] <= 1


def test_progress_and_bookmarks_sync(client):
    comic = client.get("/api/libraries/Test/comics", params={"search": "Saga 001"}).json()[0]
    updated = client.post(
        f"/api/libraries/Test/comics/{comic['id']}/progress", json={"page": 2, "scroll": 0.42}
    ).json()
    assert updated["current_page"] == 2 and updated["read"] == 0
    assert client.get(f"/api/libraries/Test/comics/{comic['id']}/scroll").json()["scroll"] == 0.42
    client.post(f"/api/libraries/Test/comics/{comic['id']}/bookmarks", json={"page": 2})
    detail = client.get(f"/api/libraries/Test/comics/{comic['id']}").json()
    assert detail["bookmarks"][0]["page"] == 2


def test_batch_metadata_and_tags_endpoints(client):
    comics = client.get("/api/libraries/Test/comics", params={"folder": "Saga"}).json()
    ids = [comic["id"] for comic in comics]
    response = client.put(
        "/api/libraries/Test/metadata", json={"comic_ids": ids, "values": {"publisher": "Image"}}
    )
    assert response.json()["updated"] == 3
    client.post("/api/libraries/Test/tags", json={"comic_ids": ids, "tags": ["sci-fi"]})
    assert client.get("/api/libraries/Test/tags").json()[0]["count"] == 3


def test_settings_and_custom_themes(client):
    client.put("/api/settings", json={"theme": "paper", "reader": {"double_page": True}})
    settings = client.get("/api/settings").json()["settings"]
    assert settings["theme"] == "paper" and settings["reader"]["double_page"] is True
    themes = client.post("/api/themes/mine", json={"--bg": "#101010"}).json()
    assert "mine" in themes


def test_covers_and_qr_endpoints(client):
    comic = client.get("/api/libraries/Test/comics", params={"search": "Bone"}).json()[0]
    assert client.get(f"/api/libraries/Test/comics/{comic['id']}/cover").status_code == 200
    assert client.get("/api/server/qr").headers["content-type"] == "image/png"
    assert client.get("/api/libraries/Test/covers/export").status_code == 200


def test_maintenance_endpoints(client):
    assert isinstance(client.get("/api/libraries/Test/missing").json(), list)
    assert isinstance(client.get("/api/libraries/Test/duplicates").json(), list)
    progress = client.post("/api/libraries/Test/update", json={"folder": "Saga"}).json()
    assert progress["done"] == 3 and progress["running"] is False


def test_webui_is_served(client):
    assert client.get("/webui/").status_code == 200
    assert client.get("/", follow_redirects=False).status_code in (307, 302)
