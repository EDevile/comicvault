"""Online metadata providers (Comic Vine and an open manga database)."""

from __future__ import annotations

import httpx

TIMEOUT = 20.0


class MetadataError(Exception):
    """Raised when a provider is unavailable or misconfigured."""


class ComicVineSource:
    """Comic Vine client: volume/issue search and issue detail download."""

    name = "comicvine"
    base_url = "https://comicvine.gamespot.com/api"

    def __init__(self, api_key: str):
        if not api_key:
            raise MetadataError("missing Comic Vine API key")
        self.api_key = api_key

    def _get(self, resource: str, params: dict) -> dict:
        query = {"api_key": self.api_key, "format": "json", **params}
        response = httpx.get(
            f"{self.base_url}/{resource}/",
            params=query,
            timeout=TIMEOUT,
            headers={"User-Agent": "ComicVault/1.0"},
        )
        if response.status_code != 200:
            raise MetadataError(f"Comic Vine returned HTTP {response.status_code}")
        payload = response.json()
        if payload.get("error") not in (None, "OK"):
            raise MetadataError(payload["error"])
        return payload

    def search(self, query: str, limit: int = 20) -> list[dict]:
        payload = self._get(
            "search",
            {"query": query, "resources": "issue,volume", "limit": limit},
        )
        results = []
        for item in payload.get("results", []):
            results.append(
                {
                    "source": self.name,
                    "id": str(item.get("id")),
                    "kind": item.get("resource_type", "issue"),
                    "name": item.get("name") or (item.get("volume") or {}).get("name"),
                    "issue_number": item.get("issue_number"),
                    "volume": (item.get("volume") or {}).get("name"),
                    "publisher": (item.get("publisher") or {}).get("name"),
                    "cover_date": item.get("cover_date"),
                    "description": _strip_html(item.get("deck") or ""),
                    "image": (item.get("image") or {}).get("medium_url"),
                }
            )
        return results

    def issue(self, issue_id: str) -> dict:
        payload = self._get(
            f"issue/4000-{issue_id}",
            {"field_list": "name,issue_number,volume,cover_date,description,person_credits,"
                           "character_credits,story_arc_credits,image,site_detail_url"},
        )
        result = payload.get("results") or {}
        credits: dict[str, list[str]] = {}
        for person in result.get("person_credits", []) or []:
            for role in (person.get("role") or "").split(","):
                credits.setdefault(role.strip().lower(), []).append(person.get("name", ""))
        volume = result.get("volume") or {}
        return {
            "comicvine_id": str(result.get("id", issue_id)),
            "title": result.get("name") or "",
            "series": volume.get("name") or "",
            "volume": volume.get("name") or "",
            "number": result.get("issue_number") or "",
            "synopsis": _strip_html(result.get("description") or ""),
            "year": int((result.get("cover_date") or "0000")[:4] or 0) or None,
            "writer": ", ".join(credits.get("writer", [])),
            "penciller": ", ".join(credits.get("penciler", []) + credits.get("penciller", [])),
            "inker": ", ".join(credits.get("inker", [])),
            "colorist": ", ".join(credits.get("colorist", [])),
            "letterer": ", ".join(credits.get("letterer", [])),
            "cover_artist": ", ".join(credits.get("cover", [])),
            "characters": ", ".join(
                person.get("name", "") for person in result.get("character_credits", []) or []
            ),
            "story_arc": ", ".join(
                arc.get("name", "") for arc in result.get("story_arc_credits", []) or []
            ),
            "web": result.get("site_detail_url") or "",
            "image": (result.get("image") or {}).get("medium_url"),
        }


class MangaDexSource:
    """Additional provider covering manga, which Comic Vine indexes poorly."""

    name = "mangadex"
    base_url = "https://api.mangadex.org"

    def search(self, query: str, limit: int = 20) -> list[dict]:
        response = httpx.get(
            f"{self.base_url}/manga",
            params={"title": query, "limit": limit, "includes[]": "author"},
            timeout=TIMEOUT,
        )
        if response.status_code != 200:
            raise MetadataError(f"MangaDex returned HTTP {response.status_code}")
        results = []
        for item in response.json().get("data", []):
            attributes = item.get("attributes", {})
            titles = attributes.get("title", {})
            authors = [
                relation["attributes"]["name"]
                for relation in item.get("relationships", [])
                if relation.get("type") == "author" and relation.get("attributes")
            ]
            results.append(
                {
                    "source": self.name,
                    "id": item.get("id"),
                    "kind": "manga",
                    "name": titles.get("en") or next(iter(titles.values()), ""),
                    "publisher": "",
                    "cover_date": str(attributes.get("year") or ""),
                    "description": (attributes.get("description") or {}).get("en", "")[:600],
                    "writer": ", ".join(authors),
                    "image": None,
                }
            )
        return results

    def issue(self, manga_id: str) -> dict:
        response = httpx.get(
            f"{self.base_url}/manga/{manga_id}", params={"includes[]": "author"}, timeout=TIMEOUT
        )
        if response.status_code != 200:
            raise MetadataError(f"MangaDex returned HTTP {response.status_code}")
        item = response.json().get("data", {})
        attributes = item.get("attributes", {})
        titles = attributes.get("title", {})
        authors = [
            relation["attributes"]["name"]
            for relation in item.get("relationships", [])
            if relation.get("type") == "author" and relation.get("attributes")
        ]
        return {
            "title": titles.get("en") or next(iter(titles.values()), ""),
            "series": titles.get("en") or next(iter(titles.values()), ""),
            "synopsis": (attributes.get("description") or {}).get("en", ""),
            "year": attributes.get("year"),
            "writer": ", ".join(authors),
            "type": "manga",
            "language": attributes.get("originalLanguage"),
        }


def _strip_html(text: str) -> str:
    import re

    return re.sub(r"<[^>]+>", "", text).strip()


def get_source(name: str, api_key: str = "") -> ComicVineSource | MangaDexSource:
    if name == "mangadex":
        return MangaDexSource()
    return ComicVineSource(api_key)
