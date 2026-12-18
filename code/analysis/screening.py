#!/usr/bin/env python3
"""Screen matched controls using the same two judges and review procedure as for candidates.

Draw a sample stratified by repository. A TP or UNCLEAR verdict triggers
review of the remaining matched controls in that repository. Exclude flagged
controls and rematch with the original designs. Under fp_controls_only,
affected repositories can contribute only controls cleared as FP.

The estimate command reports the initial sample separately from expanded
screening. Verdict files need full_name, commit_hash and final_label.
See EXECUTION_FLOW.md for the sequence of commands.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from analysis import settings as S
from shared.git_snapshot import clone_at

ITEM_COLUMNS = ["full_name", "commit_hash", "kind", "squash_commit", "ai_state", "ai_agents", "ai_evidence_json",
                "ai_spans_json", "commit_message", "commit_date", "author_name", "author_email", "committer_name",
                "committer_email"]
POSITIVE = ("TP", "UNCLEAR")
LABELS = ("TP", "FP", "UNCLEAR")


def _keys(df: pd.DataFrame) -> list[tuple[str, str]]:
    return list(zip(df["full_name"], df["commit_hash"].astype(str).str.lower()))


def in_frame(smp: pd.DataFrame, cfg: dict) -> pd.Series:
    """The repositories of the screening frame: the acceptance rule of the settings with the control ESS floor
    `screening.frame_min_control_ess` (lower than the analysis floor, so the frame holds every analysed
    repository)."""
    a = "matching.acceptance."
    return ((smp["status"] == "ok") & (smp["max_asmd_own"] <= S.get(cfg, a + "max_asmd"))
            & (smp["ess_controls"] >= S.get(cfg, "screening.frame_min_control_ess"))
            & (smp["n_ai_matched"] >= S.get(cfg, a + "min_matched_ai_commits")))


def matched_controls(rq1: Path, runs: list[str], cfg: dict) -> pd.DataFrame:
    """Distinct (full_name, control commit) of the given runs, in the repositories of the screening frame, with
    `uses`: the number of pair rows that use the control over the runs."""
    parts = []
    for run in runs:
        smp = pd.read_csv(rq1 / run / "sample_summary.csv")
        repos = set(smp.loc[in_frame(smp, cfg), "full_name"])
        pairs = pd.read_csv(rq1 / run / "matched_pairs.csv", dtype=str)
        parts.append(pairs.loc[pairs["full_name"].isin(repos), ["full_name", "control_commit"]])
    if not parts:
        return pd.DataFrame(columns=["full_name", "commit_hash", "uses"])
    allp = pd.concat(parts, ignore_index=True)
    allp["control_commit"] = allp["control_commit"].str.lower()
    out = allp.groupby(["full_name", "control_commit"]).size().rename("uses").reset_index()
    return out.rename(columns={"control_commit": "commit_hash"}).sort_values(["full_name", "commit_hash"]).reset_index(drop=True)


def to_screen(rq1: Path, runs: list[str], screened: pd.DataFrame | None, cfg: dict) -> pd.DataFrame:
    c = matched_controls(rq1, runs, cfg)
    if screened is None or screened.empty:
        return c
    done = set(_keys(screened))
    return c[[k not in done for k in _keys(c)]].reset_index(drop=True)


def allocate(sizes: pd.Series, minimum: int, share_total: int) -> pd.Series:
    """Stage-1 sample size per repository: max(minimum, round(share_total * N_r / N)), at most N_r."""
    share = np.round(share_total * sizes / sizes.sum())
    return pd.Series(np.minimum(np.maximum(minimum, share), sizes).astype(int), index=sizes.index)


def draw_sample(controls: pd.DataFrame, minimum: int, share_total: int, seed: int) -> pd.DataFrame:
    """Stage 1: a simple random sample in every repository (stratum), sizes from `allocate`. Repositories and
    commits are sorted first, so the draw depends only on the list and the seed."""
    c = controls.assign(commit_hash=controls["commit_hash"].astype(str).str.lower())
    sizes = c.groupby("full_name").size().sort_index()
    n = allocate(sizes, minimum, share_total)
    rng = np.random.default_rng(seed)
    parts = []
    for name in sizes.index:
        g = c[c["full_name"] == name].sort_values("commit_hash").reset_index(drop=True)
        pick = np.sort(rng.choice(len(g), size=int(n[name]), replace=False))
        parts.append(g.iloc[pick].assign(stratum_size=int(sizes[name]), stratum_n=int(n[name])))
    return pd.concat(parts, ignore_index=True) if parts else c.assign(stratum_size=[], stratum_n=[])


def check_verdicts(verdicts: pd.DataFrame) -> pd.DataFrame:
    v = verdicts[["full_name", "commit_hash", "final_label"]].copy()
    v["commit_hash"] = v["commit_hash"].astype(str).str.lower()
    v["final_label"] = v["final_label"].fillna("").astype(str)
    bad = sorted(set(v["final_label"]) - set(LABELS))
    if bad:
        raise SystemExit(f"control verdicts other than TP, FP, UNCLEAR: {bad} (every control needs a final label)")
    if v.duplicated(["full_name", "commit_hash"]).any():
        raise SystemExit("a control has two verdicts")
    return v


def flagged_repositories(verdicts: pd.DataFrame) -> list[str]:
    v = check_verdicts(verdicts)
    return sorted(set(v.loc[v["final_label"].isin(POSITIVE), "full_name"]))


def expand(controls: pd.DataFrame, verdicts: pd.DataFrame) -> pd.DataFrame:
    """Stage 2: the controls without a verdict in the repositories with a TP or UNCLEAR verdict."""
    flagged = set(flagged_repositories(verdicts))
    done = set(_keys(check_verdicts(verdicts)))
    c = controls.assign(commit_hash=controls["commit_hash"].astype(str).str.lower())
    keep = [n in flagged and k not in done for n, k in zip(c["full_name"], _keys(c))]
    return c[keep].reset_index(drop=True)


def restrict(labels: pd.DataFrame, verdicts: pd.DataFrame) -> pd.DataFrame:
    """In every repository with a TP or UNCLEAR control verdict, the control-arm commits without an FP verdict:
    they may not serve as controls (the screening loop is closed on the screened controls)."""
    v = check_verdicts(verdicts)
    flagged = set(flagged_repositories(verdicts))
    fp = set(_keys(v[v["final_label"] == "FP"]))
    lab = labels[labels["full_name"].isin(flagged) & (labels["arm"] == "control")]
    lab = lab.assign(commit_hash=lab["commit_hash"].astype(str).str.lower())
    out = lab[[k not in fp for k in _keys(lab)]][["full_name", "commit_hash"]]
    return out.assign(reason="control_not_screened_in_screened_repository").sort_values(["full_name", "commit_hash"]) \
        .reset_index(drop=True)


def _exact_upper(x: int, n: int) -> float:
    from scipy.stats import beta
    return float("nan") if n == 0 else (1.0 if x >= n else float(beta.ppf(0.95, x + 1, n - x)))


def _exact_interval(x: int, n: int) -> tuple[float, float]:
    from scipy.stats import beta
    if n == 0:
        return float("nan"), float("nan")
    return (0.0 if x == 0 else float(beta.ppf(0.025, x, n - x + 1)),
            1.0 if x >= n else float(beta.ppf(0.975, x + 1, n - x)))


def estimate(sample: pd.DataFrame, controls: pd.DataFrame, verdicts: pd.DataFrame, iterations: int,
             seed: int) -> tuple[dict, pd.DataFrame]:
    v = check_verdicts(verdicts)
    lab = dict(zip(_keys(v), v["final_label"]))
    s = sample.assign(commit_hash=sample["commit_hash"].astype(str).str.lower())
    s["label"] = [lab.get(k) for k in _keys(s)]
    if s["label"].isna().any():
        raise SystemExit(f"{int(s['label'].isna().sum())} stage-1 controls have no verdict")
    s["pos"] = s["label"].isin(POSITIVE)
    st = s.groupby("full_name").agg(N=("stratum_size", "first"), n=("pos", "size"), x=("pos", "sum")).sort_index()
    w = st["N"] / st["N"].sum()
    point = float((w * st["x"] / st["n"]).sum())
    rng = np.random.default_rng(seed)
    idx = np.arange(len(st))
    boot = []
    for _ in range(iterations):
        b = st.iloc[rng.choice(idx, size=len(idx), replace=True)]
        boot.append(float((b["N"] * b["x"] / b["n"]).sum() / b["N"].sum()))
    x, n = int(st["x"].sum()), int(st["n"].sum())
    clean = st[st["x"] == 0]
    c = controls.assign(commit_hash=controls["commit_hash"].astype(str).str.lower())
    flagged = flagged_repositories(verdicts)
    per = []
    for name in flagged:
        cur = c[c["full_name"] == name]
        judged = v[v["full_name"] == name]
        per.append({"full_name": name, "stage1_n": int(st.loc[name, "n"]) if name in st.index else 0,
                    "stage1_positive": int(st.loc[name, "x"]) if name in st.index else 0,
                    "controls_now": int(len(cur)), "screened": int(len(judged)),
                    "positive": int(judged["final_label"].isin(POSITIVE).sum()),
                    "tp": int((judged["final_label"] == "TP").sum()),
                    "unclear": int((judged["final_label"] == "UNCLEAR").sum()),
                    "unscreened_now": int(sum(k not in lab for k in _keys(cur)))})
    report = {
        "stage1": {"repositories": int(len(st)), "controls_in_frame": int(st["N"].sum()), "sampled": n,
                   "positive": x, "tp": int((s["label"] == "TP").sum()), "unclear": int((s["label"] == "UNCLEAR").sum()),
                   "share_weighted": point,
                   "share_weighted_bootstrap_ci95": [float(np.percentile(boot, 2.5)), float(np.percentile(boot, 97.5))],
                   "bootstrap": {"over": "repositories", "iterations": iterations, "seed": seed},
                   "share_pooled": x / n if n else float("nan"), "share_pooled_exact_ci95": list(_exact_interval(x, n))},
        "residual": {"repositories_without_positive": int(len(clean)), "their_controls": int(clean["N"].sum()),
                     "their_sampled": int(clean["n"].sum()),
                     "upper_95_one_sided": _exact_upper(0, int(clean["n"].sum()))},
        "fully_screened": {"repositories": len(flagged), "positive": int(sum(r["positive"] for r in per)),
                           "unscreened_now": int(sum(r["unscreened_now"] for r in per))},
    }
    return report, pd.DataFrame(per, columns=["full_name", "stage1_n", "stage1_positive", "controls_now", "screened",
                                              "positive", "tp", "unclear", "unscreened_now"])


def read_commits(repo: Path, commits: list[str]) -> dict[str, dict]:
    """{commit: committer date, full message, author and committer}."""
    fmt = "%x1e%H%x1f%cI%x1f%an%x1f%ae%x1f%cn%x1f%ce%x1f%B"
    r = subprocess.run(["git", "-C", str(repo), "log", "--no-walk=unsorted", f"--format={fmt}", "--stdin"],
                       input="\n".join(commits).encode(), capture_output=True, timeout=3600)
    out = {}
    for rec in r.stdout.decode("utf-8", "replace").split("\x1e"):
        parts = rec.split("\x1f", 6)
        if len(parts) == 7:
            out[parts[0].strip().lower()] = {"commit_date": parts[1], "author_name": parts[2], "author_email": parts[3],
                                             "committer_name": parts[4], "committer_email": parts[5],
                                             "commit_message": parts[6].rstrip("\n")}
    return out


def _repo_items(name: str, hashes: list[str], head: str, work: Path, url: str | None) -> list[dict]:
    dest = work / name.replace("/", "__")
    repo = clone_at(name, head, dest, url=url, filter_spec="tree:0")   # commit objects only
    info = read_commits(repo, hashes)
    missing = [h for h in hashes if h not in info]
    if missing:
        raise RuntimeError(f"{name}: {len(missing)} controls not in the clone, e.g. {missing[0]}")
    shutil.rmtree(dest, ignore_errors=True)
    return [{"full_name": name, "commit_hash": h, "kind": "control", "squash_commit": "", "ai_state": 0,
             "ai_agents": "", "ai_evidence_json": "[]", "ai_spans_json": "[]", **info[h]} for h in hashes]


def items(controls: pd.DataFrame, heads: dict[str, str], work: Path, url_of=None, workers: int = 1) -> pd.DataFrame:
    """The jury items of the controls, one treeless clone per repository at its snapshot (removed after use)."""
    from concurrent.futures import ThreadPoolExecutor
    jobs = [(name, g["commit_hash"].astype(str).str.lower().tolist()) for name, g in controls.groupby("full_name")]
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        parts = list(pool.map(lambda j: _repo_items(j[0], j[1], heads[j[0]], work, url_of(j[0]) if url_of else None),
                              jobs))
    rows = [r for part in parts for r in part]
    return pd.DataFrame(rows, columns=ITEM_COLUMNS)


def _write(df: pd.DataFrame, out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out, index=False)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="step", required=True)
    a = sub.add_parser("controls")
    a.add_argument("--rq1", type=Path, required=True)
    a.add_argument("--runs", nargs="+", required=True)
    a.add_argument("--screened", type=Path, default=None, help="verdicts already given (full_name, commit_hash)")
    a.add_argument("--settings", type=Path, default=None)
    a.add_argument("--out", type=Path, required=True)
    s = sub.add_parser("sample")
    s.add_argument("--controls", type=Path, required=True)
    s.add_argument("--settings", type=Path, default=None)
    s.add_argument("--out", type=Path, required=True)
    e = sub.add_parser("expand")
    e.add_argument("--controls", type=Path, required=True)
    e.add_argument("--verdicts", type=Path, nargs="+", required=True)
    e.add_argument("--out", type=Path, required=True)
    b = sub.add_parser("items")
    b.add_argument("--controls", type=Path, required=True)
    b.add_argument("--frozen-heads", type=Path, required=True)
    b.add_argument("--work-dir", type=Path, required=True)
    b.add_argument("--workers", type=int, default=1, help="repositories cloned at the same time")
    b.add_argument("--out", type=Path, required=True)
    m = sub.add_parser("estimate")
    m.add_argument("--sample", type=Path, required=True)
    m.add_argument("--controls", type=Path, required=True)
    m.add_argument("--verdicts", type=Path, nargs="+", required=True)
    m.add_argument("--settings", type=Path, default=None)
    m.add_argument("--out", type=Path, required=True)
    r = sub.add_parser("restrict")
    r.add_argument("--labels", type=Path, required=True, help="labels.parquet of assemble_labels.py")
    r.add_argument("--verdicts", type=Path, nargs="+", required=True)
    r.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    read = lambda p: pd.read_csv(p, dtype=str, keep_default_na=False)  # noqa: E731
    if args.step == "controls":
        screened = pd.read_csv(args.screened, dtype=str) if args.screened and args.screened.exists() else None
        c = to_screen(args.rq1, args.runs, screened, S.load(args.settings))
        _write(c, args.out)
        print(f"{len(c)} matched controls in {c['full_name'].nunique()} repositories")
        return 0
    if args.step == "sample":
        cfg = S.load(args.settings)
        smp = draw_sample(read(args.controls), int(S.get(cfg, "screening.min_per_repository")),
                          int(S.get(cfg, "screening.share_total")), int(S.get(cfg, "screening.seed")))
        _write(smp, args.out)
        print(f"stage 1: {len(smp)} controls in {smp['full_name'].nunique()} repositories")
        return 0
    if args.step == "expand":
        v = pd.concat([read(p) for p in args.verdicts], ignore_index=True)
        x = expand(read(args.controls), v)
        _write(x, args.out)
        print(f"stage 2: {len(x)} controls in {x['full_name'].nunique()} repositories "
              f"(repositories with a positive: {len(flagged_repositories(v))})" if len(x) else
              "stage 2: no control left to screen")
        return 0
    if args.step == "items":
        heads = pd.read_csv(args.frozen_heads, dtype=str)
        it = items(read(args.controls), dict(zip(heads["full_name"], heads["frozen_head_sha"])), args.work_dir,
                   workers=args.workers)
        _write(it, args.out)
        print(f"{len(it)} control items")
        return 0
    if args.step == "restrict":
        v = pd.concat([read(p) for p in args.verdicts], ignore_index=True)
        lab = pd.read_parquet(args.labels, columns=["full_name", "commit_hash", "arm"])
        x = restrict(lab, v)
        _write(x, args.out)
        per = x.groupby("full_name").size().to_dict()
        print(f"{len(x)} control-arm commits without an FP verdict in {len(per)} screened repositories leave both arms: {per}")
        return 0
    cfg = S.load(args.settings)
    v = pd.concat([read(p) for p in args.verdicts], ignore_index=True)
    smp = pd.read_csv(args.sample, dtype={"commit_hash": str, "full_name": str})
    report, per = estimate(smp, read(args.controls), v, int(S.get(cfg, "screening.bootstrap_iterations")),
                           int(S.get(cfg, "screening.seed")))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2) + "\n")
    per.to_csv(args.out.with_name(args.out.stem + "_repositories.csv"), index=False)
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
