#!/usr/bin/env python3
"""GitHub collection stage: identities, PRs, squash inner commits and fix evidence, at the census snapshot.

Per repository (read at its frozen_head_sha), in four resumable stages:
  A. commits.parquet   every corpus commit (Java-touching, 2018 to the observation end): account IDs of
                       author, committer and co-authors (4a), and all associated PRs (4f) with the selected PR
                       (the one whose merge commit is in the snapshot's history, i.e. merged into the default
                       branch; several -> flagged, none selected);
  B. prs.parquet       every PR of the repository (4b): number, title, state, branches, labels, author,
                       merge commit, number of commits;
  C. pr_details.parquet for the merged PRs associated with corpus commits, the agent PRs and the multi-commit
                       squash PRs: title, description, closing issues, timeline links, #N references (4e); for
                       squash PRs also the inner commits (4c);
  D. issues.parquet    every issue or PR cited as #N in those descriptions or in corpus commit messages.
Raw responses are kept as gzipped JSON lines with their fetch time. All outputs contain personal data
(names, e-mails) and stay outside the repository; the analysis uses derived, hashed tables.

Usage:
    python collect.py --repos frozen_heads.csv --observation-end YYYY-MM-DD --token-file TOKENS.yml \
        --work-dir WORK --out-dir OUT [--repo-labels pr_labels.json] [--threads 4] [--keep-clones]
"""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import shutil
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
PACKAGE = HERE.parents[1]
for p in (HERE, PACKAGE):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import queries as Q  # noqa: E402
import rules  # noqa: E402
from github_client import GraphQL, TokenPool  # noqa: E402
from shared import git_snapshot as G  # noqa: E402
from shared.provenance import write_manifest  # noqa: E402

COMMITS_PER_QUERY, DETAILS_PER_QUERY, SQUASH_PER_QUERY, ISSUES_PER_QUERY = 10, 10, 5, 25
DETAIL_COLUMNS = ["number", "found", "title", "body", "closing_json", "timeline_json", "body_refs_json",
                  "n_inner_commits", "inner_commits_json", "inner_truncated", "detail_reduced", "detail_failed"]
ISSUE_COLUMNS = ["number", "found", "typename", "title", "created_at", "author_login", "labels_json", "issue_type"]


class RawLog:
    """Append-only gzipped JSON lines of raw responses, one file per repository and stage."""

    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path, self._lock = path, threading.Lock()

    def write(self, kind: str, body: dict) -> None:
        line = json.dumps({"fetched_at": datetime.now(timezone.utc).isoformat(), "kind": kind,
                           "data": body.get("data"), "errors": body.get("errors")})
        with self._lock, gzip.open(self.path, "at", encoding="utf-8") as fh:
            fh.write(line + "\n")


def fetch_aliased(gq, owner: str, name: str, items: list, body_fn, fragments: str, prefix: str, raw: RawLog,
                  kind: str, min_split: int = 1, reduced: list[str] | None = None) -> dict:
    """{item: node or None}; a failing batch is split in halves down to ``min_split`` items. A single item that
    still fails is asked again with each of the ``reduced`` fragments in turn (smaller nested pages; its node is
    then marked ``_reduced``); if all of them fail, the item is recorded as ``{"_failed": True}`` and the
    repository goes on."""
    try:
        res = gq.query(Q.repo_query(owner, name, body_fn(items), fragments))
        raw.write(kind, res)
        repo = (res.get("data") or {}).get("repository")
        if repo is None:
            raise RuntimeError(f"repository not resolved: {json.dumps(res.get('errors'))[:300]}")
        return {it: repo.get(f"{prefix}{i}") for i, it in enumerate(items)}
    except RuntimeError:
        if len(items) <= min_split:
            if reduced is None or len(items) != 1:
                raise
            last = ""
            for fragments_reduced in reduced:
                try:
                    res = gq.query(Q.repo_query(owner, name, body_fn(items), fragments_reduced))
                except RuntimeError as exc:
                    last = str(exc)
                    continue
                raw.write(f"{kind}_reduced", res)
                node = ((res.get("data") or {}).get("repository") or {}).get(f"{prefix}0")
                return {items[0]: {**node, "_reduced": True} if node else node}
            print(f"{owner}/{name} {kind} {items[0]}: not fetched with any page size ({last}); recorded as failed",
                  file=sys.stderr, flush=True)
            return {items[0]: {"_failed": True}}
        h = len(items) // 2
        return {**fetch_aliased(gq, owner, name, items[:h], body_fn, fragments, prefix, raw, kind, min_split, reduced),
                **fetch_aliased(gq, owner, name, items[h:], body_fn, fragments, prefix, raw, kind, min_split, reduced)}


