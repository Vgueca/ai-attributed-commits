#!/usr/bin/env python3
"""Choose, evaluate or apply the jury. Use --members 2 for the study.

Choose on the selection rows using each model and prompt's most frequent label.
Ties and invalid answers count as UNCLEAR. Only unanimous TP or FP verdicts
are automatic. Other items need review before their final labels are used.

Evaluation reports automatic decisions separately. Per-stratum and weighted
results use the reference label for the items routed to review.
See the jury README for commands and scoring examples.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from validation_metrics import evaluate_pairs, krippendorff_alpha_nominal, wilson_ci  # noqa: E402

KEY = ["full_name", "commit_hash"]
CANDIDATE = ["model", "prompt_variant"]


def modal_labels(j: pd.DataFrame) -> pd.DataFrame:
    """One row per candidate and commit: label (most frequent over runs), runs, flipped."""
    ok = j[j["status"].isin(["ok", "invalid_answer"])].copy()
    ok.loc[ok["status"] == "invalid_answer", "llm_label"] = "UNCLEAR"
    rows = []
    for key, g in ok.groupby(CANDIDATE + KEY, sort=True):
        counts = Counter(g["llm_label"])
        top = counts.most_common()
        label = top[0][0] if len(top) == 1 or top[0][1] > top[1][1] else "UNCLEAR"
        rows.append({**dict(zip(CANDIDATE + KEY, key)), "label": label, "runs": int(len(g)),
                     "invalid_runs": int((g["status"] == "invalid_answer").sum()),
                     "flipped": len(counts) > 1, "family": g["family"].iloc[0]})
    return pd.DataFrame(rows)


def stability(j: pd.DataFrame) -> pd.DataFrame:
    """Per candidate and k: share of commits whose label over the first k runs equals the label over all runs."""
    final = modal_labels(j).set_index(CANDIDATE + KEY)["label"]
    out = []
    for k in range(1, int(j["run"].max()) + 1):
        at_k = modal_labels(j[j["run"] <= k]).set_index(CANDIDATE + KEY)["label"]
        same = (at_k == final.reindex(at_k.index)).groupby(level=CANDIDATE).mean()
        out += [{"model": m, "prompt_variant": p, "k": k, "same_as_final": round(float(v), 4)}
                for (m, p), v in same.items()]
    return pd.DataFrame(out)


def gold_pairs(gold: pd.DataFrame, sample: pd.DataFrame, labels: pd.DataFrame, subset: str) -> pd.DataFrame:
    g = gold.merge(sample[["item_id", "stratum", "set"] + KEY], on="item_id")
    g = g[g["set"] == subset]
    return g.merge(labels, on=KEY, how="left")


def choose(gold: pd.DataFrame, sample: pd.DataFrame, modal: pd.DataFrame, reps: int = 2000, members: int = 3) -> dict:
    m = gold_pairs(gold, sample, modal, "selection")
    if m["label"].isna().any():
        raise SystemExit("a candidate has no label for some selection commits")
    scores = []
    for (model, prompt), g in m.groupby(CANDIDATE):
        e = evaluate_pairs(list(zip(g["gold_label"], g["label"])), bootstrap_reps=reps)
        scores.append({"model": model, "prompt_variant": prompt, "family": g["family"].iloc[0], "n": int(e["n"]),
                       "invalid_runs": int(g["invalid_runs"].sum()),
                       "kappa": e["cohen_kappa"], "kappa_ci": [e.get("cohen_kappa_ci_low"), e.get("cohen_kappa_ci_high")],
                       "tp_precision": e["tp_precision"]})
    s = pd.DataFrame(scores).sort_values(["kappa", "tp_precision", "model", "prompt_variant"],
                                         ascending=[False, False, True, True])
    best = s.drop_duplicates("model")                                        # best prompt per model
    jury, families = [], set()
    for r in best.to_dict("records"):
        if r["family"] not in families:
            families.add(r["family"])
            jury.append({k: r[k] for k in ("model", "prompt_variant", "family", "kappa", "tp_precision", "invalid_runs")})
        if len(jury) == members:
            break
    if len(jury) < members:
        raise SystemExit(f"only {len(jury)} model families among the candidates; the jury needs {members}")
    return {"jury": jury, "ranking": best.to_dict("records"), "all_candidates": s.to_dict("records")}


def verdicts(modal: pd.DataFrame, jury: list[dict]) -> pd.DataFrame:
    members = []
    for i, m in enumerate(jury):
        part = modal[(modal["model"] == m["model"]) & (modal["prompt_variant"] == m["prompt_variant"])]
        members.append(part[KEY + ["label"]].rename(columns={"label": f"member_{i + 1}"}))
    v = members[0]
    for part in members[1:]:
        v = v.merge(part, on=KEY, how="outer")
    cols = [f"member_{i + 1}" for i in range(len(jury))]
    votes = v[cols].fillna("MISSING").values.tolist()
    v["majority"] = [next((x for x, c in Counter(r).items() if c > len(r) / 2 and x != "MISSING"), "UNCLEAR")
                     for r in votes]
    v["unanimous"] = [len(set(r)) == 1 and r[0] != "MISSING" for r in votes]
    v["route"] = ["jury" if u and maj in ("TP", "FP") else "human" for u, maj in zip(v["unanimous"], v["majority"])]
    return v


def apply(modal: pd.DataFrame, jury: list[dict]) -> pd.DataFrame:
    """The verdict of every item: the members' labels, the majority, the route, and final_label (the
    majority where the jury decides, empty where a human decides)."""
    v = verdicts(modal, jury)
    v["final_label"] = [m if r == "jury" else "" for m, r in zip(v["majority"], v["route"])]
    return v.sort_values(KEY).reset_index(drop=True)


def evaluate(gold: pd.DataFrame, sample: pd.DataFrame, strata: pd.DataFrame, verdict: pd.DataFrame) -> dict:
    m = gold_pairs(gold, sample, verdict, "evaluation")
    auto = m[m["route"] == "jury"]
    out = {"n": int(len(m)), "routed_to_human": int((m["route"] != "jury").sum())}
    e = evaluate_pairs(list(zip(auto["gold_label"], auto["majority"])))
    out["jury_decided"] = {k: e.get(k) for k in ("n", "cohen_kappa", "cohen_kappa_ci_low", "cohen_kappa_ci_high",
                                                 "tp_precision", "tp_recall")}
    out["jury_decided"]["krippendorff_alpha"] = krippendorff_alpha_nominal(list(zip(auto["gold_label"], auto["majority"])))
    # Final labels: the jury where it decides, the human (here the gold) elsewhere.
    m["final"] = [v if r == "jury" else g for v, r, g in zip(m["majority"], m["route"], m["gold_label"])]
    w = strata.set_index("stratum")["weight"]
    per, num_p, den_p, num_r, den_r = {}, 0.0, 0.0, 0.0, 0.0
    for name, g in m.groupby("stratum"):
        pred_tp, gold_tp = g["final"] == "TP", g["gold_label"] == "TP"
        hit = int((pred_tp & gold_tp).sum())
        p = wilson_ci(hit, int(pred_tp.sum()))
        r = wilson_ci(hit, int(gold_tp.sum()))
        per[name] = {"n": int(len(g)), "routed_to_human": int((g["route"] != "jury").sum()),
                     "tp_precision": p, "tp_recall": r}
        num_p += w[name] * hit
        den_p += w[name] * int(pred_tp.sum())
        num_r += w[name] * hit
        den_r += w[name] * int(gold_tp.sum())
    out["per_stratum"] = per
    out["population_tp_precision"] = num_p / den_p if den_p else None
    out["population_tp_recall"] = num_r / den_r if den_r else None
    return out


def load_judgements(dirs: list[Path]) -> pd.DataFrame:
    return pd.concat([pd.read_csv(d / "judgements.csv", dtype={"llm_label": str}, keep_default_na=False)
                      .assign(run=lambda x: x["run"].astype(int)) for d in dirs], ignore_index=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["choose", "evaluate", "apply"])
    ap.add_argument("--gold", type=Path)
    ap.add_argument("--sample", type=Path)
    ap.add_argument("--judgements", type=Path, nargs="+", required=True)
    ap.add_argument("--strata", type=Path)
    ap.add_argument("--jury", type=Path)
    ap.add_argument("--members", type=int, default=3, help="choose: number of jury members (configs: jury_size)")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    j = load_judgements(a.judgements)
    modal = modal_labels(j)
    if a.step == "apply":
        v = apply(modal, json.loads(a.jury.read_text())["jury"])
        v.to_csv(a.out, index=False)
        print(v["route"].value_counts().to_dict())
        return 0
    gold, sample = pd.read_csv(a.gold, dtype=str), pd.read_csv(a.sample, dtype=str)
    if a.step == "choose":
        res = choose(gold, sample, modal, members=a.members)
        res["flip_rate"] = modal.groupby(CANDIDATE)["flipped"].mean().round(4).reset_index().to_dict("records")
        res["stability"] = stability(j).to_dict("records")
    else:
        res = evaluate(gold, sample, pd.read_csv(a.strata), verdicts(modal, json.loads(a.jury.read_text())["jury"]))
    a.out.write_text(json.dumps(res, indent=2, default=str) + "\n")
    print(json.dumps(res.get("jury") or {k: res[k] for k in ("n", "routed_to_human", "population_tp_precision")},
                     default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
