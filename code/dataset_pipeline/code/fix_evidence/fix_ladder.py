#!/usr/bin/env python3
"""Grade fix evidence and prepare R-SZZ input.

After exclusions, a primary fix needs an independent bug report (A1),
a bug-labelled PR (B) or the message rule (C). A resolved issue reference
in the message disables C. Check issue independence against known authors
and the earliest of commit author time and available PR creation times.

The SZZ pool also includes A2 and initial collector candidates. The earliest
qualifying report date is used when available. See repo_collector/README.md.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

import pandas as pd

CODE = Path(__file__).resolve().parents[1]
GITHUB_CODE = CODE.parents[1] / "github_collection" / "code"
for p in (CODE / "repo_collector", GITHUB_CODE):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import rules as github_rules  # noqa: E402
import fix_filters  # noqa: E402  (the STEP 1a collector's exclusion filters)

# Rule C requires a fix or solve term and a bug, problem or error term in the same sentence.
C_FIX = re.compile(r"\b(?:fix(?:es|ed|ing)?|solv(?:e|es|ed|ing))\b", re.I)
C_BUG = re.compile(r"\b(?:bugs?|problems?|errors?)\b", re.I)
SENTENCE = re.compile(r"(?<=[.!?;])\s+|\n+")
# D and A2: the collector's keyword list, as whole words.
BUG_WORDS = re.compile(r"\b(bugs?|fix(es|ed)?|errors?|crash(es|ed)?|broken|issues?|problems?|fail(s|ed|ure|ing)?|"
                       r"exceptions?|wrong|incorrect|regressions?|defects?|glitch(es)?|faults?|mistakes?|typos?|"
                       r"doesn'?t work|not working|patch(es)?|correct)\b", re.I)
# Bug labels: the word bug, bugs, bugfix, defect or regression anywhere in the label ("type: bug",
# "kind/bug", "Type : Defect"); or the issue type Bug.
BUG_LABEL = re.compile(r"(?:^|[^a-z])(?:bugs?|bugfix|defects?|regressions?)(?:[^a-z]|$)", re.I)

COLUMNS = ["commit_hash", "excluded", "a1", "a2", "b", "c", "c_rule", "c_subject", "d", "cites_issue", "step1a",
           "primary", "szz_pool", "report_date", "a1_issues", "a2_issues", "b_prs", "links_json",
           "step1a_link_evidence", "step1a_source_kind"]


def is_bug(labels, issue_type=None) -> bool:
    return bool(issue_type and str(issue_type).strip().lower() == "bug") or any(BUG_LABEL.search(x or "")
                                                                               for x in labels or [])


def rule_c(text: str) -> bool:
    return any(C_FIX.search(s) and C_BUG.search(s) for s in SENTENCE.split(text or ""))


def subject_of(message: str) -> str:
    return (message or "").strip().split("\n", 1)[0]


def excluded(message: str, paths: list[str] | None) -> str | None:
    """The STEP 1a collector's filters: git reverts, feat:/docs: subjects, test/doc/build-only commits."""
    if fix_filters.is_revert_message(message):
        return "revert"
    if fix_filters.has_non_bug_prefix(message):
        return "non_bug_prefix"
    if fix_filters.is_test_only(paths or []):
        return "test_only"
    return None


def changed_paths(repo: Path, sha: str) -> list[str]:
    """Old and new paths of every file the commit changes (rename detection on, as the collector)."""
    out = subprocess.run(["git", "-C", str(repo), "diff-tree", "-r", "-M", "--root", "--name-status", "-z",
                          "--no-commit-id", sha], capture_output=True, check=True).stdout.decode("utf-8", "replace")
    tokens, paths, i = out.split("\0"), [], 0
    while i < len(tokens):
        status = tokens[i].strip()
        i += 1
        if not status:
            continue
        n = 2 if status[0] in "RC" else 1
        paths.extend(tokens[i:i + n])
        i += n
    return paths


def read_commits(repo: Path, commits: list[str]) -> dict[str, dict]:
    """{commit: {author_time, message}} read in one ``git log --no-walk``."""
    if not commits:
        return {}
    r = subprocess.run(["git", "-C", str(repo), "log", "--no-walk=unsorted", "--format=%x1e%H%x1f%at%x1f%B",
                        "--stdin"], input="\n".join(commits).encode(), capture_output=True, check=True)
    out = {}
    for rec in r.stdout.decode("utf-8", "replace").split("\x1e"):
        parts = rec.split("\x1f", 2)
        if len(parts) == 3:
            out[parts[0].strip()] = {"author_time": int(parts[1]), "message": parts[2].rstrip("\n")}
    return out


def iso_ts(value) -> pd.Timestamp | None:
    if value is None or (isinstance(value, float) and pd.isna(value)) or value == "":
        return None
    ts = pd.Timestamp(value)
    return ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")