def _actor(a: dict | None) -> dict:
    a = a or {}
    u = a.get("user") or {}
    return {"email": a.get("email"), "name": a.get("name"), "id": u.get("databaseId"), "login": u.get("login")}


def commit_row(oid: str, c: dict | None, history) -> dict:
    if not c:
        return {"commit_hash": oid, "found": False}
    au, co = _actor(c.get("author")), _actor(c.get("committer"))
    apr = c.get("associatedPullRequests") or {"totalCount": 0, "nodes": []}
    prs = [{"number": p["number"], "state": p.get("state"), "merged": p.get("merged"), "merged_at": p.get("mergedAt"),
            "baseRefName": p.get("baseRefName"), "merge_commit": ((p.get("mergeCommit") or {}).get("oid") or "").lower() or None}
           for p in apr["nodes"]]
    selected, several = rules.select_pr(prs, history)
    return {"commit_hash": oid, "found": True,
            "author_email": au["email"], "author_name": au["name"], "author_id": au["id"], "author_login": au["login"],
            "committer_email": co["email"], "committer_name": co["name"], "committer_id": co["id"],
            "committer_login": co["login"], "n_authors": (c.get("authors") or {}).get("totalCount"),
            "authors_json": json.dumps([_actor(n) for n in (c.get("authors") or {}).get("nodes", [])]),
            "n_prs": apr["totalCount"], "prs_json": json.dumps(prs), "pr_selected": selected,
            "pr_several_merged": several, "pr_list_truncated": apr["totalCount"] > len(apr["nodes"])}


def pr_list_row(n: dict) -> dict:
    a = n.get("author") or {}
    mc_author = (((n.get("mergeCommit") or {}).get("author") or {}).get("user") or {})
    return {"number": n["number"], "title": n.get("title"), "state": n.get("state"), "merged": n.get("merged"),
            "merged_at": n.get("mergedAt"), "created_at": n.get("createdAt"), "head_ref": n.get("headRefName"),
            "base_ref": n.get("baseRefName"), "cross_repository": n.get("isCrossRepository"),
            "author_type": a.get("__typename"), "author_login": a.get("login"), "author_id": a.get("databaseId"),
            "merge_commit": ((n.get("mergeCommit") or {}).get("oid") or "").lower() or None,
            "merge_commit_author_login": mc_author.get("login"), "merge_commit_author_id": mc_author.get("databaseId"),
            "n_commits": (n.get("commits") or {}).get("totalCount"),
            "labels_json": json.dumps([x["name"] for x in (n.get("labels") or {}).get("nodes", [])])}


def as_rule_pr(row: dict) -> dict:
    """A prs.parquet row in the shape the rules expect."""
    return {"number": row["number"], "merged": row["merged"], "baseRefName": row["base_ref"],
            "headRefName": row["head_ref"], "labels": json.loads(row["labels_json"] or "[]"),
            "author_type": row["author_type"], "author_login": row["author_login"],
            "mergeCommit": {"oid": row["merge_commit"]}, "n_commits": row["n_commits"]}


def _issue(node: dict | None) -> dict | None:
    if not node:
        return None
    return {"number": node.get("number"), "title": node.get("title"), "created_at": node.get("createdAt"),
            "author_login": (node.get("author") or {}).get("login"),
            "labels": [x["name"] for x in (node.get("labels") or {}).get("nodes", [])],
            "issue_type": (node.get("issueType") or {}).get("name")}


