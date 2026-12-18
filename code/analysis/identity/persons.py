#!/usr/bin/env python3
"""Link author records and identify the human developer of attributed commits.

Strict IDs use GitHub accounts, email and .mailmap. Loose IDs also link
matching full names within a project. For agent authors, a single resolved
human co-author can supply the principal. Unknown principals receive -1.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

PACKAGE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PACKAGE / "ai_detection" / "code"))

import agent_catalogue as C  # noqa: E402

MAX_NAMES_PER_ACCOUNT = 20
PLACEHOLDER_EMAIL = re.compile(r"^(root|admin|user|test|none|nobody|noreply|no-reply|you|me|email|unknown)@|@localhost|"
                               r"@example\.(com|org)$|^none@none$|\(none\)", re.I)
AGENT_IDS = set(C.AGENT_IDS_HCA) | set(C.AGENT_IDS_CA)


class UnionFind:
    def __init__(self, n: int):
        self.p = list(range(n))

    def find(self, a: int) -> int:
        while self.p[a] != a:
            self.p[a] = self.p[self.p[a]]
            a = self.p[a]
        return a

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[max(ra, rb)] = min(ra, rb)


def norm_name(n) -> str:
    return " ".join(str(n or "").lower().split())


def is_agent(name: str, email: str) -> bool:
    """An agent account, by exact address, noreply account ID or login (never by display name)."""
    ident, login = C.noreply_parts(email)
    bare = login.replace("[bot]", "")
    if email in C.AGENT_ADDRESSES_HCA or email in C.AGENT_ADDRESSES_CA:
        return True
    if ident is not None and ident in AGENT_IDS:
        return True
    if bare in C.AGENT_LOGINS_CA:
        return True
    if "[bot]" in login and (bare in C.AGENT_ACCOUNT_LOGINS or bare in C.GENERIC_LOGINS):
        return True
    return False


def commit_records(full_name: str, ids: pd.DataFrame, gh: pd.DataFrame | None, ai: dict) -> pd.DataFrame:
    acc = {}
    if gh is not None and len(gh):
        acc = {str(h).lower(): (i, lg) for h, i, lg in zip(gh["commit_hash"], gh["author_id"], gh["author_login"])}
    rows = []
    for r in ids.itertuples():
        h = str(r.commit_hash).lower()
        aid, _ = acc.get(h, (None, None))
        nid, _ = C.noreply_parts(str(r.author_email or "").lower())
        is_ai = bool(ai.get(h, False))
        cos = [(norm_name(x.get("name")), str(x.get("email") or "").strip().lower(), x.get("noreply_id"))
               for x in json.loads(r.coauthors_json or "[]")] if is_ai else []
        rows.append({"full_name": full_name, "commit_hash": h, "name": norm_name(r.author_name),
                     "email": str(r.author_email or "").strip().lower(), "name_mm": norm_name(r.author_name_mailmap),
                     "email_mm": str(r.author_email_mailmap or "").strip().lower(),
                     "account_id": int(aid) if aid is not None and not pd.isna(aid) else None,
                     "noreply_id": nid, "ai": is_ai, "coauthors": cos})
    return pd.DataFrame(rows)


def build(df: pd.DataFrame) -> pd.DataFrame:
    """Persons and principals for the commit records of every repository."""
    keys = pd.concat([df[["name", "email"]], df[["name_mm", "email_mm"]].set_axis(["name", "email"], axis=1)])
    keys = keys.drop_duplicates().reset_index(drop=True)
    idx = {(n, e): i for i, (n, e) in enumerate(zip(keys["name"], keys["email"]))}
    df = df.assign(ident=[idx[(n, e)] for n, e in zip(df["name"], df["email"])],
                   ident_mm=[idx[(n, e)] for n, e in zip(df["name_mm"], df["email_mm"])])
    names_per_email = keys.groupby("email")["name"].nunique()
    acc_per_email = df.dropna(subset=["account_id"]).groupby("email")["account_id"].nunique()
    cls = []
    for n, e in zip(keys["name"], keys["email"]):
        if is_agent(n, e):
            cls.append("agent")
        elif "[bot]" in n or "[bot]" in e:
            cls.append("bot")
        elif PLACEHOLDER_EMAIL.search(e) or (names_per_email.get(e, 0) >= 3 and acc_per_email.get(e, 0) != 1):
            cls.append("placeholder")
        else:
            cls.append("human")
    keys["cls"] = cls
    human = keys["cls"].to_numpy() == "human"

    edges: dict[str, list] = {k: [] for k in ("E1", "E2", "E3", "E4")}
    ident_acc: dict[int, set] = defaultdict(set)
    for i, a, nid in zip(df["ident"], df["account_id"], df["noreply_id"]):
        for v in (a, nid):
            if v is not None and not (isinstance(v, float) and np.isnan(v)):
                ident_acc[i].add(int(v))
    names_per_acc: dict[int, set] = defaultdict(set)
    for i, accs in ident_acc.items():
        for a in accs:
            names_per_acc[a].add(keys["name"][i])
    by_acc: dict[int, set] = defaultdict(set)
    for i, accs in ident_acc.items():
        if human[i]:
            for a in accs:
                if len(names_per_acc[a]) <= MAX_NAMES_PER_ACCOUNT:
                    by_acc[a].add(i)
    for members in by_acc.values():
        m = sorted(members)
        edges["E1"] += [(m[0], j) for j in m[1:]]
    for _, g in keys[human].groupby("email"):
        m = sorted(g.index)
        edges["E2"] += [(m[0], j) for j in m[1:]]
    for a, b in set(zip(df["ident"], df["ident_mm"])):
        if a != b and human[a] and human[b]:
            edges["E3"].append((a, b))
    for _, g in df.groupby("full_name"):
        cand: dict[str, set] = defaultdict(set)
        for i in set(g["ident"]):
            toks = keys["name"][i].split()
            if human[i] and len(toks) >= 2 and all(len(t) >= 3 for t in toks):
                cand[keys["name"][i]].add(i)
        for members in cand.values():
            m = sorted(members)
            edges["E4"] += [(m[0], j) for j in m[1:]]

    def components(types):
        uf = UnionFind(len(keys))
        for t in types:
            for a, b in edges[t]:
                uf.union(a, b)
        return np.array([uf.find(i) for i in range(len(keys))])

    strict, loose = components(["E1", "E2", "E3"]), components(["E1", "E2", "E3", "E4"])
    by_email: dict[str, set] = defaultdict(set)
    for i, e in enumerate(keys["email"]):
        by_email[e].add(i)
    out = df[["full_name", "commit_hash", "ai"]].copy()
    out["cls"] = keys["cls"].to_numpy()[df["ident"].to_numpy()]
    out["person_strict"] = strict[df["ident_mm"].to_numpy()]
    out["person_loose"] = loose[df["ident_mm"].to_numpy()]
    rule, ps, pl = [], [], []
    for c, s, lo, cos, ai in zip(out["cls"], out["person_strict"], out["person_loose"], df["coauthors"], df["ai"]):
        if not ai:
            rule.append("")
            ps.append(-1)
            pl.append(-1)
            continue
        if c == "human":
            rule.append("human_author")
            ps.append(s)
            pl.append(lo)
            continue
        humans = set()
        for _, e, nid in cos:
            humans.update(i for i in by_email.get(e, ()) if human[i])
            if nid is not None and not pd.isna(nid):
                humans.update(i for i in by_acc.get(int(nid), ()) if human[i])
        if c == "agent" and len({strict[i] for i in humans}) == 1:
            i = next(iter(humans))
            rule.append("agent_author_one_human_coauthor")
            ps.append(strict[i])
            pl.append(loose[i])
        else:
            rule.append("unknown")
            ps.append(-1)
            pl.append(-1)
    out["principal_rule"], out["principal_strict"], out["principal_loose"] = rule, ps, pl
    out.attrs["edges"] = {k: len(v) for k, v in edges.items()}
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--results", type=Path, required=True)
    ap.add_argument("--github-dir", type=Path, required=True)
    ap.add_argument("--repos", type=Path, required=True)
    ap.add_argument("--labels", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    labels = pd.read_parquet(a.labels, columns=["full_name", "commit_hash", "ai"])
    parts = []
    for name in pd.read_csv(a.repos)["full_name"]:
        owner, repo = name.split("/", 1)
        ids = pd.read_parquet(a.results / f"{owner}_{repo}" / "identities.parquet")
        ghf = a.github_dir / f"{owner}__{repo}" / "commits.parquet"
        gh = pd.read_parquet(ghf, columns=["commit_hash", "author_id", "author_login"]) if ghf.exists() else None
        lab = labels[labels["full_name"] == name]
        parts.append(commit_records(name, ids, gh, dict(zip(lab["commit_hash"].str.lower(), lab["ai"].astype(bool)))))
    out = build(pd.concat(parts, ignore_index=True))
    a.out.parent.mkdir(parents=True, exist_ok=True)
    out.to_parquet(a.out, index=False)
    hum = out["cls"] == "human"
    print(json.dumps({"commits": len(out), "persons_strict": int(out.loc[hum, "person_strict"].nunique()),
                      "persons_loose": int(out.loc[hum, "person_loose"].nunique()), "edges": out.attrs["edges"],
                      "principal_rules": out.loc[out["ai"], "principal_rule"].value_counts().to_dict()},
                     indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
