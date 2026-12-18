"""Write entries into the ledger repository, keep its index, and complete proofs.

An entry's canonical text, statement and signature never change once written.
Its proof files can be added to later: a timestamp authority that was down at
recording time is retried, and a pending OpenTimestamps proof is completed.
"""

from __future__ import annotations

import datetime as dt
import json
import shutil
from dataclasses import dataclass
from pathlib import Path

from ledger import timestamps
from ledger.files import SIGNED_FILES, STATEMENT_NAME
from ledger.timestamps import AUTHORITIES, OTS_SUFFIX, TimestampError

ENTRIES_DIR = "entries"
KEYS_DIR = "keys"
ALLOWED_SIGNERS = "allowed_signers"
TSA_ROOTS_DIR = "tsa"
INDEX_NAME = "index.json"
RECORD_NAME = "record.json"


@dataclass(frozen=True)
class Source:
    """Where a recorded version came from, for record.json."""

    repository: str
    commit: str
    run_url: str | None


def allowed_signers(ledger: Path) -> Path:
    return ledger / KEYS_DIR / ALLOWED_SIGNERS


def tsa_root(ledger: Path, authority: timestamps.Authority) -> Path:
    return ledger / KEYS_DIR / TSA_ROOTS_DIR / authority.root_certificate


def post_folder(ledger: Path, site: str, slug: str) -> Path:
    return ledger / ENTRIES_DIR / site / slug


def versions(folder: Path) -> list[Path]:
    found = [p for p in folder.glob("v*") if p.is_dir() and p.name[1:].isdigit()]
    return sorted(found, key=lambda p: int(p.name[1:]))


def is_already_recorded(folder: Path, statement: bytes) -> bool:
    existing = versions(folder)
    return bool(existing) and (existing[-1] / STATEMENT_NAME).read_bytes() == statement


def _now() -> str:
    return dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat()


def collect_proofs(entry: Path) -> dict[str, str]:
    """Request every proof the entry lacks; return the outcome for each service."""
    statement = entry / STATEMENT_NAME
    outcome = {}
    for authority in AUTHORITIES:
        token = timestamps.token_path(statement, authority)
        if not token.is_file():
            try:
                timestamps.request_rfc3161(statement, authority)
            except TimestampError as error:
                outcome[authority.name] = f"failed: {error}"
                continue
        outcome[authority.name] = timestamps.rfc3161_time(token).isoformat()
    proof = statement.with_name(STATEMENT_NAME + OTS_SUFFIX)
    if not proof.is_file():
        try:
            timestamps.stamp_ots(statement)
        except TimestampError as error:
            outcome["opentimestamps"] = f"failed: {error}"
            return outcome
    timestamps.upgrade_ots(proof)
    attested = timestamps.bitcoin_attestations(statement, proof)
    outcome["opentimestamps"] = (
        f"bitcoin block {attested[0].height}" if attested else "pending"
    )
    return outcome


def record_version(folder: Path, signed_dir: Path, source: Source) -> Path:
    """Copy one signed statement into the next version folder and timestamp it."""
    number = len(versions(folder)) + 1
    entry = folder / f"v{number}"
    entry.mkdir(parents=True)
    for name in SIGNED_FILES:
        shutil.copyfile(signed_dir / name, entry / name)
    record = {
        "version": number,
        "recorded_at": _now(),
        "source_repository": source.repository,
        "source_commit": source.commit,
        "run_url": source.run_url,
        "proofs": collect_proofs(entry),
    }
    _write_json(entry / RECORD_NAME, record)
    return entry


def refresh_proofs(ledger: Path) -> list[Path]:
    """Retry missing tokens and complete pending proofs; return entries changed."""
    changed = []
    for record_file in sorted((ledger / ENTRIES_DIR).glob(f"*/*/v*/{RECORD_NAME}")):
        record = json.loads(record_file.read_text())
        proofs = collect_proofs(record_file.parent)
        if proofs != record["proofs"]:
            record["proofs"] = proofs
            _write_json(record_file, record)
            changed.append(record_file.parent)
    return changed


def write_index(ledger: Path) -> Path:
    """Rebuild index.json from the entries, newest recording first."""
    rows = []
    for record_file in (ledger / ENTRIES_DIR).glob(f"*/*/v*/{RECORD_NAME}"):
        entry = record_file.parent
        statement = json.loads((entry / STATEMENT_NAME).read_text())
        record = json.loads(record_file.read_text())
        rows.append(
            {
                "site": statement["site"],
                "path": statement["path"],
                "version": record["version"],
                "published": statement["published"],
                "updated": statement["updated"],
                "content_sha256": statement["content_sha256"],
                "signer": statement["signer"],
                "recorded_at": record["recorded_at"],
                "entry": entry.relative_to(ledger).as_posix(),
            }
        )
    rows.sort(key=lambda row: (row["recorded_at"], row["entry"]), reverse=True)
    index = ledger / INDEX_NAME
    _write_json(index, rows)
    return index


def _write_json(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
