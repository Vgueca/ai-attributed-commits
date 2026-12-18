#!/usr/bin/env python3
"""Annotation sample of candidate (CA) commits, its selection / evaluation split, and a calibration set.

Population: the CA commits (detector state -1) whose label depends on the jury, of every candidate repository
(wave 1 and borderline) that can be processed, as detection wrote them. A CA commit that the PR channel
attributes to AI is AI-attributed whatever the jury says, so it is left out. Candidates excluded by the
selection values (`configs/selection.yaml`: shared history, pipeline-dominated, above the processing size limit)
are left out: their commits never enter the corpus. Commits with an unidentifiable AI-like signature are held
out of both arms and are not sampled.

Strata: a repository listed under `repository_strata` in `configs/annotation.yaml` is a stratum of its own;
any other commit gets the stratum of its first candidate ("ambiguous") rule, in the detector's order, because
that rule tells the shape of the evidence. The strata and their rule-id prefixes are in the configuration.

Sample: the same number of commits per stratum (all of them when a stratum is smaller), drawn at random with
the fixed seed of `configs/annotation.yaml`. Inside each stratum the drawn commits are split at random into a
selection set (to choose the jury) and an evaluation set (to measure it once), before any model sees them.
Population estimates are re-weighted with the sampling fractions (`strata.csv`).

Calibration: `calibration_size` further commits from outside the sample, taken one stratum at a time so that
every stratum appears. The annotators label them together before the sample, to align on the guide; these
labels enter no agreement and no gold.

The sampling refuses to run when a size in the configuration is null or a CA commit has no stratum.

Outputs in --out-dir:
  strata.csv               stratum, population, sampled, selection, evaluation, weight (population/evaluation)
  sample.csv               every sampled commit: item id, stratum, set, repository, commit, detector fields
  calibration.csv          the calibration commits, with the same fields (item ids C001, ...)
  annotator_A.csv, annotator_B.csv   the same blind sheets (no model output), with empty `label` and `note`
  manifest.json            provenance

Usage:
    python annotation_sample.py --details-dir DET/details --candidates candidates.csv \
        --selection-config configs/selection.yaml --sizes TABLES/sizes.csv --pr-channel pr_channel.parquet \
        --config configs/annotation.yaml --out-dir OUT
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import sys
from pathlib import Path

import pandas as pd
import yaml

HERE = Path(__file__).resolve().parent
PACKAGE = HERE.parents[3]
for p in (HERE, PACKAGE):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from shared.provenance import write_manifest  # noqa: E402

csv.field_size_limit(2**31 - 1 if sys.platform == "win32" else sys.maxsize)
LABELS = ("TP", "FP", "UNCLEAR")
SHEET_FIELDS = ["item_id", "full_name", "commit_url", "author_name", "author_email", "committer_name",
                "committer_email", "commit_date", "commit_message", "label", "note"]


def first_ambiguous_rule(evidence_json: str) -> str | None:
    """Rule id of the first candidate (ambiguous) evidence, in the detector's order."""
    for ev in json.loads(evidence_json or "[]"):
        if ev.get("strength") == "ambiguous":
            return (ev.get("rule_id") or "").split("|", 1)[0]
    return None


def stratum_of(evidence_json: str, strata: dict[str, list[str]], full_name: str = "",
               repository_strata: dict[str, list[str]] | None = None) -> str | None:
    """The repository's own stratum if it has one; else the stratum whose prefixes match the first ambiguous rule."""
    for name, repos in (repository_strata or {}).items():
        if full_name in repos:
            return name
    rule = first_ambiguous_rule(evidence_json)
    if rule is None:
        return None
    for name, prefixes in strata.items():
        if any(rule.startswith(p) for p in prefixes):
            return name
    return None


def load_config(path: Path) -> dict:
    cfg = yaml.safe_load(path.read_text()) or {}
    missing = [k for k in ("seed", "strata", "per_stratum_evaluation", "per_stratum_selection") if cfg.get(k) is None]
    if missing:
        raise SystemExit(f"{path}: not set yet: {', '.join(missing)}")
    return cfg


