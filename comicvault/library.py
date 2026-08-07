"""Library model: indexing, querying and maintenance of a comic collection."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import threading
import time
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from . import archives, comicinfo
from .db import EDITABLE_COLUMNS, METADATA_COLUMNS, PER_USER_COLUMNS, connect
from .natsort import entry_key, natural_key, parse_number

CONTROL_DIR = ".comicvault"


@dataclass
class ScanProgress:
    """Granular progress of a library rescan, exposed to the UI."""

    running: bool = False
    total: int = 0
    done: int = 0
    current: str = ""
    started: float = 0.0
    finished: float = 0.0
    error: str = ""
    scope: str = ""

    def as_dict(self) -> dict:
        elapsed = (self.finished or time.time()) - self.started if self.started else 0.0
        rate = self.done / elapsed if elapsed > 0 and self.done else 0.0
        remaining = (self.total - self.done) / rate if rate > 0 else None
        return {
            "running": self.running,
            "total": self.total,
            "done": self.done,
            "current": self.current,
            "scope": self.scope,
            "elapsed": round(elapsed, 1),
            "eta": round(remaining, 1) if remaining is not None else None,
            "error": self.error,
        }


@dataclass
class Library:
    """A collection of comics rooted at a folder on disk."""

    name: str
    path: Path
    covers_path: Path | None = None
    _lock: threading.RLock = field(default_factory=threading.RLock, repr=False)

    def __post_init__(self):
        self.path = Path(self.path).expanduser().resolve()
        self.control_dir.mkdir(parents=True, exist_ok=True)
        self.covers_dir.mkdir(parents=True, exist_ok=True)
        self.db = connect(self.control_dir / "library.db")
        self.progress = ScanProgress()

    # ------------------------------------------------------------------ paths
    @property
    def control_dir(self) -> Path:
        return self.path / CONTROL_DIR

    @property
    def covers_dir(self) -> Path:
        return Path(self.covers_path) if self.covers_path else self.control_dir / "covers"

    def cover_file(self, comic_id: int) -> Path:
        return self.covers_dir / f"{comic_id}.jpg"

    def absolute(self, relative: str) -> Path:
        return self.path / relative

    def relative(self, absolute: Path) -> str:
        return str(Path(absolute).relative_to(self.path)).replace(os.sep, "/")

    # --------------------------------------------------------------- settings
    def get_setting(self, key: str, default=None):
        row = self.db.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        if row is None:
            return default
        try:
            return json.loads(row["value"])
        except json.JSONDecodeError:
            return row["value"]

    def set_setting(self, key: str, value) -> None:
        self.db.execute(
            "INSERT INTO settings(key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(value)),
        )
        self.db.commit()

    # ---------------------------------------------------------------- scanning
    def _folder_id(self, folder: Path) -> int:
        relative = "" if folder == self.path else self.relative(folder)
        row = self.db.execute("SELECT id FROM folders WHERE path = ?", (relative,)).fetchone()
        if row:
            return row["id"]
        parent_id = None if relative == "" else self._folder_id(folder.parent)
        name = self.name if relative == "" else folder.name
        cursor = self.db.execute(
            "INSERT INTO folders(parent_id, name, path) VALUES (?, ?, ?)",
            (parent_id, name, relative),
        )
        return int(cursor.lastrowid)

    def _candidate_files(self, root: Path) -> list[Path]:
        found: list[Path] = []
        for current, dirs, files in os.walk(root):
            dirs[:] = sorted(d for d in dirs if not d.startswith("."))
            current_path = Path(current)
            images = [f for f in files if archives.is_image_file(f)]
            comics = [f for f in files if archives.is_comic_file(f)]
            found.extend(current_path / f for f in sorted(comics, key=natural_key))
            # a folder made only of loose images counts as a single comic
            if images and not comics and current_path != self.path:
                found.append(current_path)
        return found

    def update(self, subfolder: str = "", use_comicinfo: bool = True) -> dict:
        """Rescan the library (or a single folder) and index new/changed comics."""
        with self._lock:
            root = self.absolute(subfolder) if subfolder else self.path
            self.progress = ScanProgress(
                running=True, started=time.time(), scope=subfolder or "/"
            )
            try:
                files = self._candidate_files(root)
                self.progress.total = len(files)
                for file_path in files:
                    self.progress.current = file_path.name
                    try:
                        self._index_comic(file_path, use_comicinfo=use_comicinfo)
                    except Exception as error:  # noqa: BLE001 - keep scanning
                        self.progress.error = f"{file_path.name}: {error}"
                    self.progress.done += 1
                self._prune_missing(subfolder)
                self.db.commit()
            except Exception as error:  # noqa: BLE001
                self.progress.error = str(error)
            finally:
                self.progress.running = False
                self.progress.finished = time.time()
                self.set_setting("last_update", time.time())
            return self.progress.as_dict()

    def _index_comic(self, file_path: Path, use_comicinfo: bool = True) -> int:
        relative = self.relative(file_path)
        stat = file_path.stat()
        size = stat.st_size if file_path.is_file() else 0
        row = self.db.execute(
            "SELECT id, mtime, size FROM comics WHERE path = ?", (relative,)
        ).fetchone()
        if row and row["mtime"] == stat.st_mtime and row["size"] == size:
            return row["id"]

        folder_id = self._folder_id(file_path.parent if file_path.is_file() else file_path.parent)
        metadata: dict = {}
        num_pages = 0
        cover_bytes: bytes | None = None
        with archives.open_comic(file_path) as comic:
            num_pages = comic.page_count
            if use_comicinfo:
                info = comic.comic_info()
                if info:
                    metadata = comicinfo.parse(info)
            if num_pages:
                try:
                    cover_bytes = archives.make_thumbnail(comic.read_page(0))
                except Exception:  # noqa: BLE001 - cover generation is best effort
                    cover_bytes = None

        defaults = guess_metadata_from_name(file_path.name)
        for key, value in defaults.items():
            metadata.setdefault(key, value)
        metadata["num_pages"] = num_pages

        if row:
            comic_id = row["id"]
            self.db.execute(
                "UPDATE comics SET size = ?, mtime = ?, num_pages = ? WHERE id = ?",
                (size, stat.st_mtime, num_pages, comic_id),
            )
            fields = {k: v for k, v in metadata.items() if k != "num_pages"}
            self.update_metadata([comic_id], fields, write_file=False)
        else:
            columns = ["folder_id", "file_name", "path", "size", "mtime", "num_pages", "digest"]
            values = [
                folder_id,
                file_path.name,
                relative,
                size,
                stat.st_mtime,
                num_pages,
                quick_digest(file_path),
            ]
            for column in METADATA_COLUMNS + ["type"]:
                if column in metadata:
                    columns.append(column)
                    values.append(metadata[column])
            placeholders = ", ".join("?" for _ in columns)
            cursor = self.db.execute(
                f"INSERT INTO comics({', '.join(columns)}) VALUES ({placeholders})", values
            )
            comic_id = int(cursor.lastrowid)
        if cover_bytes:
            self.cover_file(comic_id).write_bytes(cover_bytes)
        return comic_id

    def _prune_missing(self, subfolder: str = "") -> None:
        prefix = f"{subfolder}/" if subfolder else ""
        rows = self.db.execute(
            "SELECT id, path FROM comics WHERE path LIKE ?", (f"{prefix}%",)
        ).fetchall()
        for row in rows:
            if not self.absolute(row["path"]).exists():
                self.db.execute("DELETE FROM comics WHERE id = ?", (row["id"],))
                self.cover_file(row["id"]).unlink(missing_ok=True)
        self.db.execute(
            "DELETE FROM folders WHERE path != '' AND id NOT IN "
            "(SELECT folder_id FROM comics) AND id NOT IN (SELECT parent_id FROM folders "
            "WHERE parent_id IS NOT NULL)"
        )

    # ---------------------------------------------------------------- queries
    def folder_tree(self) -> list[dict]:
        rows = self.db.execute(
            "SELECT f.*, (SELECT COUNT(*) FROM comics c WHERE c.folder_id = f.id) AS comic_count "
            "FROM folders f"
        ).fetchall()
        nodes = {row["id"]: {**dict(row), "children": []} for row in rows}
        roots = []
        for node in nodes.values():
            parent = nodes.get(node["parent_id"])
            (parent["children"] if parent else roots).append(node)
        for node in nodes.values():
            node["children"].sort(key=lambda item: natural_key(item["name"]))
        return roots

    # --------------------------------------------------------- per-user state
    def _apply_overlay(self, comics: list[dict], user_id: int) -> list[dict]:
        """Replace the shared reading state with the state owned by ``user_id``."""
        if not user_id or not comics:
            return comics
        by_id = {comic["id"]: comic for comic in comics}
        placeholders = ",".join("?" * len(by_id))
        rows = self.db.execute(
            f"SELECT * FROM user_progress WHERE user_id = ? AND comic_id IN ({placeholders})",
            [user_id, *by_id],
        )
        defaults = {"current_page": 1, "read": 0, "opened": 0, "last_opened": None,
                    "favorite": 0, "rating": 0}
        for comic in comics:
            comic.update(defaults)
        for row in rows:
            comic = by_id[row["comic_id"]]
            for column in PER_USER_COLUMNS:
                comic[column] = row[column]
        return comics

    def _progress_expression(self, column: str, user_id: int) -> str:
        if not user_id:
            return f"c.{column}"
        return (
            f"COALESCE((SELECT up.{column} FROM user_progress up "
            f"WHERE up.comic_id = c.id AND up.user_id = {int(user_id)}), "
            f"{'NULL' if column == 'last_opened' else 0})"
        )

    def _set_progress_fields(self, comic_id: int, user_id: int, fields: dict) -> None:
        if not fields:
            return
        if not user_id:
            assignments = ", ".join(f"{key} = ?" for key in fields)
            self.db.execute(
                f"UPDATE comics SET {assignments} WHERE id = ?", [*fields.values(), comic_id]
            )
        else:
            columns = list(fields)
            self.db.execute(
                f"INSERT INTO user_progress(user_id, comic_id, {', '.join(columns)}) "
                f"VALUES (?, ?, {', '.join('?' * len(columns))}) "
                "ON CONFLICT(user_id, comic_id) DO UPDATE SET "
                + ", ".join(f"{key} = excluded.{key}" for key in columns),
                [user_id, comic_id, *fields.values()],
            )
        self.db.commit()

    def get_scroll(self, comic_id: int, user_id: int = 0) -> float:
        return float(self.get_setting(f"scroll:{user_id}:{comic_id}", 0.0))

    def set_scroll(self, comic_id: int, value: float, user_id: int = 0) -> None:
        self.set_setting(f"scroll:{user_id}:{comic_id}", float(value))

    def comic_row(self, comic_id: int, user_id: int = 0) -> dict | None:
        row = self.db.execute("SELECT * FROM comics WHERE id = ?", (comic_id,)).fetchone()
        if row is None:
            return None
        comic = self._apply_overlay([dict(row)], user_id)[0]
        comic["tags"] = self.comic_tags(comic_id, user_id)
        comic["bookmarks"] = [
            dict(item)
            for item in self.db.execute(
                "SELECT page, note FROM bookmarks WHERE comic_id = ? AND user_id = ? "
                "ORDER BY page",
                (comic_id, user_id),
            )
        ]
        return comic

    def query_comics(
        self,
        folder: str | None = None,
        recursive: bool = False,
        search: str = "",
        smart_list: str = "",
        tag: str | None = None,
        reading_list: int | None = None,
        filters: dict | None = None,
        sort: str = "natural",
        descending: bool = False,
        limit: int | None = None,
        offset: int = 0,
        user_id: int = 0,
    ) -> list[dict]:
        """Main listing endpoint: folders, smart lists, tags, search and filters."""
        where: list[str] = []
        params: list = []
        if folder is not None:
            if recursive:
                where.append("(c.path LIKE ? OR ? = '')")
                params.extend([f"{folder}/%", folder])
            else:
                where.append("f.path = ?")
                params.append(folder)
        if search:
            terms = [term for term in search.split() if term]
            searchable = ["c.file_name", "c.title", "c.series", "c.writer", "c.publisher",
                          "c.synopsis", "c.characters", "c.story_arc", "c.path"]
            for term in terms:
                clause = " OR ".join(f"{column} LIKE ?" for column in searchable)
                where.append(f"({clause})")
                params.extend([f"%{term}%"] * len(searchable))
        read_expr = self._progress_expression("read", user_id)
        opened_expr = self._progress_expression("opened", user_id)
        last_opened_expr = self._progress_expression("last_opened", user_id)
        if smart_list == "favorites":
            where.append(f"{self._progress_expression('favorite', user_id)} = 1")
        elif smart_list == "reading":
            where.append(f"{opened_expr} = 1 AND {read_expr} = 0")
        elif smart_list == "recent":
            where.append(f"{last_opened_expr} IS NOT NULL")
        elif smart_list == "unread":
            where.append(f"{read_expr} = 0")
        elif smart_list == "read":
            where.append(f"{read_expr} = 1")
        elif smart_list == "added":
            pass
        if tag:
            where.append(
                "c.id IN (SELECT ct.comic_id FROM comic_tags ct JOIN tags t ON t.id = ct.tag_id "
                "WHERE t.name = ? AND t.user_id IN (0, ?))"
            )
            params.extend([tag, user_id])
        if reading_list is not None:
            where.append("c.id IN (SELECT comic_id FROM reading_list_items WHERE list_id = ?)")
            params.append(reading_list)
        for clause, value in build_filter_clauses(filters or {}):
            where.append(clause)
            params.extend(value)

        sql = (
            "SELECT c.* FROM comics c JOIN folders f ON f.id = c.folder_id"
            + (" WHERE " + " AND ".join(where) if where else "")
        )
        order = {
            "recent": f" ORDER BY {last_opened_expr} DESC",
            "added": " ORDER BY c.added DESC, c.id DESC",
            "rating": " ORDER BY c.rating DESC",
        }.get(smart_list if smart_list in {"recent", "added"} else sort, "")
        rows = [dict(row) for row in self.db.execute(sql + order, params)]
        if not order:
            rows.sort(
                key=lambda comic: sort_key(comic, sort),
                reverse=descending,
            )
        elif descending:
            rows.reverse()
        rows = self._apply_overlay(rows, user_id)
        if limit is not None:
            rows = rows[offset : offset + limit]
        for comic in rows:
            comic["tags"] = self.comic_tags(comic["id"], user_id)
        return rows

    def folder_children(self, folder: str) -> list[dict]:
        row = self.db.execute("SELECT id FROM folders WHERE path = ?", (folder,)).fetchone()
        if row is None:
            return []
        children = [
            dict(item)
            for item in self.db.execute(
                "SELECT f.*, (SELECT COUNT(*) FROM comics c WHERE c.folder_id = f.id) AS "
                "comic_count FROM folders f WHERE parent_id = ?",
                (row["id"],),
            )
        ]
        children.sort(key=lambda item: natural_key(item["name"]))
        for child in children:
            cover = self.db.execute(
                "SELECT id FROM comics WHERE folder_id = ? ORDER BY file_name LIMIT 1",
                (child["id"],),
            ).fetchone()
            child["cover_comic_id"] = cover["id"] if cover else None
        return children

    def continue_reading(
        self, folder: str | None = None, limit: int = 12, user_id: int = 0
    ) -> list[dict]:
        comics = self.query_comics(
            folder=folder, recursive=folder is not None, smart_list="reading", sort="recent",
            user_id=user_id,
        )
        comics.sort(key=lambda comic: comic.get("last_opened") or "", reverse=True)
        return comics[:limit]

    # --------------------------------------------------------------- metadata
    def update_metadata(
        self, comic_ids: list[int], values: dict, write_file: bool = False, user_id: int = 0
    ) -> int:
        """Update one or many comics; only the provided fields are touched.

        Reading state (progress, favourite, rating) belongs to ``user_id`` while the
        remaining metadata is shared by the whole library.
        """
        fields = {key: value for key, value in values.items() if key in EDITABLE_COLUMNS}
        if not fields or not comic_ids:
            return 0
        personal = {key: fields.pop(key) for key in list(fields) if key in PER_USER_COLUMNS}
        for comic_id in comic_ids:
            self._set_progress_fields(comic_id, user_id, personal)
        if fields:
            assignments = ", ".join(f"{key} = ?" for key in fields)
            for comic_id in comic_ids:
                self.db.execute(
                    f"UPDATE comics SET {assignments} WHERE id = ?",
                    [*fields.values(), comic_id],
                )
        self.db.commit()
        if write_file:
            for comic_id in comic_ids:
                self.write_comicinfo(comic_id)
        return len(comic_ids)

    def write_comicinfo(self, comic_id: int) -> bool:
        """Persist metadata back into the comic container as ComicInfo.xml (CBZ only)."""
        comic = self.comic_row(comic_id)
        if comic is None:
            return False
        target = self.absolute(comic["path"])
        if target.suffix.lower() not in {".cbz", ".zip"}:
            return False
        payload = comicinfo.serialize(comic)
        temporary = target.with_suffix(target.suffix + ".tmp")
        with zipfile.ZipFile(target) as source, zipfile.ZipFile(
            temporary, "w", zipfile.ZIP_DEFLATED
        ) as destination:
            for item in source.infolist():
                if Path(item.filename).name.lower() == archives.COMIC_INFO_NAME:
                    continue
                destination.writestr(item, source.read(item.filename))
            destination.writestr("ComicInfo.xml", payload)
        temporary.replace(target)
        self.db.execute(
            "UPDATE comics SET mtime = ? WHERE id = ?", (target.stat().st_mtime, comic_id)
        )
        self.db.commit()
        return True

    def set_custom_cover(self, comic_id: int, image: bytes) -> None:
        self.cover_file(comic_id).write_bytes(archives.make_thumbnail(image))
        self.db.execute("UPDATE comics SET custom_cover = 1 WHERE id = ?", (comic_id,))
        self.db.commit()

    # ------------------------------------------------------------------- tags
    def comic_tags(self, comic_id: int, user_id: int = 0) -> list[str]:
        return [
            row["name"]
            for row in self.db.execute(
                "SELECT DISTINCT t.name FROM tags t JOIN comic_tags ct ON ct.tag_id = t.id "
                "WHERE ct.comic_id = ? AND t.user_id IN (0, ?) ORDER BY t.name",
                (comic_id, user_id),
            )
        ]

    def all_tags(self, user_id: int = 0) -> list[dict]:
        return [
            dict(row)
            for row in self.db.execute(
                "SELECT t.name, t.user_id, COUNT(ct.comic_id) AS count FROM tags t "
                "LEFT JOIN comic_tags ct ON ct.tag_id = t.id WHERE t.user_id IN (0, ?) "
                "GROUP BY t.id ORDER BY t.name",
                (user_id,),
            )
        ]

    def add_tags(self, comic_ids: list[int], tags: list[str], user_id: int = 0) -> None:
        for name in tags:
            name = name.strip()
            if not name:
                continue
            self.db.execute(
                "INSERT OR IGNORE INTO tags(name, user_id) VALUES (?, ?)", (name, user_id)
            )
            tag_id = self.db.execute(
                "SELECT id FROM tags WHERE name = ? AND user_id = ?", (name, user_id)
            ).fetchone()["id"]
            for comic_id in comic_ids:
                self.db.execute(
                    "INSERT OR IGNORE INTO comic_tags(comic_id, tag_id) VALUES (?, ?)",
                    (comic_id, tag_id),
                )
        self.db.commit()

    def remove_tag(self, comic_ids: list[int], tag: str, user_id: int = 0) -> None:
        rows = self.db.execute(
            "SELECT id FROM tags WHERE name = ? AND user_id IN (0, ?)", (tag, user_id)
        ).fetchall()
        for row in rows:
            for comic_id in comic_ids:
                self.db.execute(
                    "DELETE FROM comic_tags WHERE comic_id = ? AND tag_id = ?",
                    (comic_id, row["id"]),
                )
        self.db.commit()

    # ---------------------------------------------------------- reading lists
    def reading_lists(self) -> list[dict]:
        return [
            dict(row)
            for row in self.db.execute(
                "SELECT rl.*, (SELECT COUNT(*) FROM reading_list_items i WHERE i.list_id = rl.id) "
                "AS count FROM reading_lists rl ORDER BY position, name"
            )
        ]

    def create_reading_list(self, name: str, parent_id: int | None = None) -> int:
        cursor = self.db.execute(
            "INSERT INTO reading_lists(name, parent_id) VALUES (?, ?)", (name, parent_id)
        )
        self.db.commit()
        return int(cursor.lastrowid)

    def delete_reading_list(self, list_id: int) -> None:
        self.db.execute("DELETE FROM reading_lists WHERE id = ?", (list_id,))
        self.db.commit()

    def add_to_reading_list(self, list_id: int, comic_ids: list[int]) -> None:
        row = self.db.execute(
            "SELECT COALESCE(MAX(position), 0) AS top FROM reading_list_items WHERE list_id = ?",
            (list_id,),
        ).fetchone()
        position = row["top"]
        for comic_id in comic_ids:
            position += 1
            self.db.execute(
                "INSERT OR IGNORE INTO reading_list_items(list_id, comic_id, position) "
                "VALUES (?, ?, ?)",
                (list_id, comic_id, position),
            )
        self.db.commit()

    def remove_from_reading_list(self, list_id: int, comic_ids: list[int]) -> None:
        for comic_id in comic_ids:
            self.db.execute(
                "DELETE FROM reading_list_items WHERE list_id = ? AND comic_id = ?",
                (list_id, comic_id),
            )
        self.db.commit()

    # -------------------------------------------------------- reading status
    def open_comic_record(self, comic_id: int, user_id: int = 0) -> None:
        if not user_id:
            self.db.execute(
                "UPDATE comics SET opened = 1, last_opened = datetime('now') WHERE id = ?",
                (comic_id,),
            )
            self.db.commit()
            return
        self.db.execute(
            "INSERT INTO user_progress(user_id, comic_id, opened, last_opened) "
            "VALUES (?, ?, 1, datetime('now')) ON CONFLICT(user_id, comic_id) DO UPDATE SET "
            "opened = 1, last_opened = datetime('now')",
            (user_id, comic_id),
        )
        self.db.commit()

    def set_progress(
        self, comic_id: int, page: int, read: bool | None = None, user_id: int = 0
    ) -> dict | None:
        comic = self.comic_row(comic_id, user_id)
        if comic is None:
            return None
        page = max(1, min(page, comic["num_pages"] or page))
        finished = read if read is not None else page >= (comic["num_pages"] or page)
        self._set_progress_fields(
            comic_id,
            user_id,
            {"current_page": page, "read": int(bool(finished)), "opened": 1},
        )
        self.open_comic_record(comic_id, user_id)
        return self.comic_row(comic_id, user_id)

    def set_read(self, comic_ids: list[int], read: bool, user_id: int = 0) -> None:
        for comic_id in comic_ids:
            row = self.db.execute(
                "SELECT num_pages FROM comics WHERE id = ?", (comic_id,)
            ).fetchone()
            pages = row["num_pages"] if row else 1
            self._set_progress_fields(
                comic_id,
                user_id,
                {"read": int(read), "current_page": pages if read else 1,
                 "opened": 1 if read else 0},
            )

    def set_folder_read(self, folder: str, read: bool, user_id: int = 0) -> None:
        rows = self.db.execute(
            "SELECT id FROM comics WHERE path LIKE ?", (f"{folder}/%" if folder else "%",)
        ).fetchall()
        self.set_read([row["id"] for row in rows], read, user_id)

    def add_bookmark(self, comic_id: int, page: int, note: str = "", user_id: int = 0) -> None:
        self.db.execute(
            "INSERT INTO bookmarks(comic_id, user_id, page, note) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(comic_id, user_id, page) DO UPDATE SET note = excluded.note",
            (comic_id, user_id, page, note),
        )
        self.db.commit()

    def remove_bookmark(self, comic_id: int, page: int, user_id: int = 0) -> None:
        self.db.execute(
            "DELETE FROM bookmarks WHERE comic_id = ? AND page = ? AND user_id = ?",
            (comic_id, page, user_id),
        )
        self.db.commit()

    # -------------------------------------------------------- saved filters
    def saved_filters(self) -> list[dict]:
        return [
            {"id": row["id"], "name": row["name"], "query": json.loads(row["query"])}
            for row in self.db.execute("SELECT * FROM saved_filters ORDER BY name")
        ]

    def save_filter(self, name: str, query: dict) -> int:
        cursor = self.db.execute(
            "INSERT INTO saved_filters(name, query) VALUES (?, ?) "
            "ON CONFLICT(name) DO UPDATE SET query = excluded.query",
            (name, json.dumps(query)),
        )
        self.db.commit()
        return int(cursor.lastrowid)

    def delete_filter(self, filter_id: int) -> None:
        self.db.execute("DELETE FROM saved_filters WHERE id = ?", (filter_id,))
        self.db.commit()

    # ---------------------------------------------------------- maintenance
    def duplicates(self) -> list[dict]:
        """Group comics that share size+digest or the same series/number pair."""
        groups: dict[tuple, list[dict]] = {}
        for row in self.db.execute("SELECT * FROM comics"):
            comic = dict(row)
            key = ("digest", comic["digest"], comic["size"]) if comic["digest"] else None
            if key:
                groups.setdefault(key, []).append(comic)
            if comic.get("series") and comic.get("number"):
                groups.setdefault(
                    ("issue", comic["series"].lower(), str(comic["number"]).lower()), []
                ).append(comic)
        result = []
        seen: set[frozenset] = set()
        for key, comics in groups.items():
            if len(comics) < 2:
                continue
            identity = frozenset(comic["id"] for comic in comics)
            if identity in seen:
                continue
            seen.add(identity)
            result.append({"reason": key[0], "key": key[1], "comics": comics})
        return result

    def missing_issues(self) -> list[dict]:
        """Detect numbering gaps within each series."""
        series: dict[str, list[float]] = {}
        for row in self.db.execute(
            "SELECT series, number FROM comics WHERE series IS NOT NULL AND number IS NOT NULL"
        ):
            value = parse_number(row["number"])
            if value is not None:
                series.setdefault(row["series"], []).append(value)
        report = []
        for name, numbers in series.items():
            present = sorted({int(n) for n in numbers if float(n).is_integer()})
            if len(present) < 2:
                continue
            missing = [n for n in range(present[0], present[-1] + 1) if n not in present]
            if missing:
                report.append(
                    {
                        "series": name,
                        "first": present[0],
                        "last": present[-1],
                        "have": len(present),
                        "missing": missing,
                    }
                )
        report.sort(key=lambda item: item["series"].lower())
        return report

    def export_covers(self, destination: Path) -> Path:
        """Pack the visual catalogue (covers + metadata) without the comic files."""
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED) as bundle:
            catalogue = []
            for row in self.db.execute("SELECT * FROM comics"):
                comic = dict(row)
                catalogue.append(comic)
                cover = self.cover_file(comic["id"])
                if cover.exists():
                    bundle.write(cover, f"covers/{comic['id']}.jpg")
            bundle.writestr(
                "catalogue.json",
                json.dumps({"library": self.name, "comics": catalogue}, indent=1, default=str),
            )
        return destination

    def import_covers(self, source: Path) -> int:
        """Restore covers exported by :meth:`export_covers`, matched by path."""
        imported = 0
        with zipfile.ZipFile(source) as bundle:
            catalogue = json.loads(bundle.read("catalogue.json"))
            by_path = {comic["path"]: comic for comic in catalogue["comics"]}
            for path, comic in by_path.items():
                row = self.db.execute("SELECT id FROM comics WHERE path = ?", (path,)).fetchone()
                if row is None:
                    continue
                name = f"covers/{comic['id']}.jpg"
                if name in bundle.namelist():
                    self.cover_file(row["id"]).write_bytes(bundle.read(name))
                    imported += 1
        return imported

    def import_content(self, sources: list[Path], destination_folder: str = "") -> list[str]:
        """Copy dropped files/folders into the library and index them."""
        target = self.absolute(destination_folder) if destination_folder else self.path
        target.mkdir(parents=True, exist_ok=True)
        copied = []
        for source in sources:
            source = Path(source)
            final = target / source.name
            if source.is_dir():
                shutil.copytree(source, final, dirs_exist_ok=True)
            else:
                shutil.copy2(source, final)
            copied.append(self.relative(final))
        self.update(destination_folder)
        return copied

    def stats(self, user_id: int = 0) -> dict:
        row = self.db.execute(
            "SELECT COUNT(*) AS comics, "
            f"SUM({self._progress_expression('read', user_id)}) AS read, "
            f"SUM({self._progress_expression('favorite', user_id)}) AS favorites, "
            "SUM(num_pages) AS pages, SUM(size) AS size FROM comics c"
        ).fetchone()
        folders = self.db.execute("SELECT COUNT(*) AS n FROM folders").fetchone()["n"]
        return {
            "name": self.name,
            "path": str(self.path),
            "comics": row["comics"] or 0,
            "read": row["read"] or 0,
            "favorites": row["favorites"] or 0,
            "pages": row["pages"] or 0,
            "size": row["size"] or 0,
            "folders": folders,
            "covers_dir": str(self.covers_dir),
            "last_update": self.get_setting("last_update"),
        }


def sort_key(comic: dict, sort: str):
    if sort == "title":
        return natural_key(comic.get("title") or comic["file_name"])
    if sort == "series":
        return (
            natural_key(comic.get("series") or ""),
            parse_number(comic.get("number")) or 0.0,
        )
    if sort == "rating":
        return (-int(comic.get("rating") or 0),)
    if sort == "date":
        return (int(comic.get("year") or 0), int(comic.get("month") or 0))
    return entry_key(False, comic.get("number"), comic.get("file_name", ""))


FILTER_OPERATORS = {
    "eq": "{column} = ?",
    "neq": "{column} != ?",
    "gte": "{column} >= ?",
    "lte": "{column} <= ?",
    "contains": "{column} LIKE ?",
}

FILTERABLE = {
    "publisher", "year", "rating", "read", "type", "genre", "writer", "series", "language",
    "age_rating", "favorite", "format",
}


def build_filter_clauses(filters: dict) -> list[tuple[str, list]]:
    """Translate the saved-filter JSON structure into SQL fragments."""
    clauses: list[tuple[str, list]] = []
    for key, condition in filters.items():
        if key not in FILTERABLE:
            continue
        if isinstance(condition, dict):
            operator = condition.get("op", "eq")
            value = condition.get("value")
        else:
            operator, value = "eq", condition
        template = FILTER_OPERATORS.get(operator)
        if template is None or value is None:
            continue
        if operator == "contains":
            value = f"%{value}%"
        clauses.append((template.format(column=f"c.{key}"), [value]))
    return clauses


def quick_digest(path: Path) -> str:
    """Cheap content fingerprint (head + tail + size) used for duplicate detection."""
    if not path.is_file():
        return ""
    digest = hashlib.sha1()
    size = path.stat().st_size
    digest.update(str(size).encode())
    with path.open("rb") as handle:
        digest.update(handle.read(65536))
        if size > 131072:
            handle.seek(-65536, os.SEEK_END)
            digest.update(handle.read(65536))
    return digest.hexdigest()


def guess_metadata_from_name(file_name: str) -> dict:
    """Derive series/number/year from a typical "Series 012 (2019).cbz" file name."""
    import re

    stem = Path(file_name).stem
    metadata: dict = {"title": stem}
    year = re.search(r"\((\d{4})\)", stem)
    if year:
        metadata["year"] = int(year.group(1))
        stem = stem[: year.start()].strip()
    match = re.match(r"^(?P<series>.+?)[\s_-]+#?(?P<number>\d{1,4}(?:\.\d+)?)\s*$", stem)
    if match:
        metadata["series"] = match.group("series").replace("_", " ").strip(" -")
        metadata["number"] = match.group("number").lstrip("0") or "0"
    else:
        metadata["series"] = stem.replace("_", " ").strip()
    return metadata
