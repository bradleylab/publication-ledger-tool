import datetime as dt
import json
import shutil
from pathlib import Path

import pytest

from ledger import entries, timestamps
from ledger import verify as verify_module
from ledger.cli import main
from ledger.timestamps import AUTHORITIES

POST = """\
---
title: Open analyses
date: 2026-12-20
---

Body text.
"""
PROOFS = {"freetsa": "2026-12-20T12:00:00+00:00", "opentimestamps": "pending"}


@pytest.fixture
def ledger(tmp_path, signing_key):
    _, allowed = signing_key
    root = tmp_path / "publication-ledger"
    (root / "keys/tsa").mkdir(parents=True)
    shutil.copy(allowed, root / "keys/allowed_signers")
    return root


@pytest.fixture
def signed_post(site, signing_key, monkeypatch):
    monkeypatch.setattr(entries, "collect_proofs", lambda entry: dict(PROOFS))
    key, _ = signing_key
    post = site / "src/content/notes/open-analyses.md"
    post.write_text(POST)
    main(["sign", str(post), "--key", str(key)])
    return post


def record(site: Path, ledger: Path, commit: str = "abc123") -> None:
    main(
        [
            "record",
            "--site-root",
            str(site),
            "--ledger",
            str(ledger),
            "--source-repository",
            "bradleylab/example",
            "--commit",
            commit,
        ]
    )


def test_record_writes_the_first_version(signed_post, site, ledger):
    record(site, ledger)
    entry = ledger / "entries/www.example.org/open-analyses/v1"
    for name in ("canonical.txt", "statement.json", "statement.json.sig"):
        assert (entry / name).read_bytes() == (
            site / "ledger/open-analyses" / name
        ).read_bytes()
    saved = json.loads((entry / "record.json").read_text())
    assert saved["version"] == 1
    assert saved["source_commit"] == "abc123"
    assert saved["proofs"] == PROOFS
    index = json.loads((ledger / "index.json").read_text())
    assert [row["entry"] for row in index] == [
        "entries/www.example.org/open-analyses/v1"
    ]


def test_recording_again_without_changes_adds_nothing(signed_post, site, ledger):
    record(site, ledger)
    record(site, ledger, commit="def456")
    assert [
        p.name for p in (ledger / "entries/www.example.org/open-analyses").iterdir()
    ] == ["v1"]


def test_a_signed_edit_becomes_version_two(signed_post, site, ledger, signing_key):
    key, _ = signing_key
    record(site, ledger)
    signed_post.write_text(POST.replace("Body text.", "Body text, revised."))
    main(["sign", str(signed_post), "--key", str(key)])
    record(site, ledger, commit="def456")
    folder = ledger / "entries/www.example.org/open-analyses"
    assert sorted(p.name for p in folder.iterdir()) == ["v1", "v2"]
    assert "revised" in (folder / "v2/canonical.txt").read_text()
    assert "revised" not in (folder / "v1/canonical.txt").read_text()


def test_an_unsigned_edit_records_nothing(signed_post, site, ledger):
    signed_post.write_text(POST.replace("Body text.", "Unsigned edit."))
    with pytest.raises(SystemExit):
        record(site, ledger)
    assert not (ledger / "entries").exists()


def test_verify_judges_key_dates_at_the_earliest_timestamp(
    signed_post, site, ledger, monkeypatch, capsys
):
    record(site, ledger)
    entry = ledger / "entries/www.example.org/open-analyses/v1"
    issued = dt.datetime(2026, 11, 1, 12, 0, tzinfo=dt.UTC)
    for authority in AUTHORITIES:
        timestamps.token_path(entry / "statement.json", authority).write_bytes(b"x")
    monkeypatch.setattr(verify_module.timestamps, "verify_rfc3161", lambda *a: issued)
    # Retire the key before today but after the timestamp: still verifies.
    allowed = ledger / "keys/allowed_signers"
    allowed.write_text(
        allowed.read_text().replace(
            'namespaces="publication-ledger"',
            'namespaces="publication-ledger",valid-before="20261201"',
        )
    )
    main(["verify", str(entry), "--offline"])
    out = capsys.readouterr().out
    assert "ok    signature: test-signer, as of 2026-11-01T12:00:00+00:00" in out
    assert "FAIL  opentimestamps: no proof" in out


def test_verify_fails_when_the_text_was_altered(signed_post, site, ledger, monkeypatch):
    record(site, ledger)
    entry = ledger / "entries/www.example.org/open-analyses/v1"
    (entry / "canonical.txt").write_text("Title: Something else\n")
    with pytest.raises(SystemExit):
        main(["verify", str(entry), "--offline"])


def test_pending_bitcoin_proof_waits_without_failing(tmp_path, monkeypatch):
    (tmp_path / "statement.json.ots").write_bytes(b"proof")
    monkeypatch.setattr(verify_module.timestamps, "bitcoin_attestations", lambda *a: [])
    check, when = verify_module._bitcoin_check(tmp_path, offline=False)
    assert (check.status, when) == (verify_module.WAITING, None)
    assert not check.passed
