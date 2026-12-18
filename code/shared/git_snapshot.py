"""Git helpers for stages that read a repository at its census snapshot (frozen_head_sha)."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

CORPUS_SINCE = "2018-01-01"   # the pipeline processes commits from 2018 onward that modify Java files


def utc_day_start(day: str) -> str:
    """A git date for 00:00:00 UTC of ``day`` (YYYY-MM-DD). A bare date is read by git as that day at the current
    local time of day, which differs from pydriller's start (00:00 UTC)."""
    return f"{day} 00:00:00 +0000"


def utc_day_end(day: str) -> str:
    """A git date for 23:59:59 UTC of ``day`` (YYYY-MM-DD), the end pydriller uses."""
    return f"{day} 23:59:59 +0000"


def git(repo: Path, *args: str, timeout: int = 600) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, timeout=timeout)


def has_commit(repo: Path, sha: str) -> bool:
    return git(repo, "cat-file", "-e", f"{sha}^{{commit}}").returncode == 0


def clone_at(full_name: str, sha: str, dest: Path, timeout: int = 1800, url: str | None = None,
             filter_spec: str = "blob:none") -> Path:
    """Partial clone of the default branch (blobless by default; "tree:0" keeps only the commit objects, enough
    for messages and identities); the snapshot is fetched by hash when it is not reachable."""
    if dest.exists():
        shutil.rmtree(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "clone", "--quiet", f"--filter={filter_spec}", "--no-checkout", "--single-branch",
                    url or f"https://github.com/{full_name}.git", str(dest)], check=True, timeout=timeout)
    if not has_commit(dest, sha):
        git(dest, "fetch", "--quiet", f"--filter={filter_spec}", "origin", sha, timeout=timeout)
    if not has_commit(dest, sha):
        raise RuntimeError(f"{full_name}: snapshot {sha} not available")
    return dest


def corpus_commits(repo: Path, sha: str, until: str, since: str = CORPUS_SINCE, timeout: int = 1800) -> list[str]:
    """Non-merge commits reachable from the snapshot, committed in [since, until], that modify Java files."""
    r = git(repo, "rev-list", "--full-history", "--no-merges", f"--since={utc_day_start(since)}", f"--until={utc_day_end(until)}", sha, "--",
            "*.java", timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(f"rev-list failed: {r.stderr.decode('utf-8', 'replace')[:200]}")
    return r.stdout.decode().split()


def parent_counts(repo: Path, sha: str, since: str = CORPUS_SINCE, timeout: int = 1800) -> dict[str, int]:
    """{commit: number of parents} for every commit reachable from the snapshot since ``since``."""
    r = git(repo, "rev-list", "--parents", f"--since={utc_day_start(since)}", sha, timeout=timeout)
    out = {}
    for line in r.stdout.decode().splitlines():
        parts = line.split()
        if parts:
            out[parts[0]] = len(parts) - 1
    return out


def commit_messages(repo: Path, commits: list[str], timeout: int = 1800) -> dict[str, str]:
    """{commit: full message} for the given commits (read in one ``git log --no-walk``)."""
    if not commits:
        return {}
    r = subprocess.run(["git", "-C", str(repo), "log", "--no-walk=unsorted", "--format=%x1e%H%x1f%B", "--stdin"],
                       input="\n".join(commits).encode(), capture_output=True, timeout=timeout)
    out = {}
    for rec in r.stdout.decode("utf-8", "replace").split("\x1e"):
        if "\x1f" in rec:
            h, msg = rec.split("\x1f", 1)
            out[h.strip()] = msg.rstrip("\n")
    return out


def first_commit_time(repo: Path, sha: str, timeout: int = 1800) -> int | None:
    """Author time of the oldest root commit reachable from the snapshot (the age of the history)."""
    r = git(repo, "log", "--max-parents=0", "--format=%at", sha, timeout=timeout)
    times = [int(x) for x in r.stdout.decode().split()]
    return min(times) if times else None
