"""A site whose posts use other front-matter names maps them in ledger.toml."""

import json

import pytest

from ledger.cli import check_post, main
from ledger.config import ConfigError, load_config

FIELDS = '\n[fields]\ndescription = "summary"\ndate = "published"\n'

POST = """\
---
title: The Island Trace
summary: A sheet with no title, scale or legend.
published: 2026-09-15
tags: [Cartography]
---

Body text.
"""


@pytest.fixture
def mapped_site(site):
    with (site / "ledger.toml").open("a") as toml:
        toml.write(FIELDS)
    return site


def test_mapped_fields_supply_description_and_date(mapped_site, signing_key):
    key, allowed = signing_key
    post = mapped_site / "src/content/notes/the-island-trace.mdx"
    post.write_text(POST)
    main(["sign", str(post), "--key", str(key)])
    folder = mapped_site / "ledger/the-island-trace"
    assert (folder / "canonical.txt").read_text() == (
        "Title: The Island Trace\n"
        "Description: A sheet with no title, scale or legend.\n\n"
        "Body text.\n"
    )
    assert json.loads((folder / "statement.json").read_text())["published"] == (
        "2026-09-15"
    )
    assert check_post(post, allowed) == "/notes/the-island-trace"


def test_unknown_field_setting_is_refused(site):
    with (site / "ledger.toml").open("a") as toml:
        toml.write('\n[fields]\nsumary = "summary"\n')
    with pytest.raises(ConfigError, match="unknown \\[fields\\] setting"):
        load_config(site)


def test_unmapped_site_reports_the_missing_date_field(site, capsys):
    post = site / "src/content/notes/the-island-trace.mdx"
    post.write_text(POST)
    with pytest.raises(SystemExit):
        main(["sign", str(post), "--key", "unused"])
    assert "the post has no date" in capsys.readouterr().err
