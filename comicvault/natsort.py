"""Natural ordering helpers (folders first, comics ordered by issue number)."""

import re

_CHUNK = re.compile(r"(\d+)")


def natural_key(text: str) -> list:
    """Split a string into text/number chunks so that "2" sorts before "10"."""
    parts = _CHUNK.split(text.lower())
    key = []
    for index, part in enumerate(parts):
        if index % 2:
            key.append((1, int(part), ""))
        elif part:
            key.append((0, 0, part))
    return key


def entry_key(is_folder: bool, number: str | None, name: str) -> tuple:
    """Sort key used by library listings: folders first, then issue number."""
    parsed = parse_number(number)
    return (0 if is_folder else 1, parsed is None, parsed or 0.0, natural_key(name))


def parse_number(number) -> float | None:
    """Best effort conversion of an issue number ("12", "1.5", "007") to float."""
    if number is None:
        return None
    match = re.search(r"\d+(?:[.,]\d+)?", str(number))
    if not match:
        return None
    return float(match.group(0).replace(",", "."))
