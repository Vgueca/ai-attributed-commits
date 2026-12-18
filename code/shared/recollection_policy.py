"""Single-source safety policy for repository recollection and promotion.

The GitHub repository census remains complete: blocklisted repositories may
appear in the collected universe and its filter ledger.  They must never be
cloned, scanned, promoted into a threshold cohort, or processed on the cluster.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Iterable


BLOCKLIST_REASON = "fixed safety blocklist"

BLOCKLISTED_REPOSITORIES = (
    "javaweb-sec/javaweb-sec",
    "Firebasky/Java",
    "alpha1e0/pentestdb",
    "threedr3am/JSP-WebShells",
    "ce-automne/TomcatMemShell",
    "bitterzzZZ/MemoryShellLearn",
)

_BLOCKLIST_CASEFOLDED = frozenset(
    repository.casefold() for repository in BLOCKLISTED_REPOSITORIES
)


def normalize_repository(value: str) -> str:
    """Return the case-insensitive identity used by GitHub repository names."""

    return value.strip().casefold()


def is_blocklisted(repository: str) -> bool:
    """Return whether ``owner/repo`` belongs to the fixed safety blacklist."""

    return normalize_repository(repository) in _BLOCKLIST_CASEFOLDED


def find_blocklisted(repositories: Iterable[str]) -> list[str]:
    """Return unique forbidden repositories in deterministic display form."""

    found = {
        repository.strip()
        for repository in repositories
        if repository.strip() and is_blocklisted(repository)
    }
    return sorted(found, key=str.casefold)


def require_no_blocklisted(repositories: Iterable[str], context: str) -> None:
    """Fail closed when a promotable artifact contains a forbidden repository."""

    forbidden = find_blocklisted(repositories)
    if forbidden:
        raise ValueError(
            f"{context} contains {len(forbidden)} blocklisted repositories: "
            + ", ".join(forbidden)
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assert-allowed", metavar="OWNER/REPO", required=True)
    args = parser.parse_args()
    if is_blocklisted(args.assert_allowed):
        print(
            f"ERROR: repository is blocked by the canonical safety policy: "
            f"{args.assert_allowed}",
            file=sys.stderr,
        )
        return 2
    print(f"SAFETY_POLICY_ALLOWED={args.assert_allowed}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
