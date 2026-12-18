from pathlib import Path

import pytest

from ledger.canonical import PostFormatError, canonical_text, read_post, sha256_hex

# CRLF endings, a trailing hard-break, a decomposed accent (e + U+0301),
# a title folded across two YAML lines, and blank lines around the body.
SOURCE = (
    "---\r\n"
    "title: >-\r\n"
    "  What open analyses\r\n"
    "  could change\r\n"
    'description: "Agents reading each other\'s work"\r\n'
    "date: 2026-12-20\r\n"
    "tags: [conjectures]\r\n"
    "---\r\n"
    "\r\n"
    "\r\n"
    "First line with a hard break  \r\n"
    "Second line, café.\t\r\n"
    "\r\n"
    "## A heading\r\n"
    "\r\n"
)

# Written out by hand from the rules in SPEC.md, not produced by the code.
EXPECTED = (
    "Title: What open analyses could change\n"
    "Description: Agents reading each other's work\n"
    "\n"
    "First line with a hard break\n"
    "Second line, café.\n"
    "\n"
    "## A heading\n"
)
# shasum -a 256 of EXPECTED encoded as UTF-8, computed outside Python.
EXPECTED_SHA256 = "6d69fd84ed7963f2b8bc88bb0ba70f632f9931b8303d8ad1f3daaf259fbf1cee"


def write(tmp_path: Path, text: str, name: str = "post.md") -> Path:
    path = tmp_path / name
    path.write_bytes(text.encode("utf-8"))
    return path


def test_canonical_text_matches_hand_written_form(tmp_path):
    assert canonical_text(read_post(write(tmp_path, SOURCE))) == EXPECTED


def test_hash_matches_external_value():
    assert sha256_hex(EXPECTED.encode("utf-8")) == EXPECTED_SHA256


def test_design_fields_do_not_change_the_text(tmp_path):
    restyled = SOURCE.replace("tags: [conjectures]", "tags: [a, b]\r\nimage: hero.png")
    assert canonical_text(read_post(write(tmp_path, restyled))) == EXPECTED


def test_missing_description_is_empty(tmp_path):
    post = write(tmp_path, "---\ntitle: T\ndate: 2026-12-20\n---\nBody\n")
    assert canonical_text(read_post(post)) == "Title: T\nDescription: \n\nBody\n"


@pytest.mark.parametrize(
    "text, message",
    [
        ("no front matter\n", "no front matter"),
        ("---\ntitle: T\n", "never closed"),
        ("---\ndate: 2026-12-20\n---\nBody\n", "no title"),
        ("---\n- a list\n---\nBody\n", "not a mapping"),
    ],
)
def test_malformed_posts_are_refused(tmp_path, text, message):
    with pytest.raises(PostFormatError, match=message):
        canonical_text(read_post(write(tmp_path, text)))
