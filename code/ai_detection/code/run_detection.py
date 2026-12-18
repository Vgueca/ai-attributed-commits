#!/usr/bin/env python3
"""Scan Java commits at each recorded default-branch revision.

The first pass defers large repositories to a separate run.
summary.csv records repository status. The details directory stores approved and
candidate matches and unknown signatures. Use --dry-run to inspect a scan plan.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

SCRIPT_DIR = Path(__file__).resolve().parent
EXTENSION_ROOT = SCRIPT_DIR.parents[1]
if str(EXTENSION_ROOT) not in sys.path:
    sys.path.insert(0, str(EXTENSION_ROOT))

from shared.recollection_policy import (  # noqa: E402
    BLOCKLISTED_REPOSITORIES,
    is_blocklisted,
    require_no_blocklisted,
)
from shared import provenance  # noqa: E402

try:
    from .detector import detect_ai_attribution
except ImportError:  # Allows direct script execution.
    sys.path.insert(0, str(SCRIPT_DIR))
    from detector import detect_ai_attribution


# Configuration

SUBSYSTEM_ROOT = SCRIPT_DIR.parent
DEFAULT_RUNS_DIR = SUBSYSTEM_ROOT / "outputs" / "runs"
DEFAULT_WORK_ROOT = SUBSYSTEM_ROOT / "work" / "repos"

DEFAULT_WORKERS = 2
DEFAULT_BATCH_SIZE = 50
DEFAULT_MIN_FREE_GB = 30.0

# Repository-level limits.
# Large repos are deferred in the primary pass and can be retried with the same
# full-history contract using --large-retry-only.
SIZE_SKIP_THRESHOLD_KB = 2_000_000
# The study imposed the repository size limit later, during selection.
DEFAULT_JAVA_COMMIT_CAP = 0

# Time bounds.
# GitHub `pushed_at` is the repository's last recorded push timestamp.
# Exclude repositories whose last recorded push predates the scan window.
PUSHED_AT_CUTOFF = "2022-01-01"
GIT_LOG_SINCE = "2022-01-01"                  # Start of the Java-history walk.
AI_YEAR_THRESHOLD = 2022                      # Defensive guard for parsed commit dates.
AI_DETECTION_START_DATE_ISO = "2022-06-21"    # Only detections on/after this date are written.
AI_DETECTION_START_DATE = datetime.strptime(AI_DETECTION_START_DATE_ISO, "%Y-%m-%d")

# Subprocess timeouts.
# Clone timeouts are retryable with a higher timeout and one worker.
CLONE_TIMEOUT = 600
GIT_LOG_TIMEOUT = 180
GIT_REVLIST_TIMEOUT = 120

# Shared state + locks

_progress_lock = threading.Lock()
_summary_lock = threading.Lock()
_details_lock = threading.Lock()
_skipped_lock = threading.Lock()
_print_lock = threading.Lock()
_counter_lock = threading.Lock()
_stop_event = threading.Event()

_total_approved = 0
_total_ambiguous = 0
_total_processed = 0
_start_time: Optional[datetime] = None


def utc_now() -> datetime:
    """Return a timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


def atomic_write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, indent=2, sort_keys=True), encoding="utf-8")
    tmp.replace(path)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def command_output(command: list[str]) -> str:
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=15)
        return result.stdout.strip() if result.returncode == 0 else ""
    except Exception:
        return ""


def parse_observation_end(value: str) -> datetime:
    """Parse the inclusive frozen history cutoff used by every repository."""
    try:
        parsed = datetime.strptime(value, "%Y-%m-%d")
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            "observation end must use YYYY-MM-DD"
        ) from exc
    if parsed < AI_DETECTION_START_DATE:
        raise argparse.ArgumentTypeError(
            f"observation end must be on or after {AI_DETECTION_START_DATE_ISO}"
        )
    return parsed


def git_observation_end(value: str) -> str:
    """Return an inclusive UTC timestamp accepted by git --until/--before."""
    return f"{value}T23:59:59Z"


def read_repository_names(path: Path) -> list[str]:
    """Read a strict, duplicate-free owner/repo recovery manifest."""
    names: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if line.count("/") != 1 or any(not part for part in line.split("/")):
            raise ValueError(f"invalid owner/repo entry in recovery manifest: {raw!r}")
        names.append(line)
    if not names:
        raise ValueError("recovery repository manifest is empty")
    folded = [name.casefold() for name in names]
    if len(folded) != len(set(folded)):
        raise ValueError("recovery repository manifest contains duplicates")
    require_no_blocklisted(names, context="recovery repository manifest")
    return names


def load_frozen_heads(path: Path) -> dict[str, str]:
    """{full_name (case-folded): frozen_head_sha} from a CSV with columns full_name, frozen_head_sha."""
    out: dict[str, str] = {}
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            name, sha = (row.get("full_name") or "").strip(), (row.get("frozen_head_sha") or "").strip().lower()
            if not name or not re.fullmatch(r"[0-9a-f]{40}", sha):
                raise ValueError(f"frozen heads file has an invalid row: {name!r}")
            out[name.casefold()] = sha
    return out


