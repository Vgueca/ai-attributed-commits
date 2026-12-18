#!/usr/bin/env python3
"""Find repository instructions that may change how AI attribution is recorded.

At the saved revision, scan agent files, settings, hooks and workflows.
Record the first appearance of each matching instruction in Git history.
Reviewers classify the rows in config_events_to_classify.csv. The program
build_declarations.py then prepares trailer names, PR labels and dates
when attribution was prohibited or disabled.

Usage:
    python config_scan.py --repos frozen_heads.csv --work-dir WORK --out-dir OUT
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

_PACKAGE = Path(__file__).resolve().parents[2]
if str(_PACKAGE) not in sys.path:
    sys.path.insert(0, str(_PACKAGE))
from shared.git_snapshot import clone_at  # noqa: E402
from shared.provenance import write_manifest  # noqa: E402

ROOT_ITEMS = ["AGENTS.md", "AGENT.md", "CLAUDE.md", ".claude", ".claudeignore", "GEMINI.md", ".gemini", ".cursor",
              ".cursorrules", "CURSOR.md", ".codex", ".junie", ".kilocode", ".kiro", ".openhands", ".opencode", ".roo",
              ".clinerules", ".cline", "memory-bank", "memory_bank", ".continue", ".augment", ".aider.conf.yml",
              "CRUSH.md", "WARP.md", ".windsurf", ".windsurfrules", ".taskmaster", ".trae", ".specify", ".copilotignore",
              ".copilot"]
GITHUB_ITEMS = [".github/copilot-instructions.md", ".github/instructions", ".github/workflows"]
AUTOMATION_ITEMS = [".githooks", ".husky", "lefthook.yml", ".lefthook.yml", ".pre-commit-config.yaml"]
AGENT_ITEMS = set(ROOT_ITEMS) | {".github/copilot-instructions.md", ".github/instructions"}
TEXT_EXT = (".md", ".mdc", ".txt", ".json", ".toml", ".yml", ".yaml", ".sh")
SIGNING = re.compile(r"co-?authored|attribution|trailer|generated (?:with|by)|made with (?:cursor|claude)|claude-session|"
                     r"assisted-by|sign(?:ed|ing)? (?:the |your )?commits?|mention (?:of )?(?:claude|ai|anthropic|copilot|codex)|"
                     r"ai[- ]generated|includeCoAuthoredBy", re.I)
DCO_ONLY = re.compile(r"signed-off-by|sign-?off|\bdco\b", re.I)
AI_WORD = re.compile(r"\b(ai|agent|claude|anthropic|copilot|codex|cursor|gemini|llm|assistant|bot)\b", re.I)
NEGATION = re.compile(r"\b(?:never|do not|don't|dont|no|without|avoid|remove|omit|must not|should not)\b", re.I)
STRIP = re.compile(r"(co-?authored-by.*(sed|grep\s+-v|perl|awk|filter|remove|strip|delete))|"
                   r"((sed|grep\s+-v|perl|awk|filter|remove|strip|delete).*co-?authored-by)|"
                   r"(remove[-_ ]?labels?.*(codex|ai|agent|copilot|claude))|((codex|ai-generated).*remove[-_ ]?label)", re.I)
SETTINGS = ".claude/settings.json"
MAX_FILES, MAX_BYTES, MAX_VERSIONS = 300, 200_000, 200
EVENT_FIELDS = ["full_name", "file", "kind", "ai_word", "line", "first_seen_sha", "first_seen_date",
                "class", "redirect_tokens", "pro_labels", "note"]


def git(repo: Path, *args: str, timeout: int = 300) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, timeout=timeout)


def ls(repo: Path, ref: str, path: str = "") -> list[str]:
    args = ["ls-tree", "--name-only", ref] + (["--", path] if path else [])
    return [p for p in git(repo, *args).stdout.decode("utf-8", "replace").splitlines() if p]


def present_items(repo: Path, ref: str) -> list[str]:
    root = set(ls(repo, ref))
    items = [p for p in ROOT_ITEMS + AUTOMATION_ITEMS if p in root]
    if ".github" in root:
        gh = set(ls(repo, ref, ".github/"))
        items += [p for p in GITHUB_ITEMS if p in gh]
    return items


def list_files(repo: Path, ref: str, item: str) -> list[str]:
    out = git(repo, "ls-tree", "-r", "--name-only", ref, "--", item).stdout.decode("utf-8", "replace").splitlines()
    return [f for f in out if f.lower().endswith(TEXT_EXT) or "." not in f.rsplit("/", 1)[-1]][:MAX_FILES]


def show(repo: Path, ref: str, path: str) -> str:
    r = git(repo, "show", f"{ref}:{path}", timeout=120)
    return r.stdout[:MAX_BYTES].decode("utf-8", "replace") if r.returncode == 0 else ""


def settings_flags(text: str) -> dict:
    """Attribution switches in .claude/settings.json (Claude Code settings documentation)."""
    try:
        cfg = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return {"settings_parse_error": True}
    if not isinstance(cfg, dict):
        return {"settings_parse_error": True}
    attr = cfg.get("attribution")
    off = cfg.get("includeCoAuthoredBy") is False or attr is False or (
        isinstance(attr, dict) and (attr.get("commit") == "" or attr.get("commit") is False))
    return {"settings_attribution_off": bool(off),
            "settings_has_attribution_key": "attribution" in cfg or "includeCoAuthoredBy" in cfg}


def is_automation(path: str) -> bool:
    return path.startswith((".github/workflows", ".githooks", ".husky")) or "lefthook" in path or "pre-commit" in path


def classify_line(path: str, line: str) -> str | None:
    """Kind of an attribution-related line, or None."""
    s = line.strip()
    if not s:
        return None
    if is_automation(path):
        return "automation_strip" if STRIP.search(s) else None
    if SIGNING.search(s) and not (DCO_ONLY.search(s) and not AI_WORD.search(s)):
        return "instruction_negated" if NEGATION.search(s) else "instruction"
    return None


def file_versions(repo: Path, ref: str, path: str) -> list[tuple[str, str]]:
    """(sha, committer ISO date) of the commits touching ``path`` up to ``ref``, oldest first (capped)."""
    out = git(repo, "log", "--format=%H%x1f%cI", ref, "--", path, timeout=1800).stdout.decode("utf-8", "replace").splitlines()
    vers = [tuple(x.split("\x1f", 1)) for x in out if "\x1f" in x]
    return list(reversed(vers[:MAX_VERSIONS]))


def first_seen(repo: Path, ref: str, path: str, predicate) -> tuple[str | None, str | None]:
    """First version of ``path`` (oldest first) whose text satisfies ``predicate``."""
    for sha, date in file_versions(repo, ref, path):
        if predicate(show(repo, sha, path)):
            return sha, date
    return None, None


def scan_repository(repo: Path, full_name: str, ref: str) -> tuple[dict, list[dict]]:
    present = present_items(repo, ref)
    row = {"full_name": full_name, "frozen_head_sha": ref, "present": ";".join(present),
           "n_agent_items": len([p for p in present if p in AGENT_ITEMS]),
           "settings_attribution_off": False, "settings_off_since": None}
    files: list[str] = []
    for item in present:
        files += list_files(repo, ref, item)
    matches: list[dict] = []
    n_inst = n_neg = n_strip = 0
    for f in sorted(set(files)):
        text = show(repo, ref, f)
        if not text:
            continue
        if f == SETTINGS:
            flags = settings_flags(text)
            row.update(flags)
            if flags.get("settings_attribution_off"):
                sha, date = first_seen(repo, ref, f, lambda t: settings_flags(t).get("settings_attribution_off", False))
                row["settings_off_since"] = date
                matches.append({"full_name": full_name, "file": f, "kind": "settings_attribution_off",
                                "ai_word": True, "line": "attribution switched off", "first_seen_sha": sha,
                                "first_seen_date": date})
        for ln in text.splitlines():
            kind = classify_line(f, ln)
            if not kind:
                continue
            n_inst += kind.startswith("instruction")
            n_neg += kind == "instruction_negated"
            n_strip += kind == "automation_strip"
            ai = bool(AI_WORD.search(ln))
            sha = date = None
            if kind != "instruction" or ai:
                target = ln.strip()
                sha, date = first_seen(repo, ref, f, lambda t, target=target: target in t)
            matches.append({"full_name": full_name, "file": f, "kind": kind, "ai_word": ai, "line": ln.strip()[:400],
                            "first_seen_sha": sha, "first_seen_date": date})
    row.update(files_scanned=len(set(files)), attribution_lines=n_inst, attribution_lines_negated=n_neg,
               automation_strip_lines=n_strip, events_for_review=len(matches))
    return row, matches


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repos", type=Path, required=True, help="CSV full_name,frozen_head_sha")
    ap.add_argument("--work-dir", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--keep-clones", action="store_true")
    args = ap.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    with args.repos.open(newline="", encoding="utf-8") as handle:
        repos = [(r["full_name"], r["frozen_head_sha"].strip().lower()) for r in csv.DictReader(handle)]
    rows, events, failures = [], [], []
    for i, (name, sha) in enumerate(repos, 1):
        dest = args.work_dir / name.replace("/", "__")
        try:
            clone_at(name, sha, dest)
            row, matches = scan_repository(dest, name, sha)
            rows.append(row)
            events += matches
            print(f"[{i}/{len(repos)}] {name}: {row['n_agent_items']} agent items, {len(matches)} events", flush=True)
        except (subprocess.SubprocessError, RuntimeError, OSError) as exc:
            failures.append({"full_name": name, "error": str(exc)[:300]})
            print(f"[{i}/{len(repos)}] {name}: FAILED {exc}", flush=True)
        finally:
            if not args.keep_clones and dest.exists():
                shutil.rmtree(dest, ignore_errors=True)
    fields = sorted({k for r in rows for k in r}, key=lambda k: (k != "full_name", k))
    with (args.out_dir / "config_by_repo.csv").open("w", newline="", encoding="utf-8") as handle:
        w = csv.DictWriter(handle, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    with (args.out_dir / "config_events_to_classify.csv").open("w", newline="", encoding="utf-8") as handle:
        w = csv.DictWriter(handle, fieldnames=EVENT_FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(events)
    (args.out_dir / "config_scan_failures.json").write_text(json.dumps(failures, indent=2) + "\n", encoding="utf-8")
    write_manifest(args.out_dir, "config_scan", code_dirs=[_PACKAGE / "ai_detection" / "code", _PACKAGE / "shared"],
                   snapshot=dict(repos), inputs=[args.repos],
                   outputs=[args.out_dir / f for f in ("config_by_repo.csv", "config_events_to_classify.csv",
                                                       "config_scan_failures.json")])
    print(f"{len(rows)} repositories scanned, {len(events)} events, {len(failures)} failures")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
