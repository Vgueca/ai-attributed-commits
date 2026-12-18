#!/usr/bin/env python3
"""Check a repository's output before marking it complete.

Require a readable, nonempty table with the 451 metric columns, the
expected family counts and the attribution and defect label columns.
When detector details are supplied, they bound the provisional AI count.
Flag repositories with bug-inducing labels but no recorded fix.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

EXPECTED_METRIC_COUNT = 451
EXPECTED_FAMILIES = {
    "size_diffusion": 56,
    "history_experience": 18,
    "code_complexity": 26,
    "lexical_style": 207,
    "comments_formatting_layout": 144,
}
AI_COLUMNS = ("ai_attribution", "explicit_ai_used")

results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> bool:
    results.append((name, ok, detail))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name:<34} {detail}")
    return ok


def accepted_states() -> set[str]:
    """The detector states that lookup_ai_commits.py marks as AI (same variable, default and parsing)."""
    raw = os.environ.get("AI_DETAILS_ACCEPTED_STATES", "1")
    return {s.strip() for s in raw.split(",") if s.strip()}


def expected_ai_count(details_dir: Path, owner: str, repo: str) -> int | None:
    """Rows in an accepted state that the detector recorded for this repository.

    Same file resolution (`<owner>_<repo>__<digest>.csv`) and accepted states as lookup_ai_commits.py.
    Returns None when the inventory cannot be resolved; the caller reports it.
    """
    import csv

    csv.field_size_limit(min(sys.maxsize, 2**31 - 1))
    candidates = []
    for pattern in (f"{owner}_{repo}__*.csv", f"{owner}-{repo}__*.csv"):
        candidates.extend(sorted(details_dir.glob(pattern)))
    files = sorted({c for c in candidates if c.is_file()})
    if len(files) != 1:
        return None                      # none, or two scans of one repository
    path = files[0]

    states = accepted_states()
    accepted = 0
    with path.open(encoding="utf-8", errors="replace", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            state = str(row.get("ai_state", "")).strip()
            if state in states:
                accepted += 1
    return accepted


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dataset", required=True, help="dataset_with_metrics.csv")
    parser.add_argument("--owner", required=True)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--details-dir", default=None,
                        help="detector details directory, for the AI-count cross-check")
    parser.add_argument("--json", default=None, help="write a machine-readable report here")
    parser.add_argument("--allow-zero-ai", action="store_true",
                        help="permit an all-zero AI column (only for a repository genuinely without AI commits)")
    args = parser.parse_args()

    print("=" * 70)
    print(f"  end-state validation: {args.owner}/{args.repo}")
    print("=" * 70)

    dataset = Path(args.dataset)
    if not dataset.is_file():
        check("dataset exists", False, str(dataset))
        return 1

    try:
        import pandas as pd
        df = pd.read_csv(dataset, low_memory=False)
    except Exception as exc:
        check("dataset parses", False, f"{type(exc).__name__}: {exc}")
        return 1

    check("dataset exists", True, f"{dataset}")
    rows_ok = check("dataset is non-empty", len(df) > 0, f"{len(df):,} rows, {len(df.columns)} columns")

    # --- metric contract -------------------------------------------------
    metrics_dir = Path(__file__).resolve().parent / "metrics"
    metric_ok = False
    try:
        sys.path.insert(0, str(metrics_dir))
        import registry
        import taxonomy
        present = [m for m in registry.ALL_METRICS_LIST if m in df.columns]
        missing = [m for m in registry.ALL_METRICS_LIST if m not in df.columns]
        metric_ok = check(
            "451-metric contract",
            len(present) == EXPECTED_METRIC_COUNT,
            f"{len(present)}/{EXPECTED_METRIC_COUNT} present"
            + (f"; missing e.g. {missing[:3]}" if missing else ""),
        )
        counts = taxonomy.category_counts()
        check("metric families", counts == EXPECTED_FAMILIES, f"{counts}")
    except Exception as exc:
        check("451-metric contract", False, f"{type(exc).__name__}: {exc}")
    finally:
        if str(metrics_dir) in sys.path:
            sys.path.remove(str(metrics_dir))

    # --- AI attribution --------------------------------------------------
    import pandas as pd
    ai_col = next((c for c in AI_COLUMNS if c in df.columns), None)
    ai_ok = check("AI attribution column", ai_col is not None,
                  ai_col or f"none of {AI_COLUMNS} present")

    ai_sum = 0
    expected = None
    if args.details_dir and ai_col:
        expected = expected_ai_count(Path(args.details_dir), args.owner, args.repo)
    # A repository can enter the cohort through the PR channel alone. Its detector inventory then has no
    # AI-attributed commit, and an all-zero column is correct.
    no_inventory_ai = expected == 0
    if ai_col:
        ai_sum = int(pd.to_numeric(df[ai_col], errors="coerce").fillna(0).sum())
        # An empty attribution column needs an explicit exception.
        ai_ok = check(
            "AI attribution is non-zero",
            ai_sum > 0 or args.allow_zero_ai or no_inventory_ai,
            f"{ai_col} sums to {ai_sum}"
            + ("  (allowed by --allow-zero-ai)" if ai_sum == 0 and args.allow_zero_ai else "")
            + ("  (the inventory has none)" if ai_sum == 0 and no_inventory_ai else ""),
        ) and ai_ok

    # --- cross-check against the detector inventory ----------------------
    # An all-zero or absent AI column can occur while every stage reports
    # success. The comparison with the inventory catches that case.
    if args.details_dir and ai_col:
        if expected is None:
            check("detector inventory resolved", False,
                  f"no detail file for {args.owner}/{args.repo} in {args.details_dir}")
        else:
            # The dataset covers Java commits in the analysis window, so the
            # inventory is an upper bound rather than an equality.
            check(
                "AI count vs detector inventory",
                0 < ai_sum <= expected or (ai_sum == 0 and (args.allow_zero_ai or expected == 0)),
                f"dataset={ai_sum}, inventory={expected} (states {sorted(accepted_states())})",
            )

    # --- defect labels ---------------------------------------------------
    for col in ("fix", "buggy"):
        check(f"{col} column present", col in df.columns)
    if "fix" in df.columns and "buggy" in df.columns:
        fix_n = int(pd.to_numeric(df["fix"], errors="coerce").fillna(0).sum())
        bug_n = int(pd.to_numeric(df["buggy"], errors="coerce").fillna(0).sum())
        # Zero fixes is legitimate for a repository without a linked issue
        # workflow; bug-inducing commits without any fix is not.
        check("buggy implies fix", not (bug_n > 0 and fix_n == 0),
              f"fix={fix_n}, buggy={bug_n}")

    failures = [r for r in results if not r[1]]
    print("=" * 70)
    print(f"  {len(results)} checks | {len(results) - len(failures)} pass | {len(failures)} FAIL")
    if failures:
        for name, _, detail in failures:
            print(f"    - {name}: {detail}")
    print("=" * 70)

    if args.json:
        Path(args.json).write_text(json.dumps({
            "repository": f"{args.owner}/{args.repo}",
            "dataset": str(dataset),
            "rows": int(len(df)),
            "columns": int(len(df.columns)),
            "ai_column": ai_col,
            "ai_sum": ai_sum,
            "checks": [{"check": n, "ok": o, "detail": d} for n, o, d in results],
            "failures": len(failures),
        }, indent=2, sort_keys=True) + "\n")

    return 1 if failures else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"validator error: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(2)
