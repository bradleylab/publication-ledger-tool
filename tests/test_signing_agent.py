from pathlib import Path

import pytest

from ledger import signing

KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIEXAMPLEEXAMPLEEXAMPLEEXAMPLEEXAMPLEEXAMPL"


@pytest.fixture
def public_key(tmp_path: Path) -> Path:
    path = tmp_path / "signer.pub"
    path.write_text(KEY + " comment\n")
    return path


@pytest.fixture
def onepassword(tmp_path, monkeypatch) -> Path:
    socket = tmp_path / "1password.sock"
    socket.touch()
    monkeypatch.setattr(signing, "ONEPASSWORD_AGENT", socket)
    monkeypatch.delenv(signing.AGENT_ENV, raising=False)
    return socket


def holders(*sockets):
    return lambda socket, key_id: socket in {str(s) for s in sockets}


def test_explicit_agent_wins(public_key, onepassword, monkeypatch):
    monkeypatch.setenv(signing.AGENT_ENV, "/explicit.sock")
    assert signing.choose_agent(public_key) == "/explicit.sock"


def test_current_agent_kept_when_it_holds_the_key(public_key, onepassword, monkeypatch):
    monkeypatch.setenv("SSH_AUTH_SOCK", "/macos.sock")
    monkeypatch.setattr(signing, "_agent_holds", holders("/macos.sock", onepassword))
    assert signing.choose_agent(public_key) is None


def test_falls_back_to_onepassword(public_key, onepassword, monkeypatch):
    monkeypatch.setenv("SSH_AUTH_SOCK", "/macos.sock")
    monkeypatch.setattr(signing, "_agent_holds", holders(onepassword))
    assert signing.choose_agent(public_key) == str(onepassword)


def test_no_agent_holds_the_key(public_key, onepassword, monkeypatch):
    monkeypatch.setenv("SSH_AUTH_SOCK", "/macos.sock")
    monkeypatch.setattr(signing, "_agent_holds", holders())
    assert signing.choose_agent(public_key) is None


def test_private_key_file_needs_no_agent(tmp_path, onepassword, monkeypatch):
    private = tmp_path / "signer"
    private.write_text("-----BEGIN OPENSSH PRIVATE KEY-----\n")
    monkeypatch.setattr(signing, "_agent_holds", holders(onepassword))
    assert signing.choose_agent(private) is None
