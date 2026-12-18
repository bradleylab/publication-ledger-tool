"""Sign and verify statements with OpenSSH file signatures (ssh-keygen -Y)."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

NAMESPACE = "publication-ledger"
SIGNATURE_SUFFIX = ".sig"
# 1Password's op-ssh-sign takes the same arguments as ssh-keygen -Y sign; set
# this variable to its path if signing through the plain agent fails.
SIGN_PROGRAM_ENV = "LEDGER_SSH_SIGN_PROGRAM"


class SignatureError(RuntimeError):
    """Signing failed, or a signature does not verify."""


def sign(path: Path, public_key: Path) -> Path:
    """Sign with the private key held by the SSH agent for this public key."""
    signature = path.with_name(path.name + SIGNATURE_SUFFIX)
    signature.unlink(missing_ok=True)  # ssh-keygen will not overwrite one
    program = os.environ.get(SIGN_PROGRAM_ENV, "ssh-keygen")
    result = subprocess.run(
        [program, "-Y", "sign", "-n", NAMESPACE, "-f", str(public_key), str(path)],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0 or not signature.is_file():
        raise SignatureError(f"signing {path} failed: {result.stderr.strip()}")
    return signature


def verify(
    data: bytes,
    signature: Path,
    allowed_signers: Path,
    principal: str,
    verify_time: str | None = None,
) -> None:
    """Raise SignatureError unless `principal` signed `data`.

    verify_time (YYYYMMDD or YYYYMMDDHHMMSS) checks key validity dates as of
    that moment; OpenSSH otherwise uses today, which would reject entries made
    with a key that has since been retired.
    """
    command = [
        "ssh-keygen",
        "-Y",
        "verify",
        "-f",
        str(allowed_signers),
        "-I",
        principal,
        "-n",
        NAMESPACE,
        "-s",
        str(signature),
    ]
    if verify_time:
        command.append(f"-Overify-time={verify_time}")
    result = subprocess.run(command, input=data, capture_output=True)
    if result.returncode != 0:
        message = (result.stderr or result.stdout).decode(errors="replace").strip()
        raise SignatureError(f"{signature}: {message}")
