#!/usr/bin/env python3
"""Repeat detection on the saved Git revision before accepting the dataset.

Compare commit hashes, detection states and unknown-signature flags with
the original scan. Any missing, additional or changed signal fails the check.

Usage:
    python check_detection_consistency.py --repo-path CLONE --details-file DETAILS.csv \
        --observation-end YYYY-MM-DD --owner OWNER --repo REPO [--rev SHA] [--report OUT.json]
Exit status: 0 when consistent, 1 otherwise.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

DETECTION_CODE = Path(__file__).resolve().parents[3] / "ai_detection" / "code"
if str(DETECTION_CODE) not in sys.path:
    sys.path.insert(0, str(DETECTION_CODE))

import run_detection as detection  # noqa: E402

csv.field_size_limit(2**31 - 1 if sys.platform == "win32" else sys.maxsize)


def detected_states(rows) -> dict[str, tuple[int, int]]:
    """{commit_hash: (state, unknown_flag)} for the rows a detection run writes to its details."""
    out = {}
    for r in rows:
        state = int(r.get("ai_state") or 0)
        flag = int(r.get("unknown_ai_like") or 0)
        if state != 0 or flag:
            out[str(r["commit_hash"]).lower()] = (state, flag)
    return out


def compare(recomputed: dict, stored: dict) -> dict:
    only_recomputed = sorted(set(recomputed) - set(stored))
    only_stored = sorted(set(stored) - set(recomputed))
    changed = sorted(h for h in set(recomputed) & set(stored) if recomputed[h] != stored[h])
    return {
        "commits_recomputed": len(recomputed),
        "commits_in_details": len(stored),
        "only_in_pipeline_clone": only_recomputed,
        "only_in_detection_run": only_stored,
        "state_differs": changed,
        "differences": len(only_recomputed) + len(only_stored) + len(changed),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo-path", type=Path, required=True)
    ap.add_argument("--details-file", type=Path, required=True)
    ap.add_argument("--observation-end", required=True)
    ap.add_argument("--owner", required=True)
    ap.add_argument("--repo", required=True)
    ap.add_argument("--rev", default="HEAD", help="snapshot to read (default HEAD of the pinned clone)")
    ap.add_argument("--declared-trailers", default="", help="comma-separated declared trailer tokens")
    ap.add_argument("--declared-trailers-file", type=Path, default=None,
                    help="the JSON given to the detection run with --declared-trailers")
    ap.add_argument("--git-log-timeout", type=int, default=1800)
    ap.add_argument("--report", type=Path, default=None)
    args = ap.parse_args()

    declared = frozenset(t.strip().lower() for t in args.declared_trailers.split(",") if t.strip())
    if args.declared_trailers_file is not None:
        by_repo = detection.load_declared_trailers(args.declared_trailers_file)
        declared |= by_repo.get(f"{args.owner}/{args.repo}".casefold(), frozenset())
    summary, detected, _ = detection.analyze_repo(
        args.owner, args.repo, args.repo_path, 0, 0, args.observation_end, args.git_log_timeout,
        args.rev, declared,
    )
    if summary["status"] != "success":
        print(f"[consistency] detector failed on the pipeline clone: {summary['status']}", file=sys.stderr)
        return 1
    recomputed = detected_states(detected)
    with args.details_file.open(newline="", encoding="utf-8") as handle:
        stored = detected_states(csv.DictReader(handle))
    report = compare(recomputed, stored)
    report.update({"repository": f"{args.owner}/{args.repo}", "rev": args.rev,
                   "observation_end": args.observation_end, "status": "pass" if report["differences"] == 0 else "fail"})
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"[consistency] {args.owner}/{args.repo}: {report['differences']} differences "
          f"({report['commits_recomputed']} recomputed, {report['commits_in_details']} in details)")
    return 0 if report["differences"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
