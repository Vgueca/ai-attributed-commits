#!/usr/bin/env python3
"""Identity record of every corpus commit, read from the pinned clone.

For every non-merge commit reachable from the snapshot that modifies Java files in the corpus window
(the corpus), it records:
* author and committer, exactly as written, and as resolved by the project's ``.mailmap`` (gitmailmap);
* the terminal trailer block, parsed by git itself (``%(trailers:only,unfold)``);
* the co-authors (``Co-authored-by``, ``Assisted-by``, ``Co-developed-by`` trailers) as name and e-mail;
* the GitHub account ID and login readable from noreply e-mails (``<id>+<login>@users.noreply.github.com``).
Account IDs for other e-mails come from the GitHub collection stage. Persons (strict and loose) are built
from both in the analysis; agent markers are always matched on the unresolved strings.

Usage:
    python extract_identities.py --repo-path CLONE --rev SHA --until YYYY-MM-DD --out identities.parquet
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

import pandas as pd

FIELDS = ["commit_hash", "author_name", "author_email", "author_name_mailmap", "author_email_mailmap",
          "committer_name", "committer_email", "committer_name_mailmap", "committer_email_mailmap",
          "author_time", "committer_time", "trailers"]
FORMAT = "%x1f".join(["%H", "%an", "%ae", "%aN", "%aE", "%cn", "%ce", "%cN", "%cE", "%at", "%ct",
                      "%(trailers:only,unfold)"])
NOREPLY = re.compile(r"^(?:(\d+)\+)?([^@]+)@users\.noreply\.github\.com$", re.I)
COAUTHOR = re.compile(r"^(?P<name>.*?)\s*<(?P<email>[^<>]+)>\s*$")
COAUTHOR_TOKENS = {"co-authored-by", "assisted-by", "co-developed-by"}


def noreply(email: str) -> tuple[int | None, str | None]:
    m = NOREPLY.match((email or "").strip())
    if not m:
        return None, None
    return (int(m.group(1)) if m.group(1) else None), m.group(2).lower()


def parse_trailers(block: str) -> list[list[str]]:
    out = []
    for line in (block or "").splitlines():
        if ":" in line:
            token, value = line.split(":", 1)
            out.append([token.strip().lower(), value.strip()])
    return out


def coauthors(trailers: list[list[str]]) -> list[dict]:
    out = []
    for token, value in trailers:
        if token in COAUTHOR_TOKENS:
            m = COAUTHOR.match(value)
            name, email = (m.group("name").strip(), m.group("email").strip()) if m else (value, "")
            ident, login = noreply(email)
            out.append({"token": token, "name": name, "email": email, "noreply_id": ident, "noreply_login": login})
    return out


def extract(repo: Path, rev: str, until: str, since: str = "2018-01-01", timeout: int = 3600) -> pd.DataFrame:
    has_mailmap = subprocess.run(["git", "-C", str(repo), "cat-file", "-e", f"{rev}:.mailmap"],
                                 capture_output=True).returncode == 0
    cfg = ["-c", f"mailmap.blob={rev}:.mailmap"] if has_mailmap else ["-c", "mailmap.file=/dev/null"]
    r = subprocess.run(["git", "-C", str(repo), *cfg, "log", "-z", "--full-history", "--no-merges", f"--since={since} 00:00:00 +0000",
                        f"--until={until} 23:59:59 +0000", f"--format={FORMAT}", rev, "--", "*.java"],
                       capture_output=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(f"git log failed: {r.stderr.decode('utf-8', 'replace')[:200]}")
    rows = []
    for rec in r.stdout.decode("utf-8", "replace").split("\x00"):
        parts = rec.lstrip("\n").split("\x1f", len(FIELDS) - 1)
        if len(parts) != len(FIELDS):
            continue
        row = dict(zip(FIELDS, parts))
        trailers = parse_trailers(row.pop("trailers"))
        row["author_time"], row["committer_time"] = int(row["author_time"]), int(row["committer_time"])
        row["trailers_json"] = json.dumps(trailers)
        row["coauthors_json"] = json.dumps(coauthors(trailers))
        row["author_noreply_id"], row["author_noreply_login"] = noreply(row["author_email"])
        row["committer_noreply_id"], row["committer_noreply_login"] = noreply(row["committer_email"])
        row["mailmap_used"] = has_mailmap
        rows.append(row)
    df = pd.DataFrame(rows)
    for col in ("author_noreply_id", "committer_noreply_id"):
        if col in df:
            df[col] = df[col].astype("Int64")
    return df


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo-path", type=Path, required=True)
    ap.add_argument("--rev", default="HEAD")
    ap.add_argument("--until", required=True)
    ap.add_argument("--since", default="2018-01-01")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    df = extract(args.repo_path, args.rev, args.until, args.since)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(args.out, index=False)
    print(f"{len(df)} commits; mailmap {'used' if len(df) and bool(df.mailmap_used.iloc[0]) else 'absent'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