def load_declared_trailers(path: Path) -> dict[str, frozenset]:
    """{full_name (case-folded): frozenset of lower-case trailer tokens} from a JSON object."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("declared trailers file must be a JSON object")
    return {str(k).casefold(): frozenset(str(t).strip().lower() for t in v) for k, v in data.items()}


def build_run_manifest(args: argparse.Namespace, repos: list[dict]) -> dict:
    planned_preclone_counts = {
        "eligible_for_full_history_clone": 0,
        "skipped_blocklisted": 0,
        "skipped_large_primary": 0,
        "skipped_inactive_pre2022": 0,
    }
    for repo in repos:
        if is_blocklisted(repo["full_name"]):
            planned_preclone_counts["skipped_blocklisted"] += 1
        elif (
            repo["size_kb"] > SIZE_SKIP_THRESHOLD_KB
            and not args.large_retry_only
            and args.recovery_repos_file is None
        ):
            planned_preclone_counts["skipped_large_primary"] += 1
        elif is_inactive_pre_cutoff(repo.get("pushed_at", "")):
            planned_preclone_counts["skipped_inactive_pre2022"] += 1
        else:
            planned_preclone_counts["eligible_for_full_history_clone"] += 1
    return {
        "schema_version": 3,
        "run_id": args.run_id,
        "mode": args.mode,
        "created_at": utc_now().isoformat(),
        "finished_at": None,
        "status": "initialized",
        "source_git_commit": command_output(["git", "rev-parse", "HEAD"]),
        "source_git_dirty": provenance.git_state()["dirty"],
        "code_tree_sha256": provenance.tree_sha256([Path(__file__).resolve().parent, provenance.PACKAGE / "shared"]),
        "repo_csv": str(args.repo_csv.resolve()),
        "repo_csv_sha256": sha256_file(args.repo_csv),
        "repositories_selected": len(repos),
        "planned_preclone_counts": planned_preclone_counts,
        "workers": args.workers,
        "logical_batch_size": args.batch_size,
        "minimum_free_disk_gb": args.min_free_gb,
        "history_scope": "default_branch_history_through_frozen_observation_end",
        "observation_end": args.observation_end,
        "git_log_since": GIT_LOG_SINCE,
        "ai_detection_start_date": AI_DETECTION_START_DATE_ISO,
        "java_commit_cap": args.java_commit_cap or None,
        "java_commit_cap_lifted": not args.java_commit_cap,
        "snapshot_rule": ("frozen_head_sha = HEAD of the default-branch clone, or the hash given in "
                          "--frozen-heads; every count and walk reads that hash"),
        "frozen_heads_file_sha256": (
            sha256_file(args.frozen_heads) if args.frozen_heads is not None else None
        ),
        "declared_trailers_file_sha256": (
            sha256_file(args.declared_trailers) if args.declared_trailers is not None else None
        ),
        "plain_clone_size_defer_kb": SIZE_SKIP_THRESHOLD_KB,
        "repository_selection": (
            "explicit_recovery_manifest"
            if args.recovery_repos_file is not None
            else (
                "github_size_gt_2gb_only" if args.large_retry_only
                else "full_universe_primary_with_gt2gb_deferred"
            )
        ),
        "recovery_repos_file": (
            str(args.recovery_repos_file.resolve())
            if args.recovery_repos_file is not None else None
        ),
        "recovery_repos_file_sha256": (
            sha256_file(args.recovery_repos_file)
            if args.recovery_repos_file is not None else None
        ),
        "clone_timeout_seconds": args.clone_timeout,
        "git_log_timeout_seconds": args.git_log_timeout,
        "git_revlist_timeout_seconds": args.rev_list_timeout,
        "safety_policy": {
            "blocklist": list(BLOCKLISTED_REPOSITORIES),
            "blocklist_matching": "case-insensitive",
            "policy_sha256": sha256_file(
                EXTENSION_ROOT / "shared/recollection_policy.py"
            ),
            "enforcement": "before clone, scan, threshold selection, and cluster processing",
        },
        "clone_mode": "single_default_branch_full_history_blobless_no_checkout",
        "python_version": sys.version.split()[0],
        "git_version": command_output(["git", "--version"]),
        "detector": {
            "detector_sha256": sha256_file(SCRIPT_DIR / "detector.py"),
            "agent_catalogue_sha256": sha256_file(SCRIPT_DIR / "agent_catalogue.py"),
            "runner_sha256": sha256_file(SCRIPT_DIR / "run_detection.py"),
        },
        "paths": {
            "results_dir": str(args.results_dir.resolve()),
            "repos_dir": str(args.repos_dir.resolve()),
            "progress_file": str(args.progress_file.resolve()),
        },
    }


# Repo CSV loading

def load_repo_list(csv_path: Path) -> list[dict]:
    """Load repos from a git-collector CSV, sorted by stars desc."""
    if not csv_path.exists():
        sys.exit(f"ERROR: repo CSV not found: {csv_path}")

    repos: list[dict] = []
    with csv_path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            full_name = (row.get("full_name") or "").strip()
            if not full_name or "/" not in full_name:
                continue
            owner, repo = full_name.split("/", 1)
            try:
                stars = int(row.get("stars") or 0)
            except (ValueError, TypeError):
                stars = 0
            try:
                size_kb = int(row.get("size") or 0)
            except (ValueError, TypeError):
                size_kb = 0
            repos.append({
                "owner": owner,
                "repo": repo,
                "full_name": full_name,
                "stars": stars,
                "size_kb": size_kb,
                "pushed_at": (row.get("pushed_at") or "").strip(),
                "archived": (row.get("archived") or "").strip().lower() == "true",
            })

    repos.sort(key=lambda r: r["stars"], reverse=True)
    return repos


def parse_pushed_at(value: str) -> Optional[datetime]:
    """Parse the GitHub-format pushed_at timestamp. Returns None on failure."""
    if not value:
        return None
    try:
        # Strip trailing Z (Python <3.11 doesn't accept it directly).
        clean = value.rstrip("Z")
        return datetime.fromisoformat(clean)
    except ValueError:
        return None


def is_inactive_pre_cutoff(pushed_at_str: str) -> bool:
    """True if pushed_at is parseable AND strictly before PUSHED_AT_CUTOFF."""
    pa = parse_pushed_at(pushed_at_str)
    if pa is None:
        return False  # Unparseable -> don't pre-skip; let clone path handle.
    cutoff = datetime.fromisoformat(PUSHED_AT_CUTOFF)
    return pa < cutoff


# Progress tracking

PROGRESS_BUCKETS = (
    "completed",
    "failed",
    "skipped_blocklisted",
    "skipped_large",
    "skipped_inactive_pre2022",
    "skipped_too_many_commits",
)

RESUME_DONE_BUCKETS = tuple(bucket for bucket in PROGRESS_BUCKETS if bucket != "failed")


def load_progress(path: Path) -> dict:
    if path.exists():
        with path.open() as f:
            data = json.load(f)
    else:
        data = {}
    for bucket in PROGRESS_BUCKETS:
        data.setdefault(bucket, [])
    return data


def _save_progress_locked(progress: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w") as f:
        json.dump(progress, f, indent=2)
    tmp.replace(path)


def mark_progress(progress: dict, bucket: str, full_name: str, path: Path) -> None:
    assert bucket in PROGRESS_BUCKETS, bucket
    with _progress_lock:
        for existing_bucket in PROGRESS_BUCKETS:
            progress[existing_bucket] = [
                name for name in progress[existing_bucket] if name != full_name
            ]
        progress[bucket].append(full_name)
        _save_progress_locked(progress, path)


def load_skipped_sidecar(path: Path) -> list:
    if path.exists():
        with path.open() as f:
            return json.load(f)
    return []


def append_skipped_sidecar(path: Path, entry: dict, store: list) -> None:
    with _skipped_lock:
        store.append(entry)
        tmp = path.with_suffix(path.suffix + ".tmp")
        with tmp.open("w") as f:
            json.dump(store, f, indent=2)
        tmp.replace(path)


# Git helpers

def _run(cmd: list[str], timeout: int, env: Optional[dict] = None) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)


def clone_repo(owner: str, repo: str, repo_path: Path,
               timeout: int = CLONE_TIMEOUT) -> tuple[bool, str, float]:
    """Clone a repo. Returns (ok, error_msg, seconds).

    Both strategies preserve full history from the remote default branch.
    The first avoids downloading blobs; the fallback removes only the partial
    clone filter, never history.
    """
    repo_url = f"https://github.com/{owner}/{repo}.git"
    repo_path.parent.mkdir(parents=True, exist_ok=True)

    env = os.environ.copy()
    env["GIT_LFS_SKIP_SMUDGE"] = "1"

    strategies = [
        ["git", "clone", "--filter=blob:none", "--no-checkout",
         "--single-branch", "--no-tags", "--quiet", repo_url, str(repo_path)],
        ["git", "clone", "--no-checkout", "--single-branch",
         "--no-tags", "--quiet", repo_url, str(repo_path)],
    ]

    t0 = utc_now()
    last_err = ""
    for strat in strategies:
        try:
            r = _run(strat, timeout=timeout, env=env)
        except subprocess.TimeoutExpired:
            elapsed = (utc_now() - t0).total_seconds()
            if repo_path.exists():
                shutil.rmtree(repo_path, ignore_errors=True)
            return False, f"clone_timeout ({timeout}s)", elapsed

        if r.returncode == 0:
            elapsed = (utc_now() - t0).total_seconds()
            return True, "", elapsed

        last_err = r.stderr.strip()[:120]
        if repo_path.exists():
            shutil.rmtree(repo_path, ignore_errors=True)
        # Try next strategy

    elapsed = (utc_now() - t0).total_seconds()
    return False, f"clone_failed: {last_err}", elapsed


_SHA_RE = re.compile(r"^[0-9a-f]{40}$")


def resolve_frozen_head(repo_path: Path, expected: Optional[str], timeout: int) -> str:
    """The snapshot of the repository: HEAD of the clone, or the recorded hash when one is given.

    Every later stage (GitHub stage, pipeline, consistency check, later waves) reads this hash, so
    commits merged after the snapshot never enter, whatever their dates.
    """
    if expected:
        expected = expected.strip().lower()
        if not _SHA_RE.match(expected):
            raise ValueError(f"invalid frozen head: {expected!r}")
        check = _run(["git", "-C", str(repo_path), "cat-file", "-e", f"{expected}^{{commit}}"], timeout=timeout)
        if check.returncode != 0:
            raise ValueError(f"frozen head {expected} is not in the clone")
        return expected
    result = _run(["git", "-C", str(repo_path), "rev-parse", "HEAD"], timeout=timeout)
    if result.returncode != 0 or not _SHA_RE.match(result.stdout.strip()):
        raise ValueError("cannot resolve HEAD of the clone")
    return result.stdout.strip()


def resolve_observed_head(repo_path: Path, observation_end: str, timeout: int, rev: str = "HEAD") -> str:
    """Resolve the newest commit reachable from ``rev`` at or before the observation end."""
    try:
        result = _run(
            [
                "git", "-C", str(repo_path), "rev-list", "-1",
                f"--before={git_observation_end(observation_end)}", rev,
            ],
            timeout=timeout,
        )
        if result.returncode == 0:
            return result.stdout.strip()
    except subprocess.TimeoutExpired:
        pass
    return ""


def count_total_commits(repo_path: Path, observation_end: str, timeout: int, rev: str = "HEAD") -> int:
    """Count commits reachable from ``rev`` through the inclusive observation end."""
    try:
        r = _run(
            [
                "git", "-C", str(repo_path), "rev-list", "--count",
                f"--until={git_observation_end(observation_end)}", rev,
            ],
            timeout=timeout,
        )
        if r.returncode == 0:
            return int(r.stdout.strip() or 0)
    except (subprocess.TimeoutExpired, ValueError):
        pass
    return 0


def count_java_since_cutoff(
    repo_path: Path, observation_end: str, timeout: int, rev: str = "HEAD"
) -> int:
    """Java-touching commits reachable from ``rev`` in the common scan window."""
    try:
        r = _run(
            [
                "git", "-C", str(repo_path),
                "rev-list", "--full-history", "--no-merges", f"--since={GIT_LOG_SINCE}",
                f"--until={git_observation_end(observation_end)}",
                "--count", rev,
                "--", "*.java",
            ],
            timeout=timeout,
        )
        if r.returncode == 0:
            return int(r.stdout.strip() or 0)
    except (subprocess.TimeoutExpired, ValueError):
        pass
    return 0


# Commit walk + detector application

def analyze_repo(
    owner: str,
    repo: str,
    repo_path: Path,
    total_commits: int,
    java_since_cutoff: int,
    observation_end: str,
    git_log_timeout: int = GIT_LOG_TIMEOUT,
    rev: str = "HEAD",
    declared_trailers: frozenset = frozenset(),
) -> tuple[dict, list[dict], float]:
    """Walk the Java commits reachable from ``rev`` in the window and apply the detector."""
    summary = {
        "owner": owner,
        "repo": repo,
        "full_name": f"{owner}/{repo}",
        "total_commits": total_commits,
        "java_commits": 0,             # commits since GIT_LOG_SINCE that touch .java
        "java_commits_pct": 0.0,
        "ai_commits": 0,               # APPROVED tier count
        "ambiguous_commits": 0,
        "ai_commits_pct": 0.0,
        "unknown_ai_like_commits": 0,
        "first_java_commit_date": None,
        "last_java_commit_date": None,
        "first_ai_commit_date": None,
        "ai_keywords_found": [],
        "java_commits_since_2022": java_since_cutoff,
        "observation_end": observation_end,
        "status": "success",
    }
    detected_commits: list[dict] = []
    gitlog_seconds = 0.0
    observation_end_date = datetime.strptime(observation_end, "%Y-%m-%d")

    cmd = [
        # Non-merge commits only: the corpus (and therefore t) never contains merge commits.
        "git", "-C", str(repo_path), "log", "--full-history", "--no-merges",
        f"--since={GIT_LOG_SINCE}",
        f"--until={git_observation_end(observation_end)}",
        "--pretty=format:%x1e%H%x1f%ai%x1f%an%x1f%ae%x1f%cn%x1f%ce%x1f%s%x1f%b",
        rev, "--", "*.java",
    ]

    t0 = utc_now()
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=git_log_timeout)
    except subprocess.TimeoutExpired:
        gitlog_seconds = (utc_now() - t0).total_seconds()
        summary["status"] = f"error: git log timeout ({git_log_timeout}s)"
        return summary, detected_commits, gitlog_seconds
    gitlog_seconds = (utc_now() - t0).total_seconds()
    stdout = proc.stdout.decode("utf-8", errors="replace")

    commit_hash = None
    commit_date_str = None
    author_name = None
    author_email = None
    committer_name = None
    committer_email = None
    msg_lines: list[str] = []

    def flush() -> None:
        nonlocal commit_hash, commit_date_str, author_name, author_email
        nonlocal committer_name, committer_email, msg_lines
        if not commit_hash or not commit_date_str:
            commit_hash = commit_date_str = author_name = author_email = None
            committer_name = committer_email = None
            msg_lines = []
            return

        full_msg = "\n".join(l for l in msg_lines if l is not None).strip()
        if not full_msg:
            commit_hash = commit_date_str = author_name = author_email = None
            committer_name = committer_email = None
            msg_lines = []
            return

        try:
            date_only = commit_date_str.split()[0]
            commit_dt = datetime.strptime(date_only, "%Y-%m-%d")
            commit_year = commit_dt.year
        except Exception:
            commit_hash = commit_date_str = author_name = author_email = None
            committer_name = committer_email = None
            msg_lines = []
            return

        if commit_year < AI_YEAR_THRESHOLD or commit_dt > observation_end_date:
            # Git filters on committer time. Apply the study bounds to the author date.
            commit_hash = commit_date_str = author_name = author_email = None
            committer_name = committer_email = None
            msg_lines = []
            return

        summary["java_commits"] += 1
        if (summary["first_java_commit_date"] is None
                or commit_dt < summary["first_java_commit_date"]):
            summary["first_java_commit_date"] = commit_dt
        if (summary["last_java_commit_date"] is None
                or commit_dt > summary["last_java_commit_date"]):
            summary["last_java_commit_date"] = commit_dt

        if commit_dt < AI_DETECTION_START_DATE:
            commit_hash = commit_date_str = author_name = author_email = None
            committer_name = committer_email = None
            msg_lines = []
            return

        detector_kwargs = dict(
            message=full_msg,
            author_name=author_name or "",
            author_email=author_email or "",
            committer_name=committer_name or "",
            committer_email=committer_email or "",
        )
        det = detect_ai_attribution(**detector_kwargs, declared_trailers=declared_trailers)
        if det.state == 1:
            summary["ai_commits"] += 1
        elif det.state == -1:
            summary["ambiguous_commits"] += 1
        if det.unknown_ai_like:
            summary["unknown_ai_like_commits"] += 1

        if det.state in (1, -1) or det.unknown_ai_like:
            summary["ai_keywords_found"].extend(det.rules)
            if (summary["first_ai_commit_date"] is None
                    or commit_dt < summary["first_ai_commit_date"]):
                summary["first_ai_commit_date"] = commit_dt
            detected_commits.append({
                "owner": owner,
                "repo": repo,
                "full_name": f"{owner}/{repo}",
                "commit_hash": commit_hash,
                "ai_state": det.state,
                "ai_rules": "; ".join(det.rules),
                "ai_agents": "; ".join(det.agents),
                "ai_mode": det.mode,
                "ai_submode": det.submode,
                "unknown_ai_like": int(det.unknown_ai_like),
                "ai_evidence_json": det.evidence_json(),
                "ai_spans_json": det.spans_json(),
                "author_name": author_name or "",
                "author_email": author_email or "",
                "committer_name": committer_name or "",
                "committer_email": committer_email or "",
                "commit_date": date_only,
                "commit_year": commit_year,
                "observation_end": observation_end,
                "subject": msg_lines[0] if msg_lines else "",
                "commit_message": full_msg,
            })

        commit_hash = commit_date_str = author_name = author_email = None
        committer_name = committer_email = None
        msg_lines = []

    for raw_record in stdout.split("\x1e"):
        if not raw_record:
            continue
        fields = raw_record.lstrip("\n").split("\x1f", 7)
        if len(fields) != 8:
            continue
        (
            commit_hash,
            commit_date_str,
            author_name,
            author_email,
            committer_name,
            committer_email,
            subject,
            body,
        ) = fields
        msg_lines = [subject]
        if body:
            msg_lines.extend(["", *body.rstrip("\n").splitlines()])
        flush()

    if proc.returncode != 0:
        summary["status"] = "error: git log failed"
        return summary, detected_commits, gitlog_seconds

    if summary["total_commits"] > 0:
        summary["java_commits_pct"] = summary["java_commits"] / summary["total_commits"] * 100
    if summary["java_commits"] > 0:
        summary["ai_commits_pct"] = summary["ai_commits"] / summary["java_commits"] * 100
    summary["ai_keywords_found"] = sorted(set(summary["ai_keywords_found"]))

    for field in ("first_java_commit_date", "last_java_commit_date", "first_ai_commit_date"):
        if summary[field] is not None:
            summary[field] = summary[field].strftime("%Y-%m-%d")

    return summary, detected_commits, gitlog_seconds


# Output helpers

SUMMARY_FIELDS = [
    # Summary schema
    "owner", "repo", "full_name", "stars", "status",
    "total_commits", "java_commits", "java_commits_pct",
    "ai_commits", "ai_commits_pct",
    "first_java_commit_date", "last_java_commit_date", "first_ai_commit_date",
    "ai_keywords_found", "observation_end", "observed_head_sha", "frozen_head_sha", "processed_at",
    "unknown_ai_like_commits",
    # Additional columns
    "ambiguous_commits", "java_commits_since_2022",
    "pushed_at", "size_kb",
    "clone_seconds", "gitlog_seconds", "free_disk_gb",
]

DETAIL_FIELDS = [
    "owner", "repo", "full_name", "commit_hash",
    "ai_state", "ai_rules", "ai_agents", "ai_mode", "ai_submode", "unknown_ai_like",
    "ai_evidence_json", "ai_spans_json",
    "author_name", "author_email",
    "committer_name", "committer_email",
    "commit_date", "commit_year", "observation_end", "subject", "commit_message",
]


def append_summary(row: dict, summary_csv: Path) -> None:
    summary_csv.parent.mkdir(parents=True, exist_ok=True)
    with _summary_lock:
        is_new = not summary_csv.exists()
        with summary_csv.open("a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=SUMMARY_FIELDS, extrasaction="ignore")
            if is_new:
                writer.writeheader()
            out = dict(row)
            keywords = out.get("ai_keywords_found", [])
            if not isinstance(keywords, str):
                out["ai_keywords_found"] = json.dumps(keywords)
            out.setdefault("processed_at", datetime.now(timezone.utc).isoformat())
            writer.writerow(out)


def deduplicate_summary(summary_csv: Path) -> int:
    """Atomically keep the newest row per repository after resume/retry."""
    if not summary_csv.exists():
        return 0
    with _summary_lock:
        with summary_csv.open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        newest: dict[str, dict] = {}
        for row in rows:
            full_name = row.get("full_name", "")
            if full_name:
                newest[full_name] = row
        ordered = sorted(
            newest.values(),
            key=lambda row: (-int(row.get("stars") or 0), row.get("full_name", "").lower()),
        )
        tmp = summary_csv.with_suffix(summary_csv.suffix + ".tmp")
        with tmp.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=SUMMARY_FIELDS, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(ordered)
        tmp.replace(summary_csv)
    return len(rows) - len(ordered)


def build_validation_summary(
    summary_csv: Path,
    progress: dict,
    details_dir: Path,
    repos_dir: Path,
    selected_repositories: int,
    removed_duplicate_rows: int,
) -> dict:
    rows: list[dict] = []
    if summary_csv.exists():
        with summary_csv.open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
    status_counts: dict[str, int] = {}
    for row in rows:
        status = row.get("status", "")
        status_counts[status] = status_counts.get(status, 0) + 1
    clone_dirs = [
        str(path.relative_to(repos_dir))
        for path in repos_dir.glob("*/*")
        if path.is_dir()
    ] if repos_dir.exists() else []
    unique_repos = len({row.get("full_name", "") for row in rows if row.get("full_name")})
    hard_failures = status_counts.get("clone_failed", 0) + status_counts.get("clone_timeout", 0)
    hard_failures += sum(
        count for status, count in status_counts.items() if status.startswith("error:")
    )
    blocklist_violations = sorted(
        row.get("full_name", "")
        for row in rows
        if row.get("status") == "success" and is_blocklisted(row.get("full_name", ""))
    )
    observation_ends = sorted(
        {row.get("observation_end", "") for row in rows if row.get("observation_end")}
    )
    coverage_complete = unique_repos == selected_repositories
    return {
        "status": (
            "pass"
            if (
                not clone_dirs
                and not hard_failures
                and coverage_complete
                and not blocklist_violations
                and len(observation_ends) <= 1
            )
            else "needs_review"
        ),
        "selected_repositories": selected_repositories,
        "summary_rows": len(rows),
        "unique_repositories": unique_repos,
        "coverage_complete": coverage_complete,
        "removed_duplicate_summary_rows": removed_duplicate_rows,
        "status_counts": dict(sorted(status_counts.items())),
        "progress_counts": {bucket: len(progress[bucket]) for bucket in PROGRESS_BUCKETS},
        "detail_files": len(list(details_dir.glob("*.csv"))) if details_dir.exists() else 0,
        "remaining_clone_directories": clone_dirs,
        "blocklist_success_violations": blocklist_violations,
        "observation_ends": observation_ends,
        "ai_approved": sum(int(row.get("ai_commits") or 0) for row in rows),
        "ai_ambiguous": sum(int(row.get("ambiguous_commits") or 0) for row in rows),
        "unknown_ai_like": sum(int(row.get("unknown_ai_like_commits") or 0) for row in rows),
    }


def save_details(owner: str, repo: str, detected_commits: list[dict],
                 details_dir: Path) -> None:
    """Write the repository's inventory; a successful scan without detections gets a header-only file."""
    details_dir.mkdir(parents=True, exist_ok=True)
    full_name = f"{owner}/{repo}"
    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", full_name)
    suffix = hashlib.sha256(full_name.encode("utf-8")).hexdigest()[:10]
    out_path = details_dir / f"{safe_name}__{suffix}.csv"
    with _details_lock:
        with out_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=DETAIL_FIELDS, extrasaction="ignore")
            writer.writeheader()
            for row in detected_commits:
                writer.writerow(row)


