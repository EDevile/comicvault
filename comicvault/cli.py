"""Command line interface: server mode and library maintenance."""

from __future__ import annotations

import argparse
import getpass
import json
import sys
from pathlib import Path

from . import __version__
from .registry import Registry, scan_all
from .users import ROLES, UserManager


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="comicvault", description="ComicVault library manager")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--config", type=Path, default=None, help="path to config.json")
    subparsers = parser.add_subparsers(dest="command", required=True)

    serve = subparsers.add_parser("serve", help="run the library server and web UI")
    serve.add_argument("--host", default="0.0.0.0")
    serve.add_argument("--port", type=int, default=8080)
    serve.add_argument("--headless", action="store_true", help="server only, no desktop shell")
    serve.add_argument("--reload", action="store_true")

    add = subparsers.add_parser("add-library", help="register and scan a library")
    add.add_argument("name")
    add.add_argument("path")

    subparsers.add_parser("list-libraries", help="show registered libraries")

    update = subparsers.add_parser("update", help="rescan libraries")
    update.add_argument("name", nargs="?", default=None)
    update.add_argument("--folder", default="")

    remove = subparsers.add_parser("remove-library", help="unregister a library")
    remove.add_argument("name")
    remove.add_argument("--purge", action="store_true", help="also delete the control folder")

    export = subparsers.add_parser("export-covers", help="pack covers into a .cvpack file")
    export.add_argument("name")
    export.add_argument("destination")

    check = subparsers.add_parser("check", help="report duplicates and missing issues")
    check.add_argument("name")

    user_add = subparsers.add_parser("add-user", help="create an account")
    user_add.add_argument("username")
    user_add.add_argument("--role", choices=ROLES, default="reader")
    user_add.add_argument("--password", default="", help="prompted for when omitted")
    user_add.add_argument("--display-name", default="")
    user_add.add_argument(
        "--library", action="append", default=[], help="restrict to a library (repeatable)"
    )

    subparsers.add_parser("list-users", help="show accounts and roles")

    user_set = subparsers.add_parser("set-user", help="change role or password")
    user_set.add_argument("username")
    user_set.add_argument("--role", choices=ROLES, default=None)
    user_set.add_argument("--password", default=None, help="'-' prompts for a new password")
    user_set.add_argument("--display-name", default=None)

    user_del = subparsers.add_parser("remove-user", help="delete an account")
    user_del.add_argument("username")
    return parser


def user_manager(registry: Registry) -> UserManager:
    return UserManager(registry.config_path.parent / "users.db")


def ask_password(value: str | None) -> str:
    if value and value != "-":
        return value
    password = getpass.getpass("Password: ")
    if password != getpass.getpass("Repeat password: "):
        raise SystemExit("passwords do not match")
    return password


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    registry = Registry(args.config)

    if args.command == "serve":
        import uvicorn

        uvicorn.run(
            "comicvault.app:create_app",
            factory=True,
            host=args.host,
            port=args.port,
            reload=args.reload,
        )
        return 0

    if args.command == "add-library":
        library = registry.add(args.name, args.path)
        print(json.dumps(library.stats(), indent=2))
    elif args.command == "list-libraries":
        print(json.dumps([registry.get(e["name"]).stats() for e in registry.entries()], indent=2))
    elif args.command == "update":
        if args.name:
            print(json.dumps(registry.get(args.name).update(args.folder), indent=2))
        else:
            print(json.dumps(scan_all(registry), indent=2))
    elif args.command == "remove-library":
        registry.remove(args.name, delete_control_dir=args.purge)
        print(f"removed {args.name}")
    elif args.command == "export-covers":
        destination = registry.get(args.name).export_covers(Path(args.destination))
        print(f"covers exported to {destination}")
    elif args.command == "add-user":
        users = user_manager(registry)
        try:
            user = users.create(
                args.username,
                ask_password(args.password),
                args.role,
                args.display_name,
                args.library,
            )
        except ValueError as error:
            users.close()
            raise SystemExit(str(error)) from error
        print(json.dumps(user.as_dict(), indent=2))
        users.close()
    elif args.command == "list-users":
        users = user_manager(registry)
        print(json.dumps(users.list(), indent=2))
        users.close()
    elif args.command == "set-user":
        users = user_manager(registry)
        user = users.by_username(args.username)
        if user is None:
            users.close()
            raise SystemExit(f"unknown user: {args.username}")
        password = ask_password(args.password) if args.password is not None else None
        updated = users.update(
            user.id, password=password, role=args.role, display_name=args.display_name
        )
        print(json.dumps(updated.as_dict(), indent=2))
        users.close()
    elif args.command == "remove-user":
        users = user_manager(registry)
        user = users.by_username(args.username)
        if user is None:
            users.close()
            raise SystemExit(f"unknown user: {args.username}")
        try:
            users.delete(user.id)
        except ValueError as error:
            users.close()
            raise SystemExit(str(error)) from error
        print(f"removed {args.username}")
        users.close()
    elif args.command == "check":
        library = registry.get(args.name)
        print(
            json.dumps(
                {"duplicates": library.duplicates(), "missing": library.missing_issues()},
                indent=2,
                default=str,
            )
        )
    registry.shutdown()
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
