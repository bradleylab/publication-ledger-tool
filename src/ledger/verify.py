"""Check one ledger entry the way a stranger would."""

from __future__ import annotations

import datetime as dt
import json
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from ledger import entries, timestamps
from ledger.canonical import sha256_hex
from ledger.files import CANONICAL_NAME, SIGNATURE_NAME, STATEMENT_NAME
from ledger.signing import SignatureError, verify
from ledger.timestamps import AUTHORITIES, OTS_SUFFIX, TimestampError

LIVE_SUFFIX = ".txt"

# How a check came out. Only OK counts toward an entry verifying; WAITING (a
# Bitcoin proof not yet confirmed) and UNCHECKED (skipped offline) are not
# failures, but they are not evidence either.
OK, FAILED, WAITING, UNCHECKED = "ok", "FAIL", "wait", "skip"


@dataclass(frozen=True)
class Check:
    name: str
    status: str
    detail: str

    @property
    def passed(self) -> bool:
        return self.status == OK


def _result(name: str, passed: bool, detail: str) -> Check:
    return Check(name, OK if passed else FAILED, detail)


def _text_check(entry: Path, statement: dict) -> Check:
    actual = sha256_hex((entry / CANONICAL_NAME).read_bytes())
    expected = statement["content_sha256"]
    return _result("text hash", actual == expected, actual)


def _authority_checks(
    entry: Path, ledger: Path
) -> tuple[list[Check], list[dt.datetime]]:
    statement = entry / STATEMENT_NAME
    checks, times = [], []
    for authority in AUTHORITIES:
        token = timestamps.token_path(statement, authority)
        if not token.is_file():
            checks.append(Check(authority.name, FAILED, "no token"))
            continue
        try:
            when = timestamps.verify_rfc3161(
                statement, token, entries.tsa_root(ledger, authority)
            )
        except TimestampError as error:
            checks.append(Check(authority.name, FAILED, str(error)))
            continue
        times.append(when)
        checks.append(Check(authority.name, OK, when.isoformat()))
    return checks, times


def _bitcoin_check(entry: Path, offline: bool) -> tuple[Check, dt.datetime | None]:
    statement = entry / STATEMENT_NAME
    proof = statement.with_name(STATEMENT_NAME + OTS_SUFFIX)
    if not proof.is_file():
        return Check("opentimestamps", FAILED, "no proof"), None
    try:
        attested = timestamps.bitcoin_attestations(statement, proof)
    except TimestampError as error:
        return Check("opentimestamps", FAILED, str(error)), None
    if not attested:
        return Check("opentimestamps", WAITING, "pending Bitcoin confirmation"), None
    first = attested[0]
    if offline:
        detail = (
            f"claims block {first.height}, Merkle root {first.merkle_root} (unchecked)"
        )
        return Check("opentimestamps", UNCHECKED, detail), None
    try:
        when = timestamps.bitcoin_block_time(first)
    except TimestampError as error:
        return Check("opentimestamps", FAILED, str(error)), None
    return Check(
        "opentimestamps", OK, f"block {first.height}, {when.isoformat()}"
    ), when


def _signature_check(
    entry: Path, ledger: Path, statement: dict, earliest: dt.datetime | None
) -> Check:
    # Key validity dates are judged at the earliest outside evidence, so an entry
    # signed with a key retired later still verifies.
    verify_time = earliest.strftime("%Y%m%d%H%M%S") if earliest else None
    try:
        verify(
            (entry / STATEMENT_NAME).read_bytes(),
            entry / SIGNATURE_NAME,
            entries.allowed_signers(ledger),
            statement["signer"],
            verify_time,
        )
    except SignatureError as error:
        return Check("signature", FAILED, str(error))
    when = f"as of {earliest.isoformat()}" if earliest else "as of today (no timestamp)"
    return Check("signature", OK, f"{statement['signer']}, {when}")


def _live_check(entry: Path, statement: dict) -> Check:
    url = f"https://{statement['site']}{statement['path']}{LIVE_SUFFIX}"
    try:
        with urllib.request.urlopen(
            url, timeout=timestamps.REQUEST_TIMEOUT_SECONDS
        ) as r:
            live = r.read()
    except OSError as error:
        return Check("live post", FAILED, f"{url}: {error}")
    same = live == (entry / CANONICAL_NAME).read_bytes()
    return _result(
        "live post", same, url if same else f"{url} differs from this version"
    )


def verify_entry(entry: Path, ledger: Path, offline: bool, live: bool) -> list[Check]:
    statement = json.loads((entry / STATEMENT_NAME).read_text())
    checks = [_text_check(entry, statement)]
    authority_checks, times = _authority_checks(entry, ledger)
    bitcoin, block_time = _bitcoin_check(entry, offline)
    if block_time:
        times.append(block_time)
    earliest = min(times) if times else None
    checks += [_signature_check(entry, ledger, statement, earliest)]
    checks += authority_checks + [bitcoin]
    if live:
        checks.append(_live_check(entry, statement))
    return checks
