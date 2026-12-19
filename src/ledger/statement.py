"""The statement a signer signs: which text, published where and when."""

from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass
from pathlib import Path

from ledger.assets import hash_assets
from ledger.canonical import Post, PostFormatError, canonical_text, sha256_hex
from ledger.config import SiteConfig

LEDGER_FORMAT = 1


@dataclass(frozen=True)
class PreparedPost:
    slug: str
    canonical: str
    statement: dict


def _iso_date(post: Post, field: str) -> str | None:
    value = post.front_matter.get(field)
    if value is None:
        return None
    if isinstance(value, dt.datetime):
        return value.date().isoformat()
    if isinstance(value, dt.date):
        return value.isoformat()
    try:
        return dt.date.fromisoformat(str(value)).isoformat()
    except ValueError:
        raise PostFormatError(
            f"{post.path}: {field} is not a YYYY-MM-DD date"
        ) from None


def post_slug(post: Post) -> str:
    return str(post.front_matter.get("slug") or post.path.stem)


def prepare(post: Post, config: SiteConfig) -> PreparedPost:
    fields = config.fields
    published = _iso_date(post, fields.date)
    if published is None:
        raise PostFormatError(f"{post.path}: the post has no {fields.date}")
    slug = post_slug(post)
    canonical = canonical_text(post, fields.description)
    statement = {
        "ledger_format": LEDGER_FORMAT,
        "site": config.site,
        "path": config.url_prefix + slug,
        "published": published,
        "updated": _iso_date(post, fields.updated),
        "author": config.signer.name,
        "orcid": config.signer.orcid,
        "signer": config.signer.principal,
        "content_sha256": sha256_hex(canonical.encode("utf-8")),
        "assets": hash_assets(post.body, post.path.parent, config.public_dir),
    }
    return PreparedPost(slug=slug, canonical=canonical, statement=statement)


def statement_bytes(statement: dict) -> bytes:
    """Fixed serialization, so the same post always yields the same bytes."""
    return (
        json.dumps(statement, sort_keys=True, indent=2, ensure_ascii=False) + "\n"
    ).encode()


def statement_folder(config: SiteConfig, slug: str) -> Path:
    return config.statements_dir / slug
