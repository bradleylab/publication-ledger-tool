"""Outside evidence that a file existed by a given time.

Two RFC 3161 authorities answer in seconds; OpenTimestamps anchors the hash in
Bitcoin and its proof is completed later by `upgrade_ots`.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import subprocess
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from opentimestamps.core.notary import BitcoinBlockHeaderAttestation
from opentimestamps.core.serialize import StreamDeserializationContext
from opentimestamps.core.timestamp import DetachedTimestampFile


@dataclass(frozen=True)
class Authority:
    name: str
    url: str
    root_certificate: str  # file name under the ledger's keys/tsa/


# Both tested 2026-12-17: each granted a token, and both tokens verified
# against these roots with `openssl ts -verify`.
AUTHORITIES = (
    Authority("freetsa", "https://freetsa.org/tsr", "freetsa-root.pem"),
    Authority("digicert", "http://timestamp.digicert.com", "digicert-root.pem"),
)
OTS_SUFFIX = ".ots"
REQUEST_TIMEOUT_SECONDS = 30
# Public block explorers with the same API, tried in order. Used only to read a
# block's Merkle root, which anyone can check against any other copy of the
# Bitcoin chain.
BLOCK_EXPLORERS = ("https://blockstream.info/api", "https://mempool.space/api")


class TimestampError(RuntimeError):
    """A timestamp could not be obtained or does not verify."""


def token_path(path: Path, authority: Authority) -> Path:
    return path.with_name(f"{path.name}.{authority.name}.tsr")


def _run(command: list[str], **kwargs) -> subprocess.CompletedProcess:
    return subprocess.run(command, capture_output=True, **kwargs)


def request_rfc3161(path: Path, authority: Authority) -> Path:
    """Ask one authority to timestamp `path`; write and return its token."""
    query = _run(["openssl", "ts", "-query", "-data", str(path), "-sha256", "-cert"])
    if query.returncode != 0:
        raise TimestampError(f"openssl could not build a request: {query.stderr!r}")
    request = urllib.request.Request(
        authority.url,
        data=query.stdout,
        headers={"Content-Type": "application/timestamp-query"},
    )
    try:
        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as reply:
            token = reply.read()
    except OSError as error:
        raise TimestampError(f"{authority.name}: {error}") from None
    out = token_path(path, authority)
    out.write_bytes(token)
    return out


def rfc3161_time(token: Path) -> dt.datetime:
    """The time an authority wrote into its token."""
    text = _run(["openssl", "ts", "-reply", "-in", str(token), "-text"], text=True)
    match = re.search(r"^Time stamp: (.+?)(?: GMT)?$", text.stdout, re.M)
    if text.returncode != 0 or not match:
        raise TimestampError(f"{token}: not a readable timestamp token")
    stamp = re.sub(r"\.\d+", "", match.group(1)).strip()
    return dt.datetime.strptime(stamp, "%b %d %H:%M:%S %Y").replace(tzinfo=dt.UTC)


def verify_rfc3161(path: Path, token: Path, root_certificate: Path) -> dt.datetime:
    result = _run(
        [
            "openssl",
            "ts",
            "-verify",
            "-in",
            str(token),
            "-data",
            str(path),
            "-CAfile",
            str(root_certificate),
        ],
        text=True,
    )
    if result.returncode != 0:
        raise TimestampError(f"{token}: {(result.stderr or result.stdout).strip()}")
    return rfc3161_time(token)


def _ots_command(*args: str) -> list[str]:
    # The ots script is installed beside this interpreter by the
    # opentimestamps-client dependency.
    return [str(Path(sys.executable).with_name("ots")), "--no-cache", *args]


def stamp_ots(path: Path) -> Path:
    result = _run(_ots_command("stamp", str(path)), text=True)
    out = path.with_name(path.name + OTS_SUFFIX)
    if result.returncode != 0 or not out.is_file():
        raise TimestampError(f"OpenTimestamps: {result.stderr.strip()}")
    return out


def upgrade_ots(proof: Path) -> None:
    """Fetch the Bitcoin part of a pending proof, if the calendars have it yet."""
    _run(_ots_command("upgrade", str(proof)), text=True)


@dataclass(frozen=True)
class BitcoinAttestation:
    height: int
    merkle_root: str  # hex, in the byte order block explorers display


def bitcoin_attestations(path: Path, proof: Path) -> list[BitcoinAttestation]:
    """Read the Bitcoin attestations in a proof, after checking it covers `path`."""
    with proof.open("rb") as handle:
        detached = DetachedTimestampFile.deserialize(
            StreamDeserializationContext(handle)
        )
    if detached.file_digest != hashlib.sha256(path.read_bytes()).digest():
        raise TimestampError(f"{proof} is a proof for a different file")
    return sorted(
        {
            BitcoinAttestation(attestation.height, message[::-1].hex())
            for message, attestation in detached.timestamp.all_attestations()
            if isinstance(attestation, BitcoinBlockHeaderAttestation)
        },
        key=lambda a: a.height,
    )


def _get(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=REQUEST_TIMEOUT_SECONDS) as reply:
        return reply.read()


def bitcoin_block_time(attestation: BitcoinAttestation) -> dt.datetime:
    """Confirm the attested Merkle root is in the Bitcoin chain; return block time."""
    errors = []
    for base in BLOCK_EXPLORERS:
        try:
            block_hash = _get(f"{base}/block-height/{attestation.height}").decode()
            block = json.loads(_get(f"{base}/block/{block_hash.strip()}"))
        except (OSError, ValueError) as error:
            errors.append(f"{base}: {error}")
            continue
        if block["merkle_root"] != attestation.merkle_root:
            raise TimestampError(
                f"block {attestation.height} has Merkle root {block['merkle_root']}, "
                f"the proof needs {attestation.merkle_root}"
            )
        return dt.datetime.fromtimestamp(block["timestamp"], tz=dt.UTC)
    raise TimestampError("no block explorer answered: " + "; ".join(errors))
