#!/usr/bin/env python3
"""Provenance manifests: which code, configuration and snapshot produced a stage's outputs.

Every stage writes a manifest next to its outputs (default ``manifest.json``) with:
  stage, creation time (UTC) and command line;
  code:        the package's git commit, whether the checkout had uncommitted changes, and a sha256 of
               every code and configuration file under the stage's code directories;
  environment: Python and git versions and the versions of the key libraries;
  config:      sha256 of the configuration files, and the stage's parameters;
  snapshot:    {repository: frozen_head_sha} of the repositories read;
  inputs and outputs: {path: {sha256, bytes}}.
``validate`` re-hashes the outputs (and the inputs that still exist) and lists every difference.

Usage (for shell stages):
    python provenance.py write --stage NAME --out-dir DIR [--code-dir D ...] [--config F ...] [--input F ...]
        [--output F ...] [--snapshot OWNER/NAME=SHA ...] [--param KEY=VALUE ...] [--name manifest.json]
    python provenance.py validate MANIFEST
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
CODE_SUFFIXES = {".py", ".sh", ".yml", ".yaml", ".json", ".sql"}
# Not code: tests and caches, and the run-time directories of the dataset pipeline, which clones the
# repositories into dataset_pipeline/code/repos and writes its array logs to dataset_pipeline/code/results.
SKIP_DIRS = {"tests", "__pycache__", "repos", "results"}
LIBRARIES = ("pandas", "numpy", "pyarrow", "PyYAML", "pydriller", "GitPython", "PyGithub", "requests", "dateparser",
             "tree-sitter", "scikit-learn")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def tree_sha256(dirs) -> str:
    """sha256 over (relative path, file sha256) of every code file under ``dirs``.

    The walk does not enter SKIP_DIRS or a git clone: their files are data, not code, and walking the clones
    of large repositories takes a long time on a shared file system."""
    digest = hashlib.sha256()
    files = []
    for d in dirs:
        for root, subdirs, names in os.walk(Path(d).resolve()):
            subdirs[:] = [s for s in subdirs
                          if s not in SKIP_DIRS and not os.path.exists(os.path.join(root, s, ".git"))]
            files += [p for p in (Path(root, n) for n in names) if p.suffix in CODE_SUFFIXES and p.is_file()]
    for p in sorted(set(files)):
        rel = p.relative_to(PACKAGE) if PACKAGE in p.parents else p
        digest.update(f"{rel}\0{sha256_file(p)}\n".encode())
    return digest.hexdigest()


def git_state() -> dict:
    def run(*args):
        r = subprocess.run(["git", "-C", str(PACKAGE), *args], capture_output=True, text=True)
        return r.stdout.strip() if r.returncode == 0 else None
    commit = run("rev-parse", "HEAD")
    status = run("status", "--porcelain", "--", ".")
    return {"commit": commit, "dirty": bool(status) if status is not None else None}


def environment() -> dict:
    from importlib import metadata
    versions = {}
    for lib in LIBRARIES:
        try:
            versions[lib] = metadata.version(lib)
        except metadata.PackageNotFoundError:
            versions[lib] = None
    git = subprocess.run(["git", "--version"], capture_output=True, text=True).stdout.strip()
    return {"python": platform.python_version(), "git": git, "libraries": versions}


def _files(paths) -> dict:
    out = {}
    for p in paths or []:
        p = Path(p)
        out[str(p)] = {"sha256": sha256_file(p), "bytes": p.stat().st_size} if p.is_file() else None
    return out


def write_manifest(out_dir, stage: str, *, code_dirs=(), params: dict | None = None, configs=(), snapshot=None,
                   inputs=(), outputs=(), name: str = "manifest.json") -> Path:
    """Write the manifest of a finished stage and return its path."""
    code_dirs = [Path(d) for d in code_dirs] or [PACKAGE / "shared"]
    manifest = {
        "stage": stage,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "argv": sys.argv,
        "code": {**git_state(), "dirs": [str(d.relative_to(PACKAGE)) if PACKAGE in d.resolve().parents else str(d)
                                         for d in code_dirs],
                 "tree_sha256": tree_sha256(code_dirs)},
        "environment": environment(),
        "config": {"files": _files(configs), "params": params or {}},
        "snapshot": dict(snapshot or {}),
        "inputs": _files(inputs),
        "outputs": _files(outputs),
    }
    path = Path(out_dir) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, indent=2, default=str) + "\n", encoding="utf-8")
    return path


def github_stage_snapshots(repos_dir) -> dict:
    """{full_name: frozen_head_sha} of the repositories the GitHub stage finished (``repos/`` directory)."""
    out = {}
    for d in sorted(Path(repos_dir).iterdir()):
        if (d / "DONE").exists():
            meta = json.loads((d / "repository.json").read_text())
            out[meta["full_name"]] = meta.get("frozen_head_sha")
    return out


def github_stage_files(repos_dir) -> list[Path]:
    """The table files of the repositories the GitHub stage finished."""
    files = []
    for d in sorted(Path(repos_dir).iterdir()):
        if (d / "DONE").exists():
            files += [d / f for f in ("repository.json", "commits.parquet", "prs.parquet", "pr_details.parquet",
                                      "issues.parquet") if (d / f).exists()]
    return files


def validate(manifest_path) -> list[str]:
    """Differences between the manifest and the files on disk (empty when everything matches)."""
    m = json.loads(Path(manifest_path).read_text())
    problems = []
    for section, required in (("outputs", True), ("inputs", False)):
        for p, rec in (m.get(section) or {}).items():
            f = Path(p)
            if rec is None:
                problems.append(f"{section}: {p} was missing when the manifest was written")
            elif not f.is_file():
                if required:
                    problems.append(f"{section}: {p} is missing")
            elif sha256_file(f) != rec["sha256"]:
                problems.append(f"{section}: {p} changed (sha256 differs)")
    if m.get("code", {}).get("dirty"):
        problems.append("code: the package checkout had uncommitted changes")
    return problems


def _pairs(values) -> dict:
    out = {}
    for v in values or []:
        k, _, val = v.partition("=")
        out[k] = val
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("write")
    w.add_argument("--stage", required=True)
    w.add_argument("--out-dir", type=Path, required=True)
    w.add_argument("--name", default="manifest.json")
    for flag in ("--code-dir", "--config", "--input", "--output", "--snapshot", "--param"):
        w.add_argument(flag, action="append", default=[])
    v = sub.add_parser("validate")
    v.add_argument("manifest", type=Path)
    args = ap.parse_args()
    if args.cmd == "write":
        path = write_manifest(args.out_dir, args.stage, code_dirs=args.code_dir, params=_pairs(args.param),
                              configs=args.config, snapshot=_pairs(args.snapshot), inputs=args.input,
                              outputs=args.output, name=args.name)
        print(path)
        return 0
    problems = validate(args.manifest)
    for p in problems:
        print(p)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
