"""Pure rules of the GitHub collection stage (no network)."""
from __future__ import annotations

import re
import sys
from pathlib import Path

_DETECTION = Path(__file__).resolve().parents[2] / "ai_detection" / "code"
if str(_DETECTION) not in sys.path:
    sys.path.insert(0, str(_DETECTION))

import agent_catalogue as C  # noqa: E402

BODY_REF = re.compile(r"(?<![\w/#])#(\d{1,7})\b")
AGENT_BOT_LOGINS = C.AGENT_ACCOUNT_LOGINS | {"copilot", "cursor", "codex"}


def refs(text: str | None) -> set[int]:
    """Issue or PR numbers cited as #N (not part of a URL, a path or another word)."""
    return {int(x) for x in BODY_REF.findall(text or "")}


def merge_oid(pr: dict) -> str:
    return ((pr.get("mergeCommit") or {}).get("oid") or pr.get("merge_commit") or "").lower()


def merged_into(pr: dict, history) -> bool:
    """Merged, with its merge commit in the snapshot's history (``history``: a set or dict of commit hashes).

    The base branch name cannot be used: repositories rename their default branch (master -> main) and
    merged PRs keep the old name; some move their development branch between releases.
    """
    return bool(pr.get("merged")) and merge_oid(pr) in history


def select_pr(prs: list[dict], history) -> tuple[int | None, bool]:
    """The PR of a commit: the one merged into the snapshot's history (the default branch).

    Returns (number, several). With several such PRs no PR is selected and the commit is flagged; all PRs
    stay stored.
    """
    merged = sorted({int(p["number"]) for p in prs if merged_into(p, history)})
    if len(merged) == 1:
        return merged[0], False
    return None, len(merged) > 1


def squash_candidate(pr: dict, parents: dict[str, int]) -> bool:
    """A merged multi-commit PR whose merge commit is a single-parent commit of the snapshot's history."""
    return bool(pr.get("merged")) and int(pr.get("n_commits") or 0) >= 2 and parents.get(merge_oid(pr)) == 1


def agent_of_pr(pr: dict, repo_labels: set[str] | frozenset = frozenset()) -> str | None:
    """Agent named by the PR's head branch, an agent label (catalogue or repository-declared) or its author."""
    agent = C.branch_agent(pr.get("headRefName"))
    if agent:
        return agent
    for label in pr.get("labels") or []:
        low = label.lower()
        if low in C.AGENT_PR_LABELS:
            return C.AGENT_PR_LABELS[low]
        if label in repo_labels or low in {x.lower() for x in repo_labels}:
            return "repository-label"
    login = (pr.get("author_login") or "").lower().replace("[bot]", "")
    if pr.get("author_type") == "Bot" and login in AGENT_BOT_LOGINS:
        return login
    return None
