"""Per-site settings, read from the ledger.toml at the root of a site repository."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

CONFIG_NAME = "ledger.toml"


class ConfigError(ValueError):
    """ledger.toml is missing or incomplete."""


@dataclass(frozen=True)
class Signer:
    principal: str
    name: str
    orcid: str | None


@dataclass(frozen=True)
class Fields:
    """Front-matter field names; a site with its own schema maps them in ledger.toml."""

    description: str = "description"
    date: str = "date"
    updated: str = "updated"


@dataclass(frozen=True)
class SiteConfig:
    root: Path
    site: str
    content_dir: Path
    url_prefix: str
    public_dir: Path
    statements_dir: Path
    signer: Signer
    fields: Fields = Fields()


def find_site_root(start: Path) -> Path:
    for folder in [start.resolve(), *start.resolve().parents]:
        if (folder / CONFIG_NAME).is_file():
            return folder
    raise ConfigError(f"no {CONFIG_NAME} in {start} or any folder above it")


def load_config(root: Path) -> SiteConfig:
    raw = tomllib.loads((root / CONFIG_NAME).read_text(encoding="utf-8"))
    try:
        signer = raw["signer"]
        unknown = set(raw.get("fields", {})) - set(Fields.__dataclass_fields__)
        if unknown:
            raise ConfigError(
                f"{root / CONFIG_NAME}: unknown [fields] setting {sorted(unknown)}"
            )
        return SiteConfig(
            root=root,
            site=raw["site"],
            content_dir=root / raw["content_dir"],
            url_prefix="/" + raw["url_prefix"].strip("/") + "/",
            public_dir=root / raw["public_dir"],
            statements_dir=root / raw["statements_dir"],
            signer=Signer(
                principal=signer["principal"],
                name=signer["name"],
                orcid=signer.get("orcid"),
            ),
            fields=Fields(**raw.get("fields", {})),
        )
    except KeyError as missing:
        raise ConfigError(f"{root / CONFIG_NAME}: missing setting {missing}") from None
