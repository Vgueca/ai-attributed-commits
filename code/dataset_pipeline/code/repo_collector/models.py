"""Dataclasses used by the bug-fix collection pipeline."""

from dataclasses import dataclass
from typing import List, Optional


@dataclass
class BugReport:
    """A closed GitHub Issue confirmed as a bug (i.e. has a fixing commit)."""
    issue_number: int
    title: str
    created_at: str
    closed_at: str
    labels: List[str]
    html_url: str
    # Who opened the issue and its GitHub issue type, so the fix ladder can test independence.
    author_login: Optional[str] = None
    issue_type: Optional[str] = None


@dataclass
class FixingCommit:
    """A commit that fixes a specific issue.

    `source` records which discovery strategy produced the match:
    "pr", "github_search", "git_log", or "timeline_commit".

    The remaining fields describe the strength and provenance of the
    report-to-commit link. None of them changes which commits are collected.
    They qualify the evidence, so a stricter rule can be applied downstream
    without re-mining.
    """
    repo_name: str
    fix_commit_hash: str
    issue_number: int
    commit_date: Optional[str] = None
    pr_number: Optional[int] = None
    pr_created_at: Optional[str] = None
    issue_title: Optional[str] = None
    source: Optional[str] = None

    # "issue", "pr_native", or "unknown" -- what the candidate report was.
    source_kind: Optional[str] = None
    # "strict" or "broad" -- which title-keyword rule the report survives.
    keyword_tier: Optional[str] = None
    # "native_closing", "timeline", "retrieval", or "self_referential".
    # "self_referential" marks the circular case: the only evidence linking the
    # report to the commit is the report's own title, copied into the commit
    # subject by a squash merge. That is one piece of evidence counted twice.
    link_evidence: Optional[str] = None
    # True when GitHub's own closing reference confirms the link.
    native_closing_link: Optional[bool] = None
