#!/usr/bin/env python3
"""Check inputs and tools before processing repositories in a batch.

The pipeline calls check_inputs and check_tools. These verify the saved
Git revisions, GitHub records, observation date, detector files and tools.
The standalone command also checks the token pool and can write a report.
It returns a nonzero exit status if required inputs or tools are missing.

Usage:
    python preflight.py --manifest MANIFEST.csv --mode full --max-parallel N --end-date YYYY-MM-DD \
        [--result-base DIR] [--report FILE] [--token-hours 48]
"""
from __future__ import annotations

import argparse
import importlib
import json
import os
import re
try:
    import resource
except ImportError:  # Unix only
    resource = None
import shutil
import subprocess
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

SHA = re.compile(r"^[0-9a-f]{40}$")
TOKEN = re.compile(r"(gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|\b[0-9a-f]{40}\b)")
# Module -> minimum version (None: any). The pipeline's imports, and pySZZ's dateparser requirement.
MODULES = {"pandas": None, "numpy": None, "pyarrow": None, "yaml": None, "git": None, "pydriller": None,
           "github": None, "requests": None, "javalang": None, "tree_sitter_languages": None,
           "dateparser": (1, 1)}
CA_VARS = ("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE")
MIN_OPEN_FILES = 4096


def read_manifest(path: Path) -> list[tuple[str, str]]:
    out = []
    for line in path.read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        owner, _, repo = line.replace("/", ",").partition(",")
        out.append((owner.strip(), repo.strip()))
    return out


def frozen_heads(path: Path) -> dict[str, str]:
    heads = {}
    for i, line in enumerate(path.read_text().splitlines()):
        parts = [p.strip() for p in line.split(",")]
        if i == 0 and parts[0] == "full_name":
            continue
        if len(parts) >= 2:
            heads[parts[0].casefold()] = parts[1].lower()
    return heads