def detail_row(number: int, p: dict | None) -> dict:
    if p and p.get("_failed"):
        return {"number": number, "found": False, "detail_failed": True}
    if not p:
        return {"number": number, "found": False}
    timeline = []
    for e in (p.get("timelineItems") or {}).get("nodes", []):
        node = e.get("subject") if e.get("__typename") == "ConnectedEvent" else e.get("source")
        if node and node.get("__typename") == "Issue":
            timeline.append({"route": "connected" if e["__typename"] == "ConnectedEvent" else "cross_referenced",
                             **_issue(node)})
    commits = p.get("commits")
    inner = None
    if commits is not None:
        inner = [{"oid": n["commit"]["oid"], "message": n["commit"].get("message"),
                  "author": _actor(n["commit"].get("author")), "committer": _actor(n["commit"].get("committer")),
                  "authors": [_actor(a) for a in (n["commit"].get("authors") or {}).get("nodes", [])]}
                 for n in commits.get("nodes", [])]
    return {"number": number, "found": True, "title": p.get("title"), "body": p.get("body"),
            "closing_json": json.dumps([_issue(i) for i in (p.get("closingIssuesReferences") or {}).get("nodes", [])]),
            "timeline_json": json.dumps(timeline), "body_refs_json": json.dumps(sorted(rules.refs(p.get("body")))),
            "n_inner_commits": commits.get("totalCount") if commits is not None else None,
            "inner_commits_json": json.dumps(inner) if inner is not None else None,
            "inner_truncated": bool(commits is not None and commits.get("totalCount", 0) > len(commits.get("nodes", []))),
            "detail_reduced": bool(p.get("_reduced"))}


def issue_row(number: int, node: dict | None) -> dict:
    if not node:
        return {"number": number, "found": False}
    base = _issue(node)
    return {"number": number, "found": True, "typename": node.get("__typename"), "title": base["title"],
            "created_at": base["created_at"], "author_login": base["author_login"],
            "labels_json": json.dumps(base["labels"]), "issue_type": base["issue_type"]}


def _write(df: pd.DataFrame, path: Path) -> None:
    for col in ("author_id", "committer_id"):
        if col in df:
            df[col] = df[col].astype("Int64")
    tmp = path.with_suffix(".part")
    df.to_parquet(tmp, index=False)
    tmp.replace(path)


PR_PAGE_SIZES = (100, 50, 25, 12)


def list_prs(gq, owner: str, name: str, raw: RawLog) -> tuple[pd.DataFrame, str | None]:
    """Every PR of the repository (4b), and the default branch name. A page that GitHub cannot serve in time
    (HTTP 502/503/504, or a 200 without a JSON body, for PRs with heavy fields) is asked again from the same
    cursor with half as many PRs."""
    rows, after, default_branch, size = [], None, None, 0
    while True:
        try:
            res = gq.query(Q.PR_LIST, {"owner": owner, "name": name, "after": after, "first": PR_PAGE_SIZES[size]})
        except RuntimeError as exc:
            if size + 1 < len(PR_PAGE_SIZES) and any(f"HTTP {c}" in str(exc) for c in (502, 503, 504, 200)):
                size += 1
                continue
            raise
        raw.write("pr_list", res)
        repo = (res.get("data") or {}).get("repository")
        if repo is None:
            raise RuntimeError(f"repository not resolved: {json.dumps(res.get('errors'))[:300]}")
        default_branch = (repo.get("defaultBranchRef") or {}).get("name")
        page = repo["pullRequests"]
        rows += [pr_list_row(n) for n in page["nodes"]]
        if not page["pageInfo"]["hasNextPage"]:
            break
        after = page["pageInfo"]["endCursor"]
    return pd.DataFrame(rows, columns=list(pr_list_row({"number": 0}).keys())), default_branch


