"""Locates the fixing commit for each candidate bug issue.

For every candidate issue, tries four strategies in priority order:
    1. PR → Issue linkage (merged PR that explicitly closes the issue).
    2. Issue Timeline API (direct commits or cross-referenced commits).
    3. GitHub commit search (`#N` references with fix keywords nearby).
    4. Local `git log --grep` over the primary branch.

Each candidate commit is filtered by primary-branch reachability, file-extension
scope, revert detection, and conventional-commit non-bug prefixes. A commit that
predates the issue by more than one day is rejected.

Optionally excludes "test-only" fixes (commits that touch only test/doc/build
files) from the pySZZ-format output so SZZ blame does not start on test files. 
"""

import json
import os
import random
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone, timedelta
from typing import Dict, List, Optional, Tuple

import requests
from colorama import Fore, Style
from git import Repo

import fix_filters
from models import BugReport, FixingCommit
from utils import (
    ColoredLogger,
    TRANSIENT_NETWORK_ERRORS,
    TokenManager,
    safe_get_repo,
)


class FixingCommitCollector:
    """Look for a fixing commit linked to each candidate issue."""

    # The exclusion filters live in fix_filters.py (shared with the fix ladder).
    _CC_NEG_PREFIX_RE = fix_filters.CC_NEG_PREFIX_RE
    _TEST_ONLY_PATH_RE = fix_filters.TEST_ONLY_PATH_RE

    def __init__(self, github_token: Optional[str] = None,
                 repo_path: Optional[str] = None,
                 owner: str = "microsoft",
                 repo: str = "typespec",
                 file_extensions: Optional[List[str]] = None,
                 token_file: Optional[str] = None):
        """
        Args:
            github_token: Personal access token (ignored when a token pool is used).
            repo_path: Local clone path; enables git-log strategy and file-extension filtering.
            owner: Repository owner.
            repo: Repository name.
            file_extensions: Restrict accepted commits to those touching these extensions.
        """
        self.owner = owner
        self.repo = repo
        self.repo_full_name = f"{owner}/{repo}"
        self.file_extensions = file_extensions
        self.repo_path = repo_path

        # Same reason as in BugReportCollector: safe_get_repo() below is a live
        # API call, so the token pool must be configured before it, not
        # assigned by the caller afterwards.
        self.token_manager = TokenManager(token_file=token_file)
        self.github = self.token_manager.get_github_client()
        self.repository = safe_get_repo(self.github, self.repo_full_name)

        self.git_repo = None
        self.primary_branch_ref = None
        self._primary_branch_warning_emitted = False
        self._primary_branch_cache: Dict[str, bool] = {}
        self._commit_scope_cache: Dict[str, bool] = {}
        self._issue_cache: Dict[int, object] = {}
        self._pull_cache: Dict[int, object] = {}
        self._commit_cache: Dict[str, object] = {}
        self._timeline_cache: Dict[int, Optional[Dict]] = {}
        if repo_path and os.path.exists(repo_path):
            try:
                self.git_repo = Repo(repo_path)
                self.primary_branch_ref = self._resolve_primary_branch_ref()
            except Exception as e:
                print(f"Warning: Could not initialize git repo at {repo_path}: {e}")

        # Counts commits accepted because primary-branch reachability could not be checked.
        self._primary_branch_filter_disabled_count = 0

        # Optional NativeClosingLinks for this repository. When present it
        # only annotates `native_closing_link`; it does not change which commits
        # are discovered unless `native_link_discovery` is explicitly enabled.
        self.native_links = None
        self.native_link_discovery = False

    def _rotate_github_client(self):
        """Switch to the next token / authenticated client in the pool."""
        self.github = self.token_manager.get_github_client()
        self.repository = safe_get_repo(self.github, self.repo_full_name)

    def _make_worker_collector(self, explicit_tokens: Optional[List[str]] = None) -> "FixingCommitCollector":
        """Build an isolated collector for a parallel worker.

        Each worker gets its own GitHub client, git Repo handle and caches to
        avoid cross-thread contention.
        """
        worker = FixingCommitCollector(
            repo_path=self.repo_path,
            owner=self.owner,
            repo=self.repo,
            file_extensions=self.file_extensions,
            # Each worker constructs its own client and immediately calls
            # safe_get_repo(); without the pool here every worker spends one
            # anonymous request before it is ever authenticated.
            token_file=getattr(self.token_manager, "token_file", None),
        )
        worker.token_manager = TokenManager(token_file=self.token_manager.token_file, explicit_tokens=explicit_tokens)
        worker.github = worker.token_manager.get_github_client()
        worker.repository = safe_get_repo(worker.github, worker.repo_full_name)
        return worker

    def _rest_call_with_retry(self, fn, *args, max_retries: int = 5, context: str = "REST call"):
        """Wrap a get_issue / get_pull / get_commit call with rate-limit retry and token rotation."""
        attempts = 0
        while True:
            attempts += 1
            try:
                return fn(*args)
            except Exception as e:
                msg = str(e)
                is_rate_limit = ("403" in msg) or ("Forbidden" in msg) or ("rate limit" in msg.lower())
                if not is_rate_limit:
                    raise
                if attempts > max_retries:
                    ColoredLogger.warning(f"{context}: rate-limited after {max_retries} retries — giving up")
                    raise
                ColoredLogger.warning(f"{context}: REST 403 (attempt {attempts}/{max_retries}) — waiting for reset...")
                self.token_manager.wait_for_rate_limit_reset(self.github)
                self._rotate_github_client()
                self.repository = safe_get_repo(self.github, self.repo_full_name)
                time.sleep(random.uniform(1.0, 3.0))

    def _get_issue_cached(self, issue_number: int):
        if issue_number not in self._issue_cache:
            self._issue_cache[issue_number] = self._rest_call_with_retry(
                self.repository.get_issue, issue_number,
                context=f"get_issue #{issue_number}"
            )
        return self._issue_cache[issue_number]

    def _get_pull_cached(self, pr_number: int):
        if pr_number not in self._pull_cache:
            self._pull_cache[pr_number] = self._rest_call_with_retry(
                self.repository.get_pull, pr_number,
                context=f"get_pull #{pr_number}"
            )
        return self._pull_cache[pr_number]

    def _get_commit_cached(self, commit_sha: str):
        if commit_sha not in self._commit_cache:
            self._commit_cache[commit_sha] = self._rest_call_with_retry(
                self.repository.get_commit, commit_sha,
                context=f"get_commit {commit_sha[:8]}"
            )
        return self._commit_cache[commit_sha]

    @staticmethod
    def _issue_to_payload(issue) -> Dict:
        return {
            "issue_number": issue.number,
            "title": issue.title,
            "created_at": issue.created_at.isoformat(),
            "closed_at": issue.closed_at.isoformat() if issue.closed_at else "",
            "labels": [label.name for label in issue.labels],
            "html_url": issue.html_url,
            # Author and issue type, read from the listing's raw record (no extra request).
            "author_login": issue.user.login if issue.user else None,
            "issue_type": ((getattr(issue, "_rawData", None) or {}).get("type") or {}).get("name"),
        }

    @staticmethod
    def _parse_issue_datetime(issue_payload: Dict) -> datetime:
        issue_dt = datetime.fromisoformat(issue_payload["created_at"])
        if issue_dt.tzinfo is None:
            issue_dt = issue_dt.replace(tzinfo=timezone.utc)
        return issue_dt

    def _evaluate_issue_payload(self, issue_payload: Dict) -> Tuple[Optional[FixingCommit], Optional[BugReport]]:
        """Try to find a fixing commit for one issue payload. Returns (commit, bug) or (None, None)."""
        fixing_commit = self.find_fixing_commit(issue_payload["issue_number"], issue_payload["title"])

        if fixing_commit and fixing_commit.commit_date:
            if not self._is_valid_fix_date(fixing_commit.commit_date, self._parse_issue_datetime(issue_payload)):
                ColoredLogger.warning(
                    f"Rejected commit {fixing_commit.fix_commit_hash[:8]}: "
                    f"date ({fixing_commit.commit_date[:10]}) is before "
                    f"issue #{issue_payload['issue_number']} creation ({issue_payload['created_at'][:10]})"
                )
                fixing_commit = None

        if not fixing_commit:
            return None, None

        bug_report = BugReport(
            issue_number=issue_payload["issue_number"],
            title=issue_payload["title"],
            created_at=issue_payload["created_at"],
            closed_at=issue_payload["closed_at"],
            labels=issue_payload["labels"],
            html_url=issue_payload["html_url"],
            author_login=issue_payload.get("author_login"),
            issue_type=issue_payload.get("issue_type"),
        )
        return fixing_commit, bug_report

    def _collect_fixing_commits_serial(self, candidate_issues: List, rotate_tokens_every: int = 5) -> Tuple[List[FixingCommit], List[BugReport]]:
        fixing_commits = []
        bug_reports = []

        for i, issue in enumerate(candidate_issues, 1):
            if i % rotate_tokens_every == 0:
                ColoredLogger.info(f"Rotating to next token (issue {i}/{len(candidate_issues)})")
                self.github = self.token_manager.get_github_client()
                self.repository = safe_get_repo(self.github, self.repo_full_name)

            ColoredLogger.progress(i, len(candidate_issues), f"issue #{issue.number}", show_percent=True)

            fixing_commit, bug_report = self._evaluate_issue_payload(self._issue_to_payload(issue))
            if fixing_commit and bug_report:
                fixing_commits.append(fixing_commit)
                bug_reports.append(bug_report)
                source_icon = {"pr": "🔗", "github_search": "🔍", "git_log": "📝", "timeline_commit": "⏱️"}.get(fixing_commit.source, "✓")
                pr_info = f" (PR #{fixing_commit.pr_number})" if fixing_commit.pr_number else ""
                label_info = f" [labels: {', '.join(bug_report.labels[:2])}]" if bug_report.labels else " [no labels]"
                print(f" {Fore.GREEN}{source_icon}{Style.RESET_ALL} Fix linked via {fixing_commit.source}: {Fore.CYAN}{fixing_commit.fix_commit_hash[:8]}{Style.RESET_ALL}{pr_info}{label_info}")
            else:
                print(f" {Fore.YELLOW}✗{Style.RESET_ALL} No fixing commit found (not a bug)")

        return fixing_commits, bug_reports

    def _collect_fixing_commits_parallel(self, candidate_issues: List, issue_workers: int) -> Tuple[List[FixingCommit], List[BugReport]]:
        issue_payloads = [self._issue_to_payload(issue) for issue in candidate_issues]
        worker_count = min(issue_workers, len(issue_payloads))
        token_shards = self.token_manager.build_token_shards(worker_count)
        shards = [issue_payloads[i::worker_count] for i in range(worker_count)]

        ColoredLogger.info(f"Parallel fixing-commit discovery enabled: {worker_count} worker(s)")
        for idx, shard in enumerate(shards, start=1):
            ColoredLogger.info(f"  worker {idx}: {len(shard)} issues | tokens={len(token_shards[idx - 1])}")

        fixing_commits: List[FixingCommit] = []
        bug_reports: List[BugReport] = []

        def run_shard(worker_index: int, shard_payloads: List[Dict], shard_tokens: List[str]):
            worker_collector = self._make_worker_collector(explicit_tokens=shard_tokens)
            shard_fixing = []
            shard_bugs = []
            for payload in shard_payloads:
                fixing_commit, bug_report = worker_collector._evaluate_issue_payload(payload)
                if fixing_commit and bug_report:
                    shard_fixing.append(fixing_commit)
                    shard_bugs.append(bug_report)
            return worker_index, shard_fixing, shard_bugs

        with ThreadPoolExecutor(max_workers=worker_count) as executor:
            futures = [
                executor.submit(run_shard, idx + 1, shard, token_shards[idx])
                for idx, shard in enumerate(shards)
                if shard
            ]
            for future in as_completed(futures):
                worker_index, shard_fixing, shard_bugs = future.result()
                ColoredLogger.info(
                    f"worker {worker_index} completed: "
                    f"{len(shard_fixing)} fixing commits / {len(shard_bugs)} linked reports"
                )
                fixing_commits.extend(shard_fixing)
                bug_reports.extend(shard_bugs)

        fixing_commits.sort(key=lambda item: (item.issue_number, item.fix_commit_hash))
        bug_reports.sort(key=lambda item: item.issue_number)
        return fixing_commits, bug_reports

    def _search_issues_with_retry(self, query: str, per_page: Optional[int] = None,
                                  context: str = "GitHub issue search",
                                  max_total_seconds: float = 600.0):
        """Retry transient search failures and raise TimeoutError when the time budget expires."""
        start = time.time()
        net_attempts = 0
        net_max_attempts = 4
        rate_attempts = 0
        rate_max_attempts = 6
        transient_signatures = (
            "SSL", "EOF occurred", "Connection reset", "ConnectionError",
            "Connection aborted", "Read timed out", "timeout",
            "Max retries exceeded", "BadStatusLine", "RemoteDisconnected",
        )
        while True:
            elapsed = time.time() - start
            if elapsed >= max_total_seconds:
                msg = (f"{context}: total-time budget {max_total_seconds:.0f}s exhausted "
                       f"after {elapsed:.0f}s — abandoning search")
                ColoredLogger.warning(msg)
                raise TimeoutError(msg)

            self._rotate_github_client()
            self.token_manager.wait_for_search_rate_limit(self.github, min_remaining=2)
            try:
                if per_page is None:
                    return self.github.search_issues(query)
                return self.github.search_issues(query, per_page=per_page)
            except TRANSIENT_NETWORK_ERRORS as e:
                err_str = str(e)
                if isinstance(e, OSError) and not any(s in err_str for s in transient_signatures):
                    raise
                net_attempts += 1
                if net_attempts >= net_max_attempts:
                    ColoredLogger.warning(
                        f"{context} hit transient network error {net_attempts} times "
                        f"({type(e).__name__}: {err_str[:120]}); giving up."
                    )
                    raise
                delay = min(5.0 * (2 ** (net_attempts - 1)), 180.0)
                ColoredLogger.warning(
                    f"{context} transient network error ({type(e).__name__}: {err_str[:120]}); "
                    f"retrying in {delay:.0f}s ({net_attempts}/{net_max_attempts})"
                )
                time.sleep(delay)
                continue
            except Exception as e:
                if '403' in str(e) or 'Forbidden' in str(e):
                    rate_attempts += 1
                    if rate_attempts >= rate_max_attempts:
                        msg = (f"{context}: hit rate-limit {rate_attempts} times "
                               f"in {elapsed:.0f}s — abandoning search")
                        ColoredLogger.warning(msg)
                        raise TimeoutError(msg) from e
                    ColoredLogger.warning(
                        f"{context} hit Search API rate limit "
                        f"({rate_attempts}/{rate_max_attempts}). Waiting for reset..."
                    )
                    self.token_manager.wait_for_rate_limit_reset(self.github)
                    time.sleep(random.uniform(1.0, 3.0))
                    continue
                raise

    def _search_commits_with_retry(self, query: str, context: str = "GitHub commit search",
                                   max_total_seconds: float = 600.0):
        """Run a Search API commits query, retrying on rate limits with bounded budget."""
        start = time.time()
        rate_attempts = 0
        rate_max_attempts = 6
        while True:
            elapsed = time.time() - start
            if elapsed >= max_total_seconds:
                msg = (f"{context}: total-time budget {max_total_seconds:.0f}s exhausted "
                       f"after {elapsed:.0f}s — abandoning search")
                ColoredLogger.warning(msg)
                raise TimeoutError(msg)

            self._rotate_github_client()
            self.token_manager.wait_for_search_rate_limit(self.github, min_remaining=2)
            try:
                return self.github.search_commits(query)
            except Exception as e:
                if '403' in str(e) or 'Forbidden' in str(e):
                    rate_attempts += 1
                    if rate_attempts >= rate_max_attempts:
                        msg = (f"{context}: hit rate-limit {rate_attempts} times "
                               f"in {elapsed:.0f}s — abandoning search")
                        ColoredLogger.warning(msg)
                        raise TimeoutError(msg) from e
                    ColoredLogger.warning(
                        f"{context} hit Search API rate limit "
                        f"({rate_attempts}/{rate_max_attempts}). Waiting for reset..."
                    )
                    self.token_manager.wait_for_rate_limit_reset(self.github)
                    time.sleep(random.uniform(1.0, 3.0))
                    continue
                raise

    @staticmethod
    def _message_explicitly_closes_issue(text: str, issue_number: int) -> bool:
        """Return True if `text` contains an explicit closing keyword for `issue_number`."""
        if not text:
            return False

        issue_ref = rf"#{issue_number}\b"
        patterns = [
            rf"\bfix(?:es|ed)?\s+{issue_ref}",
            rf"\bclose(?:s|d)?\s+{issue_ref}",
            rf"\bresolve(?:s|d)?\s+{issue_ref}",
        ]
        return any(re.search(pattern, text, re.IGNORECASE) for pattern in patterns)

    def _resolve_primary_branch_ref(self) -> Optional[str]:
        """Resolve the repo's primary branch ref.

        Prefers origin/HEAD so scope matches the repository's default branch;
        falls back to HEAD then common main/master refs.
        """
        if not self.git_repo:
            return None

        candidates = []
        try:
            origin_head = self.git_repo.git.symbolic_ref("refs/remotes/origin/HEAD").strip()
            if origin_head:
                candidates.append(origin_head)
        except Exception:
            pass

        candidates.extend([
            "HEAD",
            "refs/heads/main",
            "refs/heads/master",
            "refs/remotes/origin/main",
            "refs/remotes/origin/master",
            "main",
            "master",
        ])

        seen = set()
        for ref in candidates:
            if not ref or ref in seen:
                continue
            seen.add(ref)
            try:
                self.git_repo.git.rev_parse("--verify", ref)
                return ref
            except Exception:
                continue
        return None

    def _commit_is_on_primary_branch(self, commit_hash: str) -> bool:
        """True if the commit is reachable from the primary branch.

        Keeps STEP 1a aligned with extract_all_commits.py, which traverses only
        the repository's main branch.
        """
        if commit_hash in self._primary_branch_cache:
            return self._primary_branch_cache[commit_hash]

        if not self.git_repo:
            return True

        branch_ref = self.primary_branch_ref or self._resolve_primary_branch_ref()
        if not branch_ref:
            if not self._primary_branch_warning_emitted:
                ColoredLogger.warning(
                    "Could not determine the primary branch locally; "
                    "branch-scope filtering is disabled for fixing commits."
                )
                self._primary_branch_warning_emitted = True
            self._primary_branch_filter_disabled_count += 1
            return True

        try:
            result = subprocess.run(
                ["git", "merge-base", "--is-ancestor", commit_hash, branch_ref],
                cwd=self.git_repo.working_dir,
                capture_output=True,
                text=True,
                timeout=15
            )
            is_reachable = result.returncode == 0
            self._primary_branch_cache[commit_hash] = is_reachable
            return is_reachable
        except Exception as e:
            if not self._primary_branch_warning_emitted:
                ColoredLogger.warning(
                    f"Primary-branch reachability check failed ({e}); "
                    "branch-scope filtering is disabled for fixing commits."
                )
                self._primary_branch_warning_emitted = True
            self._primary_branch_filter_disabled_count += 1
            return True

    def commit_modifies_target_files(self, commit_hash: str) -> bool:
        """True if the commit is on the primary branch and touches a file matching `file_extensions`.

        With no file-extension filter, branch membership alone is sufficient.
        Conservative on errors: accepts the commit.
        """
        if commit_hash in self._commit_scope_cache:
            return self._commit_scope_cache[commit_hash]

        if self.git_repo and not self._commit_is_on_primary_branch(commit_hash):
            self._commit_scope_cache[commit_hash] = False
            return False

        if not self.file_extensions or not self.git_repo:
            self._commit_scope_cache[commit_hash] = True
            return True

        try:
            commit = self.git_repo.commit(commit_hash)

            if commit.parents:
                diffs = commit.parents[0].diff(commit)
            else:
                diffs = commit.diff(None)

            for diff in diffs:
                paths = [diff.a_path, diff.b_path]
                for path in paths:
                    if path and any(path.lower().endswith(ext.lower()) for ext in self.file_extensions):
                        self._commit_scope_cache[commit_hash] = True
                        return True

            self._commit_scope_cache[commit_hash] = False
            return False
        except Exception:
            self._commit_scope_cache[commit_hash] = True
            return True

    def _is_valid_fix_date(self, commit_date_str: str, issue_created_at) -> bool:
        """True if the commit date is no more than one day before the issue creation.

        The one-day tolerance accommodates bot-driven flows that merge a PR and
        create the linked issue seconds to minutes later. Commits more than a day
        earlier than the issue cannot be the fixing commit and are rejected.

        Permissive on parse errors (returns True to avoid accidental drops).
        """
        try:
            commit_dt = datetime.fromisoformat(commit_date_str.replace('Z', '+00:00'))
            if isinstance(issue_created_at, datetime):
                issue_dt = issue_created_at
            else:
                issue_dt = datetime.fromisoformat(str(issue_created_at))
            if commit_dt.tzinfo is None:
                commit_dt = commit_dt.replace(tzinfo=timezone.utc)
            if issue_dt.tzinfo is None:
                issue_dt = issue_dt.replace(tzinfo=timezone.utc)
            return commit_dt >= (issue_dt - timedelta(days=1))
        except Exception:
            return True

    def _is_revert_commit(self, message: str) -> bool:
        """True if the commit message is a git-generated revert (`Revert "..."`)."""
        return fix_filters.is_revert_message(message)

    def _is_non_bug_conventional_prefix(self, message: str) -> bool:
        """True if the message starts with a conventional-commit prefix that's never a bug fix."""
        return fix_filters.has_non_bug_prefix(message)

    def _commit_is_test_only_fix(self, commit_hash: str) -> bool:
        """True if every file the commit touches matches the test/doc/build path pattern."""
        if not self.git_repo:
            return False
        try:
            commit = self.git_repo.commit(commit_hash)
            diffs = commit.parents[0].diff(commit) if commit.parents else commit.diff(None)
            paths = []
            for diff in diffs:
                for p in (diff.a_path, diff.b_path):
                    if p:
                        paths.append(p)
            return fix_filters.is_test_only(paths)
        except Exception:
            return False

    def find_commits_by_git_log(self, issue_number: int) -> List[Dict]:
        """Local `git log --grep` for messages that reference `#issue_number`.

        Matches all GitHub closing keywords (fix/close/resolve and inflections),
        and bare `#N` if the same line carries a fix-related context keyword.
        Returns commits as `{sha, date, message}` dicts.
        """
        if not self.git_repo:
            return []

        commits = []
        repo_path = self.git_repo.working_dir

        pattern = rf"((fix(es|ed)?|close[sd]?|resolve[sd]?)\s*)?#{issue_number}\b"

        try:
            result = subprocess.run(
                ["git", "log", "--grep", pattern, "--format=%H|%aI|%s", "-E", "HEAD"],
                cwd=repo_path,
                capture_output=True,
                text=True,
                timeout=30
            )

            if result.returncode == 0 and result.stdout:
                for line in result.stdout.strip().split("\n"):
                    if line:
                        parts = line.split("|", 2)
                        if len(parts) == 3:
                            sha, date, message = parts
                            message_lower = message.lower()
                            issue_ref = f"#{issue_number}"

                            if issue_ref in message_lower:
                                has_explicit = any(p in message_lower for p in [
                                    f"fixes {issue_ref}", f"fixed {issue_ref}",
                                    f"closes {issue_ref}", f"closed {issue_ref}",
                                    f"resolves {issue_ref}", f"resolved {issue_ref}",
                                    f"fix {issue_ref}", f"close {issue_ref}", f"resolve {issue_ref}"
                                ])

                                lines = message_lower.split('\n')
                                context_keywords = [
                                    "fix", "fixes", "fixed", "fixing",
                                    "close", "closes", "closed", "closing",
                                    "resolve", "resolves", "resolved", "resolving",
                                    "bug", "bugs", "error", "errors", "issue"
                                ]
                                has_context = False
                                for msg_line in lines:
                                    if issue_ref in msg_line:
                                        if any(kw in msg_line for kw in context_keywords):
                                            has_context = True
                                            break

                                if has_explicit or has_context:
                                    commits.append({
                                        "sha": sha,
                                        "date": date,
                                        "message": message
                                    })
        except (subprocess.TimeoutExpired, subprocess.SubprocessError, Exception) as e:
            ColoredLogger.warning(f"Git log search failed for issue #{issue_number}: {e}")

        return commits

    def find_commits_by_github_search(self, issue_number: int) -> List[Dict]:
        """GitHub commit search for `#issue_number`, capped at 25 results.

        Accepts a result if its message explicitly closes the issue, or if the
        same line as `#N` carries a fix-related context keyword.
        """
        commits = []

        query = f'repo:{self.repo_full_name} type:commit "#{issue_number}"'

        try:
            search_results = self._search_commits_with_retry(
                query,
                context=f"commit search for issue #{issue_number}"
            )
            issue_ref = f"#{issue_number}"
            context_keywords = [
                "fix", "fixes", "fixed", "fixing",
                "close", "closes", "closed", "closing",
                "resolve", "resolves", "resolved", "resolving",
                "bug", "bugs", "error", "errors", "issue"
            ]

            for idx, commit in enumerate(search_results):
                if idx >= 25:
                    break

                message = commit.commit.message or ""
                if self._message_explicitly_closes_issue(message, issue_number):
                    commits.append({
                        "sha": commit.sha,
                        "date": commit.commit.author.date.isoformat(),
                        "message": message
                    })
                    continue

                lowered_message = message.lower()
                if issue_ref in lowered_message:
                    for line in lowered_message.split('\n'):
                        if issue_ref in line and any(keyword in line for keyword in context_keywords):
                            commits.append({
                                "sha": commit.sha,
                                "date": commit.commit.author.date.isoformat(),
                                "message": message
                            })
                            break

            time.sleep(0.25)

        except Exception as e:
            ColoredLogger.warning(f"GitHub search failed for issue #{issue_number}: {e}")

        return commits

    def find_commits_via_pr_linkage(self, issue_number: int, issue_title: str = None) -> Optional[Dict]:
        """Find the fixing commit via merged PRs that explicitly close the issue.

        Strategy 1: GitHub Search for `type:pr "#N" is:merged`, then verify the
        PR's title/body or merge-commit message explicitly closes the issue.
        Strategy 2: walk the issue's cross-referenced events and inspect each
        referenced PR.

        Returns the merge commit's `{sha, date, message, pr_number, pr_created_at, source}`
        or None.
        """
        try:
            search_query = f'repo:{self.repo_full_name} type:pr "#{issue_number}" is:merged'
            search_results = self._search_issues_with_retry(
                search_query,
                context=f"PR linkage search for issue #{issue_number}"
            )

            for idx, result in enumerate(search_results):
                if idx >= 25:
                    break
                if not result.pull_request:
                    continue
                try:
                    pr = self._get_pull_cached(result.number)
                    if not pr.merged:
                        continue

                    closing_text = "\n".join(filter(None, [
                        getattr(result, "title", None),
                        getattr(result, "body", None),
                        getattr(pr, "title", None),
                        getattr(pr, "body", None),
                    ]))

                    merge_sha = pr.merge_commit_sha
                    if not merge_sha:
                        continue

                    merge_commit = self._get_commit_cached(merge_sha)
                    merge_message = merge_commit.commit.message or ""

                    if not self._message_explicitly_closes_issue(closing_text, issue_number) and \
                       not self._message_explicitly_closes_issue(merge_message, issue_number):
                        continue

                    pr_created_at = pr.created_at.isoformat() if getattr(pr, "created_at", None) else None
                    return {
                        "sha": merge_sha,
                        "date": merge_commit.commit.author.date.isoformat(),
                        "message": merge_message,
                        "pr_number": pr.number,
                        "pr_created_at": pr_created_at,
                        "source": "pr"
                    }
                except Exception:
                    continue

            # Strategy 2: walk issue events for cross-referenced PRs.
            try:
                issue = self._get_issue_cached(issue_number)
                if issue:
                    events = issue.get_events()
                    for event in events:
                        if event.event == "cross-referenced":
                            try:
                                if hasattr(event, 'source') and hasattr(event.source, 'issue'):
                                    referenced_issue = event.source.issue
                                    if referenced_issue.pull_request:
                                        pr = self._get_pull_cached(referenced_issue.number)
                                        if pr.merged:
                                            pr_body = (pr.body or "").lower()
                                            pr_title = (pr.title or "").lower()
                                            if any(f"#{issue_number}" in text and any(word in text for word in ["fix", "fixed", "close", "closed", "resolve", "resolved"])
                                                   for text in [pr_body, pr_title]):
                                                merge_sha = pr.merge_commit_sha
                                                if merge_sha:
                                                    merge_commit = self._get_commit_cached(merge_sha)
                                                    pr_created_at = pr.created_at.isoformat() if getattr(pr, "created_at", None) else None
                                                    return {
                                                        "sha": merge_sha,
                                                        "date": merge_commit.commit.author.date.isoformat(),
                                                        "message": merge_commit.commit.message,
                                                        "pr_number": pr.number,
                                                        "pr_created_at": pr_created_at,
                                                        "source": "pr"
                                                    }
                            except:
                                continue
            except:
                pass

        except Exception as e:
            ColoredLogger.warning(f"PR linkage search failed for issue #{issue_number}: {e}")

        return None

    def _native_confirms(self, issue_number: int, commit_sha: Optional[str]) -> Optional[bool]:
        """Does GitHub's own closing reference confirm this link?

        None means "not established": either the closing references were not
        fetched for this repository, or their enumeration did not complete. Callers must not read
        None as a refutation.
        """
        if self.native_links is None:
            return None
        try:
            return self.native_links.confirms(issue_number, commit_sha)
        except Exception:
            return None

    def _candidate_is_pr(self, issue_number: int) -> Optional[bool]:
        """True when this candidate report is actually a pull request.

        Uses the cached issue payload, so it costs no extra API call. Returns
        None when the answer cannot be established; callers must not treat that
        as False.
        """
        try:
            issue = self._get_issue_cached(issue_number)
            if issue is None:
                return None
            return issue.pull_request is not None
        except Exception:
            return None

    @staticmethod
    def _normalise_subject(text: str, issue_number: int) -> str:
        """Normalise a commit subject or report title for circularity comparison."""
        if not text:
            return ""
        subject = text.strip().splitlines()[0]
        # Drop a trailing GitHub PR reference such as "(#123)".
        subject = re.sub(rf"\s*\(#\s*{issue_number}\s*\)\s*$", "", subject)
        subject = re.sub(r"\s+", " ", subject)
        return subject.strip().lower()

    def _is_self_referential_link(self, commit_message: str, issue_title: Optional[str],
                                  issue_number: int) -> bool:
        """Detect the circular PR-as-issue link.

        The contaminated pattern is: a pull request is admitted as a candidate
        bug report because of a keyword in its title, and the only thing linking
        it to a commit is the squash-merge commit whose subject is that same
        title with "(#N)" appended. Both "independent" pieces of evidence are
        then one string. This is only circular when the candidate really is a
        pull request; an issue with a coincidentally identical title is still
        an independently authored report.
        """
        if not issue_title or not commit_message:
            return False
        if self._candidate_is_pr(issue_number) is not True:
            return False
        return (
            self._normalise_subject(commit_message, issue_number)
            == self._normalise_subject(issue_title, issue_number)
        )

    def find_fixing_commit(self, issue_number: int, issue_title: str = None) -> Optional[FixingCommit]:
        """Find the fixing commit for an issue using prioritised strategies.

        Order: PR linkage → Timeline → GitHub commit search → local git log.
        Filters every candidate by file-extension scope, revert detection and
        conventional-commit non-bug prefixes.

        Returns the first matching FixingCommit or None.

        The returned record carries `link_evidence`, which grades the link
        and does not filter it. The grade changes neither which commit is
        returned nor its `source`.
        """
        # Priority 1: PR → Issue linkage. Most reliable: GitHub itself confirms
        # the PR closes the issue, and merge_commit_sha lives on the main branch.
        pr_result = self.find_commits_via_pr_linkage(issue_number, issue_title)
        if pr_result and self.commit_modifies_target_files(pr_result["sha"]):
            if not self._is_revert_commit(pr_result.get("message", "")) \
               and not self._is_non_bug_conventional_prefix(pr_result.get("message", "")):
                return FixingCommit(
                    repo_name=self.repo_full_name,
                    fix_commit_hash=pr_result["sha"],
                    issue_number=issue_number,
                    commit_date=pr_result["date"],
                    pr_number=pr_result.get("pr_number"),
                    pr_created_at=pr_result.get("pr_created_at"),
                    issue_title=issue_title,
                    source=pr_result.get("source", "pr"),
                    # GitHub itself confirms this PR closes the issue.
                    link_evidence="native_closing",
                    native_closing_link=self._native_confirms(issue_number, pr_result["sha"]),
                )

        # Priority 2: Timeline API. Catches direct commits that closed issues without PRs.
        timeline_result = self.find_commits_via_timeline(issue_number)
        if timeline_result and self.commit_modifies_target_files(timeline_result["sha"]):
            if not self._is_revert_commit(timeline_result.get("message", "")) \
               and not self._is_non_bug_conventional_prefix(timeline_result.get("message", "")):
                return FixingCommit(
                    repo_name=self.repo_full_name,
                    fix_commit_hash=timeline_result["sha"],
                    issue_number=issue_number,
                    commit_date=timeline_result["date"],
                    issue_title=issue_title,
                    source="timeline_commit",
                    # The issue timeline records a commit that closed the issue.
                    link_evidence="timeline",
                    native_closing_link=self._native_confirms(issue_number, timeline_result["sha"]),
                )

        # Priority 3: GitHub commit search. Medium reliability, subject to rate limits.
        github_commits = self.find_commits_by_github_search(issue_number)
        if github_commits:
            filtered = [
                c for c in github_commits
                if self.commit_modifies_target_files(c["sha"])
                and not self._is_revert_commit(c.get("message", ""))
                and not self._is_non_bug_conventional_prefix(c.get("message", ""))
            ]
            if filtered:
                filtered.sort(key=lambda x: x["date"], reverse=True)
                latest = filtered[0]
                return FixingCommit(
                    repo_name=self.repo_full_name,
                    fix_commit_hash=latest["sha"],
                    issue_number=issue_number,
                    commit_date=latest["date"],
                    issue_title=issue_title,
                    source="github_search",
                    # Text retrieval, not a link GitHub asserts.
                    link_evidence=(
                        "self_referential"
                        if self._is_self_referential_link(latest.get("message", ""), issue_title, issue_number)
                        else "retrieval"
                    ),
                    native_closing_link=self._native_confirms(issue_number, latest["sha"]),
                )

        # Finally, search the local log for the issue number. The same
        # number can appear in unrelated messages.
        git_commits = self.find_commits_by_git_log(issue_number)
        if git_commits:
            filtered = [
                c for c in git_commits
                if self.commit_modifies_target_files(c["sha"])
                and not self._is_revert_commit(c.get("message", ""))
                and not self._is_non_bug_conventional_prefix(c.get("message", ""))
            ]
            if filtered:
                filtered.sort(key=lambda x: x["date"], reverse=True)
                latest = filtered[0]
                return FixingCommit(
                    repo_name=self.repo_full_name,
                    fix_commit_hash=latest["sha"],
                    issue_number=issue_number,
                    commit_date=latest["date"],
                    issue_title=issue_title,
                    source="git_log",
                    # This is where the PR-as-issue circularity concentrates:
                    # 99.5% of the PR-only fixing labels in the submitted corpus
                    # were discovered here. Flag it instead of dropping it.
                    link_evidence=(
                        "self_referential"
                        if self._is_self_referential_link(latest.get("message", ""), issue_title, issue_number)
                        else "retrieval"
                    ),
                    native_closing_link=self._native_confirms(issue_number, latest["sha"]),
                )

        return None

    def find_commits_via_timeline(self, issue_number: int) -> Optional[Dict]:
        """Find a fixing commit via the Issue Timeline API.

        Calls the REST endpoint directly (PyGithub does not expose it), rotates
        the token before each attempt, and retries on 403 / transient network errors.
        Returns the first matching commit dict or None.
        """
        try:
            if issue_number in self._timeline_cache:
                return self._timeline_cache[issue_number]

            issue = self._get_issue_cached(issue_number)
            if not issue or not issue.closed_at:
                self._timeline_cache[issue_number] = None
                return None

            timeline_url = f"https://api.github.com/repos/{self.repo_full_name}/issues/{issue_number}/timeline"
            response = None
            max_attempts = 5
            for attempt in range(1, max_attempts + 1):
                self._rotate_github_client()
                headers = {"Accept": "application/vnd.github+json"}
                if hasattr(self.github, '_Github__requester') and hasattr(self.github._Github__requester, 'auth'):
                    auth = self.github._Github__requester.auth
                    if hasattr(auth, 'token'):
                        headers["Authorization"] = f"Bearer {auth.token}"
                try:
                    response = requests.get(timeline_url, headers=headers, timeout=10)
                except TRANSIENT_NETWORK_ERRORS as e:
                    if attempt < max_attempts:
                        backoff = min(5.0 * (2 ** (attempt - 1)), 60.0)
                        ColoredLogger.warning(
                            f"Timeline API #{issue_number}: transient network error "
                            f"({type(e).__name__}, attempt {attempt}/{max_attempts}) — retry in {backoff:.0f}s"
                        )
                        time.sleep(backoff)
                        continue
                    raise
                if response.status_code == 403:
                    if attempt < max_attempts:
                        ColoredLogger.warning(
                            f"Timeline API #{issue_number}: 403 (attempt {attempt}/{max_attempts}) — rotating + waiting for reset"
                        )
                        self.token_manager.wait_for_rate_limit_reset(self.github)
                        time.sleep(random.uniform(1.0, 3.0))
                        continue
                    ColoredLogger.warning(
                        f"Timeline API #{issue_number}: 403 after {max_attempts} attempts — giving up"
                    )
                    self._timeline_cache[issue_number] = None
                    return None
                break

            if response.status_code == 200:
                timeline_events = response.json()
                for event in timeline_events:
                    # "closed" events with a commit_id mean the commit closed the issue directly.
                    if event.get("event") == "closed" and event.get("commit_id"):
                        commit_id = event["commit_id"]
                        try:
                            commit = self._get_commit_cached(commit_id)
                            result = {
                                "sha": commit.sha,
                                "date": commit.commit.author.date.isoformat(),
                                "message": commit.commit.message
                            }
                            self._timeline_cache[issue_number] = result
                            return result
                        except:
                            continue

                    # "cross-referenced" events with a commit: GitHub linked the commit to
                    # the issue. Require at least one fix-related keyword to reduce noise.
                    if event.get("event") == "cross-referenced":
                        source = event.get("source", {})
                        if source.get("type") == "commit" and source.get("commit", {}).get("sha"):
                            commit_sha = source["commit"]["sha"]
                            try:
                                commit = self._get_commit_cached(commit_sha)
                                message_lower = commit.commit.message.lower()
                                fix_keywords = [
                                    "fix", "fixes", "fixed",
                                    "close", "closes", "closed",
                                    "resolve", "resolves", "resolved",
                                    "bug", "error"
                                ]
                                if any(kw in message_lower for kw in fix_keywords):
                                    result = {
                                        "sha": commit.sha,
                                        "date": commit.commit.author.date.isoformat(),
                                        "message": commit.commit.message
                                    }
                                    self._timeline_cache[issue_number] = result
                                    return result
                            except:
                                continue
        except Exception:
            pass

        self._timeline_cache[issue_number] = None
        return None

    def collect_fixing_commits_and_identify_bugs(self, candidate_issues: List, issue_workers: int = 1) -> Tuple[List[FixingCommit], List[BugReport]]:
        """Collect linked reports and candidate fixes using the configured workers."""
        ColoredLogger.header("STEP 2: FIXING COMMIT COLLECTION & BUG IDENTIFICATION")
        ColoredLogger.subheader("Keep candidate reports with a linked fixing commit")
        ColoredLogger.subheader(f"Searching for fixing commits in {len(candidate_issues)} candidate issues")

        rate_info = self.token_manager.get_search_rate_limit(self.github)
        if rate_info:
            ColoredLogger.info(f"Search API rate limit: {rate_info['remaining']}/{rate_info['limit']} remaining")
            if rate_info['remaining'] < 10:
                ColoredLogger.warning("Search API rate limit is low! Some issues may fail to find fixing commits.")
                ColoredLogger.warning("Consider using tokens from DIFFERENT GitHub accounts to increase rate limit.")

        fixing_commits = []
        bug_reports = []
        failed_issues = []
        start_time = time.time()

        effective_workers = max(1, issue_workers)
        if effective_workers > 1 and len(candidate_issues) > 1:
            fixing_commits, bug_reports = self._collect_fixing_commits_parallel(candidate_issues, effective_workers)
        else:
            fixing_commits, bug_reports = self._collect_fixing_commits_serial(candidate_issues)

        elapsed_time = time.time() - start_time
        success_rate = (len(fixing_commits) / len(candidate_issues) * 100) if candidate_issues else 0
        ColoredLogger.success(f"Identified {len(bug_reports)} bugs (with fixing commits) out of {len(candidate_issues)} candidates ({success_rate:.1f}% bug rate)")
        ColoredLogger.info(f"Time elapsed: {elapsed_time:.1f} seconds")

        rate_info = self.token_manager.get_search_rate_limit(self.github)
        if rate_info:
            ColoredLogger.info(f"Final Search API rate limit: {rate_info['remaining']}/{rate_info['limit']} remaining")

        if failed_issues:
            ColoredLogger.warning(f"{len(failed_issues)} issues may have failed due to rate limiting")
            try:
                failed_file = f"results/{self.repo}_failed_issues.json"
                os.makedirs("results", exist_ok=True)
                with open(failed_file, "w") as f:
                    json.dump(failed_issues, f, indent=2)
                ColoredLogger.info(f"Failed issues saved to: {failed_file}")
                ColoredLogger.info("You can re-run the pipeline later to process these issues")
            except Exception as e:
                ColoredLogger.warning(f"Could not save failed issues: {e}")

        return fixing_commits, bug_reports