def delete_repo(repos_dir: Path, owner: str, repo: str) -> None:
    repo_path = repos_dir / owner / repo
    if repo_path.exists():
        shutil.rmtree(repo_path, ignore_errors=True)
    owner_dir = repos_dir / owner
    try:
        if owner_dir.exists() and not any(owner_dir.iterdir()):
            owner_dir.rmdir()
    except OSError:
        pass


def cleanup_orphan_clones(repos_dir: Path, progress: dict) -> tuple[int, int]:
    """Sweep `repos/` and remove clones whose repo is logged as done.

    Safe by construction: only deletes dirs whose `<owner>/<repo>` appears in
    one of the progress buckets (completed / failed / skipped_*). A repo
    that is currently mid-clone or mid-analyze has not been marked yet, so
    its directory will be untouched.

    Returns (n_dirs_removed, n_bytes_freed).
    """
    if not repos_dir.exists():
        return 0, 0

    done: set[str] = set()
    for bucket in PROGRESS_BUCKETS:
        done.update(progress[bucket])

    removed = 0
    freed = 0
    for owner_dir in list(repos_dir.iterdir()):
        if not owner_dir.is_dir():
            continue
        for repo_dir in list(owner_dir.iterdir()):
            if not repo_dir.is_dir():
                continue
            full_name = f"{owner_dir.name}/{repo_dir.name}"
            if full_name not in done:
                continue  # might still be in flight — leave alone
            try:
                size = sum(p.stat().st_size for p in repo_dir.rglob("*")
                           if p.is_file())
            except OSError:
                size = 0
            shutil.rmtree(repo_dir, ignore_errors=True)
            if not repo_dir.exists():
                removed += 1
                freed += size
        try:
            if owner_dir.exists() and not any(owner_dir.iterdir()):
                owner_dir.rmdir()
        except OSError:
            pass
    return removed, freed


