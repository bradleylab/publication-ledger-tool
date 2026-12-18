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
# The agent to sign with, when it is not the one in SSH_AUTH_SOCK.
AGENT_ENV = "LEDGER_SSH_AUTH_SOCK"
# ssh-keygen reads only SSH_AUTH_SOCK, not the IdentityAgent line that points
# ssh logins at 1Password, so a key kept in 1Password is invisible to it in a
# terminal whose SSH_AUTH_SOCK is the macOS agent. Fall back to 1Password's
# socket when the current agent does not hold the key.
ONEPASSWORD_AGENT = (
    Path.home() / "Library/Group Containers/2BUA8C4S2C.com.1password/t/agent.sock"
)


class SignatureError(RuntimeError):
    """Signing failed, or a signature does not verify."""


def _key_id(public_key_line: str) -> str:
    """Key type and base64 body, without the comment."""
    return " ".join(public_key_line.split()[:2])


def _agent_holds(socket: str, key_id: str) -> bool:
    listed = subprocess.run(
        ["ssh-add", "-L"],
        env={**os.environ, "SSH_AUTH_SOCK": socket},
        capture_output=True,
        text=True,
    )
    return any(_key_id(line) == key_id for line in listed.stdout.splitlines())


def choose_agent(public_key: Path) -> str | None:
    """The agent socket to sign with, or None to leave SSH_AUTH_SOCK alone.

    A private key file needs no agent. Otherwise: LEDGER_SSH_AUTH_SOCK if set,
    then the current agent if it holds the key, then 1Password's agent if it
    does.
    """
    if os.environ.get(AGENT_ENV):
        return os.environ[AGENT_ENV]
    text = public_key.read_text(errors="replace").strip()
    if not text.startswith(("ssh-", "ecdsa-", "sk-")):
        return None
    key_id = _key_id(text)
    current = os.environ.get("SSH_AUTH_SOCK")
    if current and _agent_holds(current, key_id):
        return None
    if ONEPASSWORD_AGENT.exists() and _agent_holds(str(ONEPASSWORD_AGENT), key_id):
        return str(ONEPASSWORD_AGENT)
    return None


def sign(path: Path, public_key: Path) -> Path:
    """Sign with the private key held by an SSH agent for this public key."""
    signature = path.with_name(path.name + SIGNATURE_SUFFIX)
    signature.unlink(missing_ok=True)  # ssh-keygen will not overwrite one
    program = os.environ.get(SIGN_PROGRAM_ENV, "ssh-keygen")
    env = dict(os.environ)
    agent = choose_agent(public_key)
    if agent:
        env["SSH_AUTH_SOCK"] = agent
    result = subprocess.run(
        [program, "-Y", "sign", "-n", NAMESPACE, "-f", str(public_key), str(path)],
        capture_output=True,
        text=True,
        env=env,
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
