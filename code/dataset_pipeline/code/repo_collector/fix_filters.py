"""Filters that exclude a commit from being a fix (shared by the STEP 1a collector and the fix ladder).

No dependencies, so both can import it.
"""
import re

# Conventional Commits prefixes that are never bug fixes.
CC_NEG_PREFIX_RE = re.compile(
    r"^\s*(feat|docs)\s*(\([^)]*\))?\s*[:!]",
    re.IGNORECASE,
)

# Paths that mark a commit as test-only / doc-only / build-only.
TEST_ONLY_PATH_RE = re.compile(
    r"(^|/)("
    r"tests?|spec|specs|__tests__|"
    r"docs?|README|CHANGELOG|HISTORY|"
    r"\.github|\.gitlab|\.circleci|"
    r"\.mvn|\.gradle|gradle|"
    r"pom\.xml|build\.gradle|build\.gradle\.kts|settings\.gradle|"
    r"Makefile|Dockerfile|"
    r"\.ya?ml|\.properties|\.editorconfig|\.gitignore|\.gitattributes"
    r")(/|$)",
    re.IGNORECASE,
)


def is_revert_message(message: str) -> bool:
    """True if the commit message is a git-generated revert (`Revert "..."`)."""
    return (message or "").strip().lower().startswith('revert "')


def has_non_bug_prefix(message: str) -> bool:
    """True if the message starts with a conventional-commit prefix that's never a bug fix."""
    if not message:
        return False
    first_line = message.lstrip().splitlines()[0] if message.strip() else ""
    return bool(CC_NEG_PREFIX_RE.match(first_line))


def is_test_only(paths) -> bool:
    """True if every path matches the test/doc/build pattern (False when there are no paths)."""
    paths = list(paths)
    return bool(paths) and all(TEST_ONLY_PATH_RE.search(p) for p in paths)