def stratum_names(cfg: dict) -> list[str]:
    """Rule strata, then repository strata, in configuration order (the order of the draw)."""
    return list(cfg["strata"]) + list(cfg.get("repository_strata") or {})


def processed_repositories(cand: pd.DataFrame, selection_cfg: dict, sizes: pd.DataFrame) -> tuple[set[str], set[str]]:
    """(candidate repositories that can be processed, candidates excluded by the selection values).

    Candidates are wave 1 and borderline. Excluded: the shared-history and pipeline-dominated exclusions, and
    the repositories above the processing size limit; their commits never enter the corpus."""
    names = set(cand.loc[cand["wave1"].astype(bool) | cand["borderline"].astype(bool), "full_name"])
    excluded = {e["full_name"] for key in ("shared_history_exclusions", "pipeline_dominated_exclusions")
                for e in (selection_cfg.get(key) or [])}
    limit = float(selection_cfg["processing_size_limit"])
    n = sizes.set_index("full_name")["n_java_commits"]
    excluded |= {name for name in names if name in n.index and pd.notna(n[name]) and float(n[name]) > limit}
    return names - excluded, names & excluded


def detail_files(details_dir: Path, repos: set[str]) -> list[Path]:
    """The detection files of these repositories (`<owner>_<repo>__<digest>.csv`, as run_detection writes them)."""
    files = set()
    for name in repos:
        owner, repo = name.split("/", 1)
        for pattern in (f"{owner}_{repo}__*.csv", f"{owner}-{repo}__*.csv"):
            files.update(details_dir.glob(pattern))
    return sorted(files)


def population(details_dir: Path, repos: set[str], strata: dict, repository_strata: dict | None = None,
               attributed: set[tuple[str, str]] | None = None) -> pd.DataFrame:
    """CA commits of these repositories whose label depends on the jury: not held out as an unidentifiable
    signature, and not in `attributed` ((full_name, commit hash) pairs that are AI-attributed anyway)."""
    rows = []
    for f in detail_files(details_dir, repos):
        d = pd.read_csv(f, dtype=str, keep_default_na=False)
        if d.empty:
            continue
        d = d[d["full_name"].isin(repos) & (pd.to_numeric(d["ai_state"], errors="coerce") == -1)]
        d = d[~d["unknown_ai_like"].str.lower().isin(["true", "1"])]
        if attributed:
            d = d[[(n, h.lower()) not in attributed for n, h in zip(d["full_name"], d["commit_hash"])]]
        rows.append(d)
    pop = pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()
    if pop.empty:
        return pop
    pop["stratum"] = [stratum_of(e, strata, n, repository_strata)
                      for e, n in zip(pop["ai_evidence_json"], pop["full_name"])]
    return pop.sort_values(["full_name", "commit_hash"]).reset_index(drop=True)


def pr_channel_commits(path: Path) -> set[tuple[str, str]]:
    """(full_name, commit hash) of the commits the PR channel attributes to AI."""
    ch = pd.read_parquet(path, columns=["full_name", "commit_hash", "pr_channel_ai"])
    ch = ch[ch["pr_channel_ai"].astype(bool)]
    return set(zip(ch["full_name"], ch["commit_hash"].str.lower()))


