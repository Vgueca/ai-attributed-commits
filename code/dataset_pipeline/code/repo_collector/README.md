# Finding candidate fixes and assigning labels

We first identify commits that may fix bugs. R-SZZ later traces the changed
lines in those fixes to earlier commits that may have introduced the bugs.
A pull request (PR) and its linked issues can provide evidence for a fix.

[run_pipeline.py](../run_pipeline.py) calls this collector in step 1a.
The collector searches issues and commits for possible links. Step 1b extracts the Java
commit history. Step 1c [grades the evidence](../fix_evidence/fix_ladder.py) for each
commit, including commits the initial search missed. A search hit alone does not establish a bug.

## Which evidence contributes to the outcome?

| Flag | Evidence | Use |
|---|---|---|
| A1 | An independent issue with a recognised bug label or type | Primary and both stricter definitions |
| A2 | An independent issue with a bug-related title but no qualifying label or type, without A1 | Additional SZZ input |
| B | The commit is the merge commit of a bug-labelled PR | Primary and the A1-or-B definition |
| C | A form of `fix` or `solve` and a form of `bug`, `problem` or `error` in the same sentence, with no resolved issue citation in the commit message | Primary |
| D | A broader keyword match | Diagnostic flag only |

Independence requires an identifiable issue author different from the known commit and PR
authors. There must be at least one known fix author. The issue must predate both the
commit's author time and any available PR creation time. A resolved issue citation disables
the keyword route C even if the issue fails A1. B is checked separately.

The [filters](fix_filters.py) and the evidence ladder exclude reverts, excluded subject
prefixes such as `feat:` and `docs:`, and changes limited to matching test, documentation
or build paths. A retained commit qualifies for the primary `fix` label through **A1, B or C**.
The R-SZZ input can also include A2 and step 1a candidates.
[Dataset construction](../dataset_builder/create_dataset.py) uses links to primary fixes for `buggy`.
The bug analysis (RQ3) uses the same matched pairs for the two stricter definitions, A1 or B and A1 alone.

## Running the initial search

Start in `replication_package/code`. Use the GitHub owner and repository
name, absolute paths to the clone and private token file, and the observation
dates. The collector writes a `results` directory under its working directory.
Use a fresh private workspace for each repository.

```bash
COLLECTOR="$PWD/dataset_pipeline/code/repo_collector/bug_fix_collector.py"
WORK="$HOME/java-fix-run"
mkdir "$WORK" && (
    cd "$WORK" && python "$COLLECTOR" \
        --owner OWNER --repo REPO --repo-path CLONE \
        --start-date 2018-01-01 --end-date YYYY-MM-DD \
        --file-extensions .java --token-file TOKENS.yml \
        --output REPO_fixing_commits.json
)
```

## Fixing-commit discovery strategies

`FixingCommitCollector.find_fixing_commit` tries them in priority order. The first
that returns a commit (after filtering) wins.

| Priority | Strategy | Method | Notes |
|---|---|---|---|
| 1 | PR → Issue linkage (merged PR closes issue) | `find_commits_via_pr_linkage` | Uses `merge_commit_sha` on the main branch |
| 2 | Issue Timeline API (direct commit closes issue) | `find_commits_via_timeline` | Catches commits that closed issues without a PR |
| 3 | GitHub commit search (`#N` + fix keyword) | `find_commits_by_github_search` | Subject to GitHub Search rate limits |
| 4 | Local `git log --grep` on primary branch | `find_commits_by_git_log` | Local fallback |

Every candidate is filtered by primary-branch reachability, file-extension scope,
revert detection (`Revert "..."`), and conventional-commit non-bug prefixes
(`feat:`, `docs:`). A commit that predates its issue by more than one day is rejected.

## Files in the collection output directory

| File | Format | Consumed by |
|------|--------|-------------|
| `<repo>_bug_reports.json` | List of `BugReport` dicts (with the issue's author and type) | STEP 1c (independence of linked issues) |
| `<repo>_fixing_commits.json` | LLM4SZZ minimal `[{repo_name, fix_commit_hash}]` | Minimal interchange format |
| `<repo>_fixing_commits_extended.json` | Full metadata (issue, PR, source, date) | debugging / analysis |
| `<repo>_fixing_commits_pyszz.json` | candidate fixes with `earliest_issue_date` and link provenance; test-only fixes dropped by default | STEP 1c (SZZ pool) |


Use a local token file outside the package. The [collector](bug_fix_collector.py) supports
`--issue-workers` for concurrent discovery. Keep raw GitHub records and logs private.
