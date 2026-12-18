# Collecting GitHub records for candidate repositories

We collect commit, pull request (PR) and issue records to identify developers,
check AI attribution and assess evidence for bug fixes. We include projects
that already meet the attribution threshold and projects that could reach it
after candidate review. Each row of the input list identifies a repository
and its saved Git revision.

## Run a new collection

Run in `replication_package/code` with the Python dependencies installed.
Use `OUT` for the collection workspace, `D` for the observation end date
(`YYYY-MM-DD`) and `TOKENS` for a private GitHub token file. The candidate
list and repository-specific PR labels come from the earlier attribution scan.

```bash
python github_collection/code/collect.py --repos OUT/candidate_heads.csv --observation-end D --token-file TOKENS \
    --work-dir OUT/work --out-dir OUT/github --repo-labels OUT/declarations/pr_labels.json
```

## Repository output

[collect.py](code/collect.py) writes four resumable tables under
`OUT/github/repos/OWNER__NAME/`.

| Table | Contents |
|---|---|
| `commits.parquet` | GitHub identities of authors, committers and co-authors, associated PRs and the selected PR |
| `prs.parquet` | PR titles, authors, states, branches, labels, merge commits and commit counts |
| `pr_details.parquet` | Descriptions, issue links and inner commits for PRs that need additional checks |
| `issues.parquet` | Issues and PRs cited by number in these descriptions and commit messages |

[rules.py](code/rules.py) selects a PR only when exactly one associated
PR has a merge commit in the snapshot's history. Multiple qualifying
associations are flagged and left unselected.

`repository.json` records the snapshot and branch. The collector saves raw
responses, a manifest and a `DONE` marker. Keep these records private because
they can identify individual contributors.
