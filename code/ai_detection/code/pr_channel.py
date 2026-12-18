#!/usr/bin/env python3
"""Check whether a merged pull request establishes attribution for a commit.

Select a single PR merged into the saved history. Flag ambiguous links.
An agent branch prefix, label or account identifies an agent PR. A commit
qualifies when its author is the PR author or a recognised agent account.
The output records the selected PR and the decision for each commit.

Usage:
    python pr_channel.py --github-dir OUT/repos --out pr_channel.parquet [--repo-labels pr_labels.json]
"""
from __future__ import annotations

import argparse
import json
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

import agent_catalogue as C  # noqa: E402
import rules  # noqa: E402  (github_collection rules: agent_of_pr)

AGENT_ACCOUNT_IDS = set(C.AGENT_IDS_HCA)


def _is_agent_account(login, ident) -> bool:
    login = (login or "").lower()
    try:
        if ident is not None and not pd.isna(ident) and int(ident) in AGENT_ACCOUNT_IDS:
            return True
    except (TypeError, ValueError):
        pass
    return login.endswith("[bot]") and login.replace("[bot]", "") in C.AGENT_ACCOUNT_LOGINS


def _same_account(a_login, a_id, b_login, b_id) -> bool:
    def ok(x):
        return x is not None and not pd.isna(x)
    if ok(a_id) and ok(b_id):
        return int(a_id) == int(b_id)
    return bool(a_login) and bool(b_login) and str(a_login).lower() == str(b_login).lower()


def attribute(commits: pd.DataFrame, prs: pd.DataFrame, repo_labels: frozenset = frozenset()) -> pd.DataFrame:
    """Check the selected merged PR and the commit author. Keep the multiple-PR flag for diagnostics."""
    agent_prs: dict[int, dict] = {}
    for r in prs.to_dict("records"):
        pr = {"number": r["number"], "headRefName": r["head_ref"], "labels": json.loads(r.get("labels_json") or "[]"),
              "author_type": r["author_type"], "author_login": r["author_login"]}
        if bool(r.get("merged_into_snapshot")):
            agent = rules.agent_of_pr(pr, repo_labels)
            if agent:
                agent_prs[int(r["number"])] = {"agent": agent, "login": r["author_login"], "id": r.get("author_id")}
    out = []
    for c in commits.to_dict("records"):
        row = {"commit_hash": c["commit_hash"], "pr_number": None, "agent": None, "by_pr_author": False,
               "by_agent_account": False, "pr_channel_ai": False, "several_merged_prs": bool(c.get("pr_several_merged"))}
        sel = c.get("pr_selected")
        if c.get("found") and sel is not None and not pd.isna(sel) and int(sel) in agent_prs:
            a = agent_prs[int(sel)]
            row.update(pr_number=int(sel), agent=a["agent"])
            row["by_pr_author"] = _same_account(c.get("author_login"), c.get("author_id"), a["login"], a["id"])
            row["by_agent_account"] = _is_agent_account(c.get("author_login"), c.get("author_id"))
            row["pr_channel_ai"] = row["by_pr_author"] or row["by_agent_account"]
        out.append(row)
    return pd.DataFrame(out, columns=["commit_hash", "pr_number", "agent", "by_pr_author", "by_agent_account",
                                      "pr_channel_ai", "several_merged_prs"])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--github-dir", type=Path, required=True, help="the collection stage's repos/ directory")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--repo-labels", type=Path, default=None)
    args = ap.parse_args()
    labels = json.loads(args.repo_labels.read_text()) if args.repo_labels else {}
    parts = []
    for d in sorted(p for p in args.github_dir.iterdir() if (p / "DONE").exists()):
        meta = json.loads((d / "repository.json").read_text())
        df = attribute(pd.read_parquet(d / "commits.parquet"), pd.read_parquet(d / "prs.parquet"),
                       frozenset(labels.get(meta["full_name"], [])))
        df.insert(0, "full_name", meta["full_name"])
        parts.append(df)
    res = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    res.to_parquet(args.out, index=False)
    write_manifest(args.out.parent, "pr_channel", code_dirs=[_PACKAGE / "ai_detection" / "code",
                                                     _PACKAGE / "github_collection" / "code", _PACKAGE / "shared"],
                   configs=[x for x in (args.repo_labels, getattr(args, "declared_trailers", None)) if x],
                   snapshot=github_stage_snapshots(args.github_dir), inputs=github_stage_files(args.github_dir),
                   outputs=[args.out], name=f"{args.out.stem}_manifest.json")
    n = int(res["pr_channel_ai"].sum()) if len(res) else 0
    print(f"{len(parts)} repositories, {len(res)} commits, {n} attributed through the PR channel")
    return 0


if __name__ == "__main__":
    sys.exit(main())
