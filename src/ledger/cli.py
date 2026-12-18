"""The `ledger` command."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from ledger.assets import AssetError
from ledger.canonical import PostFormatError, read_post
from ledger.config import ConfigError, SiteConfig, find_site_root, load_config
from ledger.signing import SIGNATURE_SUFFIX, SignatureError, sign, verify
from ledger.statement import PreparedPost, prepare, statement_bytes, statement_folder

CANONICAL_NAME = "canonical.txt"
STATEMENT_NAME = "statement.json"
SIGNING_KEY_ENV = "LEDGER_SIGNING_KEY"


class CheckFailure(RuntimeError):
    """A post's signed files no longer match the post."""


def _prepare(post_path: Path) -> tuple[SiteConfig, PreparedPost]:
    config = load_config(find_site_root(post_path.parent))
    return config, prepare(read_post(post_path), config)


def cmd_canonical(args: argparse.Namespace) -> None:
    _, prepared = _prepare(args.post)
    sys.stdout.write(prepared.canonical)


def cmd_sign(args: argparse.Namespace) -> None:
    key = args.key or os.environ.get(SIGNING_KEY_ENV)
    if not key:
        raise SignatureError(
            f"give --key or set {SIGNING_KEY_ENV} to the public key file"
        )
    config, prepared = _prepare(args.post)
    folder = statement_folder(config, prepared.slug)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / CANONICAL_NAME).write_text(
        prepared.canonical, encoding="utf-8", newline="\n"
    )
    statement = folder / STATEMENT_NAME
    statement.write_bytes(statement_bytes(prepared.statement))
    sign(statement, Path(key).expanduser())
    statement_data = prepared.statement
    print(f"signed {statement_data['path']}  sha256 {statement_data['content_sha256']}")


def check_post(post_path: Path, allowed_signers: Path) -> str:
    """Confirm the committed canonical text, statement and signature match the post."""
    config, prepared = _prepare(post_path)
    folder = statement_folder(config, prepared.slug)
    statement = folder / STATEMENT_NAME
    if not statement.is_file():
        raise CheckFailure(f"{post_path}: not signed; run `ledger sign {post_path}`")
    expected = statement_bytes(prepared.statement)
    if statement.read_bytes() != expected:
        stored = json.loads(statement.read_bytes())
        changed = sorted(
            k for k in prepared.statement if stored.get(k) != prepared.statement[k]
        )
        raise CheckFailure(
            f"{post_path}: changed after signing ({', '.join(changed)}); "
            f"run `ledger sign {post_path}` again"
        )
    if (folder / CANONICAL_NAME).read_text(encoding="utf-8") != prepared.canonical:
        raise CheckFailure(
            f"{folder / CANONICAL_NAME} does not match the post; sign again"
        )
    verify(
        expected,
        statement.with_name(STATEMENT_NAME + SIGNATURE_SUFFIX),
        allowed_signers,
        prepared.statement["signer"],
    )
    return prepared.statement["path"]


def cmd_check(args: argparse.Namespace) -> None:
    posts = args.posts
    if not posts:
        config = load_config(find_site_root(Path.cwd()))
        posts = sorted(
            p for p in config.content_dir.rglob("*") if p.suffix in (".md", ".mdx")
        )
    failures = []
    for post in posts:
        try:
            print(f"ok  {check_post(post, args.allowed_signers)}")
        except (CheckFailure, SignatureError, PostFormatError, AssetError) as error:
            failures.append(str(error))
    for failure in failures:
        print(f"FAIL  {failure}", file=sys.stderr)
    if failures:
        sys.exit(1)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ledger", description=__doc__)
    commands = parser.add_subparsers(required=True)

    canonical = commands.add_parser("canonical", help="print a post's canonical text")
    canonical.add_argument("post", type=Path)
    canonical.set_defaults(func=cmd_canonical)

    sign_cmd = commands.add_parser("sign", help="write and sign a post's statement")
    sign_cmd.add_argument("post", type=Path)
    sign_cmd.add_argument(
        "--key", help=f"public key file (default: ${SIGNING_KEY_ENV})"
    )
    sign_cmd.set_defaults(func=cmd_sign)

    check = commands.add_parser(
        "check", help="confirm posts still match their signatures"
    )
    check.add_argument("posts", type=Path, nargs="*", help="default: every post")
    check.add_argument("--allowed-signers", type=Path, required=True)
    check.set_defaults(func=cmd_check)
    return parser


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    try:
        args.func(args)
    except (
        ConfigError,
        PostFormatError,
        AssetError,
        SignatureError,
        CheckFailure,
    ) as error:
        print(f"ledger: {error}", file=sys.stderr)
        sys.exit(1)
