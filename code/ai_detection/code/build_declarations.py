#!/usr/bin/env python3
"""Turn the hand-classified configuration events into detection inputs and attribution regimes.

Input: config_events_to_classify.csv after classification. Every row needs ``class`` in
BAN, OFF, REDIRECT, PARTIAL, PRO, CONFIG-ONLY or NOISE;
REDIRECT rows give the required trailer tokens in ``redirect_tokens`` (e.g. "Assisted-by");
PRO rows may give repository AI labels in ``pro_labels`` (e.g. "tag: ai generated;Bits AI").
Outputs:
  declared_trailers.json  {full_name: [trailer tokens]}   -> run_detection.py --declared-trailers
  pr_labels.json          {full_name: [labels]}           -> pr_channel.py (repository-declared AI labels)
  regimes.csv             full_name, class, since, file   (one row per non-noise event; earliest date per class)
Labels and tokens are separated by ';'.

Usage:
    python build_declarations.py --events classified.csv --out-dir OUT
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

_PACKAGE = Path(__file__).resolve().parents[2]
if str(_PACKAGE) not in sys.path:
    sys.path.insert(0, str(_PACKAGE))
from shared.provenance import write_manifest  # noqa: E402

CLASSES = {"BAN", "OFF", "REDIRECT", "PARTIAL", "PRO", "CONFIG-ONLY", "NOISE"}


def split(value: str | None) -> list[str]:
    return [x.strip() for x in (value or "").split(";") if x.strip()]


def build(rows) -> tuple[dict, dict, list[dict]]:
    trailers: dict[str, set] = {}
    labels: dict[str, set] = {}
    regimes: dict[tuple[str, str], dict] = {}
    for i, r in enumerate(rows, 2):
        cls = (r.get("class") or "").strip().upper()
        if cls not in CLASSES:
            raise ValueError(f"row {i}: class {cls!r} is not one of {sorted(CLASSES)}")
        name = (r.get("full_name") or "").strip()
        if cls == "NOISE":
            continue
        if cls == "REDIRECT":
            tokens = [t.lower() for t in split(r.get("redirect_tokens"))]
            if not tokens:
                raise ValueError(f"row {i}: REDIRECT needs redirect_tokens")
            trailers.setdefault(name, set()).update(tokens)
        if cls == "PRO":
            labels.setdefault(name, set()).update(split(r.get("pro_labels")))
        date = (r.get("first_seen_date") or "").strip() or None
        key = (name, cls)
        if key not in regimes or (date and (regimes[key]["since"] is None or date < regimes[key]["since"])):
            regimes[key] = {"full_name": name, "class": cls, "since": date, "file": r.get("file", "")}
    return ({k: sorted(v) for k, v in sorted(trailers.items())},
            {k: sorted(v) for k, v in sorted(labels.items()) if v},
            sorted(regimes.values(), key=lambda x: (x["full_name"].casefold(), x["class"])))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--events", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    args = ap.parse_args()
    with args.events.open(newline="", encoding="utf-8") as handle:
        trailers, labels, regimes = build(csv.DictReader(handle))
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "declared_trailers.json").write_text(json.dumps(trailers, indent=2) + "\n", encoding="utf-8")
    (args.out_dir / "pr_labels.json").write_text(json.dumps(labels, indent=2) + "\n", encoding="utf-8")
    with (args.out_dir / "regimes.csv").open("w", newline="", encoding="utf-8") as handle:
        w = csv.DictWriter(handle, fieldnames=["full_name", "class", "since", "file"])
        w.writeheader()
        w.writerows(regimes)
    write_manifest(args.out_dir, "build_declarations",
                   code_dirs=[_PACKAGE / "ai_detection" / "code", _PACKAGE / "shared"],
                   inputs=[args.events],
                   outputs=[args.out_dir / f for f in ("declared_trailers.json", "pr_labels.json", "regimes.csv")])
    print(f"{len(trailers)} repositories with declared trailers, {len(labels)} with AI labels, {len(regimes)} regimes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
