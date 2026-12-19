# publication-ledger-tool

The `ledger` command records posts from bradleylab.org and fossettlab.org in
the public [publication ledger](https://github.com/bradleylab/publication-ledger).
Each record holds the post's text, a SHA-256 hash of it, the author's signature
and independent timestamps, so anyone can check what was published, who
published it and when it existed. The design is in [SPEC.md](SPEC.md).

## Use

A site repository carries a `ledger.toml` naming the site, its posts folder and
the signer. A site whose posts keep the description or date under other names
maps them in a `[fields]` table:

```toml
[fields]
description = "summary"
date = "published"
```

Sign a post before merging it:

```bash
uv run ledger sign src/content/notes/<slug>.md --key ~/.ssh/publication-ledger.pub
```

This writes the canonical text, the statement and its signature to
`ledger/<slug>/` in the site repository. The signing key stays in the SSH agent.
If the agent in `SSH_AUTH_SOCK` does not hold the key, `sign` uses 1Password's
SSH agent when that one does; set `LEDGER_SSH_AUTH_SOCK` to name another agent.
To confirm that every post still matches its signature:

```bash
uv run ledger check --allowed-signers <path to allowed_signers>
```

Print the exact text that is hashed with `ledger canonical <post>`.

## Development

```bash
uv sync
uv run pytest
uv run ruff check . && uv run ruff format --check .
```

Tests run offline and fail on any network connection.
