#!/usr/bin/env python3
"""Select repositories using the union of approved commit and PR evidence.

candidates identifies initial and borderline repositories. describe builds
diagnostic tables before repository exclusions. select applies the processing
limit and repository exclusions. Supply --ca-judged to include newly qualifying
borderline repositories. Use selection.figure_ladder for the paper figure.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from itertools import combinations
from pathlib import Path

import pandas as pd
import yaml

PACKAGE = Path(__file__).resolve().parents[1]
DETECTION = PACKAGE / "ai_detection" / "code"
if str(DETECTION) not in sys.path:
    sys.path.insert(0, str(DETECTION))

import agent_catalogue as C  # noqa: E402
if str(PACKAGE) not in sys.path:
    sys.path.insert(0, str(PACKAGE))
from shared.provenance import write_manifest  # noqa: E402

CODE_DIRS = [PACKAGE / "selection", PACKAGE / "ai_detection" / "code", PACKAGE / "shared"]

T = 50
HCA, CA = 1, -1


# ── candidates ──────────────────────────────────────────────────────────────────

def detection_sets(detection_dir: Path) -> dict[str, dict[str, set]]:
    """{full_name: {"hca": commits, "ca": commits}} from the detection details."""
    out: dict[str, dict[str, set]] = {}
    for f in sorted((detection_dir / "details").glob("*.csv")):
        d = pd.read_csv(f, usecols=["full_name", "commit_hash", "ai_state"], dtype=str)
        state = pd.to_numeric(d["ai_state"], errors="coerce")
        for name, g in d.assign(state=state).groupby("full_name"):
            s = out.setdefault(name, {"hca": set(), "ca": set()})
            s["hca"] |= set(g.commit_hash[g.state == HCA].str.lower())
            s["ca"] |= set(g.commit_hash[g.state == CA].str.lower())
    return out


def last_status(summary: pd.DataFrame) -> pd.DataFrame:
    """One row per repository: a repository deferred by the first detection pass (over 2 GB) and scanned by
    the second has two rows; the successful one counts, otherwise the last."""
    s = summary.assign(_key=summary["full_name"].str.casefold(), _ok=(summary["status"] == "success").astype(int),
                       _order=range(len(summary)))
    s = s.sort_values(["_key", "_ok", "_order"]).drop_duplicates("_key", keep="last").sort_values("_order")
    return s.drop(columns=["_key", "_ok", "_order"]).reset_index(drop=True)


def candidates(detection_dir: Path, census_channel: Path, t: int = T) -> pd.DataFrame:
    summary = last_status(pd.read_csv(detection_dir / "summary.csv", dtype=str))
    det = detection_sets(detection_dir)
    ch = pd.read_parquet(census_channel)
    ch = ch[ch["pr_channel_ai"].astype(bool)]
    channel = {n: set(g.commit_hash.str.lower()) for n, g in ch.groupby("full_name")}
    rows = []
    for r in summary.to_dict("records"):
        name = r["full_name"]
        hca, ca = det.get(name, {}).get("hca", set()), det.get(name, {}).get("ca", set())
        pc = channel.get(name, set())
        ai = hca | pc
        n_ca = len(ca - ai)
        rows.append({"full_name": name, "frozen_head_sha": r.get("frozen_head_sha"), "status": r.get("status"),
                     "t_hca": len(hca), "t_channel": len(pc), "t": len(ai), "n_ca": n_ca,
                     "wave1": r.get("status") == "success" and len(ai) >= t,
                     "borderline": r.get("status") == "success" and len(ai) < t <= len(ai) + n_ca})
    return pd.DataFrame(rows)


# ── describe ──────────────────────────────────────────────────────────────────────

def threshold_ladder(cand: pd.DataFrame) -> pd.DataFrame:
    """Repositories with t >= threshold and their AI-attributed commits, over the successfully scanned ones."""
    ok = cand[cand["status"] == "success"]
    t = ok["t"].astype(int).to_numpy()
    top = int(t.max()) if len(t) else 0
    ladder = sorted({*range(1, 21), *range(25, 101, 5), *range(110, min(200, top) + 1, 10), *range(250, top + 1, 50)})
    total_commits, total_repos = max(int(t.sum()), 1), max(len(t), 1)
    rows = []
    for k in ladder:
        kept = t[t >= k]
        rows.append({"threshold": k, "repos": len(kept), "ai_commits": int(kept.sum()),
                     "share_repos": round(len(kept) / total_repos, 4), "share_ai_commits": round(kept.sum() / total_commits, 4)})
    return pd.DataFrame(rows)


_QUOTED = re.compile(r"(['\"`]).*?\1")
_EDGE = "[](){}<>:;,.!?\"'`*#|"


def normalise_subject(text: str) -> str:
    """Template of a subject: lower case; quoted strings and every word that is not purely alphabetic
    become ``<x>``; runs of ``<x>`` collapse into one."""
    s = _QUOTED.sub(" <x> ", (text or "").split("\n", 1)[0].strip().lower())
    out: list[str] = []
    for token in s.split():
        core = "" if token == "<x>" else token.strip(_EDGE)
        if core.isalpha():
            out.append(core)
        elif core or token == "<x>":
            if not out or out[-1] != "<x>":
                out.append("<x>")
    return " ".join(out)


def is_bot_or_agent(name, email, login, ident) -> bool:
    """A platform bot ([bot]) or an agent account of the catalogue."""
    name, email, login = (str(x or "").lower() for x in (name, email, login))
    if "[bot]" in name or "[bot]" in email or login.endswith("[bot]"):
        return True
    try:
        if ident is not None and not pd.isna(ident) and int(ident) in C.AGENT_IDS_HCA:
            return True
    except (TypeError, ValueError):
        pass
    return email in C.AGENT_ADDRESSES_HCA


def concentration(commits: pd.DataFrame, ai: set) -> dict:
    h = commits[commits["commit_hash"].str.lower().isin(ai)]
    n = len(h)
    if n == 0:
        return {"n_ai": 0}
    authors = h["author_email"].fillna("").str.lower().value_counts()
    bots = [is_bot_or_agent(*x) for x in zip(h["author_name"], h["author_email"], h["author_login"], h["author_id"])]
    templates = h["subject"].fillna("").map(normalise_subject).value_counts()
    return {"n_ai": n, "n_ai_authors": int(len(authors)), "top_author_share": round(authors.iloc[0] / n, 4),
            "bot_agent_share": round(sum(bots) / n, 4), "n_templates": int(len(templates)),
            "top_template": templates.index[0], "top_template_share": round(templates.iloc[0] / n, 4)}


def describe(cand: pd.DataFrame, github_dir: Path, detection_dir: Path, pr_channel: Path | None,
           config_events: Path | None, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    threshold_ladder(cand).to_csv(out / "threshold_ladder.csv", index=False)
    names = cand.loc[cand["wave1"].astype(bool) | cand["borderline"].astype(bool), "full_name"].tolist()
    det = detection_sets(detection_dir)
    channel: dict[str, set] = {}
    if pr_channel is not None:
        ch = pd.read_parquet(pr_channel)
        ch = ch[ch["pr_channel_ai"].astype(bool)]
        channel = {n: set(g.commit_hash.str.lower()) for n, g in ch.groupby("full_name")}
    sizes, conc, owners, first = [], [], {}, {}
    for name in names:
        d = github_dir / name.replace("/", "__")
        if not (d / "DONE").exists():
            sizes.append({"full_name": name, "github_stage": "missing", "n_java_commits": None})
            continue
        meta = json.loads((d / "repository.json").read_text())
        first[name] = meta.get("first_commit_time")
        com = pd.read_parquet(d / "commits.parquet")
        sizes.append({"full_name": name, "github_stage": "done", "n_java_commits": len(com),
                      "first_commit_time": first[name]})
        for h in com["commit_hash"].str.lower():
            owners.setdefault(h, []).append(name)
        ai = det.get(name, {}).get("hca", set()) | channel.get(name, set())
        conc.append({"full_name": name, **concentration(com, ai)})
    pd.DataFrame(sizes).to_csv(out / "sizes.csv", index=False)
    pd.DataFrame(conc).to_csv(out / "concentration.csv", index=False)
    shared = [(h, n) for h, ns in owners.items() if len(ns) > 1 for n in ns]
    pd.DataFrame(shared, columns=["commit_hash", "full_name"]).to_parquet(out / "shared_hashes.parquet", index=False)
    n_commits = {r["full_name"]: r["n_java_commits"] for r in sizes if r["n_java_commits"] is not None}
    pairs = Counter()
    for h, ns in owners.items():
        for a, b in combinations(sorted(set(ns)), 2):
            pairs[(a, b)] += 1
    rows = []
    for (a, b), k in sorted(pairs.items()):
        fa, fb = first.get(a), first.get(b)
        rows.append({"repo_a": a, "repo_b": b, "n_shared": k, "n_a": n_commits[a], "n_b": n_commits[b],
                     "share_a": round(k / n_commits[a], 4), "share_b": round(k / n_commits[b], 4),
                     "first_commit_a": fa, "first_commit_b": fb})
    pd.DataFrame(rows, columns=["repo_a", "repo_b", "n_shared", "n_a", "n_b", "share_a", "share_b", "first_commit_a",
                                "first_commit_b"]).to_csv(out / "shared_pairs.csv", index=False)
    if config_events is not None and config_events.exists():
        ev = pd.read_csv(config_events, dtype=str)
        cls = ev["class"].fillna("unclassified") if "class" in ev else pd.Series("unclassified", index=ev.index)
        ev.assign(cls=cls).groupby(["full_name", "cls"]).size().rename("events").reset_index() \
            .to_csv(out / "config_events_by_repo.csv", index=False)


# ── select ──────────────────────────────────────────────────────────────────────

CONFIG_KEYS = ("processing_size_limit", "shared_history_exclusions", "pipeline_dominated_exclusions")


def load_config(path: Path) -> dict:
    cfg = yaml.safe_load(path.read_text()) or {}
    missing = [k for k in CONFIG_KEYS if cfg.get(k) is None]
    if missing:
        raise SystemExit(f"{path}: selection values not set yet: {', '.join(missing)}")
    return cfg


def select(cand: pd.DataFrame, tables_dir: Path, cfg: dict, ca_judged: pd.DataFrame | None = None,
           t: int = T) -> tuple[pd.DataFrame, pd.DataFrame]:
    cand = cand.copy()
    cand["wave"] = None
    cand.loc[cand["wave1"].astype(bool), "wave"] = "1"
    if ca_judged is not None:
        judged = ca_judged[ca_judged["judged_ai"].astype(bool)].groupby("full_name").size()
        final = cand["borderline"].astype(bool) & (cand["t"] + cand["full_name"].map(judged).fillna(0) >= t)
        cand.loc[final, "wave"] = "final"
        cand.loc[final, "t"] = cand.loc[final, "t"] + cand.loc[final, "full_name"].map(judged).fillna(0).astype(int)
    chosen = cand[cand["wave"].notna()]
    sizes = pd.read_csv(tables_dir / "sizes.csv").set_index("full_name")
    reasons: dict[str, list[str]] = {}
    limit = float(cfg["processing_size_limit"])
    for name in chosen["full_name"]:
        n = sizes["n_java_commits"].get(name) if name in sizes.index else None
        if n is None or pd.isna(n):
            reasons.setdefault(name, []).append("github_stage_missing")
        elif n > limit:
            reasons.setdefault(name, []).append(f"size_limit: {int(n)} Java commits > {cfg['processing_size_limit']}")
    for x in cfg["shared_history_exclusions"]:
        reasons.setdefault(x["full_name"], []).append(f"shared_history: {x['reason']}")
    for q in cfg["pipeline_dominated_exclusions"]:
        reasons.setdefault(q["full_name"], []).append(f"pipeline_dominated: {q['reason']}")
    keep = chosen[~chosen["full_name"].isin(reasons)]
    excluded = chosen[chosen["full_name"].isin(reasons)].assign(
        reason=lambda d: d["full_name"].map(lambda n: "; ".join(reasons[n])))
    return (keep[["full_name", "frozen_head_sha", "wave", "t", "t_hca", "t_channel"]].reset_index(drop=True),
            excluded[["full_name", "wave", "t", "reason"]].reset_index(drop=True))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="step", required=True)
    a = sub.add_parser("candidates")
    a.add_argument("--detection-dir", type=Path, required=True)
    a.add_argument("--census-channel", type=Path, required=True)
    a.add_argument("--out", type=Path, required=True)
    b = sub.add_parser("describe")
    b.add_argument("--candidates", type=Path, required=True)
    b.add_argument("--github-dir", type=Path, required=True, help="the GitHub stage's repos/ directory")
    b.add_argument("--detection-dir", type=Path, required=True)
    b.add_argument("--pr-channel", type=Path, default=None, help="pr_channel.py output (complete association)")
    b.add_argument("--config-events", type=Path, default=None)
    b.add_argument("--out-dir", type=Path, required=True)
    c = sub.add_parser("select")
    c.add_argument("--candidates", type=Path, required=True)
    c.add_argument("--tables-dir", type=Path, required=True)
    c.add_argument("--config", type=Path, required=True)
    c.add_argument("--ca-judged", type=Path, default=None, help="CSV full_name,commit_hash,judged_ai (final wave)")
    c.add_argument("--out-dir", type=Path, required=True)
    args = ap.parse_args()
    if args.step == "candidates":
        df = candidates(args.detection_dir, args.census_channel)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(args.out, index=False)
        heads = args.out.parent / "candidate_heads.csv"          # input of the configuration scan and the GitHub stage
        df.loc[df.wave1 | df.borderline, ["full_name", "frozen_head_sha"]].to_csv(heads, index=False)
        write_manifest(args.out.parent, "selection_candidates", code_dirs=CODE_DIRS, params={"t": T},
                       inputs=[args.detection_dir / "summary.csv", *sorted((args.detection_dir / "details").glob("*.csv")),
                               args.census_channel], outputs=[args.out, heads], name="candidates_manifest.json")
        print(f"{len(df)} repositories; wave 1: {int(df.wave1.sum())}; borderline: {int(df.borderline.sum())}")
    elif args.step == "describe":
        describe(pd.read_csv(args.candidates), args.github_dir, args.detection_dir, args.pr_channel,
               args.config_events, args.out_dir)
        write_manifest(args.out_dir, "selection_describe", code_dirs=CODE_DIRS,
                       inputs=[args.candidates, *[x for x in (args.pr_channel, args.config_events) if x]],
                       outputs=sorted(p for p in args.out_dir.iterdir() if p.name != "manifest.json"))
    else:
        cfg = load_config(args.config)
        judged = pd.read_csv(args.ca_judged) if args.ca_judged else None
        keep, excluded = select(pd.read_csv(args.candidates), args.tables_dir, cfg, judged)
        args.out_dir.mkdir(parents=True, exist_ok=True)
        keep.to_csv(args.out_dir / "processing.csv", index=False)
        (args.out_dir / "processing_repos.txt").write_text("".join(f"{n}\n" for n in keep.full_name))
        excluded.to_csv(args.out_dir / "excluded.csv", index=False)
        (args.out_dir / "selection_used.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False))
        write_manifest(args.out_dir, "selection_select", code_dirs=CODE_DIRS, configs=[args.config],
                       inputs=[args.candidates, *sorted(args.tables_dir.glob("*.csv")),
                               *([args.ca_judged] if args.ca_judged else [])],
                       outputs=[args.out_dir / f for f in ("processing.csv", "processing_repos.txt", "excluded.csv",
                                                           "selection_used.yaml")])
        print(f"processing {len(keep)}; excluded {len(excluded)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