def pipeline_frozen_head(path: Path, name: str) -> str:
    """The snapshot as the pipeline reads it (snapshot.frozen_head_for), or "" when it reads none."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from snapshot import frozen_head_for
    return frozen_head_for(path, name) or ""


def detail_files(details: Path, owner: str, repo: str) -> list[Path]:
    """The rule of STEP 3b: <owner>_<repo>__<digest>.csv or <owner>-<repo>__<digest>.csv."""
    return sorted(set(details.glob(f"{owner}_{repo}__*.csv")) | set(details.glob(f"{owner}-{repo}__*.csv")))


def token_count(path: Path) -> int:
    return len(set(TOKEN.findall(path.read_text(errors="replace"))))


def observation_end(details: Path) -> str | None:
    manifest = details.parent / "manifest.json"
    if not manifest.is_file():
        return None
    try:
        return json.loads(manifest.read_text()).get("observation_end")
    except (OSError, ValueError):
        return None


def check_inputs(repos: list[tuple[str, str]], env: dict, mode: str, end_date: str | None) -> tuple[list, list]:
    errors, rows = [], []
    full = mode == "full"
    heads = None
    if env.get("FROZEN_HEADS_FILE"):
        p = Path(env["FROZEN_HEADS_FILE"])
        heads = frozen_heads(p) if p.is_file() else None
        if heads is None:
            errors.append(f"FROZEN_HEADS_FILE is not a file: {p}")
    elif full:
        errors.append("FROZEN_HEADS_FILE is not set (a full run reads every repository at its census snapshot)")
    gh = Path(env["GITHUB_STAGE_DIR"]) if env.get("GITHUB_STAGE_DIR") else None
    if gh is None and full:
        errors.append("GITHUB_STAGE_DIR is not set (STEP 1c reads the GitHub stage)")
    details = Path(env["AI_DETAILS_DIR"]) if env.get("AI_DETAILS_DIR") else None
    if full and (details is None or not details.is_dir()):
        errors.append(f"AI_DETAILS_DIR is not set or not a directory: {details}")
        details = None
    if full:
        dt = env.get("DECLARED_TRAILERS_FILE")
        try:
            if not dt or not isinstance(json.loads(Path(dt).read_text()), dict):
                raise ValueError
        except (OSError, ValueError):
            errors.append(f"DECLARED_TRAILERS_FILE is not set or not a JSON object: {dt}")
        if not end_date:
            errors.append("--end-date is required in full mode (the observation end of detection)")
        elif details is not None:
            obs = observation_end(details)
            if obs is None:
                errors.append(f"no observation end in {details.parent / 'manifest.json'} to compare with --end-date")
            elif obs != end_date:
                errors.append(f"--end-date {end_date} differs from the detection's observation end {obs}")
    for owner, repo in repos:
        name, problems = f"{owner}/{repo}", []
        if heads is not None:
            sha = heads.get(name.casefold())
            if not sha or not SHA.match(sha):
                problems.append("no frozen head")
            elif not SHA.match(pipeline_frozen_head(Path(env["FROZEN_HEADS_FILE"]), name)):
                problems.append("frozen head unreadable by the pipeline (snapshot.py)")
        if gh is not None and not (gh / "repos" / f"{owner}__{repo}" / "DONE").is_file():
            problems.append("GitHub stage not DONE")
        if details is not None:
            n = len(detail_files(details, owner, repo))
            if n != 1:
                problems.append(f"{n} detail files")
        rows.append((name, problems))
    return errors, rows


def check_tokens(env: dict, max_parallel: int) -> tuple[list, list]:
    errors, warnings = [], []
    pool = env.get("TOKEN_POOL_FILE")
    if not pool or not Path(pool).is_file() or not os.access(pool, os.R_OK):
        return [f"TOKEN_POOL_FILE is not set or not readable: {pool}"], warnings
    n = token_count(Path(pool))
    sharding = env.get("TOKEN_SHARDING", "1") == "1"
    if n == 0:
        errors.append("TOKEN_POOL_FILE holds no token")
    elif sharding and n < max_parallel:
        errors.append(f"{n} distinct tokens for --max-parallel {max_parallel}: two running tasks would share a token")
    elif not sharding:
        warnings.append("TOKEN_SHARDING is not 1: every task uses the whole pool")
    return errors, warnings + [f"token pool: {n} distinct tokens (values not shown)"]


def token_expiry(token: str) -> datetime | None:
    """Expiry of a token from GitHub's response header; None when the token does not expire."""
    req = urllib.request.Request("https://api.github.com/rate_limit",
                                 headers={"Authorization": f"token {token}", "User-Agent": "pipeline-preflight"})
    with urllib.request.urlopen(req, timeout=20) as r:
        value = r.headers.get("github-authentication-token-expiration")
    return datetime.strptime(value, "%Y-%m-%d %H:%M:%S %Z").replace(tzinfo=timezone.utc) if value else None


def check_token_expiry(path: Path, hours: float, expiry=token_expiry, now: datetime | None = None) -> tuple[list, list]:
    """Tokens that expire within `hours` (or cannot be checked) are errors; shown by their last 4 characters."""
    errors, info = [], []
    limit = (now or datetime.now(timezone.utc)) + timedelta(hours=hours)
    first = None
    for tok in sorted(set(TOKEN.findall(path.read_text(errors="replace")))):
        try:
            when = expiry(tok)
        except Exception as exc:  # noqa: BLE001 - an unreachable or rejected token is a finding
            errors.append(f"token ...{tok[-4:]}: expiry not checked ({type(exc).__name__})")
            continue
        if when is not None and when < limit:
            errors.append(f"token ...{tok[-4:]} expires {when:%Y-%m-%d %H:%M} UTC, within {hours:g} h")
        elif when is not None:
            first = when if first is None or when < first else first
    info.append(f"token expiry: none within {hours:g} h" if not errors else "token expiry: see errors")
    if first is not None:
        info.append(f"first expiry among the remaining tokens: {first:%Y-%m-%d %H:%M} UTC")
    return errors, info


