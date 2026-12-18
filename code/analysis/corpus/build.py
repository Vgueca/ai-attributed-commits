#!/usr/bin/env python3
"""Join each repository's commit metrics, labels and developer identifiers.

The output has one Parquet row group per repository. Every retained commit
needs a label. match_day_index counts UTC calendar days since 1970-01-01.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from analysis.outcome_metrics import METRICS, metric_columns

LABEL_COLUMNS = ["arm", "ai_source", "agents", "mode", "submode", "reason"]
PERSON_COLUMNS = ["person_strict", "person_loose", "principal_strict", "principal_loose", "principal_rule"]
FIX_COLUMNS = ["fix_a1", "fix_a2", "fix_b", "fix_c", "fix_c_subject", "fix_d", "fix_cites_issue", "fix_step1a"]
FIX_REASON = "fix_excluded"               # why a candidate fix was excluded (revert, non_bug_prefix, test_only), or empty
FLAG_COLUMNS = ["large_change_metric_skip"]


def dataset_path(results: Path, full_name: str) -> Path:
    owner, repo = full_name.split("/", 1)
    return results / f"{owner}_{repo}" / "metrics" / "results" / "dataset_with_metrics.csv"


def match_day_index(dates: pd.Series) -> pd.Series:
    """Whole days since 1970-01-01 (UTC) of the commit date (epoch seconds or ISO text)."""
    numeric = pd.to_numeric(dates, errors="coerce")
    if numeric.notna().sum() >= max(1, int(0.8 * dates.notna().sum())):
        dt = pd.to_datetime(numeric, unit="s", errors="coerce", utc=True)
    else:
        dt = pd.to_datetime(dates, errors="coerce", utc=True)
    days = dt.dt.tz_convert("UTC").dt.tz_localize(None).astype("datetime64[ns]").astype("int64") // 86_400_000_000_000
    return days.where(dt.notna()).astype("Float64").astype(float)


def repo_table(df: pd.DataFrame, full_name: str, labels: pd.DataFrame, persons: pd.DataFrame | None,
               require_all_metrics: bool) -> pd.DataFrame:
    metrics = metric_columns(df.columns)
    if require_all_metrics and len(metrics) != len(METRICS):
        missing = sorted(set(METRICS) - set(metrics))
        raise ValueError(f"{full_name}: {len(missing)} metrics missing, e.g. {missing[:5]}")
    df = df.assign(commit_hash=df["commit_hash"].astype(str).str.lower())
    lab = labels.assign(commit_hash=labels["commit_hash"].astype(str).str.lower())
    m = df.merge(lab[["commit_hash", *LABEL_COLUMNS]], on="commit_hash", how="left", validate="one_to_one")
    if m["arm"].isna().any():
        raise ValueError(f"{full_name}: {int(m['arm'].isna().sum())} commits without a final AI label")
    if persons is not None:
        per = persons.assign(commit_hash=persons["commit_hash"].astype(str).str.lower())
        m = m.merge(per[["commit_hash", *PERSON_COLUMNS]], on="commit_hash", how="left", validate="one_to_one")
        if m["person_strict"].isna().any():
            raise ValueError(f"{full_name}: {int(m['person_strict'].isna().sum())} commits without a person")
    out = pd.DataFrame({"project": full_name, "commit_hash": m["commit_hash"], "date": m["date"].astype(str),
                        "match_day_index": match_day_index(m["date"])})
    for c in LABEL_COLUMNS:
        out[c] = m[c].astype("string")
    for c in ("buggy", "fix"):
        out[c] = pd.to_numeric(m[c], errors="coerce")
    for c in FIX_COLUMNS + FLAG_COLUMNS:
        if c in m:
            out[c] = m[c].map(lambda v: str(v).strip().lower() in ("true", "1")) if (m[c].dtype == object or pd.api.types.is_string_dtype(m[c])) else m[c].astype(bool)
    if FIX_REASON in m:
        out[FIX_REASON] = m[FIX_REASON].astype(object).where(m[FIX_REASON].notna(), "").astype(str).astype("string")
    if persons is not None:
        for c in PERSON_COLUMNS:
            out[c] = m[c] if c == "principal_rule" else pd.to_numeric(m[c]).astype("int64")
    for c in metrics:
        out[c] = pd.to_numeric(m[c], errors="coerce").astype(float)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--results", type=Path, required=True)
    ap.add_argument("--repos", type=Path, required=True, help="processing.csv of the repository selection")
    ap.add_argument("--labels", type=Path, required=True)
    ap.add_argument("--persons", type=Path, default=None)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--allow-missing-metrics", action="store_true", help="allow partial runs with missing metric columns")
    ap.add_argument("--exclude-commits", type=Path, nargs="+", default=None,
                    help="CSV files (full_name, commit_hash) of dataset commits left out of the corpus")
    a = ap.parse_args()
    drop: dict[str, set] = {}
    for f in a.exclude_commits or []:
        for n, h in pd.read_csv(f, usecols=["full_name", "commit_hash"], dtype=str).itertuples(index=False):
            drop.setdefault(n, set()).add(h.lower())
    repos = pd.read_csv(a.repos)["full_name"].tolist()
    labels = pd.read_parquet(a.labels)
    persons = pd.read_parquet(a.persons) if a.persons else None
    a.out.parent.mkdir(parents=True, exist_ok=True)
    tmp = a.out.with_suffix(".tmp")
    writer, counts = None, []
    try:
        for name in repos:
            df = pd.read_csv(dataset_path(a.results, name), low_memory=False, dtype={"commit_hash": str})
            gone = df["commit_hash"].str.lower().isin(drop.get(name, set()))
            df = df[~gone]
            t = repo_table(df, name, labels[labels["full_name"] == name],
                           persons[persons["full_name"] == name] if persons is not None else None,
                           require_all_metrics=not a.allow_missing_metrics)
            table = pa.Table.from_pandas(t, preserve_index=False)
            if writer is None:
                writer = pq.ParquetWriter(tmp, table.schema, compression="snappy")
            writer.write_table(table.cast(writer.schema, safe=False))
            counts.append({"full_name": name, "commits": len(t), "left_out": int(gone.sum()),
                           **t["arm"].value_counts().to_dict()})
    finally:
        if writer is not None:
            writer.close()
    if writer is None:
        raise SystemExit("no repository written")
    tmp.replace(a.out)
    c = pd.DataFrame(counts).fillna(0)
    c.to_csv(a.out.with_name(a.out.stem + "_counts.csv"), index=False)
    print(c.drop(columns="full_name").sum().to_string())
    return 0


if __name__ == "__main__":
    sys.exit(main())
