"""Build the canonical text of a post: the exact bytes that get hashed.

Only the title, description and Markdown body count. Layout, styling and every
other front-matter field are left out, so a site redesign changes no hash.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import yaml

FRONT_MATTER_FENCE = "---"
BYTE_ORDER_MARK = "﻿"


class PostFormatError(ValueError):
    """The post file cannot be read as front matter plus a Markdown body."""


@dataclass(frozen=True)
class Post:
    path: Path
    front_matter: dict
    body: str


def read_post(path: Path) -> Post:
    text = path.read_text(encoding="utf-8").removeprefix(BYTE_ORDER_MARK)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    if not lines or lines[0].strip() != FRONT_MATTER_FENCE:
        raise PostFormatError(f"{path}: no front matter at the top of the file")
    try:
        close = next(
            i
            for i, line in enumerate(lines[1:], start=1)
            if line.strip() == FRONT_MATTER_FENCE
        )
    except StopIteration:
        raise PostFormatError(f"{path}: front matter is never closed") from None
    front_matter = yaml.safe_load("\n".join(lines[1:close])) or {}
    if not isinstance(front_matter, dict):
        raise PostFormatError(f"{path}: front matter is not a mapping")
    return Post(
        path=path, front_matter=front_matter, body="\n".join(lines[close + 1 :])
    )


def _normalize_field(value: object) -> str:
    """One line, NFC, single spaces: YAML may fold a long title across lines."""
    text = unicodedata.normalize("NFC", "" if value is None else str(value))
    return re.sub(r"\s+", " ", text).strip()


def _normalize_body(body: str) -> str:
    # Trailing spaces are dropped even though two of them make a Markdown hard
    # line break: the hash tracks words, and invisible whitespace should not
    # create a new version.
    text = unicodedata.normalize("NFC", body)
    lines = [line.rstrip(" \t") for line in text.split("\n")]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines)


def canonical_text(post: Post, description_field: str = "description") -> str:
    title = _normalize_field(post.front_matter.get("title"))
    if not title:
        raise PostFormatError(f"{post.path}: the post has no title")
    description = _normalize_field(post.front_matter.get(description_field))
    return (
        f"Title: {title}\nDescription: {description}\n\n{_normalize_body(post.body)}\n"
    )


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