# Per-repo worker

def _base_skip_row(repo_info: dict, status: str, **extra) -> dict:
    base = {
        "owner": repo_info["owner"],
        "repo": repo_info["repo"],
        "full_name": repo_info["full_name"],
        "stars": repo_info["stars"],
        "status": status,
        "total_commits": 0,
        "java_commits": 0,
        "java_commits_pct": 0.0,
        "ai_commits": 0,
        "ambiguous_commits": 0,
        "unknown_ai_like_commits": 0,
        "ai_commits_pct": 0.0,
        "first_java_commit_date": None,
        "last_java_commit_date": None,
        "first_ai_commit_date": None,
        "ai_keywords_found": [],
        "java_commits_since_2022": 0,
        "observation_end": repo_info.get("observation_end", ""),
        "observed_head_sha": "",
        "pushed_at": repo_info.get("pushed_at", ""),
        "size_kb": repo_info.get("size_kb", 0),
        "clone_seconds": 0.0,
        "gitlog_seconds": 0.0,
        "free_disk_gb": None,
    }
    base.update(extra)
    return base


def process_repo(repo_info: dict, idx: int, total: int, ctx: dict) -> str:
    """Process one repo. Returns the bucket name it was assigned to."""
    global _total_approved, _total_ambiguous, _total_processed

    owner = repo_info["owner"]
    repo = repo_info["repo"]
    full_name = repo_info["full_name"]
    stars = repo_info["stars"]
    size_kb = repo_info["size_kb"]
    pushed_at = repo_info.get("pushed_at", "")

    progress = ctx["progress"]
    summary_csv = ctx["summary_csv"]
    details_dir = ctx["details_dir"]
    repos_dir = ctx["repos_dir"]
    progress_path = ctx["progress_path"]
    sidecars = ctx["sidecars"]

    def log(msg: str) -> None:
        with _print_lock:
            print(f"[{idx:5d}/{total:,}] {full_name} ({stars:,}★) | {msg}", flush=True)

    if _stop_event.is_set():
        log("NOT_RUN stop requested")
        return "not_run"

    # A. Pre-clone skip: blocklist
    if is_blocklisted(full_name):
        log("SKIP_BLOCKLISTED")
        append_summary(_base_skip_row(repo_info, "skipped_blocklisted"), summary_csv)
        append_skipped_sidecar(
            ctx["skipped_blocklisted_path"],
            {"full_name": full_name, "owner": owner, "repo": repo,
             "stars": stars, "size_kb": size_kb, "pushed_at": pushed_at,
             "skipped_at": utc_now().isoformat()},
            sidecars["skipped_blocklisted"],
        )
        mark_progress(progress, "skipped_blocklisted", full_name, progress_path)
        return "skipped_blocklisted"

    # B. Primary-pass deferral: GitHub-reported size > 2 GB
    # A dedicated --large-retry-only run lifts this metadata cap while keeping
    # the exact same full-history default-branch clone contract.
    if (
        size_kb > SIZE_SKIP_THRESHOLD_KB
        and not ctx.get("large_retry_only", False)
        and not ctx.get("recovery_mode", False)
    ):
        log(f"DEFER_LARGE size={size_kb:,} KB")
        append_summary(_base_skip_row(repo_info, "skipped_large"), summary_csv)
        append_skipped_sidecar(
            ctx["skipped_large_path"],
            {"full_name": full_name, "owner": owner, "repo": repo,
             "stars": stars, "size_kb": size_kb, "pushed_at": pushed_at,
             "skipped_at": utc_now().isoformat()},
            sidecars["skipped_large"],
        )
        mark_progress(progress, "skipped_large", full_name, progress_path)
        return "skipped_large"

    # C. Pre-clone skip: pushed_at < 2022-01-01
    if is_inactive_pre_cutoff(pushed_at):
        log(f"SKIP_INACTIVE pushed_at={pushed_at}")
        append_summary(_base_skip_row(repo_info, "skipped_inactive_pre2022"), summary_csv)
        append_skipped_sidecar(
            ctx["skipped_inactive_path"],
            {"full_name": full_name, "owner": owner, "repo": repo,
             "stars": stars, "size_kb": size_kb, "pushed_at": pushed_at,
             "skipped_at": utc_now().isoformat()},
            sidecars["skipped_inactive_pre2022"],
        )
        mark_progress(progress, "skipped_inactive_pre2022", full_name, progress_path)
        return "skipped_inactive_pre2022"

    # D. Clone
    repo_path = repos_dir / owner / repo
    free_gb = shutil.disk_usage(repos_dir.parent if repos_dir.parent.exists() else SUBSYSTEM_ROOT).free / 1e9
    if free_gb < ctx["min_free_gb"]:
        _stop_event.set()
        log(f"PAUSE_LOW_DISK free={free_gb:.1f} GB")
        append_summary(
            _base_skip_row(repo_info, "paused_low_disk", free_disk_gb=free_gb),
            summary_csv,
        )
        mark_progress(progress, "failed", full_name, progress_path)
        return "failed"
    clone_timeout = ctx.get("clone_timeout", CLONE_TIMEOUT)
    log("Cloning full default-branch history...")
    has_existing_clone = (repo_path / ".git").exists()
    if has_existing_clone:
        clone_seconds = 0.0
        clone_ok = True
        clone_err = ""
    else:
        clone_ok, clone_err, clone_seconds = clone_repo(
            owner, repo, repo_path, timeout=clone_timeout)

    if not clone_ok:
        log(f"FAIL {clone_err}")
        row = _base_skip_row(repo_info,
                             "clone_timeout" if "timeout" in clone_err else "clone_failed",
                             clone_seconds=clone_seconds)
        append_summary(row, summary_csv)
        delete_repo(repos_dir, owner, repo)
        mark_progress(progress, "failed", full_name, progress_path)
        return "failed"

    # E. Post-clone metrics
    observation_end = ctx["observation_end"]
    rev_list_timeout = ctx["rev_list_timeout"]
    try:
        frozen_head_sha = resolve_frozen_head(
            repo_path, (ctx.get("frozen_heads") or {}).get(full_name.casefold()), rev_list_timeout
        )
    except (ValueError, subprocess.TimeoutExpired) as exc:
        log(f"FAIL frozen head: {exc}")
        append_summary(_base_skip_row(repo_info, f"error: frozen head ({str(exc)[:60]})",
                                      clone_seconds=clone_seconds), summary_csv)
        delete_repo(repos_dir, owner, repo)
        mark_progress(progress, "failed", full_name, progress_path)
        return "failed"
    observed_head_sha = resolve_observed_head(
        repo_path, observation_end, rev_list_timeout, frozen_head_sha
    )
    total_commits = count_total_commits(
        repo_path, observation_end, rev_list_timeout, frozen_head_sha
    )
    java_since_cutoff = count_java_since_cutoff(
        repo_path, observation_end, rev_list_timeout, frozen_head_sha
    )

    java_commit_cap = ctx.get("java_commit_cap", DEFAULT_JAVA_COMMIT_CAP)
    if java_commit_cap and java_since_cutoff > java_commit_cap:
        log(f"SKIP too many java-since-2022 commits ({java_since_cutoff:,})")
        row = _base_skip_row(
            repo_info, "skipped_too_many_commits",
            total_commits=total_commits,
            java_commits_since_2022=java_since_cutoff,
            observed_head_sha=observed_head_sha,
            clone_seconds=clone_seconds,
        )
        append_summary(row, summary_csv)
        append_skipped_sidecar(
            ctx["skipped_too_many_path"],
            {"full_name": full_name, "owner": owner, "repo": repo,
             "stars": stars, "java_commits_since_2022": java_since_cutoff,
             "total_commits": total_commits,
             "skipped_at": utc_now().isoformat()},
            sidecars["skipped_too_many_commits"],
        )
        delete_repo(repos_dir, owner, repo)
        mark_progress(progress, "skipped_too_many_commits", full_name, progress_path)
        return "skipped_too_many_commits"

    # F. Analyze
    log(f"Analyzing (total={total_commits:,}, java≥2022={java_since_cutoff:,})...")
    try:
        summary, detected, gitlog_seconds = analyze_repo(
            owner,
            repo,
            repo_path,
            total_commits,
            java_since_cutoff,
            observation_end,
            ctx["git_log_timeout"],
            frozen_head_sha,
            (ctx.get("declared_trailers") or {}).get(full_name.casefold(), frozenset()),
        )
    except Exception as exc:                     # noqa: BLE001
        log(f"FAIL analysis: {exc}")
        row = _base_skip_row(
            repo_info, f"error: {str(exc)[:100]}",
            total_commits=total_commits,
            java_commits_since_2022=java_since_cutoff,
            observed_head_sha=observed_head_sha,
            clone_seconds=clone_seconds,
        )
        append_summary(row, summary_csv)
        delete_repo(repos_dir, owner, repo)
        mark_progress(progress, "failed", full_name, progress_path)
        return "failed"

    summary["stars"] = stars
    summary["pushed_at"] = pushed_at
    summary["size_kb"] = size_kb
    summary["clone_seconds"] = clone_seconds
    summary["gitlog_seconds"] = gitlog_seconds
    summary["observed_head_sha"] = observed_head_sha
    summary["frozen_head_sha"] = frozen_head_sha

    # Every successfully scanned repository has an inventory, possibly empty: a repository can enter the
    # cohort through the PR channel alone, and a missing inventory must keep meaning a wiring error.
    if detected or summary["status"] == "success":
        save_details(owner, repo, detected, details_dir)
    append_summary(summary, summary_csv)

    if summary["status"] == "success":
        with _counter_lock:
            _total_approved += summary["ai_commits"]
            _total_ambiguous += summary["ambiguous_commits"]
            _total_processed += 1
        log(
            f"OK java={summary['java_commits']:,} "
            f"ai={summary['ai_commits']}/{summary['ambiguous_commits']}"
        )
        delete_repo(repos_dir, owner, repo)
        mark_progress(progress, "completed", full_name, progress_path)
        return "completed"

    log(f"FAIL {summary['status']}")
    delete_repo(repos_dir, owner, repo)
    mark_progress(progress, "failed", full_name, progress_path)
    return "failed"


