"""Network helpers: transient-error retry decorator and a safe repo lookup.

Used by the GitHub-facing collectors to absorb SSL handshake failures,
connection resets, read timeouts and similar transient errors against
api.github.com without retrying real GitHub HTTP errors (rate limits, 404).
The repository lookup also retries GitHub 401 and 5xx answers (see
retry_on_github_glitch).
"""

import functools
import socket as _socket
import time

try:
    from requests.exceptions import (
        SSLError as _RequestsSSLError,
        ConnectionError as _RequestsConnectionError,
        Timeout as _RequestsTimeout,
        ChunkedEncodingError as _RequestsChunkedEncodingError,
    )
except ImportError:
    _RequestsSSLError = _RequestsConnectionError = _RequestsTimeout = _RequestsChunkedEncodingError = ()

try:
    from urllib3.exceptions import ProtocolError as _Urllib3ProtocolError
except ImportError:
    _Urllib3ProtocolError = ()

TRANSIENT_NETWORK_ERRORS = tuple(filter(None, (
    _RequestsSSLError,
    _RequestsConnectionError,
    _RequestsTimeout,
    _RequestsChunkedEncodingError,
    _Urllib3ProtocolError,
    _socket.timeout,
    _socket.gaierror,
    OSError,  # broadest fallback for connection-reset / EOF-while-reading
)))


def retry_on_transient_network(max_attempts: int = 4, base_delay: float = 5.0, max_delay: float = 180.0):
    """Decorator: retry the wrapped call on transient network errors with exponential backoff.

    Catches the SSL / connection-reset / read-timeout family that commonly hits
    api.github.com. Does NOT catch GitHub HTTP errors (403 rate limit, 404, etc.) —
    those are handled by the GitHub-specific retry paths in the collectors.

    Backoff: base_delay * 2**attempt, capped at max_delay.
    """
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            last_err = None
            for attempt in range(max_attempts):
                try:
                    return func(*args, **kwargs)
                except TRANSIENT_NETWORK_ERRORS as e:
                    err_str = str(e)
                    transient_signatures = (
                        "SSL", "EOF occurred", "Connection reset", "ConnectionError",
                        "Connection aborted", "Read timed out", "timeout",
                        "Max retries exceeded", "BadStatusLine", "RemoteDisconnected",
                        "Network is unreachable", "Temporary failure",
                    )
                    is_transient = (
                        isinstance(e, TRANSIENT_NETWORK_ERRORS[:-1])  # all except OSError
                        if len(TRANSIENT_NETWORK_ERRORS) > 1
                        else any(sig in err_str for sig in transient_signatures)
                    )
                    if not isinstance(e, OSError) or any(sig in err_str for sig in transient_signatures):
                        is_transient = True
                    if not is_transient:
                        raise
                    last_err = e
                    if attempt == max_attempts - 1:
                        break
                    delay = min(base_delay * (2 ** attempt), max_delay)
                    print(
                        f"[network-retry] {func.__name__}: {type(e).__name__}: "
                        f"{err_str[:140]} — retrying in {delay:.0f}s "
                        f"(attempt {attempt + 2}/{max_attempts})",
                        flush=True,
                    )
                    time.sleep(delay)
            if last_err is not None:
                raise last_err
            raise RuntimeError(f"{func.__name__} failed without raising — should not happen")
        return wrapper
    return decorator


try:
    from github import GithubException as _GithubException
except ImportError:
    _GithubException = None

# Answers that a request with a valid token can receive for some minutes during a GitHub incident.
GITHUB_GLITCH_STATUSES = (401, 500, 502, 503, 504)


def retry_on_github_glitch(max_attempts: int = 8, base_delay: float = 60.0, max_delay: float = 300.0):
    """Decorator: retry the wrapped call when GitHub answers 401 or 5xx.

    Two valid tokens received "401 Bad credentials" within the same minutes; one such answer to the repository
    lookup stopped a collection that had run for days. A token that is really revoked fails every attempt
    (about 27 minutes in total) and the error is raised as before. 403 (rate limit) and 404 are not retried here.
    """
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            for attempt in range(max_attempts):
                try:
                    return func(*args, **kwargs)
                except Exception as e:
                    status = getattr(e, "status", None)
                    if (_GithubException is None or not isinstance(e, _GithubException)
                            or status not in GITHUB_GLITCH_STATUSES or attempt == max_attempts - 1):
                        raise
                    delay = min(base_delay * (2 ** attempt), max_delay)
                    print(f"[github-retry] {func.__name__}: HTTP {status}; retrying in {delay:.0f}s "
                          f"(attempt {attempt + 2}/{max_attempts})", flush=True)
                    time.sleep(delay)
            raise RuntimeError(f"{func.__name__} failed without raising")
        return wrapper
    return decorator


@retry_on_github_glitch()
@retry_on_transient_network()
def safe_get_repo(github_client, repo_full_name: str):
    """github_client.get_repo wrapped with transient-network retry and a retry on GitHub 401/5xx answers."""
    return github_client.get_repo(repo_full_name)
