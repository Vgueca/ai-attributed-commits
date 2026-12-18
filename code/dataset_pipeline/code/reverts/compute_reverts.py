#!/usr/bin/env python3
"""Find revert pairs in the saved default-branch history.

Resolve a hash in "This reverts commit <h>" only when it is unique.
For a revert identified by subject, require exactly one earlier match
after removing a trailing pull request number. Read the full log because
a revert can fall outside the study window or modify only non-Java files.
The pipeline records a failure here and continues.

Outputs (in --out-dir):
  default_branch_log.parquet   commit_hash, parents, author_time, committer_time, message
  revert_pairs.parquet         target, reverting, evidence, target_is_revert, target_time, reverting_time,
                               days_to_revert   (times are committer times, Unix seconds)

Usage:
    python compute_reverts.py --repo-path CLONE --rev SHA --out-dir OUT
"""
from __future__ import annotations

import argparse
import bisect
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

HASH_REF = re.compile(r"this reverts commit ([0-9a-f]{7,40})", re.IGNORECASE)
REVERT_SUBJECT = re.compile(r'^revert\s+"(?P<s>.+)"(?:\s+\(#\d+\))?\s*$', re.IGNORECASE)
PR_SUFFIX = re.compile(r"\s*\(#\d+\)\s*$")


def subject(message: str) -> str:
    return (message or "").split("\n", 1)[0].strip()


def _bare(subject_line: str) -> str:
    """Subject without GitHub's trailing "(#N)"."""
    return PR_SUFFIX.sub("", subject_line).strip()


@dataclass(frozen=True)
class Revert:
    target: str              # reverted commit
    reverting: str           # commit that reverts it
    evidence: str            # "hash" or "subject"
    target_is_revert: bool   # the reverted commit is itself a revert (a re-application)


class HashIndex:
    """Resolve full or abbreviated hashes within one repository."""

    def __init__(self, hashes: list[str]):
        self.sorted = sorted(hashes)
        self.full = set(hashes)

    def resolve(self, ref: str) -> str | None:
        ref = ref.lower()
        if len(ref) == 40:
            return ref if ref in self.full else None
        i = bisect.bisect_left(self.sorted, ref)
        hits = []
        while i < len(self.sorted) and self.sorted[i].startswith(ref) and len(hits) < 2:
            hits.append(self.sorted[i])
            i += 1
        return hits[0] if len(hits) == 1 else None


def find_reverts(hashes: list[str], times: list[int], messages: list[str]) -> list[Revert]:
    """All (target, reverting) pairs in one repository's history."""
    index = HashIndex(hashes)
    time_of = dict(zip(hashes, times))
    subj = [subject(m) for m in messages]
    by_subject: dict[str, list[str]] = {}
    for h, s in zip(hashes, subj):
        by_subject.setdefault(_bare(s), []).append(h)
    is_revert = {h for h, s in zip(hashes, subj) if REVERT_SUBJECT.match(s)}
    found: list[Revert] = []
    for h, s, msg in zip(hashes, subj, messages):
        targets = set()
        for ref in HASH_REF.findall(msg):
            t = index.resolve(ref)
            if t and t != h and time_of[t] <= time_of[h]:
                targets.add(t)
        for t in sorted(targets):
            found.append(Revert(t, h, "hash", t in is_revert))
        if targets:
            continue
        m = REVERT_SUBJECT.match(s)
        if m:
            candidates = [c for c in by_subject.get(_bare(m.group("s")), []) if c != h and time_of[c] <= time_of[h]]
            if len(candidates) == 1:
                t = candidates[0]
                found.append(Revert(t, h, "subject", t in is_revert))
    return found


def read_log(repo: Path, rev: str, timeout: int = 3600) -> pd.DataFrame:
    """Every commit reachable from ``rev``: hash, parents, author and committer times, full message."""
    r = subprocess.run(["git", "-C", str(repo), "log", "--format=%x1e%H%x1f%P%x1f%at%x1f%ct%x1f%B", rev],
                       capture_output=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(f"git log failed: {r.stderr.decode('utf-8', 'replace')[:200]}")
    rows = []
    for rec in r.stdout.decode("utf-8", "replace").split("\x1e"):
        parts = rec.split("\x1f", 4)
        if len(parts) == 5:
            h, parents, at, ct, msg = parts
            rows.append({"commit_hash": h.strip(), "parents": parents.strip(), "author_time": int(at),
                         "committer_time": int(ct), "message": msg.rstrip("\n")})
    return pd.DataFrame(rows, columns=["commit_hash", "parents", "author_time", "committer_time", "message"])


def pairs_table(log: pd.DataFrame) -> pd.DataFrame:
    found = find_reverts(log["commit_hash"].tolist(), log["committer_time"].tolist(), log["message"].tolist())
    t = dict(zip(log["commit_hash"], log["committer_time"]))
    rows = [{"target": r.target, "reverting": r.reverting, "evidence": r.evidence, "target_is_revert": r.target_is_revert,
             "target_time": t[r.target], "reverting_time": t[r.reverting],
             "days_to_revert": round((t[r.reverting] - t[r.target]) / 86400, 4)} for r in found]
    return pd.DataFrame(rows, columns=["target", "reverting", "evidence", "target_is_revert", "target_time",
                                       "reverting_time", "days_to_revert"])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo-path", type=Path, required=True)
    ap.add_argument("--rev", default="HEAD")
    ap.add_argument("--out-dir", type=Path, required=True)
    args = ap.parse_args()
    log = read_log(args.repo_path, args.rev)
    pairs = pairs_table(log)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    log.to_parquet(args.out_dir / "default_branch_log.parquet", index=False)
    pairs.to_parquet(args.out_dir / "revert_pairs.parquet", index=False)
    print(f"{len(log)} commits, {len(pairs)} revert pairs "
          f"({int((pairs.evidence == 'hash').sum())} hash, {int((pairs.evidence == 'subject').sum())} subject)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