def _issue(number, title, created_at, author_login, labels, issue_type, route) -> dict:
    return {"number": int(number), "title": title, "created_at": created_at, "author_login": author_login,
            "labels": list(labels or []), "issue_type": issue_type, "route": route}


class GitHubRecords:
    """The GitHub collection stage's tables of one repository."""

    def __init__(self, github_dir: Path):
        prs = pd.read_parquet(github_dir / "prs.parquet")
        com = pd.read_parquet(github_dir / "commits.parquet")
        det = pd.read_parquet(github_dir / "pr_details.parquet")
        iss = pd.read_parquet(github_dir / "issues.parquet")
        merged = prs[prs["merged"].fillna(False).astype(bool) & prs["merge_commit"].notna()]
        self.prs_by_merge: dict[str, list[dict]] = {}
        for r in merged.to_dict("records"):
            self.prs_by_merge.setdefault(r["merge_commit"].lower(), []).append(r)
        self.author_login = {r["commit_hash"]: r.get("author_login") for r in com.to_dict("records")}
        self.details = {int(r["number"]): r for r in det.to_dict("records") if r.get("found")}
        self.issues = {int(r["number"]): r for r in iss.to_dict("records") if r.get("found")}

    def cited_issue(self, number: int, route: str) -> dict | None:
        r = self.issues.get(int(number))
        if not r or r.get("typename") != "Issue":
            return None
        return _issue(number, r.get("title"), r.get("created_at"), r.get("author_login"),
                      json.loads(r.get("labels_json") or "[]"), r.get("issue_type"), route)

    def pr_issues(self, number: int) -> list[dict]:
        d = self.details.get(int(number))
        if not d:
            return []
        out = [_issue(i["number"], i.get("title"), i.get("created_at"), i.get("author_login"), i.get("labels"),
                      i.get("issue_type"), "pr_closes") for i in json.loads(d.get("closing_json") or "[]") if i]
        out += [_issue(i["number"], i.get("title"), i.get("created_at"), i.get("author_login"), i.get("labels"),
                       i.get("issue_type"), f"pr_{i['route']}") for i in json.loads(d.get("timeline_json") or "[]")]
        for n in json.loads(d.get("body_refs_json") or "[]"):
            i = self.cited_issue(n, "pr_body_ref")
            if i:
                out.append(i)
        return out


class Step1a:
    """The STEP 1a collector's labels: the fixes it linked, their reports, report dates and link tags."""

    def __init__(self, pyszz_json: Path | None, bug_reports_json: Path | None):
        self.labels: dict[str, dict] = {}
        self.issue_links: dict[str, list[dict]] = {}
        reports = {}
        if bug_reports_json is not None and bug_reports_json.exists():
            reports = {int(r["issue_number"]): r for r in json.loads(bug_reports_json.read_text())}
        f = pyszz_json
        for e in (json.loads(f.read_text()) if f is not None and f.exists() else []):
            h = e["fix_commit_hash"]
            prev = self.labels.get(h)
            date = e.get("earliest_issue_date")
            if prev is None or (date and (not prev.get("earliest_issue_date") or date < prev["earliest_issue_date"])):
                self.labels[h] = e
            if e.get("source_kind") == "issue" and e.get("issue_number") is not None:
                r = reports.get(int(e["issue_number"]))
                if r:
                    self.issue_links.setdefault(h, []).append(_issue(
                        r["issue_number"], r.get("title"), r.get("created_at"), r.get("author_login"),
                        r.get("labels"), r.get("issue_type"), "step1a"))


