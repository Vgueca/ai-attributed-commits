#!/usr/bin/env python3
"""Assign attribution sources and comparison groups by repository and commit.

Check unknown signatures first, then metadata, pull requests and reviewed
candidates. Squash and control screening rules can exclude a commit.
A full run requires a verdict for every candidate without PR attribution.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

PACKAGE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PACKAGE / "ai_detection" / "code"))

from squash_classes import eligible_ai, eligible_control  # noqa: E402

KEY = ["full_name", "commit_hash"]
OUT = ["full_name", "commit_hash", "ai", "ai_source", "agents", "mode", "submode", "arm", "reason", "ai_state",
       "pr_channel_ai", "candidate_label", "squash_class", "purity_class", "pr_level_ai"]


def _truthy(x) -> bool:
    return str(x).strip().lower() in ("true", "1")


def _flag(x) -> bool:
    """A stored boolean; a missing value is False (NaN is truthy in Python)."""
    return False if x is None or (isinstance(x, float) and pd.isna(x)) else bool(x)


def assemble(commits: pd.DataFrame, details: pd.DataFrame, channel: pd.DataFrame, squash: pd.DataFrame,
             verdicts: pd.DataFrame, allow_missing: bool = False) -> pd.DataFrame:
    det = details.set_index(KEY)
    ch = channel[channel["pr_channel_ai"].astype(bool)].drop_duplicates(KEY).set_index(KEY)
    sq = squash.drop_duplicates(KEY).set_index(KEY)
    labels = verdicts["final_label"].fillna("").astype(str).str.strip()
    bad = sorted(set(labels) - {"", "TP", "FP", "UNCLEAR"})
    if bad:
        raise SystemExit(f"verdicts with an invalid final_label: {bad}")
    decided = verdicts[labels != ""]
    v = dict(zip(zip(decided["full_name"], decided["commit_hash"]), labels[labels != ""]))
    inner_by_squash: dict[tuple, list[str]] = {}
    for (name, key), lab in v.items():
        if ":" in key and not key.endswith(":pr"):
            inner_by_squash.setdefault((name, key.split(":", 1)[0]), []).append(lab)
    rows, missing = [], []
    for name, h in zip(commits["full_name"], commits["commit_hash"]):
        d = det.loc[(name, h)] if (name, h) in det.index else None
        state = int(float(d["ai_state"])) if d is not None and str(d["ai_state"]).strip() else 0
        s = sq.loc[(name, h)].to_dict() if (name, h) in sq.index else {"squash_class": "none"}
        s = {k: (None if isinstance(x, float) and pd.isna(x) else x) for k, x in s.items()}
        row = {"full_name": name, "commit_hash": h, "ai_state": state, "pr_channel_ai": (name, h) in ch.index,
               "candidate_label": None, "squash_class": s.get("squash_class"), "purity_class": s.get("purity_class"),
               "pr_level_ai": _flag(s.get("pr_level_ai")),
               "agents": None, "mode": None, "submode": None, "ai_source": None, "reason": None}
        if d is not None and _truthy(d.get("unknown_ai_like")):
            rows.append({**row, "ai": False, "arm": "excluded", "reason": "unknown_signature"})
            continue
        if state == -1:
            row["candidate_label"] = v.get((name, h))
            # PR attribution takes precedence, so those candidates need no verdict.
            if row["candidate_label"] is None and not row["pr_channel_ai"]:
                missing.append((name, h))
        if state == 1:
            row.update(ai_source="hca", agents=d.get("ai_agents"), mode=d.get("ai_mode"), submode=d.get("ai_submode") or None)
        elif row["pr_channel_ai"]:
            row.update(ai_source="pr_channel", agents=ch.loc[(name, h)].get("agent"), mode="pr_channel")
        elif row["candidate_label"] == "TP":
            row.update(ai_source="ca_confirmed", agents=d.get("ai_agents"), mode="message_or_trailer_candidate")
        row["ai"] = row["ai_source"] is not None
        if row["ai"]:
            ok = eligible_ai(s, pr_level_candidate_confirmed=v.get((name, f"{h}:pr")) == "TP")
            row.update(arm="ai" if ok else "excluded", reason=None if ok else "squash_mixed_without_pr_evidence")
        elif state == -1 and row["candidate_label"] != "FP":
            row.update(arm="excluded", reason="candidate_unresolved")
        elif v.get((name, h)) in ("TP", "UNCLEAR"):
            row.update(arm="excluded", reason="control_screened_out")
        else:
            inner = inner_by_squash.get((name, h), [])
            cleared = (s.get("n_inner_ca") or 0) > 0 and len(inner) >= (s.get("n_inner_ca") or 0) \
                and all(lab == "FP" for lab in inner)
            ok = eligible_control(s, inner_candidates_cleared=cleared)
            row.update(arm="control" if ok else "excluded", reason=None if ok else "squash_with_ai_or_unresolved_inner")
        rows.append(row)
    if missing and not allow_missing:
        raise SystemExit(f"{len(missing)} candidate commits have no verdict, e.g. {missing[0]}")
    return pd.DataFrame(rows, columns=OUT)


def read_table(path: Path) -> pd.DataFrame:
    return pd.read_parquet(path) if path.suffix == ".parquet" else pd.read_csv(path, dtype=str, keep_default_na=False)


def read_verdicts(paths: list[Path]) -> pd.DataFrame:
    """The verdicts files joined; a key with two different labels stops the assembly."""
    v = pd.concat([read_table(p)[["full_name", "commit_hash", "final_label"]] for p in paths], ignore_index=True)
    v = v.drop_duplicates()
    dup = v[v.duplicated(["full_name", "commit_hash"], keep=False)]
    if len(dup):
        raise SystemExit(f"{dup[['full_name', 'commit_hash']].drop_duplicates().shape[0]} keys have two different "
                         f"verdicts, e.g. {dup.iloc[0][['full_name', 'commit_hash']].tolist()}")
    return v


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--commits", type=Path, required=True)
    ap.add_argument("--details-dir", type=Path, required=True)
    ap.add_argument("--pr-channel", type=Path, required=True)
    ap.add_argument("--squash", type=Path, required=True)
    ap.add_argument("--verdicts", type=Path, nargs="+", required=True,
                    help="one or more verdicts files (e.g. the candidates' and the screened controls')")
    ap.add_argument("--allow-missing", action="store_true", help="partial runs only: candidates without a verdict are excluded")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    commits = read_table(a.commits)[KEY]
    parts = [pd.read_csv(f, dtype=str, keep_default_na=False) for f in sorted(a.details_dir.glob("*.csv"))]
    details = pd.concat([p for p in parts if not p.empty], ignore_index=True)
    labels = assemble(commits, details, pd.read_parquet(a.pr_channel), pd.read_parquet(a.squash),
                      read_verdicts(a.verdicts), a.allow_missing)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    labels.to_parquet(a.out, index=False)
    print(labels.groupby(["arm", "reason"], dropna=False).size().to_string())
    n = int(((labels["ai_state"] == -1) & labels["pr_channel_ai"] & labels["candidate_label"].isna()).sum())
    print(f"candidates already AI by the PR channel, without a verdict (none needed): {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
