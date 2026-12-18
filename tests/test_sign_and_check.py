import json
import subprocess

import pytest

from ledger.cli import CheckFailure, check_post, main
from ledger.signing import SignatureError, verify

POST = """\
---
title: Open analyses
description: What happens when agents share results
date: 2026-12-20
tags: [conjectures]
---

Body text.

![Figure](/images/fig.png)
"""


@pytest.fixture
def post(site):
    (site / "public/images/fig.png").write_bytes(b"figure")
    path = site / "src/content/notes/open-analyses.md"
    path.write_text(POST)
    return path


def test_sign_writes_canonical_statement_and_signature(post, site, signing_key):
    key, allowed = signing_key
    main(["sign", str(post), "--key", str(key)])
    folder = site / "ledger/open-analyses"
    statement = json.loads((folder / "statement.json").read_text())
    assert statement["path"] == "/notes/open-analyses"
    assert statement["published"] == "2026-12-20"
    assert statement["signer"] == "test-signer"
    assert [a["path"] for a in statement["assets"]] == ["/images/fig.png"]
    assert (folder / "canonical.txt").read_text().startswith("Title: Open analyses\n")
    assert check_post(post, allowed) == "/notes/open-analyses"


def test_text_edit_after_signing_fails_the_check(post, signing_key):
    key, allowed = signing_key
    main(["sign", str(post), "--key", str(key)])
    post.write_text(POST.replace("Body text.", "Body text, edited."))
    with pytest.raises(CheckFailure, match=r"changed after signing \(content_sha256\)"):
        check_post(post, allowed)


def test_changed_figure_fails_the_check(post, site, signing_key):
    key, allowed = signing_key
    main(["sign", str(post), "--key", str(key)])
    (site / "public/images/fig.png").write_bytes(b"new figure")
    with pytest.raises(CheckFailure, match=r"\(assets\)"):
        check_post(post, allowed)


def test_tag_edit_after_signing_passes(post, signing_key):
    key, allowed = signing_key
    main(["sign", str(post), "--key", str(key)])
    post.write_text(POST.replace("tags: [conjectures]", "tags: [conjectures, agents]"))
    assert check_post(post, allowed) == "/notes/open-analyses"


def test_unsigned_post_fails_the_check(post, signing_key):
    _, allowed = signing_key
    with pytest.raises(CheckFailure, match="not signed"):
        check_post(post, allowed)


def test_signature_from_an_untrusted_key_fails(post, site, signing_key, tmp_path):
    _, allowed = signing_key
    other = tmp_path / "other"
    subprocess.run(
        ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(other)], check=True
    )
    main(["sign", str(post), "--key", str(other)])
    with pytest.raises(SignatureError):
        check_post(post, allowed)


def test_verify_time_checks_key_dates_as_of_that_moment(post, site, signing_key):
    key, allowed = signing_key
    main(["sign", str(post), "--key", str(key)])
    retired = allowed.read_text().replace(
        'namespaces="publication-ledger"',
        'namespaces="publication-ledger",valid-before="20261231"',
    )
    allowed.write_text(retired)
    statement = site / "ledger/open-analyses/statement.json"
    signature = statement.with_name("statement.json.sig")
    data = statement.read_bytes()
    with pytest.raises(SignatureError):
        verify(data, signature, allowed, "test-signer", verify_time="20270615")
    verify(data, signature, allowed, "test-signer", verify_time="20261220")
