"""The census snapshot of a repository.

The census records one snapshot per repository: `frozen_head_sha`, the HEAD of the default branch when detection
cloned it. Every later stage reads exactly that commit, so commits merged after the census never enter, whatever
their dates.
"""
from __future__ import annotations

import csv
import re
import subprocess
from pathlib import Path

SHA = re.compile(r"^[0-9a-f]{40}$")


def frozen_head_for(path: Path, full_name: str) -> str | None:
    """The snapshot recorded for `full_name` (owner/repo, compared case-insensitively) in a CSV with the columns
    full_name and frozen_head_sha; None when the repository is absent."""
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if (row.get("full_name") or "").strip().casefold() == full_name.casefold():
                sha = (row.get("frozen_head_sha") or "").strip().lower()
                return sha or None
    return None


def _git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=check)


def _has_commit(repo: Path, sha: str) -> bool:
    return _git(repo, "cat-file", "-e", f"{sha}^{{commit}}", check=False).returncode == 0


def pin_snapshot(repo: Path, sha: str) -> None:
    """Move the default branch, origin/<branch> and origin/HEAD of the clone to `sha` and check it out, so that
    code reading HEAD or origin/HEAD sees the snapshot. Fetches `sha` by hash when the clone lacks it. Raises
    RuntimeError on any failure."""
    if not SHA.match(sha or ""):
        raise RuntimeError(f"invalid frozen head: {sha!r}")
    if not _has_commit(repo, sha):
        _git(repo, "fetch", "--quiet", "origin", sha, check=False)
    if not _has_commit(repo, sha):
        raise RuntimeError(f"frozen head {sha} is not in the clone of {repo}")
    branch = _git(repo, "symbolic-ref", "--quiet", "--short", "HEAD", check=False)
    if branch.returncode != 0:
        raise RuntimeError(f"HEAD of {repo} is not on a branch")
    branch_name = branch.stdout.strip()
    for args in (("reset", "--quiet", "--hard", sha),
                 ("update-ref", f"refs/remotes/origin/{branch_name}", sha),
                 ("symbolic-ref", "refs/remotes/origin/HEAD", f"refs/remotes/origin/{branch_name}")):
        r = _git(repo, *args, check=False)
        if r.returncode != 0:
            raise RuntimeError(f"git {args[0]} failed in {repo}: {r.stderr.strip()}")
    if _git(repo, "rev-parse", "HEAD").stdout.strip() != sha:
        raise RuntimeError(f"HEAD of {repo} is not {sha} after pinning")
