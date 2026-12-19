"""Find the images a post body references and hash each file."""

from __future__ import annotations

import re
from pathlib import Path

from ledger.canonical import sha256_hex

IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".avif")

_MARKDOWN_IMAGE = re.compile(r"!\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
_REFERENCE_DEFINITION = re.compile(r"^\s{0,3}\[[^\]]+\]:\s*<?(\S+?)>?(?:\s|$)", re.M)
_HTML_IMAGE = re.compile(r"<img\b[^>]*\bsrc\s*=\s*[\"']([^\"']+)[\"']", re.I)
# MDX components take images as attributes, e.g. <Figure src="..."> or
# <Compare before="..." after="...">. Only values with an image suffix count.
_TAG = re.compile(r"<[A-Za-z][\w.]*\b[^>]*>")
_IMAGE_ATTRIBUTE = re.compile(
    r"(?<![\w-])(?:src|before|after)\s*=\s*[\"']([^\"']+)[\"']"
)
_MDX_IMPORT = re.compile(r"^\s*import\s+[\w{},\s]+\s+from\s+[\"']([^\"']+)[\"']", re.M)


class AssetError(ValueError):
    """An image cannot be pinned: it is remote or the file is missing."""


def _is_image(ref: str) -> bool:
    return ref.split("?")[0].split("#")[0].lower().endswith(IMAGE_SUFFIXES)


def image_references(body: str) -> list[str]:
    """Image references in order of first appearance, without duplicates."""
    found = [
        *_MARKDOWN_IMAGE.findall(body),
        *(r for r in _REFERENCE_DEFINITION.findall(body) if _is_image(r)),
        *_HTML_IMAGE.findall(body),
        *(
            r
            for tag in _TAG.findall(body)
            for r in _IMAGE_ATTRIBUTE.findall(tag)
            if _is_image(r)
        ),
        *(r for r in _MDX_IMPORT.findall(body) if _is_image(r)),
    ]
    positions = {ref: body.find(ref) for ref in found}
    return sorted(dict.fromkeys(found), key=positions.__getitem__)


def resolve(ref: str, post_dir: Path, public_dir: Path) -> Path:
    if re.match(r"^[a-z][a-z0-9+.-]*:", ref, re.I) or ref.startswith("//"):
        raise AssetError(
            f"{ref}: remote images cannot be pinned; "
            "store the file in the site repository"
        )
    clean = ref.split("?")[0].split("#")[0]
    path = public_dir / clean.lstrip("/") if clean.startswith("/") else post_dir / clean
    if not path.is_file():
        raise AssetError(f"{ref}: no file at {path}")
    return path


def hash_assets(body: str, post_dir: Path, public_dir: Path) -> list[dict]:
    return [
        {
            "path": ref,
            "sha256": sha256_hex(resolve(ref, post_dir, public_dir).read_bytes()),
        }
        for ref in image_references(body)
    ]
