"""Registry of libraries plus global application settings and the auto-updater."""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

from .library import Library

DEFAULT_SETTINGS = {
    "theme": "midnight",
    "follow_system_theme": True,
    "language": "es",
    "flow_mode": "coverflow",
    "view_mode": "grid",
    "grid_background": "solid",
    "grid_size": 180,
    "continue_reading_banner": True,
    "natural_sort": True,
    "use_comicinfo": True,
    "write_comicinfo": False,
    "auto_update_minutes": 0,
    "comicvine_api_key": "",
    "external_reader": "",
    "thumbnail_cache_path": "",
    "high_contrast": False,
    "font_scale": 1.0,
    "reader": {
        "fit_mode": "width",
        "double_page": False,
        "continuous_scroll": False,
        "manga_mode": False,
        "panel_mode": False,
        "auto_crop": False,
        "interpolation": "lanczos",
        "brightness": 0,
        "contrast": 0,
        "gamma": 1.0,
        "filters": [],
    },
    "shortcuts": {
        "nextPage": "Right",
        "previousPage": "Left",
        "firstPage": "Home",
        "lastPage": "End",
        "toggleFullscreen": "f",
        "toggleDoublePage": "d",
        "toggleContinuousScroll": "c",
        "toggleMangaMode": "m",
        "toggleAutoCrop": "k",
        "togglePanelMode": "p",
        "openGoTo": "g",
        "addBookmark": "b",
        "savePage": "s",
        "toggleMagnifier": "z",
        "search": "/",
        "closeReader": "Escape",
    },
}


def config_home() -> Path:
    base = os.environ.get("COMICVAULT_HOME")
    if base:
        return Path(base).expanduser()
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "comicvault"


class Registry:
    """Holds every configured library and the shared application settings."""

    def __init__(self, config_path: Path | None = None):
        self.config_path = Path(config_path) if config_path else config_home() / "config.json"
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        self._libraries: dict[str, Library] = {}
        self._auto_thread: threading.Thread | None = None
        self._stop = threading.Event()
        self.data = self._load()
        self.start_auto_update()

    # ------------------------------------------------------------ persistence
    def _load(self) -> dict:
        if self.config_path.exists():
            data = json.loads(self.config_path.read_text())
        else:
            data = {"libraries": [], "settings": {}}
        settings = {**DEFAULT_SETTINGS, **data.get("settings", {})}
        settings["reader"] = {**DEFAULT_SETTINGS["reader"], **settings.get("reader", {})}
        settings["shortcuts"] = {**DEFAULT_SETTINGS["shortcuts"], **settings.get("shortcuts", {})}
        data["settings"] = settings
        data.setdefault("libraries", [])
        data.setdefault("themes", {})
        return data

    def save(self) -> None:
        self.config_path.write_text(json.dumps(self.data, indent=2))

    # -------------------------------------------------------------- libraries
    @property
    def settings(self) -> dict:
        return self.data["settings"]

    def update_settings(self, values: dict) -> dict:
        for key, value in values.items():
            if isinstance(value, dict) and isinstance(self.settings.get(key), dict):
                self.settings[key].update(value)
            else:
                self.settings[key] = value
        self.save()
        self.start_auto_update()
        return self.settings

    def entries(self) -> list[dict]:
        return list(self.data["libraries"])

    def get(self, name: str) -> Library:
        if name in self._libraries:
            return self._libraries[name]
        for entry in self.data["libraries"]:
            if entry["name"] == name:
                covers = entry.get("covers_path") or self.settings.get("thumbnail_cache_path") or ""
                library = Library(
                    name=name,
                    path=Path(entry["path"]),
                    covers_path=Path(covers) / name if covers else None,
                )
                self._libraries[name] = library
                return library
        raise KeyError(f"unknown library: {name}")

    def add(self, name: str, path: str | Path, scan: bool = True) -> Library:
        if any(entry["name"] == name for entry in self.data["libraries"]):
            raise ValueError(f"library '{name}' already exists")
        resolved = Path(path).expanduser().resolve()
        if not resolved.is_dir():
            raise ValueError(f"{resolved} is not a folder")
        self.data["libraries"].append({"name": name, "path": str(resolved)})
        self.save()
        library = self.get(name)
        if scan:
            library.update(use_comicinfo=self.settings["use_comicinfo"])
        return library

    def rename(self, name: str, new_name: str) -> None:
        for entry in self.data["libraries"]:
            if entry["name"] == name:
                entry["name"] = new_name
        self._libraries.pop(name, None)
        self.save()

    def remove(self, name: str, delete_control_dir: bool = False) -> None:
        library = None
        try:
            library = self.get(name)
        except KeyError:
            pass
        self.data["libraries"] = [e for e in self.data["libraries"] if e["name"] != name]
        self._libraries.pop(name, None)
        self.save()
        if delete_control_dir and library is not None:
            import shutil

            shutil.rmtree(library.control_dir, ignore_errors=True)

    # ----------------------------------------------------------- auto updates
    def start_auto_update(self) -> None:
        minutes = int(self.settings.get("auto_update_minutes") or 0)
        if self._auto_thread and self._auto_thread.is_alive():
            self._stop.set()
            self._auto_thread.join(timeout=1)
        self._stop = threading.Event()
        if minutes <= 0:
            self._auto_thread = None
            return

        def worker(stop_event: threading.Event) -> None:
            while not stop_event.wait(minutes * 60):
                for entry in list(self.data["libraries"]):
                    try:
                        self.get(entry["name"]).update(
                            use_comicinfo=self.settings["use_comicinfo"]
                        )
                    except Exception:  # noqa: BLE001 - background best effort
                        continue

        self._auto_thread = threading.Thread(target=worker, args=(self._stop,), daemon=True)
        self._auto_thread.start()

    def shutdown(self) -> None:
        self._stop.set()
        if self._auto_thread:
            self._auto_thread.join(timeout=1)

    # ---------------------------------------------------------------- themes
    def custom_themes(self) -> dict:
        return self.data.get("themes", {})

    def save_theme(self, name: str, variables: dict) -> None:
        self.data.setdefault("themes", {})[name] = variables
        self.save()

    def delete_theme(self, name: str) -> None:
        self.data.get("themes", {}).pop(name, None)
        self.save()


def scan_all(registry: Registry) -> dict:
    """Update every registered library (used by the CLI and the web UI)."""
    report = {}
    for entry in registry.entries():
        started = time.time()
        result = registry.get(entry["name"]).update(
            use_comicinfo=registry.settings["use_comicinfo"]
        )
        result["seconds"] = round(time.time() - started, 2)
        report[entry["name"]] = result
    return report
