# Publication ledger — specification

Status: phases 1 and 2 built and tested locally 2026-12-17; not yet on GitHub. Phases 3-4 not started.

## Purpose

Give every post on bradleylab.org and fossettlab.org a record that anyone can
check without trusting the lab, GitHub, or either website:

- **what** was published: a hash of the post's text;
- **who** published it: a signature from Alex Bradley's personal key;
- **by when** it existed: timestamps from two independent outside services.

The records live in one public GitHub repository that serves both sites and can
be cited by URL. It is built once; each site calls it.

## Decisions already made

- The ledger is a public repository owned by the `bradleylab` GitHub account:
  `bradleylab/publication-ledger`.
- Posts are signed with one personal key, the same on both sites. The signer is
  a person, not a lab, so one key is correct; the design still allows more
  signers later (a student or collaborator writing a post).
- What is hashed is the post's text, not its design. A site redesign must not
  change any hash.
- No email distribution, no comments. Posts are static Markdown in each site's
  repository (Barndoor on fossettlab.org; a new section on bradleylab.org).

## What gets hashed

The **canonical text** of a post is a plain UTF-8 file built from three fields
of its Markdown source and nothing else:

```
Title: <title>
Description: <description, or empty>

<body, as Markdown source>
```

Normalization, in this order: Unicode NFC; line endings to LF; trailing spaces
and tabs removed from every line; leading and trailing blank lines of the body
removed; exactly one newline at the end of the file. Nothing else is changed.

Why the Markdown source rather than the text a browser shows:

- **Layouts, fonts, navigation and styling live outside the post file**, so a
  redesign leaves the source, and the hash, untouched.
- **Rendered text depends on the renderer.** A new Astro or Markdown-library
  version can change spacing, quotes or list markers, which would change the
  hash of an unchanged post. The source is stable.
- **Anyone can reproduce it.** Each site serves the canonical text at
  `<post URL>.txt`, and the ledger keeps a copy, so checking a hash takes one
  `shasum -a 256` and no special tools.

The cost: a markup-only edit (changing `*emphasis*` to `_emphasis_`) changes the
hash even though a reader sees no difference. That edit becomes a new version.
Edits like this should be rare.

Excluded on purpose: tags, the hero image path, ordering and any other design
or navigation field. The URL and publication date are also excluded from the
hash; they go in the signed statement instead (next section), so renaming the
section later does not change the hash of the text.

**Images and figures:** the statement lists the SHA-256 of every
image file the body references, so a changed figure is detectable even though
images are not part of the canonical text. A reference is a Markdown image, an
`<img src>`, an MDX image import, or an image path in the `src`, `before` or
`after` attribute of an MDX component such as `<Figure>` or `<Compare>`.

## The signed statement

For each version of a post, a small JSON file binds the text to where and when
it was published:

```json
{
  "ledger_format": 1,
  "site": "www.bradleylab.org",
  "path": "/notes/<slug>",
  "published": "2026-12-20",
  "updated": null,
  "author": "Alex Bradley",
  "orcid": "0000-0002-4044-2802",
  "signer": "alex-bradley",
  "content_sha256": "<hash of canonical.txt>",
  "assets": [{"path": "/images/notes/figure-1.png", "sha256": "<hash>"}]
}
```

`published` and `updated` come from the post's front matter. The statement
carries no version number: the ledger numbers versions (`v1`, `v2`, …) when it
records them, so re-signing a post during review never skips a number.
Serialization is fixed (keys sorted, two-space indent, one trailing newline), so
the same post always yields the same bytes.

Images must be files in the site repository. A body that references an image by
remote URL is refused at signing, because a remote file cannot be pinned.

It is signed with OpenSSH's built-in file signing (`ssh-keygen -Y sign`), using
a dedicated Ed25519 key, signature namespace `publication-ledger`. Reasons for
OpenSSH signing over GPG or Sigstore: it ships on every Mac and Linux machine,
verification is one command, and the key can live in 1Password like the other
SSH keys. Sigstore was considered and set aside because its keyless signing
writes the signer's email address into a public log.

