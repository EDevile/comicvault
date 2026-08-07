"""SQLite schema and connection helpers for a single library database."""

from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA_VERSION = 1

METADATA_COLUMNS = [
    "title",
    "series",
    "number",
    "issue_count",
    "volume",
    "story_arc",
    "alternate_series",
    "synopsis",
    "notes",
    "year",
    "month",
    "day",
    "writer",
    "penciller",
    "inker",
    "colorist",
    "letterer",
    "cover_artist",
    "editor",
    "publisher",
    "imprint",
    "genre",
    "web",
    "language",
    "format",
    "age_rating",
    "characters",
    "teams",
    "locations",
]

EDITABLE_COLUMNS = METADATA_COLUMNS + [
    "type",
    "rating",
    "favorite",
    "read",
    "current_page",
    "cover_page",
    "comicvine_id",
]

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS folders (
    id INTEGER PRIMARY KEY,
    parent_id INTEGER,
    name TEXT NOT NULL,
    path TEXT NOT NULL UNIQUE,
    finished INTEGER NOT NULL DEFAULT 0,
    custom_cover INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS comics (
    id INTEGER PRIMARY KEY,
    folder_id INTEGER NOT NULL REFERENCES folders(id) ON DELETE CASCADE,
    file_name TEXT NOT NULL,
    path TEXT NOT NULL UNIQUE,
    size INTEGER NOT NULL DEFAULT 0,
    mtime REAL NOT NULL DEFAULT 0,
    digest TEXT,
    added TEXT NOT NULL DEFAULT (datetime('now')),
    num_pages INTEGER NOT NULL DEFAULT 0,
    current_page INTEGER NOT NULL DEFAULT 1,
    read INTEGER NOT NULL DEFAULT 0,
    opened INTEGER NOT NULL DEFAULT 0,
    last_opened TEXT,
    rating INTEGER NOT NULL DEFAULT 0,
    favorite INTEGER NOT NULL DEFAULT 0,
    type TEXT NOT NULL DEFAULT 'comic',
    cover_page INTEGER NOT NULL DEFAULT 0,
    custom_cover INTEGER NOT NULL DEFAULT 0,
    comicvine_id TEXT,
    {", ".join(f"{column} TEXT" for column in METADATA_COLUMNS)}
);
CREATE INDEX IF NOT EXISTS idx_comics_folder ON comics(folder_id);
CREATE INDEX IF NOT EXISTS idx_comics_series ON comics(series);
CREATE INDEX IF NOT EXISTS idx_folders_parent ON folders(parent_id);
CREATE TABLE IF NOT EXISTS tags (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS comic_tags (
    comic_id INTEGER NOT NULL REFERENCES comics(id) ON DELETE CASCADE,
    tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (comic_id, tag_id)
);
CREATE TABLE IF NOT EXISTS reading_lists (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    parent_id INTEGER REFERENCES reading_lists(id) ON DELETE CASCADE,
    position INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS reading_list_items (
    list_id INTEGER NOT NULL REFERENCES reading_lists(id) ON DELETE CASCADE,
    comic_id INTEGER NOT NULL REFERENCES comics(id) ON DELETE CASCADE,
    position INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (list_id, comic_id)
);
CREATE TABLE IF NOT EXISTS bookmarks (
    id INTEGER PRIMARY KEY,
    comic_id INTEGER NOT NULL REFERENCES comics(id) ON DELETE CASCADE,
    page INTEGER NOT NULL,
    note TEXT,
    created TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (comic_id, page)
);
CREATE TABLE IF NOT EXISTS saved_filters (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    query TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def connect(db_path: str | Path) -> sqlite3.Connection:
    """Open (creating if needed) a library database with the schema applied."""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, check_same_thread=False)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    connection.executescript(SCHEMA)
    connection.execute(
        "INSERT OR IGNORE INTO settings(key, value) VALUES ('schema_version', ?)",
        (str(SCHEMA_VERSION),),
    )
    connection.commit()
    return connection


def row_to_dict(row: sqlite3.Row | None) -> dict | None:
    return dict(row) if row is not None else None