# Main

def main() -> int:
    global _start_time

    parser = argparse.ArgumentParser(
        description="Repository AI-attribution scan.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--repo-csv", required=True, type=Path,
                        help="Path to a repository metadata CSV.")
    parser.add_argument("--run-id", required=True,
                        help="Stable run identifier used for output and resume paths.")
    parser.add_argument(
        "--observation-end",
        required=True,
        type=parse_observation_end,
        metavar="YYYY-MM-DD",
        help=("Inclusive common history cutoff. Commits after this date are "
              "neither counted nor scanned."),
    )
    parser.add_argument("--mode", required=True, choices=["smoke", "final"],
                        help="smoke requires --limit 10; final forbids a limit.")
    parser.add_argument("--workers", type=int, default=DEFAULT_WORKERS,
                        help=f"Parallel ThreadPoolExecutor workers (default: {DEFAULT_WORKERS}).")
    parser.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE,
                        help=f"Logical repository batch size (default: {DEFAULT_BATCH_SIZE}).")
    parser.add_argument("--min-free-gb", type=float, default=DEFAULT_MIN_FREE_GB,
                        help=f"Pause before cloning below this free-space floor (default: {DEFAULT_MIN_FREE_GB}).")
    parser.add_argument("--limit", type=int, default=0,
                        help="Process only the first N repos (0 = all). Useful for trial scans.")
    parser.add_argument("--dry-run", action="store_true",
                        help="Print the first 50 planned actions without cloning anything.")
    parser.add_argument("--repos-dir", type=Path, default=None,
                        help="Transient clone directory (default: work/repos/<run-id>).")
    parser.add_argument("--results-dir", type=Path, default=None,
                        help="Run output directory (default: outputs/runs/<run-id>).")
    parser.add_argument("--progress-file", type=Path, default=None,
                        help="Resume JSON (default: <results-dir>/progress.json).")
    parser.add_argument("--large-retry-only", action="store_true",
                        help=("Select only repositories above the 2 GB GitHub metadata "
                              "threshold and retain full default-branch history. Requires "
                              "--mode final, --workers 1, and --clone-timeout >= 1200."))
    parser.add_argument(
        "--recovery-repos-file",
        type=Path,
        help=("Explicit owner/repo manifest for a controlled one-worker recovery pass. "
              "It bypasses the 2 GB metadata deferral and uses long timeouts; it is the retry "
              "route for repositories that failed in the primary pass."),
    )
    parser.add_argument(
        "--java-commit-cap", type=int, default=DEFAULT_JAVA_COMMIT_CAP,
        help=("Operational cap on Java commits since 2022 (smoke runs only). The default 0 applies no "
              "cap: no repository is excluded for cost at detection."),
    )
    parser.add_argument(
        "--frozen-heads", type=Path, default=None,
        help=("CSV with full_name,frozen_head_sha recorded by an earlier run of the same census. "
              "Re-runs and later waves then read exactly those snapshots."),
    )
    parser.add_argument(
        "--declared-trailers", type=Path, default=None,
        help=("JSON {full_name: [trailer tokens]} of repository-declared alternative AI trailers "
              "(REDIRECT events of the configuration scan)."),
    )
    parser.add_argument("--clone-timeout", type=int, default=CLONE_TIMEOUT,
                        help=f"Per-repo clone timeout in seconds (default: {CLONE_TIMEOUT}).")
    parser.add_argument(
        "--git-log-timeout", type=int, default=GIT_LOG_TIMEOUT,
        help=f"Per-repo git-log timeout in seconds (default: {GIT_LOG_TIMEOUT}).",
    )
    parser.add_argument(
        "--rev-list-timeout", type=int, default=GIT_REVLIST_TIMEOUT,
        help=f"Per-command rev-list timeout in seconds (default: {GIT_REVLIST_TIMEOUT}).",
    )
    args = parser.parse_args()

    args.observation_end = args.observation_end.strftime("%Y-%m-%d")

    if args.mode == "smoke" and args.limit != 10:
        parser.error("smoke mode requires exactly --limit 10")
    if args.mode == "final" and args.limit != 0:
        parser.error("final mode requires --limit 0")
    if args.large_retry_only and args.mode != "final":
        parser.error("--large-retry-only requires --mode final")
    if args.large_retry_only and args.workers != 1:
        parser.error("--large-retry-only requires --workers 1")
    if args.large_retry_only and args.clone_timeout < 1200:
        parser.error("--large-retry-only requires --clone-timeout >= 1200")
    if args.large_retry_only and args.recovery_repos_file is not None:
        parser.error("--large-retry-only and --recovery-repos-file are mutually exclusive")
    if args.recovery_repos_file is not None and args.mode != "final":
        parser.error("--recovery-repos-file requires --mode final")
    if args.recovery_repos_file is not None and args.workers != 1:
        parser.error("--recovery-repos-file requires --workers 1")
    if args.recovery_repos_file is not None and args.clone_timeout < 1200:
        parser.error("--recovery-repos-file requires --clone-timeout >= 1200")
    if args.recovery_repos_file is not None and args.git_log_timeout < 1200:
        parser.error("--recovery-repos-file requires --git-log-timeout >= 1200")
    if args.recovery_repos_file is not None and args.rev_list_timeout < 1200:
        parser.error("--recovery-repos-file requires --rev-list-timeout >= 1200")
    if args.java_commit_cap < 0:
        parser.error("--java-commit-cap must be >= 0")
    if not 1 <= args.workers <= 4:
        parser.error("--workers must be between 1 and 4 on this local runner")
    if args.batch_size < args.workers or args.batch_size > 500:
        parser.error("--batch-size must be between --workers and 500")
    if args.min_free_gb < 5:
        parser.error("--min-free-gb must be at least 5")
    if min(args.clone_timeout, args.git_log_timeout, args.rev_list_timeout) < 1:
        parser.error("subprocess timeouts must be positive integers")

    args.repo_csv = args.repo_csv.resolve()
    try:
        frozen_heads = load_frozen_heads(args.frozen_heads) if args.frozen_heads else {}
        declared_trailers = load_declared_trailers(args.declared_trailers) if args.declared_trailers else {}
    except ValueError as exc:
        parser.error(str(exc))
    if args.recovery_repos_file is not None:
        args.recovery_repos_file = args.recovery_repos_file.resolve()
        if not args.recovery_repos_file.is_file():
            parser.error(
                f"recovery repository manifest not found: {args.recovery_repos_file}"
            )
    args.results_dir = (
        args.results_dir.resolve() if args.results_dir
        else (DEFAULT_RUNS_DIR / args.run_id).resolve()
    )
    args.repos_dir = (
        args.repos_dir.resolve() if args.repos_dir
        else (DEFAULT_WORK_ROOT / args.run_id).resolve()
    )
    args.progress_file = (
        args.progress_file.resolve() if args.progress_file
        else (args.results_dir / "progress.json").resolve()
    )
    _stop_event.clear()

    repos = load_repo_list(args.repo_csv)
    if args.large_retry_only:
        repos = [repo for repo in repos if repo["size_kb"] > SIZE_SKIP_THRESHOLD_KB]
    elif args.recovery_repos_file is not None:
        try:
            recovery_names = read_repository_names(args.recovery_repos_file)
        except ValueError as exc:
            parser.error(str(exc))
        available = {repo["full_name"].casefold(): repo for repo in repos}
        missing = [name for name in recovery_names if name.casefold() not in available]
        if missing:
            parser.error(
                "recovery repositories are absent from the source universe: "
                + ", ".join(missing[:10])
            )
        requested = {name.casefold() for name in recovery_names}
        repos = [repo for repo in repos if repo["full_name"].casefold() in requested]
    if args.limit > 0:
        repos = repos[:args.limit]
    for repo in repos:
        repo["observation_end"] = args.observation_end

    progress = load_progress(args.progress_file)
    already_done = set()
    for bucket in RESUME_DONE_BUCKETS:
        already_done.update(progress[bucket])
    remaining = [r for r in repos if r["full_name"] not in already_done]

    summary_csv = args.results_dir / "summary.csv"
    details_dir = args.results_dir / "details"
    manifest_path = args.results_dir / "manifest.json"
    validation_path = args.results_dir / "validation_summary.json"

    args.results_dir.mkdir(parents=True, exist_ok=True)
    removed_duplicates = deduplicate_summary(summary_csv)
    manifest = build_run_manifest(args, repos)
    if manifest_path.exists():
        existing_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        for key in (
            "run_id", "mode", "repo_csv_sha256", "detectors", "clone_mode",
            "repository_selection",
            "history_scope", "git_log_since", "ai_detection_start_date",
            "observation_end", "java_commit_cap_lifted", "safety_policy",
            "clone_timeout_seconds", "git_log_timeout_seconds",
            "git_revlist_timeout_seconds", "recovery_repos_file_sha256",
        ):
            if existing_manifest.get(key) != manifest.get(key):
                sys.exit(f"ERROR: resume manifest mismatch for {key}")
        manifest = existing_manifest
    manifest["status"] = "running"
    manifest["last_resumed_at"] = utc_now().isoformat()
    atomic_write_json(manifest_path, manifest)

    sidecar_paths = {
        "skipped_blocklisted": args.results_dir / "skipped_blocklisted.json",
        "skipped_large": args.results_dir / "skipped_large.json",
        "skipped_inactive_pre2022": args.results_dir / "skipped_inactive_pre2022.json",
        "skipped_too_many_commits": args.results_dir / "skipped_too_many_commits.json",
    }
    sidecars = {
        name: load_skipped_sidecar(path)
        for name, path in sidecar_paths.items()
    }

    print(f"\n{'=' * 70}")
    print("Repository AI-detection scan")
    print(f"{'=' * 70}")
    print(f"  Repo CSV:           {args.repo_csv}")
    print(f"  Total repos in CSV: {len(repos):,}")
    for bucket in PROGRESS_BUCKETS:
        print(f"  Already {bucket:<26}: {len(progress[bucket]):,}")
    print(f"  Remaining:          {len(remaining):,}")
    print(f"  Run ID / mode:      {args.run_id} / {args.mode}")
    print(f"  Workers:            {args.workers}")
    print(f"  Logical batch size: {args.batch_size}")
    print(f"  Free-space floor:   {args.min_free_gb:.1f} GB")
    print(f"  Repos dir:          {args.repos_dir}")
    print(f"  Results dir:        {args.results_dir}")
    print(f"  Progress file:      {args.progress_file}")
    print(f"  Java-commit cap:    {args.java_commit_cap or 'none'}")
    print(f"  Frozen heads given: {len(frozen_heads):,}")
    print(f"  Declared trailers:  {len(declared_trailers):,} repositories")
    print(f"  Plain-clone size defer: {SIZE_SKIP_THRESHOLD_KB:,} KB")
    print("  Repository selection: " + (
        "large metadata-size retry only"
        if args.large_retry_only else (
            "explicit controlled recovery manifest"
            if args.recovery_repos_file is not None
            else "full universe; >2 GB deferred"
        )
    ))
    print(f"  pushed_at cutoff:   {PUSHED_AT_CUTOFF}")
    print(f"  git log --since:    {GIT_LOG_SINCE} (--full-history)")
    print(f"  observation end:    {args.observation_end} (inclusive)")
    print(f"  CLONE_TIMEOUT:      {args.clone_timeout}s"
          + (f"  (default {CLONE_TIMEOUT})" if args.clone_timeout != CLONE_TIMEOUT else ""))
    print(f"  GIT_LOG_TIMEOUT:    {args.git_log_timeout}s")
    print(f"  REV_LIST_TIMEOUT:   {args.rev_list_timeout}s")
    print("  Clone mode:         default-branch full history, blobless, no checkout")
    blocked_in_selection = sorted(
        repo["full_name"] for repo in repos if is_blocklisted(repo["full_name"])
    )
    print(f"  Safety-blocklisted: {len(blocked_in_selection)}")
    for blocked_name in blocked_in_selection:
        print(f"    SKIP_BLOCKLISTED: {blocked_name}")
    print()

    if args.dry_run:
        print("DRY RUN — first 50 planned actions:")
        for i, r in enumerate(remaining[:50]):
            tag = []
            if is_blocklisted(r["full_name"]):
                tag.append("SKIP_BLOCKLISTED")
            if (
                r["size_kb"] > SIZE_SKIP_THRESHOLD_KB
                and not args.large_retry_only
                and args.recovery_repos_file is None
            ):
                tag.append(f"DEFER_LARGE({r['size_kb']:,}kb)")
            if is_inactive_pre_cutoff(r["pushed_at"]):
                tag.append(f"SKIP_INACTIVE({r['pushed_at']})")
            if not tag:
                tag.append("CLONE")
            print(f"  [{i + 1:4d}] {r['full_name']:<55} stars={r['stars']:,} "
                  f"-> {','.join(tag)}")
        return 0

    args.repos_dir.mkdir(parents=True, exist_ok=True)
    details_dir.mkdir(parents=True, exist_ok=True)

    ctx = {
        "progress": progress,
        "progress_path": args.progress_file,
        "summary_csv": summary_csv,
        "details_dir": details_dir,
        "repos_dir": args.repos_dir,
        "skipped_blocklisted_path": sidecar_paths["skipped_blocklisted"],
        "skipped_large_path": sidecar_paths["skipped_large"],
        "skipped_inactive_path": sidecar_paths["skipped_inactive_pre2022"],
        "skipped_too_many_path": sidecar_paths["skipped_too_many_commits"],
        "sidecars": sidecars,
        "large_retry_only": args.large_retry_only,
        "recovery_mode": args.recovery_repos_file is not None,
        "java_commit_cap": args.java_commit_cap,
        "frozen_heads": frozen_heads,
        "declared_trailers": declared_trailers,
        "observation_end": args.observation_end,
        "clone_timeout": args.clone_timeout,
        "git_log_timeout": args.git_log_timeout,
        "rev_list_timeout": args.rev_list_timeout,
        "min_free_gb": args.min_free_gb,
    }

    _start_time = utc_now()
    total = len(remaining)

    done_count = 0
    try:
        for batch_start in range(0, total, args.batch_size):
            if _stop_event.is_set():
                break
            batch = remaining[batch_start: batch_start + args.batch_size]
            with ThreadPoolExecutor(max_workers=args.workers) as executor:
                futures = {
                    executor.submit(
                        process_repo, repo_info, batch_start + offset + 1, total, ctx
                    ): repo_info
                    for offset, repo_info in enumerate(batch)
                }
                for fut in as_completed(futures):
                    repo_info = futures[fut]
                    try:
                        bucket = fut.result()
                        if bucket != "not_run":
                            done_count += 1
                    except Exception as exc:                # noqa: BLE001
                        with _print_lock:
                            print(f"  [UNHANDLED] {repo_info['full_name']}: {exc}", flush=True)
                        mark_progress(progress, "failed", repo_info["full_name"], args.progress_file)
                        done_count += 1

            deduplicate_summary(summary_csv)
            n_dirs, n_bytes = cleanup_orphan_clones(args.repos_dir, progress)
            elapsed = (utc_now() - _start_time).total_seconds()
            rate = _total_processed / elapsed * 3600 if elapsed > 0 else 0.0
            with _print_lock:
                print(
                    f"\n  --- Batch complete: {done_count:,}/{total:,} | "
                    f"rate={rate:.0f} repos/hr | approved={_total_approved:,} | "
                    f"ambiguous={_total_ambiguous:,} | cleaned={n_dirs} "
                    f"({n_bytes / 1e9:.2f} GB) ---\n",
                    flush=True,
                )
    except KeyboardInterrupt:
        print("\nInterrupted — progress saved per-repo, safe to resume.", flush=True)

    # Final sweep — catches any leftover orphans from the very last batch.
    n_dirs, n_bytes = cleanup_orphan_clones(args.repos_dir, progress)
    if n_dirs:
        print(f"  [cleanup-final] removed {n_dirs} orphan clone(s), "
              f"freed {n_bytes / 1e9:.2f} GB", flush=True)

    removed_duplicates += deduplicate_summary(summary_csv)
    validation = build_validation_summary(
        summary_csv, progress, details_dir, args.repos_dir, len(repos), removed_duplicates,
    )
    atomic_write_json(validation_path, validation)
    manifest["finished_at"] = utc_now().isoformat()
    manifest["status"] = "interrupted_low_disk" if _stop_event.is_set() else "finished"
    manifest["validation_status"] = validation["status"]
    atomic_write_json(manifest_path, manifest)

    elapsed_total = (utc_now() - _start_time).total_seconds()
    print(f"\n{'=' * 70}")
    print("Repository scan finished")
    print(f"  Processed this run: {_total_processed:,}")
    for bucket in PROGRESS_BUCKETS:
        print(f"  All-time {bucket:<26}: {len(progress[bucket]):,}")
    print(f"  Approved (all):     {validation['ai_approved']:,}")
    print(f"  Ambiguous (all):    {validation['ai_ambiguous']:,}")
    print(f"  Wall-time:          {elapsed_total / 3600:.2f} h")
    print(f"  Summary CSV:        {summary_csv}")
    print(f"  Details dir:        {details_dir}")
    print(f"  Validation:         {validation_path} ({validation['status']})")
    print(f"{'=' * 70}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