def collect_repo(gq, full_name: str, sha: str, observation_end: str, repo_dir: Path, out: Path, raw_dir: Path,
                 repo_labels: frozenset, threads: int = 4) -> dict:
    owner, name = full_name.split("/", 1)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    commits = G.corpus_commits(repo_dir, sha, observation_end)
    parents = G.parent_counts(repo_dir, sha)
    messages = G.commit_messages(repo_dir, commits)
    pool = ThreadPoolExecutor(max_workers=threads)
    try:
        # B first: the default branch name is needed to select a commit's PR.
        fprs = out / "prs.parquet"
        if fprs.exists():
            prs = pd.read_parquet(fprs)
            default_branch = json.loads((out / "repository.json").read_text())["default_branch"]
        else:
            prs, default_branch = list_prs(gq, owner, name, RawLog(raw_dir / "prs.jsonl.gz"))
            (out / "repository.json").write_text(json.dumps({"full_name": full_name, "frozen_head_sha": sha,
                                                             "default_branch": default_branch,
                                                             "first_commit_time": G.first_commit_time(repo_dir, sha)})
                                                 + "\n")
            prs["merged_into_snapshot"] = [bool(m) and (mc or "") in parents for m, mc in zip(prs["merged"], prs["merge_commit"])]
            _write(prs, fprs)
        # A: commits.
        fcom = out / "commits.parquet"
        if not fcom.exists():
            raw = RawLog(raw_dir / "commits.jsonl.gz")
            chunks = [commits[i:i + COMMITS_PER_QUERY] for i in range(0, len(commits), COMMITS_PER_QUERY)]
            merged: dict = {}
            for part in pool.map(lambda ch: fetch_aliased(gq, owner, name, ch, Q.commits_body, Q.COMMIT, "c", raw,
                                                          "commits"), chunks):
                merged.update(part)
            rows = []
            for o in commits:
                row = commit_row(o, merged.get(o), parents)
                row["n_parents"] = parents.get(o)                     # from the snapshot's history
                row["subject"] = (messages.get(o) or "").split("\n", 1)[0]
                rows.append(row)
            _write(pd.DataFrame(rows), fcom)
        com = pd.read_parquet(fcom)
        # C: details of the relevant PRs.
        fdet = out / "pr_details.parquet"
        rule_prs = [as_rule_pr(r) for r in prs.to_dict("records")]
        associated = set()
        for js in com.get("prs_json", pd.Series(dtype=str)).dropna():
            associated |= {int(p["number"]) for p in json.loads(js) if rules.merged_into(p, parents)}
        squash = {p["number"] for p in rule_prs if rules.squash_candidate(p, parents)}
        agents = {p["number"] for p in rule_prs if rules.merged_into(p, parents) and rules.agent_of_pr(p, repo_labels)}
        if not fdet.exists():
            raw = RawLog(raw_dir / "pr_details.jsonl.gz")
            plain = sorted((associated | agents) - squash)
            sq = sorted(squash)
            jobs = ([(plain[i:i + DETAILS_PER_QUERY], False) for i in range(0, len(plain), DETAILS_PER_QUERY)]
                    + [(sq[i:i + SQUASH_PER_QUERY], True) for i in range(0, len(sq), SQUASH_PER_QUERY)])

            def run(job):
                nums, with_commits = job
                return fetch_aliased(gq, owner, name, nums, lambda n: Q.prs_body(n, with_commits),
                                     Q.DETAIL_WITH_COMMITS if with_commits else Q.DETAIL, "p", raw, "pr_details",
                                     reduced=[Q.DETAIL_WITH_COMMITS_REDUCED, Q.DETAIL_WITH_COMMITS_MINIMAL]
                                     if with_commits else [Q.DETAIL_REDUCED, Q.DETAIL_MINIMAL])
            got: dict = {}
            for part in pool.map(run, jobs):
                got.update(part)
            _write(pd.DataFrame([detail_row(n, got.get(n)) for n in sorted(got)], columns=DETAIL_COLUMNS), fdet)
        det = pd.read_parquet(fdet)
        # D: issues and PRs cited as #N in PR descriptions and corpus commit messages.
        fiss = out / "issues.parquet"
        if not fiss.exists():
            raw = RawLog(raw_dir / "issues.jsonl.gz")
            cited = set()
            for js in det.get("body_refs_json", pd.Series(dtype=str)).dropna():
                cited |= set(json.loads(js))
            for msg in messages.values():
                cited |= rules.refs(msg)
            cited = sorted(cited)
            chunks = [cited[i:i + ISSUES_PER_QUERY] for i in range(0, len(cited), ISSUES_PER_QUERY)]
            got = {}
            for part in pool.map(lambda ch: fetch_aliased(gq, owner, name, ch, Q.issues_body, Q.ISSUE_OR_PR, "i", raw,
                                                          "issues"), chunks):
                got.update(part)
            _write(pd.DataFrame([issue_row(n, got.get(n)) for n in cited], columns=ISSUE_COLUMNS), fiss)
    finally:
        pool.shutdown(wait=True)
    return {"full_name": full_name, "corpus_commits": len(commits), "commits_found": int(com["found"].sum()),
            "prs": len(prs), "pr_details": len(det), "squash_prs": len(squash), "agent_prs": len(agents),
            "seconds": round(time.time() - t0, 1)}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repos", type=Path, required=True, help="CSV full_name,frozen_head_sha")
    ap.add_argument("--observation-end", required=True)
    ap.add_argument("--token-file", type=Path, required=True)
    ap.add_argument("--work-dir", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--repo-labels", type=Path, default=None, help="pr_labels.json from build_declarations.py")
    ap.add_argument("--ca-bundle", type=Path, default=None)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--keep-clones", action="store_true")
    args = ap.parse_args()
    labels = json.loads(args.repo_labels.read_text()) if args.repo_labels else {}
    gq = GraphQL(TokenPool(args.token_file), ca_bundle=args.ca_bundle)
    with args.repos.open(newline="", encoding="utf-8") as handle:
        repos = [(r["full_name"], r["frozen_head_sha"].strip().lower()) for r in csv.DictReader(handle)]
    log = args.out_dir / "progress.jsonl"
    args.out_dir.mkdir(parents=True, exist_ok=True)
    failures = 0
    for k, (full_name, sha) in enumerate(repos, 1):
        slug = full_name.replace("/", "__")
        out, done = args.out_dir / "repos" / slug, args.out_dir / "repos" / slug / "DONE"
        if done.exists():
            continue
        clone = args.work_dir / slug
        try:
            if not clone.exists() or not G.has_commit(clone, sha):
                G.clone_at(full_name, sha, clone)
            row = collect_repo(gq, full_name, sha, args.observation_end, clone, out, args.out_dir / "raw" / slug,
                               frozenset(labels.get(full_name, [])), args.threads)
            write_manifest(out, "github_collection",
                           code_dirs=[HERE, PACKAGE / "ai_detection" / "code", PACKAGE / "shared"],
                           params={"observation_end": args.observation_end},
                           configs=[args.repo_labels] if args.repo_labels else [], snapshot={full_name: sha},
                           inputs=[args.repos], outputs=[out / f for f in ("repository.json", "commits.parquet",
                                                                          "prs.parquet", "pr_details.parquet",
                                                                          "issues.parquet")])
            done.write_text(json.dumps(row) + "\n")
        except Exception as exc:  # noqa: BLE001 -- recorded; the next repository proceeds
            failures += 1
            row = {"full_name": full_name, "error": str(exc)[:500]}
        finally:
            if not args.keep_clones and clone.exists():
                shutil.rmtree(clone, ignore_errors=True)
        row.update(calls=gq.calls, cost=gq.cost, quota=[s["remaining"] for s in gq.pool.snapshot()])
        with log.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"t": time.strftime("%Y-%m-%d %H:%M:%S"), "k": k, "n": len(repos), **row}) + "\n")
        print(f"[{k}/{len(repos)}] {full_name}: {row.get('error') or row}", flush=True)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
