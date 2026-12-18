#!/usr/bin/env python3
"""Find PR-based attribution signals for repository selection.

Check agent PRs merged into the snapshot. Link commits by merge hash,
original PR hash or, for rebases, author email, author time and subject.
Flag ambiguous associations. A qualifying commit must be by the PR author
or an agent account.

Write pr_channel_census.parquet and summary.csv. For the selected repositories
the full GitHub collection provides the associations used by pr_channel.py.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import stat
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
PACKAGE = HERE.parents[1]
for p in (HERE, PACKAGE, PACKAGE / "github_collection" / "code"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import collect  # noqa: E402  (github_collection: PR listing, aliased fetches, raw logs)
import pr_channel  # noqa: E402
import queries as Q  # noqa: E402
import rules  # noqa: E402
import run_detection as D  # noqa: E402
from github_client import GraphQL, TokenPool  # noqa: E402
from shared import git_snapshot as G  # noqa: E402
from shared.provenance import write_manifest  # noqa: E402

AGENT_PRS_PER_QUERY = 10
DONE = ("success", "no_java_commits")
LINK_COLUMNS = ["full_name", "commit_hash", "pr_number", "agent", "routes", "by_pr_author", "by_agent_account",
                "pr_channel_ai", "several_merged_prs"]


def detection_population(repo: Path, rev: str, observation_end: str, timeout: int = 1800) -> pd.DataFrame:
    """The commits detection reads: non-merge, Java-touching, author date in the detection window."""
    cmd = ["git", "-C", str(repo), "log", "--full-history", "--no-merges", f"--since={D.GIT_LOG_SINCE}",
           f"--until={D.git_observation_end(observation_end)}",
           "--pretty=format:%x1e%H%x1f%ai%x1f%ae%x1f%at%x1f%s%x1f%b", rev, "--", "*.java"]
    out = subprocess.run(cmd, capture_output=True, check=True, timeout=timeout).stdout
    end = datetime.strptime(observation_end, "%Y-%m-%d")
    rows = []
    for rec in out.decode("utf-8", "replace").split("\x1e"):
        parts = rec.split("\x1f")
        if len(parts) < 6 or not parts[0].strip():
            continue
        h, ai, email, at, subject, body = parts[0].strip(), parts[1], parts[2], parts[3], parts[4], "\x1f".join(parts[5:])
        if not (subject + "\n" + body).strip():
            continue                                    # detection skips commits without a message
        day = datetime.strptime(ai.split()[0], "%Y-%m-%d")
        if day.year < D.AI_YEAR_THRESHOLD or day > end or day < D.AI_DETECTION_START_DATE:
            continue
        rows.append({"commit_hash": h, "author_email": email, "author_time": int(at), "subject": subject})
    return pd.DataFrame(rows, columns=["commit_hash", "author_email", "author_time", "subject"])


def _key(email, ts, subject) -> tuple:
    return ((email or "").lower(), int(ts), (subject or "").strip())


def link(population: pd.DataFrame, agent_prs: pd.DataFrame, pr_commits: dict[int, list[dict]]) -> pd.DataFrame:
    """The commits frame pr_channel.attribute expects, built from the cheap routes.

    ``agent_prs``: prs.parquet rows of the agent PRs merged into the snapshot. ``pr_commits``: {PR: commit
    nodes} as AGENT_PR_COMMITS returns them.
    """
    in_pop = set(population["commit_hash"])
    index: dict[tuple, list[str]] = {}
    for h, e, t, s in zip(population.commit_hash, population.author_email, population.author_time, population.subject):
        index.setdefault(_key(e, t, s), []).append(h)
    found: dict[str, dict] = {}                       # commit -> {prs: {number: author}, routes: set}

    def add(h, number, route, login, ident):
        f = found.setdefault(h, {"prs": {}, "routes": set()})
        f["prs"].setdefault(int(number), (login, ident))
        f["routes"].add(route)

    for pr in agent_prs.to_dict("records"):
        n = int(pr["number"])
        if pr.get("merge_commit") in in_pop:
            add(pr["merge_commit"], n, "merge_commit", pr.get("merge_commit_author_login"),
                pr.get("merge_commit_author_id"))
        for node in pr_commits.get(n, []):
            c = node["commit"]
            user = ((c.get("author") or {}).get("user") or {})
            login, ident = user.get("login"), user.get("databaseId")
            oid = (c.get("oid") or "").lower()
            if oid in in_pop:
                add(oid, n, "pr_commit", login, ident)
                continue
            ts = int(datetime.fromisoformat(c["authoredDate"].replace("Z", "+00:00")).timestamp())
            for h in index.get(_key((c.get("author") or {}).get("email"), ts, c.get("messageHeadline")), []):
                add(h, n, "pr_commit_match", login, ident)
    rows = []
    for h, f in found.items():
        several = len(f["prs"]) > 1
        number = None if several else next(iter(f["prs"]))
        login, ident = (None, None) if several else f["prs"][number]
        rows.append({"commit_hash": h, "found": True, "pr_selected": number, "pr_several_merged": several,
                     "author_login": login, "author_id": ident, "routes": ";".join(sorted(f["routes"]))})
    return pd.DataFrame(rows, columns=["commit_hash", "found", "pr_selected", "pr_several_merged", "author_login",
                                       "author_id", "routes"])


def _cleanup_clone(clone: Path, work_dir: Path) -> None:
    """Remove a direct child of the census work directory, including read-only Git objects."""
    if clone.is_symlink() or clone.resolve().parent != work_dir.resolve():
        raise ValueError("Unexpected clone path")

    def retry_readonly(func, path, error):
        p = Path(path)
        if (os.name == "nt" and isinstance(error[1], PermissionError) and p.is_file()
                and not p.is_symlink() and p.resolve().is_relative_to(clone.resolve())
                and not p.stat().st_mode & stat.S_IWRITE):
            p.chmod(stat.S_IWRITE)
            func(path)
        else:
            raise error[1]

    shutil.rmtree(clone, onerror=retry_readonly)


def census_repo(gq, full_name: str, sha: str, observation_end: str, clone: Path, raw_dir: Path,
                repo_labels: frozenset) -> tuple[pd.DataFrame, dict]:
    owner, name = full_name.split("/", 1)
    prs, _ = collect.list_prs(gq, owner, name, collect.RawLog(raw_dir / "prs.jsonl.gz"))
    merged = prs[prs["merged"].fillna(False).astype(bool) & prs["merge_commit"].notna()].copy()
    candidates = [r for r in merged.to_dict("records") if rules.agent_of_pr(collect.as_rule_pr(r), repo_labels)]
    summary = {"full_name": full_name, "prs": len(prs), "agent_prs_merged": len(candidates), "agent_prs_in_snapshot": 0,
               "population": None, "linked": 0, "attributed": 0, "pr_commits_truncated": 0}
    if not candidates:
        return pd.DataFrame(columns=LINK_COLUMNS), summary
    if not clone.exists() or not G.has_commit(clone, sha):
        G.clone_at(full_name, sha, clone)
    history = G.parent_counts(clone, sha)
    agent = pd.DataFrame(candidates)
    agent["merged_into_snapshot"] = agent["merge_commit"].isin(set(history))
    agent = agent[agent["merged_into_snapshot"]]
    summary["agent_prs_in_snapshot"] = len(agent)
    population = detection_population(clone, sha, observation_end)
    summary["population"] = len(population)
    nums = [int(n) for n in agent["number"]]
    raw = collect.RawLog(raw_dir / "agent_pr_commits.jsonl.gz")
    nodes: dict[int, list[dict]] = {}
    for i in range(0, len(nums), AGENT_PRS_PER_QUERY):
        got = collect.fetch_aliased(gq, owner, name, nums[i:i + AGENT_PRS_PER_QUERY], Q.agent_prs_body,
                                    Q.AGENT_PR_COMMITS, "p", raw, "agent_pr_commits")
        for n, v in got.items():
            commits = (v or {}).get("commits") or {"totalCount": 0, "nodes": []}
            summary["pr_commits_truncated"] += int(commits["totalCount"] > len(commits["nodes"]))
            nodes[int(n)] = commits["nodes"]
    linked = link(population, agent, nodes)
    if not len(linked):
        return pd.DataFrame(columns=LINK_COLUMNS), summary
    att = pr_channel.attribute(linked, agent, repo_labels)
    att = att.merge(linked[["commit_hash", "routes"]], on="commit_hash")
    att.insert(0, "full_name", full_name)
    summary["linked"], summary["attributed"] = len(att), int(att["pr_channel_ai"].sum())
    return att[LINK_COLUMNS], summary


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repos", type=Path, required=True, help="CSV full_name,frozen_head_sha")
    ap.add_argument("--observation-end", required=True)
    ap.add_argument("--token-file", type=Path, required=True)
    ap.add_argument("--work-dir", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--repo-labels", type=Path, default=None, help="pr_labels.json from build_declarations.py")
    ap.add_argument("--ca-bundle", type=Path, default=None)
    ap.add_argument("--detection-summary", type=Path, default=None,
                    help="detection summary.csv: repositories with java_commits = 0 need no query")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--shard", type=shard_arg, default=None, help="I/N: this job's share of the repositories")
    mode.add_argument("--collect-only", action="store_true", help="join the parts of finished shards")
    args = ap.parse_args()
    labels = json.loads(args.repo_labels.read_text()) if args.repo_labels else {}
    with args.repos.open(newline="", encoding="utf-8") as handle:
        repos = [(r["full_name"], r["frozen_head_sha"].strip().lower()) for r in csv.DictReader(handle)]
    parts_dir, summary_csv = args.out_dir / "repos", args.out_dir / "summary.csv"
    parts_dir.mkdir(parents=True, exist_ok=True)
    if args.collect_only:
        return collect_parts(args, repos, parts_dir, summary_csv)
    no_java = without_java_commits(args.detection_summary) if args.detection_summary else set()
    gq = GraphQL(TokenPool(args.token_file), ca_bundle=args.ca_bundle)
    failures = 0
    for k, (full_name, sha) in enumerate(repos, 1):
        if args.shard and (k - 1) % args.shard[1] != args.shard[0]:
            continue
        slug = full_name.replace("/", "__")
        part = parts_dir / f"{slug}.json"
        if part.exists() and json.loads(part.read_text()).get("status") in DONE:
            continue                                      # finished; failed repositories are retried
        if full_name.casefold() in no_java:
            part.write_text(json.dumps({"full_name": full_name, "status": "no_java_commits"}) + "\n")
            continue
        clone = args.work_dir / slug
        try:
            links, summary = census_repo(gq, full_name, sha, args.observation_end, clone, args.out_dir / "raw" / slug,
                                         frozenset(labels.get(full_name, [])))
            summary["status"] = "success"
            links.to_parquet(parts_dir / f"{slug}.parquet", index=False)
        except Exception as exc:  # noqa: BLE001 -- recorded; the next repository proceeds
            failures += 1
            summary = {"full_name": full_name, "status": f"error: {str(exc)[:300]}"}
        finally:
            if clone.exists():
                _cleanup_clone(clone, args.work_dir)
        part.write_text(json.dumps(summary) + "\n")
        print(f"[{k}/{len(repos)}] {full_name}: {summary}", flush=True)
    if args.shard and args.shard[1] > 1:
        return 1 if failures else 0                       # the parts are joined by --collect-only
    return collect_parts(args, repos, parts_dir, summary_csv)


def collect_parts(args, repos: list[tuple[str, str]], parts_dir: Path, summary_csv: Path) -> int:
    """Join the per-repository parts into the outputs; stop if a repository has no part. A repository that
    failed counts as 0 PR-channel commits for t, so any failure gives exit 1 (rerun: failures are retried)."""
    missing = [n for n, _ in repos if not (parts_dir / f"{n.replace('/', '__')}.json").exists()]
    if missing:
        print(f"{len(missing)} repositories have no part yet, e.g. {missing[:3]}", file=sys.stderr)
        return 1
    rows = [json.loads(p.read_text()) for p in sorted(parts_dir.glob("*.json"))]
    pd.DataFrame(rows).to_csv(summary_csv, index=False)
    links = [pd.read_parquet(p) for p in sorted(parts_dir.glob("*.parquet"))]
    links = [x for x in links if len(x)]
    (pd.concat(links, ignore_index=True) if links else pd.DataFrame(columns=LINK_COLUMNS)).to_parquet(
        args.out_dir / "pr_channel_census.parquet", index=False)
    write_manifest(args.out_dir, "pr_channel_census",
                   code_dirs=[HERE, PACKAGE / "github_collection" / "code", PACKAGE / "shared"],
                   params={"observation_end": args.observation_end},
                   configs=[args.repo_labels] if args.repo_labels else [], snapshot=dict(repos), inputs=[args.repos],
                   outputs=[args.out_dir / "pr_channel_census.parquet", summary_csv])
    status = pd.Series([r.get("status", "") for r in rows]).str.split(":").str[0].value_counts()
    print("census PR channel: " + ", ".join(f"{k} {v}" for k, v in status.items()), flush=True)
    return 1 if status.get("error", 0) else 0


def shard_arg(text: str) -> tuple[int, int]:
    i, n = (int(x) for x in text.split("/"))
    if not 0 <= i < n:
        raise argparse.ArgumentTypeError("--shard I/N needs 0 <= I < N")
    return i, n


def without_java_commits(summary: Path) -> set[str]:
    d = pd.read_csv(summary, usecols=["full_name", "status", "java_commits"])
    ok = d["status"].eq("success") & pd.to_numeric(d["java_commits"], errors="coerce").eq(0)
    return set(d.loc[ok, "full_name"].str.casefold())


if __name__ == "__main__":
    sys.exit(main())
