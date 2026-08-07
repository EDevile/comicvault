from comicvault.users import hash_password, verify_password


def bearer(client, username: str, password: str) -> dict:
    response = client.post("/api/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    client.cookies.clear()  # exercise the bearer flow used by remote clients
    return {"Authorization": f"Bearer {response.json()['token']}"}


def setup_users(client) -> None:
    client.post("/api/users", json={"username": "root", "password": "s3cret", "role": "admin"})
    admin = bearer(client, "root", "s3cret")
    client.post(
        "/api/users",
        json={"username": "edi", "password": "edipass", "role": "editor"},
        headers=admin,
    )
    client.post(
        "/api/users",
        json={"username": "ana", "password": "anapass", "role": "reader"},
        headers=admin,
    )
    client.post(
        "/api/users",
        json={"username": "leo", "password": "leopass", "role": "reader"},
        headers=admin,
    )
    client.cookies.clear()


def first_comic(client, headers: dict) -> dict:
    return client.get("/api/libraries/Test/comics", headers=headers).json()[0]


def test_password_hashing_roundtrip():
    encoded = hash_password("correct horse")
    assert encoded != "correct horse"
    assert verify_password("correct horse", encoded)
    assert not verify_password("wrong horse", encoded)
    assert hash_password("correct horse") != encoded  # salted


def test_open_mode_until_first_account(client):
    assert client.get("/api/status").json()["auth_enabled"] is False
    assert client.get("/api/libraries").status_code == 200
    setup_users(client)
    assert client.get("/api/status").json()["auth_enabled"] is True
    assert client.get("/api/libraries").status_code == 401


def test_login_and_session(client):
    setup_users(client)
    assert client.post(
        "/api/auth/login", json={"username": "ana", "password": "nope"}
    ).status_code == 401
    headers = bearer(client, "ana", "anapass")
    session = client.get("/api/auth/me", headers=headers).json()
    assert session == {"auth_enabled": True, "user": session["user"]}
    assert session["user"]["role"] == "reader"
    client.post("/api/auth/logout", headers=headers)
    client.cookies.clear()
    assert client.get("/api/libraries", headers=headers).status_code == 401


def test_role_permissions(client):
    setup_users(client)
    admin = bearer(client, "root", "s3cret")
    editor = bearer(client, "edi", "edipass")
    reader = bearer(client, "ana", "anapass")
    comic = first_comic(client, reader)
    metadata = {"comic_ids": [comic["id"]], "values": {"title": "Editado"}}

    def edit(headers):
        return client.put(
            "/api/libraries/Test/metadata", json=metadata, headers=headers
        ).status_code

    def rescan(headers):
        return client.post(
            "/api/libraries/Test/update", json={"folder": ""}, headers=headers
        ).status_code

    assert edit(reader) == 403
    assert edit(editor) == 200
    assert rescan(editor) == 403
    assert rescan(admin) == 200
    assert client.get("/api/users", headers=editor).status_code == 403
    assert client.get("/api/users", headers=admin).status_code == 200
    assert client.delete("/api/libraries/Test", headers=reader).status_code == 403


def test_reader_owns_progress_favorites_and_tags(client):
    setup_users(client)
    ana = bearer(client, "ana", "anapass")
    leo = bearer(client, "leo", "leopass")
    comic = first_comic(client, ana)

    client.post(
        f"/api/libraries/Test/comics/{comic['id']}/progress", json={"page": 2}, headers=ana
    )
    client.put(
        "/api/libraries/Test/metadata",
        json={"comic_ids": [comic["id"]], "values": {"favorite": 1}},
        headers=ana,
    )
    client.post(
        "/api/libraries/Test/tags",
        json={"comic_ids": [comic["id"]], "tags": ["pendiente"]},
        headers=ana,
    )
    client.post(
        f"/api/libraries/Test/comics/{comic['id']}/bookmarks", json={"page": 3}, headers=ana
    )

    mine = client.get(f"/api/libraries/Test/comics/{comic['id']}", headers=ana).json()
    theirs = client.get(f"/api/libraries/Test/comics/{comic['id']}", headers=leo).json()
    assert mine["current_page"] == 2
    assert mine["favorite"] == 1
    assert mine["tags"] == ["pendiente"]
    assert [item["page"] for item in mine["bookmarks"]] == [3]
    assert theirs["current_page"] == 1
    assert theirs["favorite"] == 0
    assert theirs["tags"] == []
    assert theirs["bookmarks"] == []

    assert client.get(
        "/api/libraries/Test/comics", params={"smart_list": "favorites"}, headers=ana
    ).json()
    assert client.get(
        "/api/libraries/Test/comics", params={"smart_list": "favorites"}, headers=leo
    ).json() == []


def test_reader_may_update_own_reading_state(client):
    setup_users(client)
    reader = bearer(client, "ana", "anapass")
    comic = first_comic(client, reader)
    response = client.put(
        "/api/libraries/Test/metadata",
        json={"comic_ids": [comic["id"]], "values": {"rating": 4}},
        headers=reader,
    )
    assert response.status_code == 200
    stored = client.get(f"/api/libraries/Test/comics/{comic['id']}", headers=reader).json()
    assert stored["rating"] == 4


def test_library_scope_restricts_access(client):
    setup_users(client)
    admin = bearer(client, "root", "s3cret")
    users = {user["username"]: user for user in client.get("/api/users", headers=admin).json()}
    client.put(
        f"/api/users/{users['leo']['id']}", json={"libraries": ["Otra"]}, headers=admin
    )
    leo = bearer(client, "leo", "leopass")
    assert client.get("/api/libraries", headers=leo).json() == []
    assert client.get("/api/libraries/Test/comics", headers=leo).status_code == 403


def test_last_admin_cannot_be_deleted(client):
    setup_users(client)
    admin = bearer(client, "root", "s3cret")
    users = {user["username"]: user for user in client.get("/api/users", headers=admin).json()}
    assert client.delete(f"/api/users/{users['root']['id']}", headers=admin).status_code == 400
    assert client.delete(f"/api/users/{users['ana']['id']}", headers=admin).status_code == 200


def test_migrates_v1_database_to_per_user_tables(tmp_path):
    """A library created before the multi-user schema keeps its data and drops the old
    UNIQUE constraints that assumed a single reader."""
    import sqlite3

    from comicvault import db

    v1 = db.SCHEMA.replace(
        """CREATE TABLE IF NOT EXISTS tags (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    user_id INTEGER NOT NULL DEFAULT 0,
    UNIQUE (name, user_id)
)""",
        """CREATE TABLE IF NOT EXISTS tags (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
)""",
    ).replace(
        "    user_id INTEGER NOT NULL DEFAULT 0,\n    page INTEGER NOT NULL",
        "    page INTEGER NOT NULL",
    ).replace("UNIQUE (comic_id, user_id, page)", "UNIQUE (comic_id, page)")
    assert "user_id INTEGER NOT NULL DEFAULT 0" not in v1

    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.executescript(v1)
    old.executescript(
        """
        INSERT INTO folders(id, path, name, parent_id) VALUES (1, '', '', NULL);
        INSERT INTO comics(id, path, file_name, folder_id) VALUES (1, 'a.cbz', 'a.cbz', 1);
        INSERT INTO tags(id, name) VALUES (1, 'favoritos');
        INSERT INTO comic_tags VALUES (1, 1);
        INSERT INTO bookmarks(comic_id, page) VALUES (1, 5);
        """
    )
    old.commit()
    old.close()

    connection = db.connect(path)
    assert connection.execute("SELECT user_id FROM tags").fetchone()[0] == 0
    assert connection.execute("SELECT COUNT(*) FROM comic_tags").fetchone()[0] == 1
    assert connection.execute("SELECT user_id, page FROM bookmarks").fetchone()[1] == 5
    # the same tag name and the same page are now free for another user
    connection.execute("INSERT INTO tags(name, user_id) VALUES ('favoritos', 2)")
    connection.execute("INSERT INTO bookmarks(comic_id, user_id, page) VALUES (1, 2, 5)")
    connection.commit()
    references = connection.execute(
        "SELECT sql FROM sqlite_master WHERE name = 'comic_tags'"
    ).fetchone()[0]
    assert "tags_new" not in references
    connection.close()
