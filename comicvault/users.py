"""User accounts, password hashing, roles and bearer tokens for the server."""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

ROLES = ("admin", "editor", "reader")
ROLE_LEVEL = {"reader": 0, "editor": 1, "admin": 2}
HASH_ITERATIONS = 240_000
TOKEN_TTL = 30 * 24 * 3600

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'reader',
    display_name TEXT,
    libraries TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    last_login TEXT
);
CREATE TABLE IF NOT EXISTS tokens (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created REAL NOT NULL,
    device TEXT
);
"""


@dataclass(frozen=True)
class User:
    id: int
    username: str
    role: str
    display_name: str = ""
    libraries: tuple[str, ...] = ()

    def can(self, role: str) -> bool:
        return ROLE_LEVEL[self.role] >= ROLE_LEVEL[role]

    def sees_library(self, name: str) -> bool:
        return not self.libraries or name in self.libraries

    def as_dict(self) -> dict:
        return {
            "id": self.id,
            "username": self.username,
            "role": self.role,
            "display_name": self.display_name,
            "libraries": list(self.libraries),
        }


#: Identity used when authentication is disabled: full rights, shared library state.
ANONYMOUS = User(id=0, username="local", role="admin", display_name="Local")


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, HASH_ITERATIONS)
    return f"pbkdf2_sha256${HASH_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        _, iterations, salt_hex, digest_hex = encoded.split("$")
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), bytes.fromhex(salt_hex), int(iterations)
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(digest.hex(), digest_hex)


class UserManager:
    """Stores accounts and issued tokens in a dedicated SQLite database."""

    def __init__(self, db_path: str | Path):
        path = Path(db_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(SCHEMA)
        self.db.commit()

    # ------------------------------------------------------------------ users
    def count(self) -> int:
        return int(self.db.execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"])

    @property
    def enabled(self) -> bool:
        """Authentication only kicks in once at least one account exists."""
        return self.count() > 0

    def _user(self, row: sqlite3.Row | None) -> User | None:
        if row is None:
            return None
        libraries = tuple(name for name in (row["libraries"] or "").split("\n") if name)
        return User(
            id=row["id"],
            username=row["username"],
            role=row["role"],
            display_name=row["display_name"] or row["username"],
            libraries=libraries,
        )

    def get(self, user_id: int) -> User | None:
        row = self.db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return self._user(row)

    def by_username(self, username: str) -> User | None:
        row = self.db.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        return self._user(row)

    def list(self) -> list[dict]:
        return [
            {**self._user(row).as_dict(), "created_at": row["created_at"],
             "last_login": row["last_login"]}
            for row in self.db.execute("SELECT * FROM users ORDER BY username")
        ]

    def create(
        self,
        username: str,
        password: str,
        role: str = "reader",
        display_name: str = "",
        libraries: list[str] | None = None,
    ) -> User:
        username = username.strip()
        if not username or not password:
            raise ValueError("username and password are required")
        if role not in ROLES:
            raise ValueError(f"unknown role: {role}")
        if self.by_username(username):
            raise ValueError(f"user '{username}' already exists")
        cursor = self.db.execute(
            "INSERT INTO users(username, password_hash, role, display_name, libraries) "
            "VALUES (?, ?, ?, ?, ?)",
            (username, hash_password(password), role, display_name or username,
             "\n".join(libraries or [])),
        )
        self.db.commit()
        return self.get(int(cursor.lastrowid))

    def update(
        self,
        user_id: int,
        password: str | None = None,
        role: str | None = None,
        display_name: str | None = None,
        libraries: list[str] | None = None,
    ) -> User | None:
        if role is not None and role not in ROLES:
            raise ValueError(f"unknown role: {role}")
        assignments, values = [], []
        if password:
            assignments.append("password_hash = ?")
            values.append(hash_password(password))
        if role is not None:
            assignments.append("role = ?")
            values.append(role)
        if display_name is not None:
            assignments.append("display_name = ?")
            values.append(display_name)
        if libraries is not None:
            assignments.append("libraries = ?")
            values.append("\n".join(libraries))
        if assignments:
            self.db.execute(
                f"UPDATE users SET {', '.join(assignments)} WHERE id = ?", [*values, user_id]
            )
            if password:
                self.db.execute("DELETE FROM tokens WHERE user_id = ?", (user_id,))
            self.db.commit()
        return self.get(user_id)

    def delete(self, user_id: int) -> None:
        user = self.get(user_id)
        if user and user.role == "admin" and self.admin_count() <= 1:
            raise ValueError("the last administrator cannot be deleted")
        self.db.execute("DELETE FROM users WHERE id = ?", (user_id,))
        self.db.commit()

    def admin_count(self) -> int:
        return int(
            self.db.execute("SELECT COUNT(*) AS n FROM users WHERE role = 'admin'").fetchone()["n"]
        )

    # ----------------------------------------------------------------- tokens
    def login(self, username: str, password: str, device: str = "") -> tuple[User, str] | None:
        row = self.db.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        if row is None or not verify_password(password, row["password_hash"]):
            return None
        token = secrets.token_urlsafe(32)
        self.db.execute(
            "INSERT INTO tokens(token, user_id, created, device) VALUES (?, ?, ?, ?)",
            (token, row["id"], time.time(), device),
        )
        self.db.execute(
            "UPDATE users SET last_login = datetime('now') WHERE id = ?", (row["id"],)
        )
        self.db.commit()
        return self._user(row), token

    def resolve(self, token: str) -> User | None:
        row = self.db.execute("SELECT * FROM tokens WHERE token = ?", (token,)).fetchone()
        if row is None:
            return None
        if time.time() - row["created"] > TOKEN_TTL:
            self.logout(token)
            return None
        return self.get(row["user_id"])

    def logout(self, token: str) -> None:
        self.db.execute("DELETE FROM tokens WHERE token = ?", (token,))
        self.db.commit()

    def logout_user(self, user_id: int) -> None:
        self.db.execute("DELETE FROM tokens WHERE user_id = ?", (user_id,))
        self.db.commit()

    def close(self) -> None:
        self.db.close()
