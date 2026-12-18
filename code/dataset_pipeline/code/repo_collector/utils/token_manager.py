"""Manages a pool of GitHub tokens with round-robin rotation and rate-limit awareness.

Tokens are loaded (in order of priority) from:
1. An explicit list passed to the constructor.
2. A file path given via `token_file` (plain text or YAML).
3. `.github_tokens.yml` searched in repo root, home, and CWD.
4. The `GITHUB_TOKEN` environment variable.
"""

import os
import time
import random
from pathlib import Path
from typing import List, Optional

# Defense-in-depth socket timeout, in case another entry point imports
# TokenManager. A stalled SSL read then raises socket.timeout and does not hang.
import socket
socket.setdefaulttimeout(60)

import yaml
from github import Github, Auth

from .logger import ColoredLogger


class TokenManager:
    """Round-robin GitHub token pool with Search API rate-limit handling."""

    def __init__(self, token_file=None, explicit_tokens: Optional[List[str]] = None):
        self.tokens = []
        self.current_index = 0
        self.token_file = token_file
        self.explicit_tokens = [t for t in (explicit_tokens or []) if t]
        # One client per token, reused on every rotation. See get_github_client.
        self._clients = {}
        self.load_tokens()

    def get_search_rate_limit(self, github_client=None):
        """Return current Search API quota as a dict or None on error."""
        try:
            client = github_client or self.get_github_client()
            rate = client.get_rate_limit()
            raw = rate.raw_data
            if 'resources' in raw and 'search' in raw['resources']:
                search = raw['resources']['search']
                return {
                    'remaining': search['remaining'],
                    'limit': search['limit'],
                    'reset': search['reset']
                }
        except Exception as e:
            ColoredLogger.warning(f"Could not get rate limit: {e}")
        return None

    def wait_for_search_rate_limit(self, github_client=None, min_remaining=5, force_wait=False):
        """Sleep until Search API quota is replenished, if it's currently below min_remaining."""
        rate_info = self.get_search_rate_limit(github_client)
        if rate_info is None:
            return False

        if rate_info['remaining'] < min_remaining:
            reset_time = rate_info['reset']
            current_time = time.time()
            wait_seconds = max(0, reset_time - current_time) + 5

            if wait_seconds > 0:
                ColoredLogger.warning(
                    f"Search API rate limit low ({rate_info['remaining']}/{rate_info['limit']}). "
                    f"Waiting {wait_seconds:.0f}s until reset..."
                )
                time.sleep(wait_seconds)
                return True
        return False

    def wait_for_rate_limit_reset(self, github_client=None):
        """Sleep until the Search API resets. Used after a 403 to recover."""
        rate_info = self.get_search_rate_limit(github_client)
        if rate_info is None:
            ColoredLogger.warning("Cannot get rate limit info, waiting 65 seconds...")
            time.sleep(65)
            return True

        reset_time = rate_info['reset']
        current_time = time.time()
        wait_seconds = max(0, reset_time - current_time) + 5

        if wait_seconds > 0:
            ColoredLogger.warning(
                f"Rate limit exhausted ({rate_info['remaining']}/{rate_info['limit']}). "
                f"Waiting {wait_seconds:.0f}s until full reset..."
            )
            time.sleep(wait_seconds)
            return True
        return False

    def load_tokens(self):
        """Populate self.tokens from explicit list, token file, .github_tokens.yml, or env."""
        if self.explicit_tokens:
            self.tokens = [str(t).strip() for t in self.explicit_tokens if str(t).strip().startswith('gh')]
            if self.tokens:
                ColoredLogger.success(f"Loaded {len(self.tokens)} explicit token(s)")
                return

        # An explicitly requested token file that does not exist is an error,
        # not a reason to fall through. Falling through ends unauthenticated at
        # 60 requests per hour. That does not stop the pipeline: step 1 then
        # collects almost nothing while every stage reports success.
        if self.token_file and not os.path.exists(self.token_file):
            raise FileNotFoundError(
                f"--token-file was given but does not exist: {self.token_file!r}. "
                f"Refusing to fall back to unauthenticated access, which would "
                f"silently collect almost nothing at 60 requests/hour."
            )

        if self.token_file and os.path.exists(self.token_file):
            try:
                with open(self.token_file, 'r') as f:
                    content = f.read()
                    if self.token_file.endswith('.yml') or self.token_file.endswith('.yaml') or 'tokens:' in content[:200]:
                        config = yaml.safe_load(content)
                        if isinstance(config, dict) and 'tokens' in config:
                            self.tokens = [str(t).strip() for t in config['tokens'] if t and str(t).strip().startswith('gh')]
                        elif isinstance(config, list):
                            self.tokens = [str(t).strip() for t in config if t and str(t).strip().startswith('gh')]
                    if not self.tokens:
                        for line in content.splitlines():
                            line = line.strip()
                            if line and not line.startswith('#') and line.startswith('gh'):
                                self.tokens.append(line)
                    if self.tokens:
                        ColoredLogger.success(f"Loaded {len(self.tokens)} tokens from {self.token_file}")
                        return
            except Exception as e:
                ColoredLogger.warning(f"Error loading tokens from {self.token_file}: {e}")

        # Look for .github_tokens.yml in standard locations. Multiple paths
        # handle symlinked invocations and CWD-relative configs.
        config_paths = [
            Path(__file__).parent.parent.parent / '.github_tokens.yml',
            Path(__file__).resolve().parent.parent.parent / '.github_tokens.yml',
            Path.home() / '.github_tokens.yml',
            Path.cwd() / '.github_tokens.yml',
        ]

        for config_path in config_paths:
            if config_path.exists():
                try:
                    with open(config_path, 'r') as f:
                        config = yaml.safe_load(f)
                        if config and 'tokens' in config:
                            self.tokens = [t for t in config['tokens'] if t and not t.startswith('ghp_token')]
                            if self.tokens:
                                ColoredLogger.success(f"Loaded {len(self.tokens)} tokens from {config_path}")
                                return
                except Exception as e:
                    ColoredLogger.warning(f"Error loading tokens from {config_path}: {e}")

        env_token = os.getenv('GITHUB_TOKEN')
        if env_token:
            self.tokens = [env_token]
            ColoredLogger.info("Using token from GITHUB_TOKEN environment variable")
        else:
            ColoredLogger.warning("No GitHub tokens configured. Rate limit: 60 requests/hour")

    def get_github_client(self):
        """Return a Github client authenticated with the next token (round-robin)."""
        if not self.tokens:
            client = Github()  # unauthenticated
            self._install_bounded_retry_adapter(client)
            return client

        token = self.tokens[self.current_index]
        self.current_index = (self.current_index + 1) % len(self.tokens)

        # Reuse the client already built for this token. Every PyGithub client
        # owns a persistent connection with its own requests.Session, and every
        # object it returns keeps a reference to it. The collectors rotate
        # before each search and timeline attempt and cache the issues, PRs and
        # commits they fetch. A fresh client per rotation would leave one
        # socket open per issue, until the process hits RLIMIT_NOFILE (EMFILE)
        # on a large repository. Rotation order, tokens and API calls stay the
        # same; only the connection is shared.
        client = self._clients.get(token)
        if client is None:
            client = Github(auth=Auth.Token(token))
            self._install_bounded_retry_adapter(client)
            self._clients[token] = client
        return client

    @staticmethod
    def _install_bounded_retry_adapter(github_client):
        """Replace PyGithub's internal HTTPAdapter with a bounded-retry one.

        Defense-in-depth against urllib3's default unbounded backoff. When
        GitHub returns 403/5xx with Retry-After headers, worker threads can
        sleep indefinitely in `urllib3.util.retry._sleep_backoff`. By capping
        total retries at 3 and ignoring Retry-After, we bound the max time
        spent on a single HTTP request — our own outer retry logic handles
        rate-limit waiting via `wait_for_rate_limit_reset`.
        """
        try:
            from urllib3.util.retry import Retry
            from requests.adapters import HTTPAdapter
        except Exception:
            return

        try:
            retry = Retry(
                total=3,
                connect=3,
                read=3,
                backoff_factor=0.5,
                status_forcelist=[500, 502, 503, 504],
                allowed_methods=frozenset({"GET", "HEAD"}),
                respect_retry_after_header=False,
                raise_on_status=False,
            )
            adapter = HTTPAdapter(max_retries=retry, pool_maxsize=20)
            requester = getattr(github_client, '_Github__requester', None)
            if requester is None:
                return
            session = getattr(requester, '_Requester__session', None)
            if session is None:
                return
            session.mount('https://', adapter)
            session.mount('http://', adapter)
        except Exception:
            pass

    @staticmethod
    def _core_remaining(rate_limit):
        """Read the remaining core budget across PyGithub API generations (H2).

        PyGithub < 2 returned an object exposing ``.core`` directly. PyGithub 2.x
        returns ``RateLimitOverview``, which exposes ``.resources.core`` and
        ``.rate`` instead and has no ``.core`` at all. The original lookup here
        was ``rate_limit.core.remaining`` inside a bare ``except Exception:
        continue``, so on PyGithub 2.x every token raised AttributeError, was
        skipped silently, and ``get_best_token`` always returned None.

        Raises AttributeError when no known shape matches, so a future API change
        fails loudly instead of silently disabling token selection again.
        """
        for getter in (
            lambda rl: rl.core.remaining,             # PyGithub < 2
            lambda rl: rl.resources.core.remaining,   # PyGithub 2.x
            lambda rl: rl.rate.remaining,             # last-resort overview
        ):
            try:
                return getter(rate_limit)
            except AttributeError:
                continue
        raise AttributeError(
            f"unrecognised rate-limit object: {type(rate_limit).__name__}"
        )

    def get_best_token(self):
        """Return the token with the highest remaining core rate-limit budget.

        Falls back to the first configured token when every probe fails, so a
        transient API problem degrades to "some token" rather than to None.
        """
        if not self.tokens:
            return None

        best_token = None
        best_remaining = -1

        for token in self.tokens:
            try:
                auth = Auth.Token(token)
                g = Github(auth=auth)
                remaining = self._core_remaining(g.get_rate_limit())
                if remaining > best_remaining:
                    best_remaining = remaining
                    best_token = token
            except Exception:
                continue

        return best_token if best_token is not None else self.tokens[0]

    def build_token_shards(self, workers: int) -> List[List[str]]:
        """Split the token pool across `workers` lists for parallel collectors.

        If `workers` exceeds the number of tokens, tokens wrap around so every
        worker still receives at least one.
        """
        if workers <= 0:
            return []
        if not self.tokens:
            return [[] for _ in range(workers)]

        shards = [[] for _ in range(workers)]
        for idx, token in enumerate(self.tokens):
            shards[idx % workers].append(token)

        for idx in range(workers):
            if not shards[idx]:
                shards[idx].append(self.tokens[idx % len(self.tokens)])
        return shards
