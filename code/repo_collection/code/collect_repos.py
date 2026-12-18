#!/usr/bin/env python3
"""Collect the GitHub repository census and resume interrupted partitions.

The primary query is intentionally frozen as ``language:Java stars:>=100``
with forks excluded. GitHub Search exposes at most 1,000 results per query, so
the collector partitions the inclusive star range and fails closed if a single
star bucket itself exceeds the API limit.

Every successful partition is appended to a durable JSONL file before it is
marked complete. Interrupted runs can therefore resume without
repeating completed partitions. No token value is written to an output.

GitHub Search matches on its index but returns the current star count, so a
repository indexed at the minimum can come back one star below it. Such rows
are not part of the census: they are left out of ``repositories.csv`` and
listed in the validation summary (``dropped_below_minimum_stars``).
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import random
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import requests
import yaml

EXTENSION_ROOT = Path(__file__).resolve().parents[2]
if str(EXTENSION_ROOT) not in sys.path:
    sys.path.insert(0, str(EXTENSION_ROOT))

from shared.recollection_policy import (  # noqa: E402
    BLOCKLISTED_REPOSITORIES,
    is_blocklisted,
)
from shared.github_api_policy import (  # noqa: E402
    classify_github_status,
    validate_github_tokens,
)


API_URL = "https://api.github.com/search/repositories"
API_VERSION = "2022-11-28"
DEFAULT_LANGUAGE = "Java"
DEFAULT_MIN_STARS = 100
PER_PAGE = 100
SEARCH_RESULT_LIMIT = 1000
MAX_RETRIES = 6

OUTPUT_FIELDS = [
    "repo_id", "node_id", "owner", "repo", "full_name", "stars", "forks",
    "language", "description", "created_at", "updated_at", "pushed_at",
    "size", "default_branch", "html_url", "clone_url", "ssh_url", "fork",
    "archived", "disabled", "open_issues", "watchers", "license",
    "collected_at",
]


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, indent=2, sort_keys=True), encoding="utf-8")
    tmp.replace(path)


def load_tokens(path: Path) -> list[str]:
    if not path.exists():
        raise FileNotFoundError(f"GitHub token file not found: {path}")
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    tokens = data.get("tokens", []) if isinstance(data, dict) else []
    tokens = [str(token).strip() for token in tokens if str(token).strip()]
    if not tokens:
        raise ValueError("Token YAML must contain a non-empty top-level 'tokens' list")
    return tokens


@dataclass(frozen=True, order=True)
class StarRange:
    low: int
    high: int

    @property
    def key(self) -> str:
        return f"{self.low}..{self.high}"

    def split(self) -> tuple["StarRange", "StarRange"]:
        if self.low >= self.high:
            raise ValueError(f"Cannot split saturated single-star range {self.key}")
        mid = (self.low + self.high) // 2
        return StarRange(self.low, mid), StarRange(mid + 1, self.high)


class GitHubSearchClient:
    def __init__(self, tokens: list[str], request_log: Path, max_wait_seconds: int = 120):
        self.tokens = tokens
        self.token_index = 0
        self.request_log = request_log
        self.max_wait_seconds = max_wait_seconds
        self.session = requests.Session()

    def _headers(self) -> dict[str, str]:
        return {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {self.tokens[self.token_index]}",
            "X-GitHub-Api-Version": API_VERSION,
            "User-Agent": "icse27-ai-commit-recollection",
        }

    def _log(self, entry: dict[str, Any]) -> None:
        self.request_log.parent.mkdir(parents=True, exist_ok=True)
        with self.request_log.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, sort_keys=True) + "\n")

    def _disable_current_token(self) -> None:
        """Remove a token rejected with 401 without exposing its value."""

        disabled_slot = self.token_index + 1
        self.tokens.pop(self.token_index)
        if not self.tokens:
            raise RuntimeError(
                f"invalid_credentials: GitHub rejected token slot {disabled_slot}; "
                "no usable tokens remain"
            )
        self.token_index %= len(self.tokens)

    def search(self, query: str, page: int = 1) -> dict[str, Any]:
        last_error = ""
        for attempt in range(1, MAX_RETRIES + 1):
            started = time.monotonic()
            response: requests.Response | None = None
            try:
                response = self.session.get(
                    API_URL,
                    headers=self._headers(),
                    params={
                        "q": query,
                        "sort": "stars",
                        "order": "desc",
                        "per_page": PER_PAGE,
                        "page": page,
                    },
                    timeout=(10, 60),
                )
                elapsed = round(time.monotonic() - started, 3)
                remaining = response.headers.get("X-RateLimit-Remaining", "")
                reset = response.headers.get("X-RateLimit-Reset", "")
                self._log({
                    "at": utc_now(), "query": query, "page": page,
                    "attempt": attempt, "status": response.status_code,
                    "elapsed_seconds": elapsed, "rate_remaining": remaining,
                    "rate_reset": reset,
                })

                classification = classify_github_status(response.status_code)
                if classification == "success":
                    payload = response.json()
                    if payload.get("incomplete_results"):
                        last_error = "GitHub returned incomplete_results=true"
                    else:
                        return payload
                elif classification == "invalid_credentials":
                    last_error = "invalid_credentials"
                    self._disable_current_token()
                    continue
                elif classification == "rate_limited":
                    last_error = f"rate_limited ({response.status_code})"
                    self.token_index = (self.token_index + 1) % len(self.tokens)
                    if len(self.tokens) == 1 and reset.isdigit():
                        wait = max(1, int(reset) - int(time.time()) + 2)
                        if wait > self.max_wait_seconds:
                            raise RuntimeError(
                                f"Search rate limit requires waiting {wait}s; "
                                f"configured maximum is {self.max_wait_seconds}s"
                            )
                        time.sleep(wait)
                        continue
                elif classification == "transient":
                    last_error = f"transient GitHub API {response.status_code}"
                else:
                    last_error = (
                        f"{classification}: GitHub API {response.status_code}: "
                        f"{response.text[:300]}"
                    )
                    raise RuntimeError(last_error)
            except (requests.Timeout, requests.ConnectionError) as exc:
                last_error = f"{type(exc).__name__}: {exc}"

            if attempt < MAX_RETRIES:
                time.sleep(min(30.0, (2 ** (attempt - 1)) + random.random()))

        raise RuntimeError(f"GitHub Search failed after {MAX_RETRIES} attempts: {last_error}")


def build_query(language: str, star_range: StarRange) -> str:
    return f"language:{language} stars:{star_range.low}..{star_range.high} fork:false"


def normalize_repo(repo: dict[str, Any], collected_at: str) -> dict[str, Any]:
    owner = repo.get("owner") or {}
    license_data = repo.get("license") or {}
    return {
        "repo_id": repo.get("id", ""),
        "node_id": repo.get("node_id", ""),
        "owner": owner.get("login", ""),
        "repo": repo.get("name", ""),
        "full_name": repo.get("full_name", ""),
        "stars": repo.get("stargazers_count", 0),
        "forks": repo.get("forks_count", 0),
        "language": repo.get("language") or "",
        "description": repo.get("description") or "",
        "created_at": repo.get("created_at") or "",
        "updated_at": repo.get("updated_at") or "",
        "pushed_at": repo.get("pushed_at") or "",
        "size": repo.get("size", 0),
        "default_branch": repo.get("default_branch") or "",
        "html_url": repo.get("html_url") or "",
        "clone_url": repo.get("clone_url") or "",
        "ssh_url": repo.get("ssh_url") or "",
        "fork": bool(repo.get("fork", False)),
        "archived": bool(repo.get("archived", False)),
        "disabled": bool(repo.get("disabled", False)),
        "open_issues": repo.get("open_issues_count", 0),
        "watchers": repo.get("watchers_count", 0),
        "license": license_data.get("spdx_id") or license_data.get("name") or "",
        "collected_at": collected_at,
    }


def append_partition(path: Path, star_range: StarRange, rows: Iterable[dict[str, Any]]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with path.open("a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps({"partition": star_range.key, "repo": row}, sort_keys=True) + "\n")
            count += 1
        handle.flush()
        os.fsync(handle.fileno())
    return count


def load_partial(path: Path) -> dict[str, dict[str, Any]]:
    repos: dict[str, dict[str, Any]] = {}
    if not path.exists():
        return repos
    with path.open(encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)["repo"]
            except Exception as exc:
                raise ValueError(f"Malformed partial JSONL at line {line_no}: {exc}") from exc
            identity = str(row.get("repo_id") or row.get("full_name") or "").lower()
            if identity:
                repos[identity] = row
    return repos


def run_relative_path(path: Path, run_dir: Path) -> str:
    """Return a portable manifest path rooted at the run directory."""
    try:
        return path.resolve().relative_to(run_dir.resolve()).as_posix()
    except ValueError as exc:
        raise ValueError(f"Manifest output is outside run directory: {path}") from exc


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=OUTPUT_FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    tmp.replace(path)


def discover_max_stars(client: GitHubSearchClient, language: str, min_stars: int) -> tuple[int, int]:
    query = f"language:{language} stars:>={min_stars} fork:false"
    payload = client.search(query, page=1)
    items = payload.get("items", [])
    if not items:
        raise RuntimeError(f"No repositories match {query}")
    return int(items[0]["stargazers_count"]), int(payload.get("total_count", 0))


def collect(args: argparse.Namespace) -> dict[str, Any]:
    args.run_dir.mkdir(parents=True, exist_ok=True)
    partial_path = args.run_dir / "repositories.partial.jsonl"
    progress_path = args.run_dir / "partition_progress.json"
    request_log = args.run_dir / "request_log.jsonl"
    output_csv = args.run_dir / "repositories.csv"
    manifest_path = args.run_dir / "query_manifest.json"
    validation_path = args.run_dir / "validation_summary.json"
    token_preflight_path = args.run_dir / "token_preflight.json"

    configured_tokens = load_tokens(args.tokens_file)
    token_validation = validate_github_tokens(configured_tokens)
    token_report = token_validation.safe_report()
    atomic_json(token_preflight_path, token_report)
    if token_validation.unverified_slots:
        raise RuntimeError(
            "GitHub token preflight could not verify slot(s): "
            + ", ".join(map(str, token_validation.unverified_slots))
        )
    tokens = list(token_validation.usable_tokens)
    if not tokens:
        raise RuntimeError("GitHub token preflight found no usable credentials")
    client = GitHubSearchClient(tokens, request_log, args.max_rate_wait)
    collected_at = utc_now()

    # A limited collection is a smoke path, not a prematurely stopped star
    # partition walk. Fetch directly from the globally star-sorted query so the
    # sample is deterministic and consists of the current top-N repositories.
    if args.max_repos:
        if any(path.exists() for path in (progress_path, output_csv, manifest_path)):
            raise ValueError(
                "limited smoke run directory already contains state; use a new run directory"
            )
        if args.max_repos > SEARCH_RESULT_LIMIT:
            raise ValueError(f"--max-repos cannot exceed {SEARCH_RESULT_LIMIT}")
        query = f"language:{args.language} stars:>={args.min_stars} fork:false"
        first = client.search(query, page=1)
        raw_items = list(first.get("items", []))
        pages_needed = (args.max_repos + PER_PAGE - 1) // PER_PAGE
        for page in range(2, pages_needed + 1):
            raw_items.extend(client.search(query, page=page).get("items", []))
        rows = [normalize_repo(repo, collected_at) for repo in raw_items[: args.max_repos]]
        rows.sort(key=lambda row: (-int(row["stars"]), row["full_name"].lower()))
        write_csv(output_csv, rows)
        progress = {
            "schema_version": 1,
            "mode": "limited_smoke",
            "requested_repositories": args.max_repos,
            "created_at": collected_at,
            "completed": len(rows),
        }
        atomic_json(progress_path, progress)
        validation = {
            "status": "pass" if len(rows) == args.max_repos else "fail",
            "unique_repositories": len(rows),
            "unique_repo_ids": len({str(row["repo_id"]) for row in rows}),
            "unique_full_names": len({row["full_name"].lower() for row in rows}),
            "minimum_observed_stars": min((int(row["stars"]) for row in rows), default=None),
            "fork_rows": sum(bool(row["fork"]) for row in rows),
            "full_collection_complete": False,
            "initial_api_total_count": int(first.get("total_count", 0)),
            "remaining_partitions": None,
            "blocklisted_repositories": sorted(
                row["full_name"] for row in rows if is_blocklisted(row["full_name"])
            ),
        }
        if validation["unique_repo_ids"] != len(rows) or validation["fork_rows"]:
            validation["status"] = "fail"
        atomic_json(validation_path, validation)
        atomic_json(manifest_path, {
            "created_at": collected_at,
            "finished_at": utc_now(),
            "mode": "limited_smoke",
            "api_url": API_URL,
            "api_version": API_VERSION,
            "query_contract": query,
            "sort": "stars desc",
            "max_repos": args.max_repos,
            "full_collection_complete": False,
            "safety_policy": {
                "blocklist": list(BLOCKLISTED_REPOSITORIES),
                "collection_behavior": "metadata retained; downstream processing forbidden",
            },
            "token_preflight": run_relative_path(token_preflight_path, args.run_dir),
            "configured_token_count": len(configured_tokens),
            "usable_token_count": len(tokens),
        })
        return validation

    if progress_path.exists():
        progress = json.loads(progress_path.read_text(encoding="utf-8"))
        if progress.get("schema_version") != 2:
            raise ValueError("resume progress schema is not compatible with this collector")
        if progress.get("language") != args.language:
            raise ValueError("resume refused: language differs from the frozen run")
        if int(progress.get("min_stars", -1)) != args.min_stars:
            raise ValueError("resume refused: minimum stars differs from the frozen run")
        max_stars = int(progress["max_stars"])
        total_reported = int(progress["initial_total_count"])
    else:
        max_stars, total_reported = discover_max_stars(client, args.language, args.min_stars)
        progress = {
            "schema_version": 2,
            "language": args.language,
            "min_stars": args.min_stars,
            "max_stars": max_stars,
            "initial_total_count": total_reported,
            "pending": [[args.min_stars, max_stars]],
            "completed": [],
            "created_at": collected_at,
        }
        atomic_json(progress_path, progress)

    while progress["pending"]:
        low, high = progress["pending"].pop(0)
        current = StarRange(int(low), int(high))
        query = build_query(args.language, current)
        first = client.search(query, page=1)
        total = int(first.get("total_count", 0))

        if total > SEARCH_RESULT_LIMIT:
            if current.low == current.high:
                progress["pending"].insert(0, [current.low, current.high])
                atomic_json(progress_path, progress)
                raise RuntimeError(
                    f"Saturated star bucket {current.key} contains {total} repositories; "
                    "add a secondary partition before continuing"
                )
            lower, upper = current.split()
            progress["pending"] = [[lower.low, lower.high], [upper.low, upper.high]] + progress["pending"]
            atomic_json(progress_path, progress)
            continue

        raw_items = list(first.get("items", []))
        pages = (total + PER_PAGE - 1) // PER_PAGE
        for page in range(2, pages + 1):
            raw_items.extend(client.search(query, page=page).get("items", []))

        if len(raw_items) != total:
            raise RuntimeError(
                f"Partition {current.key} reported {total} rows but returned {len(raw_items)}"
            )
        normalized = [normalize_repo(repo, collected_at) for repo in raw_items]
        append_partition(partial_path, current, normalized)
        progress["completed"].append({"range": [current.low, current.high], "rows": len(normalized)})
        atomic_json(progress_path, progress)

    repos = load_partial(partial_path)
    rows, dropped = split_by_stars(
        sorted(repos.values(), key=lambda row: (-int(row["stars"]), row["full_name"].lower())), args.min_stars)
    write_csv(output_csv, rows)

    full_complete = not progress["pending"]
    validation = {
        "status": "pass" if rows else "fail",
        "unique_repositories": len(rows),
        "unique_repo_ids": len({str(row["repo_id"]) for row in rows}),
        "unique_full_names": len({row["full_name"].lower() for row in rows}),
        "minimum_observed_stars": min((int(row["stars"]) for row in rows), default=None),
        "fork_rows": sum(bool(row["fork"]) for row in rows),
        "full_collection_complete": full_complete,
        "initial_api_total_count": total_reported,
        "remaining_partitions": len(progress["pending"]),
        "blocklisted_repositories": sorted(
            row["full_name"] for row in rows if is_blocklisted(row["full_name"])
        ),
    }
    below_minimum = sum(int(row["stars"]) < args.min_stars for row in rows)
    validation["rows_below_minimum_stars"] = below_minimum
    validation["dropped_below_minimum_stars"] = [
        {"full_name": row["full_name"], "repo_id": row["repo_id"], "stars": int(row["stars"])} for row in dropped
    ]
    if (
        validation["unique_repo_ids"] != len(rows)
        or validation["fork_rows"]
        or below_minimum
    ):
        validation["status"] = "fail"
    atomic_json(validation_path, validation)
    atomic_json(manifest_path, {
        "created_at": progress["created_at"],
        "finished_at": utc_now(),
        "api_url": API_URL,
        "api_version": API_VERSION,
        "query_contract": f"language:{args.language} stars:>={args.min_stars} fork:false",
        "partition_dimension": "inclusive_star_range",
        "sort": "stars desc",
        "per_page": PER_PAGE,
        "search_result_limit": SEARCH_RESULT_LIMIT,
        "configured_token_count": len(configured_tokens),
        "usable_token_count": len(tokens),
        "max_repos": args.max_repos or None,
        "safety_policy": {
            "blocklist": list(BLOCKLISTED_REPOSITORIES),
            "matching": "case-insensitive",
            "collection_behavior": (
                "retain matching metadata for census completeness; forbid clone, "
                "AI scan, threshold selection, and cluster processing"
            ),
        },
        "outputs": {
            "repositories": run_relative_path(output_csv, args.run_dir),
            "progress": run_relative_path(progress_path, args.run_dir),
            "request_log": run_relative_path(request_log, args.run_dir),
            "token_preflight": run_relative_path(token_preflight_path, args.run_dir),
            "validation": run_relative_path(validation_path, args.run_dir),
        },
    })
    return validation


def split_by_stars(rows: list[dict], min_stars: int) -> tuple[list[dict], list[dict]]:
    """(rows at or above the minimum, rows that GitHub returned below it)."""
    kept = [row for row in rows if int(row["stars"]) >= min_stars]
    return kept, [row for row in rows if int(row["stars"]) < min_stars]


def parse_args() -> argparse.Namespace:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tokens-file", type=Path, required=True)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--language", default=DEFAULT_LANGUAGE)
    parser.add_argument("--min-stars", type=int, default=DEFAULT_MIN_STARS)
    parser.add_argument("--max-repos", type=int, default=0,
                        help="Smoke-only limit; a limited run is marked incomplete")
    parser.add_argument("--max-rate-wait", type=int, default=120,
                        help="Maximum seconds to wait for one search-rate reset")
    args = parser.parse_args()
    args.tokens_file = args.tokens_file.expanduser().resolve()
    args.run_dir = args.run_dir.expanduser().resolve()
    if args.min_stars < 0 or args.max_repos < 0:
        parser.error("star and repository limits must be non-negative")
    if root in args.run_dir.parents and "source_backup" in args.run_dir.parts:
        parser.error("refusing to write a run inside source_backup")
    return args


def main() -> int:
    try:
        validation = collect(parse_args())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(validation, indent=2, sort_keys=True))
    return 0 if validation["status"] == "pass" else 2


if __name__ == "__main__":
    raise SystemExit(main())
