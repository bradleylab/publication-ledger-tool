"""Timestamp handling, tested against real tokens saved on 2026-12-17."""

import datetime as dt
import io
import shutil
from pathlib import Path

import pytest

from ledger import timestamps
from ledger.timestamps import AUTHORITIES, TimestampError

FIXTURES = Path(__file__).parent / "fixtures"
TSA = FIXTURES / "tsa"
OTS = FIXTURES / "ots"
# Both authorities answered the same request within a second; FreeTSA's token
# carries milliseconds, which are dropped.
ISSUED = dt.datetime(2026, 12, 18, 0, 34, 38, tzinfo=dt.UTC)


@pytest.mark.parametrize("authority", AUTHORITIES, ids=lambda a: a.name)
def test_real_tokens_verify_against_their_roots(authority):
    token = TSA / f"probe.txt.{authority.name}.tsr"
    root = TSA / authority.root_certificate
    assert timestamps.verify_rfc3161(TSA / "probe.txt", token, root) == ISSUED


@pytest.mark.parametrize("authority", AUTHORITIES, ids=lambda a: a.name)
def test_token_does_not_verify_for_other_data(tmp_path, authority):
    other = tmp_path / "probe.txt"
    other.write_text("different text\n")
    token = TSA / f"probe.txt.{authority.name}.tsr"
    with pytest.raises(TimestampError):
        timestamps.verify_rfc3161(other, token, TSA / authority.root_certificate)


def test_token_does_not_verify_against_the_wrong_root():
    with pytest.raises(TimestampError):
        timestamps.verify_rfc3161(
            TSA / "probe.txt",
            TSA / "probe.txt.digicert.tsr",
            TSA / "freetsa-root.pem",
        )


def test_request_writes_the_authority_reply(tmp_path, monkeypatch):
    data = tmp_path / "statement.json"
    data.write_text("{}\n")
    sent = {}

    def fake_urlopen(request, timeout):
        sent["url"], sent["type"] = request.full_url, request.get_header("Content-type")
        return io.BytesIO(b"token bytes")

    monkeypatch.setattr(timestamps.urllib.request, "urlopen", fake_urlopen)
    out = timestamps.request_rfc3161(data, AUTHORITIES[0])
    assert out.name == "statement.json.freetsa.tsr"
    assert out.read_bytes() == b"token bytes"
    assert sent == {"url": AUTHORITIES[0].url, "type": "application/timestamp-query"}


def test_pending_proof_has_no_bitcoin_attestation():
    assert (
        timestamps.bitcoin_attestations(
            OTS / "probe.txt", OTS / "probe-pending.txt.ots"
        )
        == []
    )


def test_proof_for_another_file_is_refused(tmp_path):
    other = tmp_path / "probe.txt"
    other.write_text("different\n")
    shutil.copy(OTS / "probe-pending.txt.ots", tmp_path / "p.ots")
    with pytest.raises(TimestampError, match="different file"):
        timestamps.bitcoin_attestations(other, tmp_path / "p.ots")


def test_block_with_a_different_merkle_root_is_refused(monkeypatch):
    responses = iter([b"blockhash", b'{"merkle_root": "aa", "timestamp": 0}'])
    monkeypatch.setattr(timestamps, "_get", lambda url: next(responses))
    with pytest.raises(TimestampError, match="Merkle root"):
        timestamps.bitcoin_block_time(timestamps.BitcoinAttestation(1, "bb"))


def test_matching_block_returns_its_time(monkeypatch):
    responses = iter([b"blockhash", b'{"merkle_root": "bb", "timestamp": 1798000000}'])
    monkeypatch.setattr(timestamps, "_get", lambda url: next(responses))
    when = timestamps.bitcoin_block_time(timestamps.BitcoinAttestation(1, "bb"))
    assert when == dt.datetime.fromtimestamp(1798000000, tz=dt.UTC)