**Signing happens on Alex's machine, not in CI.** A key held in a CI secret
would prove that someone controlled the repository, not that Alex approved the
text. So the author runs one command before merging:

```bash
ledger sign src/content/<section>/<slug>.md
```

That writes `ledger/<slug>/statement.json` and `statement.json.sig` at the root
of the site repository, committed with the post. Each site repository carries a
small `ledger.toml` naming its site, content folder, URL prefix and image root,
so the same tool serves both sites. Barndoor posts keep the description under
`summary` and the date under `published`; an optional `[fields]` table in
`ledger.toml` names them, and the canonical text still labels the line
`Description:`.

The public key is published in three places, so it can be checked against more
than one source: `keys/allowed_signers` in the ledger repository, the
`bradleylab` GitHub account's SSH signing keys, and the people page of both
sites. Key rotation adds a new line with a start date and closes the old key's
line with an end date. OpenSSH checks those dates against the current date
unless told otherwise, so verification passes the entry's timestamped date
(`ssh-keygen -Y verify -Overify-time=<date>`); without that, entries signed with
a retired key would stop verifying.

## Timestamps

When a post merges, CI timestamps the signed statement together with its
signature, using three services that do not depend on each other:

1. **OpenTimestamps.** Free; anchors the hash in the Bitcoin blockchain. The
   first proof is pending; a scheduled job in the ledger repository upgrades it
   to a complete proof once the anchoring block exists (usually within a day).
   Anyone can verify with the open-source `ots` client.
2. **Two RFC 3161 timestamp authorities, FreeTSA and DigiCert.** Each returns
   a signed time token in seconds, verifiable with `openssl ts -verify`. Both
   were tested on 2026-12-17: each granted a token for a test hash, and both
   tokens verified against the authorities' root certificates, which are
   stored in the ledger's `keys/tsa/`. Two authorities guard against either one
   shutting down.

A timestamp proves the statement existed **no later than** that time. The
`published` date in the statement is the author's claim; the timestamps are
the outside evidence for it.

## Repositories

Two public repositories under the `bradleylab` account.

**`publication-ledger`** holds the records and nothing else. It is the one to
point people to.

```
publication-ledger/
  README.md                what this is, and how to cite an entry
  VERIFY.md                how a stranger checks an entry with standard tools
  keys/allowed_signers     public signing key(s) with validity dates
  keys/tsa/                root certificates of the timestamp authorities
  entries/<site>/<slug>/v<N>/
    canonical.txt          the exact hashed text
    statement.json         signed by the author
    statement.json.sig
    statement.json.ots     OpenTimestamps proof
    statement.json.freetsa.tsr
    statement.json.digicert.tsr
    record.json            unsigned CI details: source commit, merge time, run URL
  index.json               every entry, newest first, for agents
  .github/workflows/
    refresh.yml            every six hours: completes pending Bitcoin proofs and
                           retries any authority that was down
```

It is append-only by policy: branch protection on `main`, no force pushes, and
entries are never edited or deleted. The one exception is proof files: a
pending OpenTimestamps proof is completed in place, and a token from an
authority that was down is added later. The canonical text, statement and
signature of an entry never change. A post withdrawn from a site stays in the
ledger. **Anything recorded here is public permanently.**

**`publication-ledger-tool`** holds the code and changes through ordinary PRs
with version tags.

```
publication-ledger-tool/
  SPEC.md                  this document
  pyproject.toml, uv.lock  the `ledger` command (Python 3.11+)
  src/ledger/              canonical text, statements, signing, timestamps, CLI
  tests/                   offline tests; network calls are blocked
  .github/workflows/
    check.yml              reusable: sites call it on pull requests
    record.yml             reusable: sites call it after a merge
    test.yml
```

Keeping them apart keeps the ledger's history a plain list of entries, and lets
the tool be fixed or upgraded without touching a single record. A stranger
needs only the ledger and standard tools; the tool repository is a convenience.

## Flow for one post

1. Write the post on a branch in the site repository.
2. Run `ledger sign <post>` locally. It builds the canonical text, hashes the
   images, writes and signs the statement.
