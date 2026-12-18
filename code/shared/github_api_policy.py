"""Shared, secret-safe GitHub HTTP and token validation policy.

The recollection and reprocessing entry points use this module so that the
same response never has two different operational meanings.  In particular,
token values are deliberately absent from every serialisable result.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Callable, Iterable

import requests


TOKEN_PROBE_URL = "https://api.github.com/user"
TRANSIENT_STATUS_CODES = frozenset({408, 425, 500, 502, 503, 504})


def classify_github_status(status_code: int) -> str:
    """Return the stable operational class for one GitHub HTTP status."""

    if status_code == 200:
        return "success"
    if status_code == 401:
        return "invalid_credentials"
    if status_code in {403, 429}:
        return "rate_limited"
    if status_code == 404:
        return "not_found"
    if status_code == 422:
        return "invalid_request"
    if status_code in TRANSIENT_STATUS_CODES or status_code >= 500:
        return "transient"
    if 400 <= status_code < 500:
        return "client_error"
    return "unexpected_response"


@dataclass(frozen=True)
class TokenProbe:
    """Secret-free outcome for one one-based token slot."""

    slot: int
    classification: str
    status_code: int | None
    attempts: int
    usable: bool

    def as_dict(self) -> dict[str, Any]:
        return {
            "slot": self.slot,
            "classification": self.classification,
            "status_code": self.status_code,
            "attempts": self.attempts,
            "usable": self.usable,
        }


@dataclass(frozen=True)
class TokenValidation:
    """Validation outcome with secrets kept separate from the safe report."""

    usable_tokens: tuple[str, ...]
    probes: tuple[TokenProbe, ...]

    @property
    def invalid_slots(self) -> list[int]:
        return [probe.slot for probe in self.probes if probe.classification == "invalid_credentials"]

    @property
    def unverified_slots(self) -> list[int]:
        return [
            probe.slot
            for probe in self.probes
            if not probe.usable and probe.classification != "invalid_credentials"
        ]

    def safe_report(self) -> dict[str, Any]:
        return {
            "configured_token_count": len(self.probes),
            "usable_token_count": len(self.usable_tokens),
            "invalid_slots": self.invalid_slots,
            "unverified_slots": self.unverified_slots,
            "probes": [probe.as_dict() for probe in self.probes],
        }


def validate_github_tokens(
    tokens: Iterable[str],
    *,
    requester: Callable[..., Any] = requests.get,
    max_attempts: int = 3,
    timeout: tuple[int, int] = (10, 30),
    sleeper: Callable[[float], None] = time.sleep,
) -> TokenValidation:
    """Validate token authentication against ``/user`` without leaking it.

    A 403/429 proves that GitHub accepted the credential even though its
    current quota or policy prevents the request, so that slot remains usable.
    A 401 disables the slot. Network/5xx outcomes are retried and then marked
    unverified; callers must not silently treat them as valid.
    """

    token_list = [str(token).strip() for token in tokens if str(token).strip()]
    if not token_list:
        raise ValueError("at least one GitHub token is required")
    if max_attempts < 1:
        raise ValueError("max_attempts must be positive")

    usable_tokens: list[str] = []
    probes: list[TokenProbe] = []
    for slot, token in enumerate(token_list, 1):
        final_classification = "unverified_network"
        final_status: int | None = None
        attempts = 0
        usable = False
        for attempt in range(1, max_attempts + 1):
            attempts = attempt
            try:
                response = requester(
                    TOKEN_PROBE_URL,
                    headers={
                        "Accept": "application/vnd.github+json",
                        "Authorization": f"Bearer {token}",
                        "X-GitHub-Api-Version": "2022-11-28",
                        "User-Agent": "icse27-ai-commit-recollection-preflight",
                    },
                    timeout=timeout,
                )
                final_status = int(response.status_code)
                final_classification = classify_github_status(final_status)
            except (requests.Timeout, requests.ConnectionError):
                final_classification = "unverified_network"
                final_status = None

            if final_classification == "success":
                usable = True
                break
            if final_classification == "rate_limited":
                usable = True
                final_classification = "authenticated_rate_limited"
                break
            if final_classification == "invalid_credentials":
                break
            if final_classification not in {"transient", "unverified_network"}:
                final_classification = "unverified_response"
                break
            if attempt < max_attempts:
                sleeper(min(4.0, float(2 ** (attempt - 1))))

        if usable:
            usable_tokens.append(token)
        probes.append(TokenProbe(
            slot=slot,
            classification=final_classification,
            status_code=final_status,
            attempts=attempts,
            usable=usable,
        ))

    return TokenValidation(tuple(usable_tokens), tuple(probes))
