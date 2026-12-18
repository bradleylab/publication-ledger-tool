"""The `ledger` command."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from ledger import entries
from ledger.assets import AssetError
from ledger.canonical import PostFormatError, read_post
from ledger.config import ConfigError, SiteConfig, find_site_root, load_config
from ledger.files import CANONICAL_NAME, SIGNATURE_NAME, STATEMENT_NAME
from ledger.signing import SignatureError, sign, verify
from ledger.statement import PreparedPost, prepare, statement_bytes, statement_folder
from ledger.verify import verify_entry

SIGNING_KEY_ENV = "LEDGER_SIGNING_KEY"
POST_SUFFIXES = (".md", ".mdx")
# Checks that must pass for an entry to count as verified. At least one
# timestamp must pass as well; a pending Bitcoin proof alone is not a failure.
REQUIRED_CHECKS = ("text hash", "signature")
TIMESTAMP_CHECKS = ("freetsa", "digicert", "opentimestamps")


class CheckFailure(RuntimeError):
    """A post no longer matches the files signed for it."""


def _prepare(post_path: Path) -> tuple[SiteConfig, PreparedPost]:
    config = load_config(find_site_root(post_path.parent))
    return config, prepare(read_post(post_path), config)


def site_posts(config: SiteConfig) -> list[Path]:
    return sorted(p for p in config.content_dir.rglob("*") if p.suffix in POST_SUFFIXES)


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
    data = prepared.statement
    print(f"signed {data['path']}  sha256 {data['content_sha256']}")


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
        folder / SIGNATURE_NAME,
        allowed_signers,
        prepared.statement["signer"],
    )
    return prepared.statement["path"]


def _check_all(posts: list[Path], allowed_signers: Path) -> list[str]:
    failures = []
    for post in posts:
        try:
            print(f"ok  {check_post(post, allowed_signers)}")
        except (CheckFailure, SignatureError, PostFormatError, AssetError) as error:
            failures.append(str(error))
    for failure in failures:
        print(f"FAIL  {failure}", file=sys.stderr)
    return failures


def cmd_check(args: argparse.Namespace) -> None:
    posts = args.posts or site_posts(load_config(find_site_root(Path.cwd())))
    if _check_all(posts, args.allowed_signers):
        sys.exit(1)


def cmd_record(args: argparse.Namespace) -> None:
    """Record every post whose signed statement is not yet the latest entry."""
    config = load_config(args.site_root.resolve())
    posts = site_posts(config)
    # Check everything before writing anything, so a bad post records nothing.
    if _check_all(posts, entries.allowed_signers(args.ledger)):
        sys.exit(1)
    source = entries.Source(args.source_repository, args.commit, args.run_url)
    for post in posts:
        _, prepared = _prepare(post)
        signed = statement_folder(config, prepared.slug)
        folder = entries.post_folder(args.ledger, config.site, prepared.slug)
        if entries.is_already_recorded(folder, (signed / STATEMENT_NAME).read_bytes()):
            continue
        entry = entries.record_version(folder, signed, source)
        print(f"recorded {entry.relative_to(args.ledger)}")
    entries.write_index(args.ledger)


def cmd_refresh(args: argparse.Namespace) -> None:
    for entry in entries.refresh_proofs(args.ledger):
        print(f"updated proofs in {entry.relative_to(args.ledger)}")
    entries.write_index(args.ledger)


def _find_ledger_root(start: Path) -> Path:
    for folder in [start.resolve(), *start.resolve().parents]:
        if entries.allowed_signers(folder).is_file():
            return folder
    raise ConfigError(f"{start} is not inside a ledger repository")


def cmd_verify(args: argparse.Namespace) -> None:
    failed = False
    for entry in args.entries:
        ledger = args.ledger or _find_ledger_root(entry)
        checks = verify_entry(entry.resolve(), ledger, args.offline, args.live)
        print(entry)
        for check in checks:
            print(f"  {check.status:<4}  {check.name}: {check.detail}")
        passed = {c.name for c in checks if c.passed}
        if not set(REQUIRED_CHECKS) <= passed or not passed & set(TIMESTAMP_CHECKS):
            failed = True
    if failed:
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

    check = commands.add_parser("check", help="confirm posts match their signatures")
    check.add_argument("posts", type=Path, nargs="*", help="default: every post")
    check.add_argument("--allowed-signers", type=Path, required=True)
    check.set_defaults(func=cmd_check)

    record = commands.add_parser("record", help="add new versions to the ledger")
    record.add_argument("--site-root", type=Path, default=Path.cwd())
    record.add_argument("--ledger", type=Path, required=True)
    record.add_argument("--source-repository", required=True)
    record.add_argument("--commit", required=True)
    record.add_argument("--run-url")
    record.set_defaults(func=cmd_record)

    refresh = commands.add_parser("refresh", help="retry and complete pending proofs")
    refresh.add_argument("--ledger", type=Path, required=True)
    refresh.set_defaults(func=cmd_refresh)

    verify_cmd = commands.add_parser("verify", help="check ledger entries")
    verify_cmd.add_argument("entries", type=Path, nargs="+", help="v<N> folders")
    verify_cmd.add_argument("--ledger", type=Path, help="default: found from entry")
    verify_cmd.add_argument(
        "--offline", action="store_true", help="skip the Bitcoin block lookup"
    )
    verify_cmd.add_argument(
        "--live", action="store_true", help="also compare with the live post"
    )
    verify_cmd.set_defaults(func=cmd_verify)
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
