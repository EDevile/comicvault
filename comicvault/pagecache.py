"""Small LRU cache of open comic containers and decoded pages.

Keeping containers open avoids re-parsing huge archives on every page turn,
while the page cache bounds memory so very long comics never load fully.
"""

from __future__ import annotations

import threading
from collections import OrderedDict
from pathlib import Path

from .archives import BaseComic, open_comic


class ComicCache:
    def __init__(self, max_open: int = 8, max_pages: int = 24):
        self.max_open = max_open
        self.max_pages = max_pages
        self._open: OrderedDict[str, BaseComic] = OrderedDict()
        self._pages: OrderedDict[tuple[str, int], bytes] = OrderedDict()
        self._lock = threading.RLock()

    def comic(self, path: Path) -> BaseComic:
        key = str(path)
        with self._lock:
            if key in self._open:
                self._open.move_to_end(key)
                return self._open[key]
            comic = open_comic(path)
            self._open[key] = comic
            while len(self._open) > self.max_open:
                _, evicted = self._open.popitem(last=False)
                evicted.close()
            return comic

    def page(self, path: Path, index: int) -> bytes:
        key = (str(path), index)
        with self._lock:
            if key in self._pages:
                self._pages.move_to_end(key)
                return self._pages[key]
        data = self.comic(path).read_page(index)
        with self._lock:
            self._pages[key] = data
            while len(self._pages) > self.max_pages:
                self._pages.popitem(last=False)
        return data

    def invalidate(self, path: Path) -> None:
        key = str(path)
        with self._lock:
            comic = self._open.pop(key, None)
            if comic:
                comic.close()
            for cached in [item for item in self._pages if item[0] == key]:
                self._pages.pop(cached, None)

    def clear(self) -> None:
        with self._lock:
            for comic in self._open.values():
                comic.close()
            self._open.clear()
            self._pages.clear()


cache = ComicCache()
