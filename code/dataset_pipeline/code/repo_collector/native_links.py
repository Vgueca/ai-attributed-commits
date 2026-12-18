"""Record which merged pull requests GitHub links to each closed issue.

The collector uses these links to check fixes it has already found.
If the query fails or returns incomplete results, the check stays unset.
"""

from __future__ import annotations

import time
from typing import Dict, List, Optional, Set

import requests

GRAPHQL_URL = "https://api.github.com/graphql"

# One page of PRs, each with up to 50 closing-issue references. Kept modest so a
# single slow repository cannot stall the whole run on one request.
_PR_PAGE_SIZE = 50
_REF_PAGE_SIZE = 50

_QUERY = """
query($owner: String!, $name: String!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    pullRequests(
      first: %d
      after: $cursor
      states: MERGED
      orderBy: {field: UPDATED_AT, direction: DESC}
    ) {
      pageInfo { hasNextPage endCursor }
      nodes {
        number
        mergedAt
        mergeCommit { oid }
        closingIssuesReferences(first: %d) {
          nodes { number }
        }
      }
    }
  }
}
""" % (_PR_PAGE_SIZE, _REF_PAGE_SIZE)


class NativeClosingLinks:
    """Materialised issue<->PR closing relations for one repository.

    ``issue_to_pr`` maps an issue number to the merged PRs that close it.
    ``pr_to_issues`` is the inverse. ``merge_sha`` maps a PR number to its merge
    commit SHA, which is the commit that retrieval attributes the fix to.
    """

    def __init__(self) -> None:
        self.issue_to_pr: Dict[int, List[int]] = {}
        self.pr_to_issues: Dict[int, List[int]] = {}
        self.merge_sha: Dict[int, str] = {}
        self.complete: bool = False
        self.pages_fetched: int = 0
        self.error: Optional[str] = None

    @property
    def linked_issue_numbers(self) -> Set[int]:
        return set(self.issue_to_pr)

    def confirms(self, issue_number: int, commit_sha: Optional[str] = None) -> Optional[bool]:
        """Check the issue and optional merge hash against the collected links.

        Return False for an absent link in a complete list. Return None if
        the list is incomplete or there is no recorded hash to compare.
        """
        if not self.complete:
            return None
        prs = self.issue_to_pr.get(issue_number)
        if not prs:
            return False
        if commit_sha is None:
            return True
        shas = {self.merge_sha.get(pr) for pr in prs}
        shas.discard(None)
        if not shas:
            return None
        return commit_sha in shas

    def merge_sha_for_issue(self, issue_number: int) -> Optional[str]:
        """Merge commit SHA of the merged PR that closes this issue, if unique."""
        prs = self.issue_to_pr.get(issue_number) or []
        shas = {self.merge_sha.get(pr) for pr in prs}
        shas.discard(None)
        if len(shas) == 1:
            return next(iter(shas))
        # Zero means no recorded SHA; more than one is a genuine ambiguity that
        # must not be silently resolved by picking one.
        return None


def fetch_closing_links(
    repo_full_name: str,
    token: str,
    max_pages: int = 400,
    timeout: int = 30,
    max_retries: int = 4,
) -> NativeClosingLinks:
    """Enumerate merged PRs and their closing-issue references for a repository.

    Fails open, not closed: on an unrecoverable error the returned object has
    ``complete=False`` and every ``confirms()`` answer becomes None, so the
    caller falls back to retrieval-only behaviour instead of recording a false
    refutation.
    """
    owner, _, name = repo_full_name.partition("/")
    links = NativeClosingLinks()
    if not owner or not name:
        links.error = f"malformed repository name: {repo_full_name!r}"
        return links

    headers = {
        "Authorization": f"bearer {token}",
        "Accept": "application/vnd.github+json",
    }
    cursor: Optional[str] = None

    for _ in range(max_pages):
        payload = {
            "query": _QUERY,
            "variables": {"owner": owner, "name": name, "cursor": cursor},
        }

        data = None
        for attempt in range(1, max_retries + 1):
            try:
                response = requests.post(GRAPHQL_URL, json=payload, headers=headers, timeout=timeout)
            except requests.RequestException as exc:
                if attempt == max_retries:
                    links.error = f"network error: {type(exc).__name__}"
                    return links
                time.sleep(min(2.0 ** attempt, 30.0))
                continue

            if response.status_code in (403, 429, 502, 503, 504):
                if attempt == max_retries:
                    links.error = f"HTTP {response.status_code} after {max_retries} attempts"
                    return links
                time.sleep(min(2.0 ** attempt, 60.0))
                continue
            if response.status_code == 401:
                links.error = "HTTP 401: invalid credentials"
                return links
            if response.status_code != 200:
                links.error = f"HTTP {response.status_code}"
                return links

            body = response.json()
            if body.get("errors"):
                messages = "; ".join(str(e.get("message")) for e in body["errors"])
                # A missing repository is a definitive answer; anything else is
                # treated as transient and retried.
                if "Could not resolve to a Repository" in messages:
                    links.error = "repository not visible"
                    return links
                if attempt == max_retries:
                    links.error = f"GraphQL errors: {messages[:200]}"
                    return links
                time.sleep(min(2.0 ** attempt, 30.0))
                continue

            data = body.get("data")
            break

        repository = (data or {}).get("repository")
        if repository is None:
            links.error = "empty repository payload"
            return links

        pull_requests = repository.get("pullRequests") or {}
        for node in pull_requests.get("nodes") or []:
            if not node:
                continue
            pr_number = node.get("number")
            if pr_number is None:
                continue
            merge_commit = node.get("mergeCommit") or {}
            oid = merge_commit.get("oid")
            if oid:
                links.merge_sha[pr_number] = oid
            refs = (node.get("closingIssuesReferences") or {}).get("nodes") or []
            issue_numbers = [r["number"] for r in refs if r and r.get("number") is not None]
            if issue_numbers:
                links.pr_to_issues[pr_number] = issue_numbers
                for issue_number in issue_numbers:
                    links.issue_to_pr.setdefault(issue_number, []).append(pr_number)

        links.pages_fetched += 1
        page_info = pull_requests.get("pageInfo") or {}
        if not page_info.get("hasNextPage"):
            links.complete = True
            return links
        cursor = page_info.get("endCursor")
        if not cursor:
            links.error = "pagination stalled: hasNextPage without endCursor"
            return links

    links.error = f"page budget exhausted after {max_pages} pages"
    return links
