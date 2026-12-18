"""Minimal GitHub GraphQL client with a token pool.

* Tokens come from a YAML file (``tokens: [...]``) outside the package; their values are never printed or
  logged. A token is identified by its last four characters only.
* Quota is tracked from the ``x-ratelimit-*`` response headers (the ``/rate_limit`` endpoint can misreport
  usage), keeping a reserve that is never spent.
* ``GITHUB_TOKEN_POOL_DENY`` (comma-separated substrings) refuses pool files reserved for other uses.
"""
from __future__ import annotations

import os
import threading
import time
from pathlib import Path

import requests
import yaml

API = "https://api.github.com/graphql"
FULL_QUOTA = 5000


class TokenPool:
    def __init__(self, path: Path, reserve: int = 500):
        denied = [d.strip() for d in os.environ.get("GITHUB_TOKEN_POOL_DENY", "").split(",") if d.strip()]
        if any(d in Path(path).name for d in denied):
            raise ValueError(f"token pool {Path(path).name} is reserved (GITHUB_TOKEN_POOL_DENY)")
        tokens = yaml.safe_load(Path(path).read_text(encoding="utf-8"))["tokens"]
        if not tokens:
            raise ValueError("empty token pool")
        self.reserve = reserve
        self._lock = threading.Lock()
        self._state = [{"token": t, "id": t[-4:], "remaining": FULL_QUOTA, "reset": 0.0} for t in tokens]

    def __len__(self) -> int:
        return len(self._state)

    def acquire(self) -> dict:
        """The token with the most quota left; waits for a reset if every token is at the reserve."""
        while True:
            with self._lock:
                now = time.time()
                for s in self._state:
                    if s["reset"] and now >= s["reset"]:
                        s["remaining"], s["reset"] = FULL_QUOTA, 0.0
                best = max(self._state, key=lambda s: s["remaining"])
                if best["remaining"] > self.reserve:
                    best["remaining"] -= 1          # provisional; corrected from the response headers
                    return best
                resets = [s["reset"] for s in self._state if s["reset"]]
                wait = max(1.0, min(resets) - now) if resets else 60.0
            time.sleep(min(wait, 300.0))

    def update(self, state: dict, headers) -> None:
        with self._lock:
            if headers.get("x-ratelimit-remaining") is not None:
                state["remaining"] = int(headers["x-ratelimit-remaining"])
            if headers.get("x-ratelimit-reset") is not None:
                state["reset"] = float(headers["x-ratelimit-reset"])

    def snapshot(self) -> list[dict]:
        with self._lock:
            return [{"id": s["id"], "remaining": s["remaining"], "reset": s["reset"]} for s in self._state]


class GraphQL:
    """POST queries with retries; 502/503/504 and a 200 without a JSON body fail fast so the caller can split a
    too-large batch."""

    def __init__(self, pool: TokenPool, ca_bundle: Path | None = None, timeout: int = 90, retries: int = 6):
        self.pool, self.timeout, self.retries = pool, timeout, retries
        self.status_counts: dict[str, int] = {}
        self.session = requests.Session()
        if ca_bundle:
            self.session.verify = str(ca_bundle)   # verification stays on, against the given store
        self.calls = 0
        self.cost = 0
        self._lock = threading.Lock()

    def query(self, query: str, variables: dict | None = None) -> dict:
        """Run one query; returns the JSON body (``data`` and possibly ``errors``)."""
        delay, last = 5.0, ""
        for attempt in range(self.retries):
            state = self.pool.acquire()
            try:
                r = self.session.post(API, json={"query": query, "variables": variables or {}},
                                      headers={"Authorization": f"bearer {state['token']}"}, timeout=self.timeout)
            except requests.exceptions.SSLError:
                raise                                  # a certificate problem is not transient
            except requests.RequestException as exc:
                last = type(exc).__name__
                time.sleep(delay)
                delay = min(delay * 2, 120)
                continue
            self.pool.update(state, r.headers)
            if r.status_code == 200:
                try:
                    body = r.json()
                except ValueError:                     # an empty or non-JSON body: GitHub could not finish
                    last = "HTTP 200 without a JSON body"
                    if attempt >= 1:
                        break
                    time.sleep(3.0)
                    continue
                with self._lock:
                    self.calls += 1
                    self.cost += int(((body.get("data") or {}).get("rateLimit") or {}).get("cost") or 0)
                return body
            last = f"HTTP {r.status_code}"
            with self._lock:
                self.status_counts[str(r.status_code)] = self.status_counts.get(str(r.status_code), 0) + 1
            if r.status_code in (403, 429):            # primary or secondary rate limit
                time.sleep(min(float(r.headers.get("retry-after") or 60), 600))
            elif r.status_code in (502, 503, 504):
                if attempt >= 1:
                    break
                time.sleep(3.0)
            else:
                break
        raise RuntimeError(f"GraphQL query failed: {last}")
