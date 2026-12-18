"""AI-attribution detection."""

from __future__ import annotations


def detect_ai_attribution(message: str, author_name: str = "", author_email: str = "", committer_name: str = "",
                          committer_email: str = "", *, declared_trailers: frozenset = frozenset()):
    """Return commit evidence and its state (1 approved, -1 candidate, 0 no match)."""
    from .detector import detect_ai_attribution as detect

    return detect(message, author_name, author_email, committer_name, committer_email,
                  declared_trailers=declared_trailers)


__all__ = ["detect_ai_attribution"]
