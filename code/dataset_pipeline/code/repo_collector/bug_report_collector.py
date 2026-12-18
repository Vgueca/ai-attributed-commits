"""Find candidate reports in closed issues and pull requests.

Use labels and title keywords to select candidates for the later search
for fixing commits.
"""

import random
import re
import time
from datetime import datetime, timezone, timedelta
from typing import List, Optional

from models import BugReport
from utils import (
    ColoredLogger,
    TRANSIENT_NETWORK_ERRORS,
    TokenManager,
    safe_get_repo,
)


class BugReportCollector:
    """Collects bug reports from GitHub Issues."""

    def __init__(self, github_token: Optional[str] = None, owner: str = "microsoft", repo: str = "typespec",
                 token_file: Optional[str] = None):
        """
        Args:
            github_token: Personal access token (ignored when a token pool is used).
            owner: Repository owner.
            repo: Repository name.
            token_file: Token pool file. Must be supplied here rather than
                assigned after construction -- see below.
        """
        self.owner = owner
        self.repo = repo
        self.repo_full_name = f"{owner}/{repo}"

        # The token file must be known *here*.
        #
        # This constructor calls safe_get_repo() below, which is a live GitHub
        # API request. Without the token file, that request goes out
        # unauthenticated. Unauthenticated access is 60 requests per hour per
        # IP, shared by every task on the node. On a busy node the constructor
        # then fails before authentication is configured.
        self.token_manager = TokenManager(token_file=token_file)
        self.github = self.token_manager.get_github_client()
        self.repository = safe_get_repo(self.github, self.repo_full_name)

        # Issue labels that count as bug evidence.
        self.bug_labels = {"bug", "type: bug", "bugfix", "regression", "crash", "wrong behavior", "incorrect"}

        # Issue labels that disqualify a candidate even if other signals match.
        self.exclude_labels = {"documentation", "enhancement", "feature", "chore", "refactor", "question"}

        # Title keywords (case-insensitive) that count as bug evidence when no bug label is present.
        self.bug_keywords = {
            "bug", "fix", "error", "crash", "broken", "issue", "problem", "fail",
            "exception", "wrong", "incorrect", "regression", "defect", "glitch",
            "fault", "mistake", "typo", "broken", "doesn't work", "not working",
            "patch", "correct"
        }

        # Conventional Commits prefixes that are never bug fixes (used downstream).
        self._cc_negative_prefix_re = re.compile(
            r"^\s*(feat|docs)\s*(\([^)]*\))?\s*[:!]",
            re.IGNORECASE,
        )

        # Distinguish pull requests from issues in the search results.
        self.candidate_source_kind = {}

        # Record whether a title contains both types of term. This flag
        # leaves the broader candidate search unchanged.
        self.bug_corrective_terms = {"fix", "solve"}
        self.bug_failure_terms = {"bug", "issue", "problem", "error"}
        # Keyed by issue number; values are "strict" or "broad".
        self.candidate_keyword_tier = {}

    def _rotate_github_client(self):
        """Switch to the next token / authenticated client in the pool."""
        self.github = self.token_manager.get_github_client()
        self.repository = safe_get_repo(self.github, self.repo_full_name)

    def _search_issues_with_retry(self, query: str, per_page: Optional[int] = None,
                                  context: str = "GitHub issue search",
                                  max_total_seconds: float = 600.0):
        """Retry transient search failures and raise TimeoutError when the time budget expires."""
        start = time.time()
        net_attempts = 0
        net_max_attempts = 4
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
                if per_page is None:
                    return self.github.search_issues(query)
                return self.github.search_issues(query, per_page=per_page)
            except TRANSIENT_NETWORK_ERRORS as e:
                err_str = str(e)
                transient_signatures = (
                    "SSL", "EOF occurred", "Connection reset", "ConnectionError",
                    "Connection aborted", "Read timed out", "timeout",
                    "Max retries exceeded", "BadStatusLine", "RemoteDisconnected",
                )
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

    def has_bug_keywords_in_title(self, title: str) -> bool:
        """True if the title contains any bug-related keyword (case-insensitive).

        Admission rule. The keyword tier below does not change it, so the
        candidate population stays the same.
        """
        title_lower = title.lower()
        return any(keyword in title_lower for keyword in self.bug_keywords)

    def bug_keyword_tier(self, title: str) -> str:
        """Mark titles matching both a corrective term and a failure term as strict."""
        title_lower = title.lower()
        has_corrective = any(t in title_lower for t in self.bug_corrective_terms)
        has_failure = any(t in title_lower for t in self.bug_failure_terms)
        return "strict" if (has_corrective and has_failure) else "broad"

    @staticmethod
    def candidate_source_kind_of(issue) -> str:
        """Return "pr_native" when this candidate is really a pull request.

        `Repository.get_issues` wraps GET /repos/{owner}/{repo}/issues, which
        GitHub documents as returning pull requests too. The `pull_request`
        attribute is already present in the payload, so this costs no API call.
        """
        try:
            return "pr_native" if issue.pull_request is not None else "issue"
        except Exception:
            # An unreadable attribute must not silently become "issue": that is
            # exactly the conflation this patch exists to remove.
            return "unknown"

    def was_closed_by_fixing_pr(self, issue) -> bool:
        """True if the issue has a cross-referenced PR or a merged PR that explicitly fixes it.

        Optimised for bulk scanning: limits expensive lookups.
        """
        try:
            events = issue.get_events()
            for event in events:
                if event.event == "cross-referenced":
                    try:
                        if hasattr(event, 'source') and hasattr(event.source, 'issue'):
                            referenced_issue = event.source.issue
                            if referenced_issue.pull_request:
                                return True
                    except:
                        continue

            try:
                query = f'repo:{self.repo_full_name} type:pr "Fixes #{issue.number}" is:merged'
                results = self._search_issues_with_retry(
                    query,
                    per_page=1,
                    context=f"PR linkage check for issue #{issue.number}"
                )
                if results.totalCount > 0:
                    return True
            except:
                pass
        except:
            pass

        return False

    def is_bug_issue(self, issue) -> bool:
        """Return True if the issue qualifies as a bug.

        Three accept paths: bug label, bug keyword in title, or closed by a fixing PR.
        Exclude labels short-circuit to False.
        """
        if issue.state != "closed":
            return False

        issue_labels = {label.name.lower() for label in issue.labels}

        if issue_labels & self.exclude_labels:
            return False

        if issue_labels & self.bug_labels:
            return True

        if self.has_bug_keywords_in_title(issue.title):
            return True

        if self.was_closed_by_fixing_pr(issue):
            return True

        return False

    def collect_candidate_issues(self,
                                 start_date: Optional[str] = None,
                                 end_date: Optional[str] = None,
                                 max_issues: Optional[int] = None) -> List:
        """Enumerate closed issues in the date range and return candidates.

        A candidate either carries a bug label or matches a bug keyword in its title.
        Exclusion labels take precedence. The next step searches for a linked fix.
        """
        if start_date is None:
            start_date = "2015-01-01"
        if end_date is None:
            end_date = datetime.now().strftime("%Y-%m-%d")

        ColoredLogger.header("STEP 1: CANDIDATE ISSUE COLLECTION")
        ColoredLogger.subheader(f"Repository: {self.repo_full_name}")
        ColoredLogger.info(f"Date range: {start_date} to {end_date}")
        ColoredLogger.info("Collecting closed issues (will determine bugs by fixing commits)")
        if max_issues:
            ColoredLogger.info(f"Max issues limit: {max_issues}")

        candidate_issues = []
        start_datetime = datetime.strptime(start_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        end_datetime = datetime.strptime(end_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        end_datetime = end_datetime + timedelta(days=1)

        start_time = time.time()
        seen_issue_numbers = set()
        label_matches = 0
        keyword_matches = 0

        try:
            ColoredLogger.step("Enumerating closed issues via Repository API to reduce Search API pressure...")
            issues = self.repository.get_issues(state="closed", sort="created", direction="desc")
            processed = 0

            for issue in issues:
                if max_issues and len(candidate_issues) >= max_issues:
                    break

                created_at = issue.created_at
                if created_at and created_at < start_datetime:
                    break
                if not (created_at and start_datetime <= created_at < end_datetime):
                    continue

                processed += 1
                if processed % 100 == 0:
                    ColoredLogger.info(f"Processed {processed} closed issues in date range...")

                if issue.number in seen_issue_numbers:
                    continue

                issue_labels = {label.name.lower() for label in issue.labels}
                has_bug_label = bool(issue_labels & self.bug_labels)
                has_exclude_label = bool(issue_labels & self.exclude_labels)
                if has_exclude_label:
                    continue

                if has_bug_label:
                    candidate_issues.append(issue)
                    seen_issue_numbers.add(issue.number)
                    # Record evidence provenance without changing admission.
                    self.candidate_source_kind[issue.number] = self.candidate_source_kind_of(issue)
                    self.candidate_keyword_tier[issue.number] = self.bug_keyword_tier(issue.title or "")
                    label_matches += 1
                    continue

                if self.has_bug_keywords_in_title(issue.title):
                    candidate_issues.append(issue)
                    seen_issue_numbers.add(issue.number)
                    # Record evidence provenance without changing admission.
                    self.candidate_source_kind[issue.number] = self.candidate_source_kind_of(issue)
                    self.candidate_keyword_tier[issue.number] = self.bug_keyword_tier(issue.title or "")
                    keyword_matches += 1

        except Exception as e:
            ColoredLogger.error(f"Error collecting candidate issues: {e}")
            ColoredLogger.warning("Falling back to GitHub Search API for bug-labeled issues...")
            try:
                query = f"repo:{self.repo_full_name} is:issue is:closed label:bug created:{start_date}..{end_date}"
                issues = self._search_issues_with_retry(query, context="candidate issue fallback search")
                for issue in issues:
                    if max_issues and len(candidate_issues) >= max_issues:
                        break

                    if issue.number in seen_issue_numbers:
                        continue

                    created_at = issue.created_at
                    if created_at and start_datetime <= created_at < end_datetime:
                        issue_labels = {label.name.lower() for label in issue.labels}
                        has_exclude_label = bool(issue_labels & self.exclude_labels)
                        if not has_exclude_label:
                            candidate_issues.append(issue)
                            seen_issue_numbers.add(issue.number)
                            # Same provenance recording on the fallback path.
                            self.candidate_source_kind[issue.number] = self.candidate_source_kind_of(issue)
                            self.candidate_keyword_tier[issue.number] = self.bug_keyword_tier(issue.title or "")
                            label_matches += 1
            except Exception as e2:
                ColoredLogger.error(f"Fallback also failed: {e2}")

        elapsed_time = time.time() - start_time
        ColoredLogger.success(f"Collected {len(candidate_issues)} candidate issues in {elapsed_time:.1f} seconds")
        ColoredLogger.info(f"  - bug labels: {label_matches}")
        ColoredLogger.info(f"  - title keywords: {keyword_matches}")
        # Report the evidence split. These counts do not change which
        # candidates were admitted; they describe what backs each one.
        pr_native = sum(1 for v in self.candidate_source_kind.values() if v == "pr_native")
        issue_native = sum(1 for v in self.candidate_source_kind.values() if v == "issue")
        unknown_kind = sum(1 for v in self.candidate_source_kind.values() if v == "unknown")
        strict_tier = sum(1 for v in self.candidate_keyword_tier.values() if v == "strict")
        ColoredLogger.info(f"  - source kind: {issue_native} issue / {pr_native} pr_native / {unknown_kind} unknown")
        ColoredLogger.info(f"  - keyword tier: {strict_tier} strict / {len(self.candidate_keyword_tier) - strict_tier} broad")
        ColoredLogger.info("Note: Issues will be confirmed as bugs if fixing commits are found")
        return candidate_issues
