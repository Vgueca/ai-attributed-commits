#!/usr/bin/env python3
"""Join the two passes of a detection run into one results directory.

`run_detection.py` defers the repositories over 2 GB (status skipped_large) and keeps them as done in its
progress file, so the second pass (`--large-retry-only`) runs in its own results directory. This step
joins both: one summary row per repository (the successful one, otherwise the row of the last pass), the
detail files of both passes, and a manifest that lists the passes and their common observation end. Every
later stage reads the joined directory (`export_frozen_heads.py`, `select_repositories.py candidates`,
`AI_DETAILS_DIR` of the pipeline).

It stops when the passes have different observation ends, when a repository has a detail file in two
passes, or when a repository deferred by the first pass has no row in a later pass.

Usage:
    python merge_detection_passes.py --passes OUT/detection OUT/detection_large --out OUT/detection_joined
"""
from __future__ import annotations

import argparse
import csv
import json
import shutil
import sys
from pathlib import Path

csv.field_size_limit(2**31 - 1 if sys.platform == "win32" else sys.maxsize)


def read_summary(path: Path) -> tuple[list[str], list[dict]]:
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        return list(reader.fieldnames or []), list(reader)


def repo_of(detail: Path) -> str:
    """`<owner>_<repo>__<digest>.csv` -> `<owner>_<repo>` (the key the pipeline matches)."""
    return detail.name.rsplit("__", 1)[0].casefold()


def merge(passes: list[Path], out: Path) -> dict:
    manifests = [json.loads((p / "manifest.json").read_text()) for p in passes]
    ends = {m.get("observation_end") for m in manifests}
    if len(ends) != 1:
        raise SystemExit(f"the passes have different observation ends: {sorted(map(str, ends))}")
    fields, best, order = [], {}, []
    for k, p in enumerate(passes):
        f, rows = read_summary(p / "summary.csv")
        fields += [x for x in f if x not in fields]
        for row in rows:
            key = row["full_name"].casefold()
            if key not in best:
                order.append(key)
            if key not in best or row.get("status") == "success" or best[key].get("status") != "success":
                best[key] = {**row, "detection_pass": k + 1}
    deferred = [key for key in order if best[key].get("status") == "skipped_large"]
    if len(passes) > 1 and deferred:
        raise SystemExit(f"{len(deferred)} repositories deferred by the first pass have no later row, e.g. {deferred[:3]}")
    out.mkdir(parents=True, exist_ok=True)
    (out / "details").mkdir(exist_ok=True)
    seen: dict[str, Path] = {}
    for p in passes:
        for detail in sorted((p / "details").glob("*.csv")):
            key = repo_of(detail)
            if key in seen:
                raise SystemExit(f"{detail.name}: a detail file of the same repository is in {seen[key].parent.parent}")
            seen[key] = detail
            shutil.copy2(detail, out / "details" / detail.name)
    with (out / "summary.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields + ["detection_pass"], extrasaction="ignore")
        writer.writeheader()
        writer.writerows(best[k] for k in order)
    joined = {"observation_end": ends.pop(), "passes": [str(p) for p in passes], "pass_manifests": manifests,
              "repositories": len(order), "success": sum(best[k].get("status") == "success" for k in order),
              "detail_files": len(seen)}
    (out / "manifest.json").write_text(json.dumps(joined, indent=2) + "\n", encoding="utf-8")
    return joined


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--passes", type=Path, nargs="+", required=True, help="results directories, first pass first")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    j = merge(a.passes, a.out)
    print(f"{j['repositories']} repositories, {j['success']} success, {j['detail_files']} detail files, "
          f"observation end {j['observation_end']} -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
