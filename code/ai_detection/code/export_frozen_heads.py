#!/usr/bin/env python3
"""Export the census snapshot of every successfully scanned repository from a detection run.

Reads the run's summary.csv and writes full_name,frozen_head_sha. The file is the input of every later
stage: re-runs and later waves of the detector (--frozen-heads), the GitHub stage, and the pipeline
(FROZEN_HEADS_FILE), so that all of them read the same commit of each repository.

Usage:
    python export_frozen_heads.py --summary RUN/summary.csv --output frozen_heads.csv
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path

SHA = re.compile(r"^[0-9a-f]{40}$")


def frozen_heads(rows) -> list[tuple[str, str]]:
    """(full_name, frozen_head_sha) of the successful rows; one row per repository, case-insensitively."""
    out: dict[str, tuple[str, str]] = {}
    for r in rows:
        if r.get("status") != "success":
            continue
        name, sha = (r.get("full_name") or "").strip(), (r.get("frozen_head_sha") or "").strip().lower()
        if not SHA.match(sha):
            raise ValueError(f"{name}: successful row without a valid frozen_head_sha")
        key = name.casefold()
        if key in out and out[key][1] != sha:
            raise ValueError(f"{name}: two different frozen heads in one run")
        out[key] = (name, sha)
    return sorted(out.values(), key=lambda x: x[0].casefold())


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--summary", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()
    with args.summary.open(newline="", encoding="utf-8") as handle:
        heads = frozen_heads(csv.DictReader(handle))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", newline="", encoding="utf-8") as handle:
        w = csv.writer(handle, lineterminator="\n")              # read by the pipeline (snapshot.py)
        w.writerow(["full_name", "frozen_head_sha"])
        w.writerows(heads)
    print(f"{len(heads)} frozen heads -> {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
