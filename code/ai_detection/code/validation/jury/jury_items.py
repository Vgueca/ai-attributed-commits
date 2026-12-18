#!/usr/bin/env python3
"""Build the jury input for eligible commits, PR descriptions and inner commits.

Supply --pr-channel to omit candidates already attributed through a PR.
The item key is a commit hash, <squash>:pr or <squash>:<inner hash>.
Control screening applies the same jury in a separate step.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

from detector import detect_ai_attribution  # noqa: E402

COLUMNS = ["full_name", "commit_hash", "kind", "squash_commit", "ai_state", "ai_agents", "ai_evidence_json",
           "ai_spans_json", "commit_message", "commit_date", "author_name", "author_email", "committer_name",
           "committer_email"]


def _item(full_name: str, key: str, kind: str, squash: str, message: str, author: dict, committer: dict,
            declared: frozenset, date: str = "") -> dict:
    r = detect_ai_attribution(message or "", (author or {}).get("name") or "", (author or {}).get("email") or "",
                                 (committer or {}).get("name") or "", (committer or {}).get("email") or "",
                                 declared_trailers=declared)
    return {"full_name": full_name, "commit_hash": key, "kind": kind, "squash_commit": squash, "ai_state": r.state,
            "ai_agents": ";".join(r.agents), "ai_evidence_json": json.dumps(r.evidence),
            "ai_spans_json": json.dumps(r.spans), "commit_message": message or "", "commit_date": date,
            "author_name": (author or {}).get("name") or "", "author_email": (author or {}).get("email") or "",
            "committer_name": (committer or {}).get("name") or "", "committer_email": (committer or {}).get("email") or ""}


def build(details: pd.DataFrame, squash: pd.DataFrame, pr_details: dict[str, pd.DataFrame],
          declared: dict[str, frozenset], pr_channel: set | None = None) -> pd.DataFrame:
    """pr_channel: (full_name, hash) of commits the PR channel already attributes to AI; they need no judgement
    (the annotated population left them out too)."""
    rows = []
    ca = details[(pd.to_numeric(details["ai_state"], errors="coerce") == -1)
                 & ~details["unknown_ai_like"].astype(str).str.lower().isin(["true", "1"])]
    if pr_channel:
        ca = ca[[(n, h.lower()) not in pr_channel for n, h in zip(ca["full_name"], ca["commit_hash"])]]
    for r in ca.to_dict("records"):
        rows.append({**{c: r.get(c, "") for c in COLUMNS}, "kind": "commit", "squash_commit": ""})
    multi = squash[squash["squash_class"] == "squash_multi"]
    for s in multi.to_dict("records"):
        name, h = s["full_name"], s["commit_hash"]
        det = pr_details.get(name)
        if det is None or pd.isna(s.get("pr_number")):
            continue
        d = det[det["number"] == int(s["pr_number"])]
        if d.empty:
            continue
        d = d.iloc[0]
        dec = declared.get(name, frozenset())
        if s.get("pr_level_state") == -1 and s.get("purity_class") != "all_ai" and not s.get("pr_agent"):
            text = f"{d.get('title') or ''}\n\n{d.get('body') or ''}"
            rows.append(_item(name, f"{h}:pr", "pr_text", h, text, {}, {}, dec))
        if (s.get("n_inner_hca") or 0) == 0 and (s.get("n_inner_ca") or 0) > 0 and s.get("purity_class") != "truncated":
            for x in json.loads(d.get("inner_commits_json") or "[]"):
                item = _item(name, f"{h}:{x['oid']}", "inner", h, x.get("message"), x.get("author"),
                               x.get("committer"), dec)
                if item["ai_state"] == -1:
                    rows.append(item)
    return pd.DataFrame(rows, columns=COLUMNS)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--details-dir", type=Path, required=True)
    ap.add_argument("--github-dir", type=Path, required=True)
    ap.add_argument("--squash", type=Path, required=True)
    ap.add_argument("--repos", type=Path, required=True, help="processing.csv (column full_name)")
    ap.add_argument("--declared-trailers", type=Path, default=None)
    ap.add_argument("--pr-channel", type=Path, default=None,
                    help="pr_channel.parquet: CA commits already AI by the PR channel are left out")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    repos = set(pd.read_csv(a.repos)["full_name"])
    parts = [pd.read_csv(f, dtype=str, keep_default_na=False) for f in sorted(a.details_dir.glob("*.csv"))]
    details = pd.concat([p for p in parts if not p.empty], ignore_index=True)
    details = details[details["full_name"].isin(repos)]
    squash = pd.read_parquet(a.squash)
    squash = squash[squash["full_name"].isin(repos)]
    pr_details = {}
    for name in repos:
        f = a.github_dir / name.replace("/", "__") / "pr_details.parquet"
        if f.exists():
            pr_details[name] = pd.read_parquet(f)
    declared = {k: frozenset(t.lower() for t in v)
                for k, v in (json.loads(a.declared_trailers.read_text()) if a.declared_trailers else {}).items()}
    channel = None
    if a.pr_channel:
        ch = pd.read_parquet(a.pr_channel, columns=["full_name", "commit_hash", "pr_channel_ai"])
        ch = ch[ch["pr_channel_ai"].astype(bool)]
        channel = set(zip(ch["full_name"], ch["commit_hash"].str.lower()))
    items = build(details, squash, pr_details, declared, channel)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    items.to_csv(a.out, index=False)
    print(items["kind"].value_counts().to_dict())
    return 0


if __name__ == "__main__":
    sys.exit(main())
