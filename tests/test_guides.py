"""The guides (web/src/app/guides): what the Guides page reads is whole, before it is built.

A guide is a JSON file of plain text and real captures of the app. These tests check the files the way the
page's own reader does (guides.model.ts), so that a wrong number or a missing picture is caught here and not
on the page: every written topic has its file, the marks are numbered with their explanations, every picture
is there at the size the guide says, with its copy for dense screens, no picture is wider than the reading width,
and no text carries markup, an AM/PM time or a difficulty said as a number (AGENTS.md).
"""

import json
import re
from pathlib import Path

import pytest

WEB = Path(__file__).resolve().parents[1] / "web"
GUIDES = WEB / "src" / "app" / "guides"
KINDS = {"paragraph", "picture", "steps", "notes", "quote"}
READING_WIDTH = 1600  # docs/guides.md: the width a picture's own size stays within


def topics() -> list[dict]:
    return json.loads((GUIDES / "topics.json").read_text(encoding="utf-8"))


def guide(topic_id: str) -> dict:
    return json.loads((GUIDES / "content" / f"{topic_id}.json").read_text(encoding="utf-8"))


def written() -> list[str]:
    return [topic["id"] for topic in topics() if topic["written"]]


def pictures(data: dict) -> list[dict]:
    return [block["picture"] for block in data["blocks"] if block["type"] == "picture"]


def texts(value) -> list[str]:
    """Every text of a guide's data, wherever it stands."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [text for item in value for text in texts(item)]
    if isinstance(value, dict):
        return [text for item in value.values() for text in texts(item)]
    return []


def webp_size(data: bytes) -> tuple[int, int]:
    """A WebP file's canvas, read from its header: the test needs no image library."""
    assert data[:4] == b"RIFF" and data[8:12] == b"WEBP", "not a WebP file"
    kind = data[12:16]
    if kind == b"VP8X":
        return int.from_bytes(data[24:27], "little") + 1, int.from_bytes(data[27:30], "little") + 1
    if kind == b"VP8 ":
        return int.from_bytes(data[26:28], "little") & 0x3FFF, int.from_bytes(data[28:30], "little") & 0x3FFF
    assert kind == b"VP8L", kind
    bits = int.from_bytes(data[21:25], "little")
    return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1


def test_the_topics_are_tabs_with_unique_ids():
    ids = [topic["id"] for topic in topics()]
    tabs = [topic["tab"] for topic in topics()]
    assert len(set(ids)) == len(ids)
    assert len(set(tabs)) == len(tabs)
    assert written(), "no guide is written: the Guides page would have nothing to show"
    assert all(topic["title"] for topic in topics())


@pytest.mark.parametrize("topic_id", written())
def test_the_guide_file_is_whole(topic_id):
    data = guide(topic_id)
    assert data["id"] == topic_id
    assert data["title"] and data["intro"]
    blocks = data["blocks"]
    assert blocks, "a guide without blocks"
    for block in blocks:
        kind = block["type"]
        assert kind in KINDS, kind
        if kind in ("paragraph", "quote"):
            assert block["text"]
        elif kind == "steps":
            assert block["heading"] and block["steps"]
            assert all(isinstance(step, str) and step for step in block["steps"])
        elif kind == "notes":
            assert block["heading"] and block["notes"]
            assert all(note["title"] and note["text"] for note in block["notes"])
        else:
            picture = block["picture"]
            assert picture["alt"] and picture["caption"]
            # its own width is within the reading width, so that no browser has to shrink it (docs/guides.md)
            assert picture["width"] <= READING_WIDTH, picture["file"]
            numbers = [marker["n"] for marker in picture["markers"]]
            assert numbers == list(range(1, len(numbers) + 1)), "the marks are numbered 1, 2, 3 in order"
            assert [item["n"] for item in block["items"]] == numbers, "every mark has its explanation"
            assert all(item["title"] and item["text"] for item in block["items"])
            for marker in picture["markers"]:
                assert 0 <= marker["x"] <= 100 and 0 <= marker["y"] <= 100, marker


@pytest.mark.parametrize(
    "picture",
    [picture for topic_id in written() for picture in pictures(guide(topic_id))],
    ids=lambda picture: picture["file"],
)
def test_every_picture_is_there_at_the_said_size(picture):
    name = picture["file"]
    assert "/" not in name and "\\" not in name and name.endswith(".webp"), name
    for topic_id in written():
        path = WEB / "public" / "guides" / topic_id / name
        if path.is_file():
            break
    else:
        pytest.fail(f"no file web/public/guides/<guide>/{name}")
    assert webp_size(path.read_bytes()) == (picture["width"], picture["height"]), name
    # and its copy with two pixels per page pixel, which a browser takes on a screen with dense pixels
    denser = path.with_name(f"{path.stem}@2x{path.suffix}")
    assert denser.is_file(), f"no file {denser.name}"
    assert webp_size(denser.read_bytes()) == (picture["width"] * 2, picture["height"] * 2), denser.name


@pytest.mark.parametrize("topic_id", written())
def test_the_texts_are_plain(topic_id):
    for text in texts(guide(topic_id)):
        assert not re.search(r"</?[A-Za-z!]", text), f"markup in: {text}"
        assert not re.search(r"\d\s?[AP]M\b", text), f"an AM/PM time in: {text}"
        assert not re.search(r"difficult(?:y|ies)\s*[:=]?\s*\d", text, re.I), f"a difficulty as a number in: {text}"