def draw(pop: pd.DataFrame, cfg: dict) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """(sample, strata table, calibration set). The calibration commits come from outside the sample, one stratum
    at a time in configuration order, so that every stratum appears; they enter no agreement and no gold."""
    rng = random.Random(int(cfg["seed"]))
    n_eval, n_sel = int(cfg["per_stratum_evaluation"]), int(cfg["per_stratum_selection"])
    picked, table = [], []
    for name in stratum_names(cfg):                              # configuration order, for reproducibility
        g = pop[pop["stratum"] == name]
        idx = list(g.index)
        take = rng.sample(idx, min(len(idx), n_eval + n_sel))
        k_sel = n_sel if len(take) == n_eval + n_sel else round(len(take) * n_sel / (n_eval + n_sel))
        sel, ev = take[:k_sel], take[k_sel:]
        picked += [(i, name, "selection") for i in sel] + [(i, name, "evaluation") for i in ev]
        table.append({"stratum": name, "population": len(idx), "sampled": len(take), "selection": len(sel),
                      "evaluation": len(ev), "weight": round(len(idx) / len(ev), 6) if ev else None})
    sample = pd.DataFrame([{**pop.loc[i].to_dict(), "stratum": s, "set": st} for i, s, st in picked])
    order = list(range(1, len(sample) + 1))
    rng.shuffle(order)
    sample.insert(0, "item_id", [f"I{n:04d}" for n in order])
    taken = {p[0] for p in picked}
    left = {name: [i for i in pop.index[pop["stratum"] == name] if i not in taken] for name in stratum_names(cfg)}
    for name in left:
        rng.shuffle(left[name])
    calib, size = [], int(cfg.get("calibration_size") or 0)
    while len(calib) < size and any(left.values()):
        for name in stratum_names(cfg):
            if left[name] and len(calib) < size:
                calib.append((left[name].pop(), name))
    rng.shuffle(calib)
    cal = pd.DataFrame([{**pop.loc[i].to_dict(), "stratum": s, "set": "calibration"} for i, s in calib])
    if len(cal):
        cal.insert(0, "item_id", [f"C{n:03d}" for n in range(1, len(cal) + 1)])
    return sample.sort_values("item_id").reset_index(drop=True), pd.DataFrame(table), cal


def sheet(sample: pd.DataFrame) -> pd.DataFrame:
    s = sample.copy()
    s["commit_url"] = "https://github.com/" + s["full_name"] + "/commit/" + s["commit_hash"]
    s["label"], s["note"] = "", ""
    return s[[c for c in SHEET_FIELDS if c in s.columns]]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--details-dir", type=Path, required=True)
    ap.add_argument("--candidates", type=Path, required=True, help="candidates.csv of selection/select_repositories.py")
    ap.add_argument("--selection-config", type=Path, required=True,
                    help="configs/selection.yaml (the selection values)")
    ap.add_argument("--sizes", type=Path, required=True, help="sizes.csv of select_repositories.py describe")
    ap.add_argument("--pr-channel", type=Path, required=True,
                    help="pr_channel.parquet of the GitHub stage; its AI-attributed commits leave the population")
    ap.add_argument("--config", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    args = ap.parse_args()
    cfg = load_config(args.config)
    cand = pd.read_csv(args.candidates)
    repos, excluded = processed_repositories(cand, yaml.safe_load(args.selection_config.read_text()),
                                             pd.read_csv(args.sizes))
    attributed = pr_channel_commits(args.pr_channel)
    pop = population(args.details_dir, repos, cfg["strata"], cfg.get("repository_strata"), attributed)
    unassigned = pop[pop["stratum"].isna()] if len(pop) else pop
    if len(unassigned):
        first = unassigned["ai_evidence_json"].map(first_ambiguous_rule)
        raise SystemExit(f"{len(unassigned)} CA commits have no stratum; first rules: "
                         f"{first.value_counts().head(10).to_dict()}")
    sample, table, calibration = draw(pop, cfg)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    table.to_csv(args.out_dir / "strata.csv", index=False)
    sample.to_csv(args.out_dir / "sample.csv", index=False)
    calibration.to_csv(args.out_dir / "calibration.csv", index=False)
    for who in ("A", "B"):
        sheet(sample).to_csv(args.out_dir / f"annotator_{who}.csv", index=False)
    outputs = ("strata.csv", "sample.csv", "calibration.csv", "annotator_A.csv", "annotator_B.csv")
    write_manifest(args.out_dir, "annotation_sample", code_dirs=[HERE, PACKAGE / "shared"],
                   configs=[args.config, args.selection_config], params={"excluded_repositories": sorted(excluded)},
                   inputs=[args.candidates, args.sizes, args.pr_channel, *detail_files(args.details_dir, repos)],
                   outputs=[args.out_dir / f for f in outputs])
    print(f"population: {len(pop)} CA commits in {pop['full_name'].nunique() if len(pop) else 0} repositories; "
          f"excluded repositories: {', '.join(sorted(excluded)) or 'none'}")
    print(table.to_string(index=False))
    print(f"sample {len(sample)}; calibration {len(calibration)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