3. Open the PR. A check rebuilds the canonical text and fails if it no longer
   matches the signed hash ("text changed after signing; run `ledger sign`
   again"). It also verifies the signature against `allowed_signers`.
4. Merge. The site's workflow calls `record.yml` from the tool repository
   (pinned to a version tag), which timestamps the statement and commits the
   entry folder to the ledger repository.
5. The site rebuilds; the post footer reads, for example: *Published 20 Dec
   2026 · signed by Alex Bradley · SHA-256 3f9a…c21e · proofs*, with "proofs"
   linking to the entry folder on GitHub.

Both site repositories are private, so the ledger cannot point outsiders at
their source. It does not need to: each entry carries its own canonical text.

## Edits and versions

- A change to the title, description, body or a referenced image creates a new
  version (`v2`, …), signed and timestamped like the first. Earlier versions
  stay. The post page shows the latest and links to its history.
- A change to tags, layout or any excluded field creates no new version.
- A post merged without a fresh signature is blocked by the PR check in step 3.

## What agents see

- Each post's `.txt` canonical copy on the site.
- `index.json` in the ledger repository.
- On each site, the post's hash and ledger URL in `llms.txt`, the site's JSON
  API (`/api/lab.json` on bradleylab.org) and the post's JSON-LD.

## How a stranger verifies an entry (outline of VERIFY.md)

```bash
shasum -a 256 canonical.txt            # equals content_sha256 in statement.json
ssh-keygen -Y verify -f keys/allowed_signers -I <signer> \
  -n publication-ledger -s statement.json.sig < statement.json
ots verify statement.json.ots
openssl ts -verify -in statement.json.digicert.tsr \
  -data statement.json -CAfile keys/tsa/digicert-root.pem
```

`ledger verify <entry folder>` runs all of these. Each check reports `ok`,
`FAIL`, `wait` (a Bitcoin proof not yet confirmed) or `skip` (the block lookup,
with `--offline`). An entry verifies when its text hash and signature are `ok`
and at least one timestamp is `ok`. The signature is judged as of the earliest
verified timestamp. `--live` also compares the site's `.txt` copy of the post.

## Failure handling

- **A timestamp service is down:** the entry is committed with the proof that
  succeeded, and the scheduled job retries the missing one. Publication is never
  blocked by a timestamp service.
- **Both sites record at once:** the second push is rejected. The workflow then
  resets to the ledger's latest state and records again, up to three times,
  rather than merging two versions of `index.json`.
- **The ledger commit fails:** the site workflow fails visibly and can be re-run;
  re-running is safe because a statement already recorded is skipped.
- **Signature or hash mismatch:** caught at the PR, before merge.

## Credentials

- Signing key: in 1Password, used through its SSH agent. Never in CI.
- Ledger write access for the two site workflows: a fine-grained GitHub token
  limited to `contents: write` on the ledger repository, stored as a secret in
  each site repository and in Doppler under a product-prefixed name. It expires
  and must be renewed; the record workflow fails loudly when it has.

## Out of scope

Email, comments, DOIs (Zenodo can be added later for posts worth citing
formally), signing pages other than posts.

## Build order

1. The `ledger` tool: canonical text, statements, sign, verify, with offline
   tests whose expected canonical bytes are written out by hand.
2. `record.yml` with both timestamp services, and `upgrade-ots.yml`.
3. bradleylab.org: the Notes section at `/notes` (minimal), the PR check, the
   post footer.
4. fossettlab.org: Barndoor's PR check and footer. *The Island Trace* gets its
   first entry then; its timestamp will date from that day, not from its
   September publication.

## Open questions

- None blocking. Before phase 2: confirm that 1Password's SSH agent signs with
  `ssh-keygen -Y sign` once the signing key exists (an agent-held test key
  worked on 2026-12-17; 1Password's `op-ssh-sign` helper is installed as a
  fallback), and confirm how `ots verify` checks a proof without a local
  Bitcoin node.

Settled 2026-12-17: sign locally; hash referenced images; ledger repository
`publication-ledger` and tool repository `publication-ledger-tool`; write
access by fine-grained token; both FreeTSA and DigiCert; section name "Notes".
