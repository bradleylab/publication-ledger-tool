import socket
import subprocess
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Tests run offline: timestamp services and GitHub must never be reached."""

    def refuse(*args, **kwargs):
        raise RuntimeError("tests must not open network connections")

    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)


LEDGER_TOML = """\
site = "www.example.org"
content_dir = "src/content/notes"
url_prefix = "notes"
public_dir = "public"
statements_dir = "ledger"

[signer]
principal = "test-signer"
name = "Test Signer"
orcid = "0000-0000-0000-0000"
"""


@pytest.fixture
def site(tmp_path: Path) -> Path:
    (tmp_path / "ledger.toml").write_text(LEDGER_TOML)
    (tmp_path / "src/content/notes").mkdir(parents=True)
    (tmp_path / "public/images").mkdir(parents=True)
    return tmp_path


@pytest.fixture
def signing_key(tmp_path: Path) -> tuple[Path, Path]:
    """A throwaway key and an allowed_signers file that trusts it."""
    key = tmp_path / "keys" / "signer"
    key.parent.mkdir()
    subprocess.run(
        ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "test", "-f", str(key)],
        check=True,
    )
    public = " ".join(key.with_suffix(".pub").read_text().split()[:2])
    allowed = tmp_path / "keys" / "allowed_signers"
    allowed.write_text(f'test-signer namespaces="publication-ledger" {public}\n')
    return key, allowed