def check_tools() -> tuple[list, list]:
    errors, info = [], []
    try:
        out = subprocess.run(["git", "--version"], capture_output=True, text=True, check=True).stdout
        version = tuple(int(x) for x in re.findall(r"\d+", out)[:2])
        (errors if version < (2, 23) else info).append(f"git {'.'.join(map(str, version))}")
    except (OSError, subprocess.CalledProcessError, ValueError):
        errors.append("git not found")
    srcml = shutil.which("srcml")
    (info if srcml else errors).append(f"srcml {'at ' + srcml if srcml else 'not on the PATH'}")
    for module, minimum in MODULES.items():
        try:
            mod = importlib.import_module(module)
        except Exception as exc:  # noqa: BLE001 - any import failure is a finding
            errors.append(f"python module {module}: {type(exc).__name__}")
            continue
        version = getattr(mod, "__version__", "")
        if minimum and tuple(int(x) for x in re.findall(r"\d+", version)[:2]) < minimum:
            errors.append(f"python module {module} {version} < {'.'.join(map(str, minimum))}")
        else:
            info.append(f"{module} {version}".strip())
    return errors, info


def first(names: list[str], n: int = 5) -> str:
    """The first n names, and how many more there are."""
    return ", ".join(names[:n]) + (f" and {len(names) - n} more" if len(names) > n else "")


def check_host(env: dict, repos: list[tuple[str, str]], result_base: Path | None) -> list:
    warnings = [f"{v} is set (it must name a readable CA bundle)" for v in CA_VARS if env.get(v)]
    if resource is None:
        warnings.append("Open-file limit unavailable on this platform")
    else:
        soft, _ = resource.getrlimit(resource.RLIMIT_NOFILE)
        if soft != resource.RLIM_INFINITY and soft < MIN_OPEN_FILES:
            warnings.append(f"open-file limit {soft} < {MIN_OPEN_FILES} on this machine")
    if result_base is not None and result_base.is_dir():
        done = [f"{o}/{r}" for o, r in repos if (result_base / f"{o}_{r}" / "SUCCESS").is_file()]
        partial = [f"{o}/{r}" for o, r in repos if (result_base / f"{o}_{r}").is_dir()
                   and not (result_base / f"{o}_{r}" / "SUCCESS").is_file()]
        if done:
            warnings.append(f"{len(done)} repositories already have SUCCESS and will be skipped: {first(done)}")
        if partial:
            warnings.append(f"{len(partial)} repositories have a partial result that the pipeline moves aside: {first(partial)}")
    return warnings


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--manifest", type=Path, required=True, help="one owner,repo (or owner/repo) per line")
    ap.add_argument("--mode", default="full")
    ap.add_argument("--max-parallel", type=int, required=True)
    ap.add_argument("--end-date", default=None)
    ap.add_argument("--result-base", type=Path, default=None)
    ap.add_argument("--report", type=Path, default=None)
    ap.add_argument("--token-hours", type=float, default=0,
                    help="fail when a token expires within this many hours (0: not checked; needs network)")
    a = ap.parse_args()
    env = dict(os.environ)
    repos = read_manifest(a.manifest)
    errors, rows = check_inputs(repos, env, a.mode, a.end_date)
    tok_errors, tok_info = check_tokens(env, a.max_parallel)
    if a.token_hours and not tok_errors:
        exp_errors, exp_info = check_token_expiry(Path(env["TOKEN_POOL_FILE"]), a.token_hours)
        tok_errors, tok_info = tok_errors + exp_errors, tok_info + exp_info
    tool_errors, tool_info = check_tools()
    warnings = check_host(env, repos, a.result_base or (Path(env["RESULT_BASE"]) if env.get("RESULT_BASE") else None))
    errors += tok_errors + tool_errors
    failed_repos = sum(1 for _, p in rows if p)
    lines = [f"pre-flight: {len(repos)} repositories, mode {a.mode}, max parallel {a.max_parallel}, "
             f"end date {a.end_date}"]
    lines += [f"  {'OK  ' if not p else 'FAIL'} {name}{'' if not p else ': ' + '; '.join(p)}" for name, p in rows]
    lines += [f"  info: {x}" for x in tool_info + tok_info]
    lines += [f"  WARNING: {x}" for x in warnings]
    lines += [f"  ERROR: {x}" for x in errors]
    if failed_repos:
        lines.append(f"  ERROR: {failed_repos} repositories with a missing input (FAIL above)")
    ok = not errors and not failed_repos
    lines.append("pre-flight PASSED" if ok else "pre-flight FAILED: nothing should run")
    text = "\n".join(lines)
    print(text)
    if a.report:
        a.report.parent.mkdir(parents=True, exist_ok=True)
        a.report.write_text(text + "\n")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
