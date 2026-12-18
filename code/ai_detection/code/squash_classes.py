#!/usr/bin/env python3
"""Squash classes, squash purity and PR-level AI evidence of every corpus commit.

Squash class (from GitHub's records and the snapshot's history):
  squash_multi   the recorded merge commit of a merged PR with >= 2 commits (a corpus commit, hence in the
                 default branch's history), single-parent, whose subject ends with "(#N)" for that PR;
  squash_single  the same for a PR with one commit;
  probable       a single-parent commit whose subject ends with "(#N)" without a matching PR record;
  none           anything else.
For squash_multi, every inner commit and the PR's own title and description are read with the detector
(the same rules as for default-branch commits):
  purity_class   all_ai (every inner commit HCA), none_ai (no HCA and no candidate inner commit),
                 mixed (otherwise), truncated (GitHub returned only part of the inner commits);
  pr_level_ai    the PR's title or description is HCA, or the PR is an agent PR.
Eligibility for matching (squash purity rule):
  AI side       a multi-commit squash enters if purity_class == all_ai, or pr_level_ai, or its PR text is
                a candidate that the jury confirmed;
  control side  a multi-commit squash enters only if none of its inner commits is HCA or a candidate
                (inner candidates can be cleared by the jury) and the inner list is complete;
  single-commit squashes, probable squashes and other commits are not restricted by this rule.

Usage:
    python squash_classes.py --github-dir OUT/repos --out squash_classes.parquet \
        [--repo-labels pr_labels.json] [--declared-trailers declared_trailers.json]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

_PACKAGE = Path(__file__).resolve().parents[2]
if str(_PACKAGE) not in sys.path:
    sys.path.insert(0, str(_PACKAGE))
from shared.provenance import github_stage_files, github_stage_snapshots, write_manifest  # noqa: E402

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "github_collection" / "code"))

import rules  # noqa: E402  (github_collection rules)
from detector import detect_ai_attribution  # noqa: E402

SQUASH_SUFFIX = re.compile(r"\(#(\d+)\)\s*$")
COLUMNS = ["commit_hash", "squash_class", "pr_number", "n_inner", "n_inner_hca", "n_inner_ca", "inner_truncated",
           "purity_class", "pr_level_state", "pr_agent", "pr_level_ai"]


def _state(message: str, author: dict, committer: dict, declared: frozenset) -> int:
    return detect_ai_attribution(message or "", (author or {}).get("name") or "", (author or {}).get("email") or "",
                                 (committer or {}).get("name") or "", (committer or {}).get("email") or "",
                                 declared_trailers=declared).state


def classify(commits: pd.DataFrame, prs: pd.DataFrame, details: pd.DataFrame,
             repo_labels: frozenset = frozenset(), declared: frozenset = frozenset()) -> pd.DataFrame:
    # A corpus commit is in the snapshot's history, so "the PR's merge commit is this commit" already means
    # merged into the default branch; base branch names are not compared (default branches get renamed).
    merged = {}
    for r in prs.to_dict("records"):
        if r["merged"] and isinstance(r.get("merge_commit"), str) and r["merge_commit"]:
            merged[str(r["merge_commit"]).lower()] = r
    det = {int(r["number"]): r for r in details.to_dict("records")} if len(details) else {}
    rows = []
    for c in commits.to_dict("records"):
        h = str(c["commit_hash"]).lower()
        m = SQUASH_SUFFIX.search(c.get("subject") or "")
        single = c.get("n_parents") == 1
        pr = merged.get(h)
        row = dict.fromkeys(COLUMNS)
        row.update(commit_hash=c["commit_hash"], squash_class="none", pr_level_ai=False)
        if pr is not None and single and m and int(m.group(1)) == int(pr["number"]):
            row["pr_number"] = int(pr["number"])
            if int(pr.get("n_commits") or 0) >= 2:
                row["squash_class"] = "squash_multi"
                d = det.get(int(pr["number"]))
                if d is not None and d.get("found"):
                    inner = json.loads(d.get("inner_commits_json") or "[]")
                    states = [_state(x.get("message"), x.get("author"), x.get("committer"), declared) for x in inner]
                    hca, ca = states.count(1), states.count(-1)
                    truncated = bool(d.get("inner_truncated")) or not inner
                    row.update(n_inner=len(inner), n_inner_hca=hca, n_inner_ca=ca, inner_truncated=truncated)
                    row["purity_class"] = ("truncated" if truncated else "all_ai" if hca == len(inner)
                                           else "none_ai" if hca == 0 and ca == 0 else "mixed")
                    text = f"{d.get('title') or ''}\n\n{d.get('body') or ''}"
                    row["pr_level_state"] = _state(text, {}, {}, declared)
                else:
                    row.update(inner_truncated=True, purity_class="truncated")
                rule_pr = {"headRefName": pr["head_ref"], "labels": json.loads(pr.get("labels_json") or "[]"),
                           "author_type": pr["author_type"], "author_login": pr["author_login"]}
                row["pr_agent"] = rules.agent_of_pr(rule_pr, repo_labels)
                row["pr_level_ai"] = row["pr_level_state"] == 1 or row["pr_agent"] is not None
            else:
                row["squash_class"] = "squash_single"
        elif m and single:
            row["squash_class"] = "probable"
        rows.append(row)
    return pd.DataFrame(rows, columns=COLUMNS)


def eligible_ai(row: dict, pr_level_candidate_confirmed: bool = False) -> bool:
    """AI side of the squash purity rule (multi-commit squashes only; other commits are not restricted).

    PR-level evidence is HCA in the PR's title or description, an agent PR, or a candidate in the PR's text
    that the jury confirmed (``pr_level_candidate_confirmed``).
    """
    if row.get("squash_class") != "squash_multi":
        return True
    if row.get("purity_class") == "all_ai" or bool(row.get("pr_level_ai")):
        return True
    return row.get("pr_level_state") == -1 and pr_level_candidate_confirmed


def eligible_control(row: dict, inner_candidates_cleared: bool = False) -> bool:
    """Control side: a multi-commit squash with no HCA inner commit, no unresolved candidate, complete list."""
    if row.get("squash_class") != "squash_multi":
        return True
    if row.get("purity_class") == "truncated" or (row.get("n_inner_hca") or 0) > 0:
        return False
    return (row.get("n_inner_ca") or 0) == 0 or inner_candidates_cleared


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--github-dir", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--repo-labels", type=Path, default=None)
    ap.add_argument("--declared-trailers", type=Path, default=None)
    args = ap.parse_args()
    labels = json.loads(args.repo_labels.read_text()) if args.repo_labels else {}
    declared = json.loads(args.declared_trailers.read_text()) if args.declared_trailers else {}
    parts = []
    for d in sorted(p for p in args.github_dir.iterdir() if (p / "DONE").exists()):
        meta = json.loads((d / "repository.json").read_text())
        name = meta["full_name"]
        df = classify(pd.read_parquet(d / "commits.parquet"), pd.read_parquet(d / "prs.parquet"),
                      pd.read_parquet(d / "pr_details.parquet"),
                      frozenset(labels.get(name, [])), frozenset(t.lower() for t in declared.get(name, [])))
        df.insert(0, "full_name", name)
        parts.append(df)
    res = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=["full_name"] + COLUMNS)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    res.to_parquet(args.out, index=False)
    write_manifest(args.out.parent, "squash_classes", code_dirs=[_PACKAGE / "ai_detection" / "code",
                                                     _PACKAGE / "github_collection" / "code", _PACKAGE / "shared"],
                   configs=[x for x in (args.repo_labels, getattr(args, "declared_trailers", None)) if x],
                   snapshot=github_stage_snapshots(args.github_dir), inputs=github_stage_files(args.github_dir),
                   outputs=[args.out], name=f"{args.out.stem}_manifest.json")
    print(res["squash_class"].value_counts().to_dict() if len(res) else {})
    return 0


if __name__ == "__main__":
    sys.exit(main())
