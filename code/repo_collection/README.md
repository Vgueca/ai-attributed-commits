# Finding Java repositories on GitHub

This is the first step of a new collection. [collect_repos.py](code/collect_repos.py)
searches for Java projects with at least 100 stars and excludes forks.
It produces the repository list used to scan for AI attribution.

For the study, the [saved inventory](../../repositories/repositories.csv)
contains 26,703 projects and their later selection decisions. A fresh search
reflects GitHub at the time of collection.

## Collect an inventory

Run from `replication_package/code` with the Python dependencies installed.
Replace `TOKENS.yml` with a private YAML file containing a `tokens` list.
Use a new output directory outside the package.

```bash
python repo_collection/code/collect_repos.py --tokens-file TOKENS.yml --run-dir OUT/census
```

GitHub limits how many results a query returns. The collector splits the
search into smaller star ranges, records completed ranges for resumption
and uses the GitHub repository ID to recognise repeated results. Use
`--max-repos N` for a limited example.

## Read the output

- `repositories.csv` contains the repository IDs, names, stars, dates, default branches and clone URLs. Pass it to the attribution scan with `--repo-csv`.
- `query_manifest.json` records the search settings.
- `validation_summary.json` reports the number of unique repositories, forks and projects whose current star count fell below the threshold.

We compared two inventories when preparing the study. One saved inventory
is sufficient to run the subsequent collection steps.