def grade_commit(sha: str, info: dict, gh: GitHubRecords, step1a: Step1a, paths_fn) -> dict:
    message = info["message"]
    subject = subject_of(message)
    prs = gh.prs_by_merge.get(sha.lower(), [])
    pr_authors = {(p.get("author_login") or "").lower() for p in prs} - {""}
    commit_author = (gh.author_login.get(sha) or "").lower()
    authors = pr_authors | ({commit_author} if commit_author else set())
    ref_time = min([iso_ts(p.get("created_at")) for p in prs if p.get("created_at")]
                   + [pd.Timestamp(info["author_time"], unit="s", tz="UTC")])

    cited = [i for i in (gh.cited_issue(n, "message_ref") for n in sorted(github_rules.refs(message))) if i]
    links = list(cited) + step1a.issue_links.get(sha, [])
    for p in prs:
        links += gh.pr_issues(p["number"])
    graded, seen = [], set()
    for i in links:
        key = (i["number"], i["route"])
        if key in seen:
            continue
        seen.add(key)
        created, author = iso_ts(i.get("created_at")), (i.get("author_login") or "").lower()
        independent = bool(created is not None and created < ref_time and author and authors and author not in authors)
        graded.append({**i, "independent": independent, "bug_label": is_bug(i["labels"], i.get("issue_type")),
                       "bug_title": bool(BUG_WORDS.search(i.get("title") or ""))})
    a1_issues = sorted({g["number"] for g in graded if g["independent"] and g["bug_label"]})
    a2_issues = sorted({g["number"] for g in graded if g["independent"] and not g["bug_label"] and g["bug_title"]}
                       - set(a1_issues))
    b_prs = sorted(int(p["number"]) for p in prs if is_bug(json.loads(p.get("labels_json") or "[]")))
    c_rule = rule_c(message)
    row = {"commit_hash": sha, "a1": bool(a1_issues), "a2": bool(a2_issues) and not a1_issues, "b": bool(b_prs),
           "c_rule": c_rule, "c": c_rule and not cited, "c_subject": rule_c(subject),
           "d": bool(BUG_WORDS.search(message)), "cites_issue": bool(cited), "step1a": sha in step1a.labels,
           "a1_issues": json.dumps(a1_issues), "a2_issues": json.dumps(a2_issues), "b_prs": json.dumps(b_prs),
           "links_json": json.dumps([{k: g[k] for k in ("number", "route", "independent", "bug_label", "bug_title")}
                                     for g in graded])}
    s1 = step1a.labels.get(sha) or {}
    row["step1a_link_evidence"], row["step1a_source_kind"] = s1.get("link_evidence"), s1.get("source_kind")
    candidate = row["a1"] or row["a2"] or row["b"] or row["c"] or row["step1a"]
    row["excluded"] = excluded(message, paths_fn(sha)) if candidate else None
    keep = row["excluded"] is None
    row["primary"] = keep and (row["a1"] or row["b"] or row["c"])
    row["szz_pool"] = keep and candidate
    dates = [g["created_at"] for g in graded if g["number"] in (set(a1_issues) | set(a2_issues)) and g["created_at"]]
    dates += [p["created_at"] for p in prs if int(p["number"]) in b_prs and p.get("created_at")]
    if s1.get("earliest_issue_date"):
        dates.append(s1["earliest_issue_date"])
    row["report_date"] = min((iso_ts(d) for d in dates), default=None) if row["szz_pool"] else None
    if row["report_date"] is not None:
        row["report_date"] = row["report_date"].isoformat()
    return row


def build(repo: Path, rev: str, corpus: list[str], github_dir: Path, step1a: Step1a) -> pd.DataFrame:
    info = read_commits(repo, corpus)
    missing = [c for c in corpus if c not in info]
    if missing:
        raise RuntimeError(f"{len(missing)} corpus commits not readable at {rev}, e.g. {missing[0]}")
    gh = GitHubRecords(github_dir)
    rows = [grade_commit(c, info[c], gh, step1a, lambda sha: changed_paths(repo, sha)) for c in corpus]
    return pd.DataFrame(rows, columns=COLUMNS)


def pyszz_input(df: pd.DataFrame, repo_name: str) -> list[dict]:
    out = []
    for r in df[df["szz_pool"]].to_dict("records"):
        e = {"repo_name": repo_name, "fix_commit_hash": r["commit_hash"],
             "rungs": [k for k in ("a1", "a2", "b", "c", "step1a") if r[k]]}
        if r["report_date"]:
            e["earliest_issue_date"] = r["report_date"]
        out.append(e)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo-path", type=Path, required=True)
    ap.add_argument("--rev", default="HEAD")
    ap.add_argument("--repo-name", required=True)
    ap.add_argument("--corpus", type=Path, required=True, help="all_commits.csv (column commit_hash)")
    ap.add_argument("--github-dir", type=Path, required=True)
    ap.add_argument("--step1a-pyszz", type=Path, help="STEP 1a's <repo>_fixing_commits_pyszz.json")
    ap.add_argument("--step1a-bug-reports", type=Path, help="STEP 1a's <repo>_bug_reports.json")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--out-pyszz", type=Path, required=True)
    args = ap.parse_args()
    corpus = pd.read_csv(args.corpus, usecols=["commit_hash"], dtype=str)["commit_hash"].tolist()
    df = build(args.repo_path, args.rev, corpus, args.github_dir, Step1a(args.step1a_pyszz, args.step1a_bug_reports))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(args.out, index=False)
    pool = pyszz_input(df, args.repo_name)
    args.out_pyszz.write_text(json.dumps(pool, indent=1))
    n = {k: int(df[k].sum()) for k in ("a1", "a2", "b", "c", "d", "step1a", "primary", "szz_pool")}
    print(json.dumps({"corpus": len(df), **n, "pool_with_date": sum("earliest_issue_date" in e for e in pool)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
