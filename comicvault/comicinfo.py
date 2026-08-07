"""Reading and writing of the ComicInfo.xml metadata standard."""

from __future__ import annotations

import xml.etree.ElementTree as ET

# ComicInfo.xml element name -> internal comic column
FIELD_MAP = {
    "Title": "title",
    "Series": "series",
    "Number": "number",
    "Count": "issue_count",
    "Volume": "volume",
    "StoryArc": "story_arc",
    "AlternateSeries": "alternate_series",
    "Summary": "synopsis",
    "Notes": "notes",
    "Year": "year",
    "Month": "month",
    "Day": "day",
    "Writer": "writer",
    "Penciller": "penciller",
    "Inker": "inker",
    "Colorist": "colorist",
    "Letterer": "letterer",
    "CoverArtist": "cover_artist",
    "Editor": "editor",
    "Publisher": "publisher",
    "Imprint": "imprint",
    "Genre": "genre",
    "Web": "web",
    "PageCount": "num_pages",
    "LanguageISO": "language",
    "Format": "format",
    "AgeRating": "age_rating",
    "Characters": "characters",
    "Teams": "teams",
    "Locations": "locations",
    "Manga": "manga",
}

INT_FIELDS = {"issue_count", "year", "month", "day", "num_pages"}


def parse(data: bytes) -> dict:
    """Parse ComicInfo.xml content into a dict of internal metadata fields."""
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        return {}
    result: dict = {}
    for element in root:
        tag = element.tag.split("}")[-1]
        column = FIELD_MAP.get(tag)
        if not column or element.text is None:
            continue
        value = element.text.strip()
        if not value:
            continue
        if column in INT_FIELDS:
            try:
                result[column] = int(float(value))
            except ValueError:
                continue
        else:
            result[column] = value
    if result.get("manga", "").lower() in {"yes", "yesandrighttoleft", "righttoleft"}:
        result["type"] = "manga"
    result.pop("manga", None)
    return result


def serialize(metadata: dict) -> bytes:
    """Build a ComicInfo.xml document from internal metadata fields."""
    root = ET.Element("ComicInfo")
    root.set("xmlns:xsi", "http://www.w3.org/2001/XMLSchema-instance")
    for tag, column in FIELD_MAP.items():
        value = metadata.get(column)
        if value in (None, "", 0):
            continue
        ET.SubElement(root, tag).text = str(value)
    if metadata.get("type") == "manga":
        ET.SubElement(root, "Manga").text = "Yes"
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)
