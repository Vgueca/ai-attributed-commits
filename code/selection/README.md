# Repository selection

This step selects projects with enough explicit AI attribution for
repository-level comparisons. The threshold is 50 high-confidence attributions
per project, counting each commit once across metadata and pull requests.

## Recreate the threshold counts

Run in `replication_package/code` with the dependencies in `requirements.txt`.
This command reads the [repository inventory](../../repositories/repositories.csv)
and removes two oversized projects and two near-duplicates. The output lists
how many projects and high-confidence signals remain at each threshold.

```bash
python -m selection.figure_ladder --data .. --out ../../results_check/threshold_ladder.csv
```

At `t = 50`, the output should show 268 repositories with 65,540 signals.

## Select repositories for a new collection

[select_repositories.py](select_repositories.py) has three stages.

1. `candidates` counts commits attributed through metadata, a pull request (PR) or both.
   The initial threshold is 50. A repository below 50 is borderline if confirming its
   remaining candidates could close the gap.
2. `describe` computes repository sizes, shared history and signal concentration.
   Its diagnostic ladder precedes the repository exclusions.
3. `select` applies the [selection settings](../configs/selection.yaml).
   Run it again with the eligible candidate verdicts to include qualifying borderline repositories.

To find shared history, `describe` groups repositories by Java commit hash.
For each hash, it adds one to the count for each pair of repositories that
contains it. In `shared_pairs.csv`, `share_a` and `share_b` divide that count
by the number of Java commits in each respective project. When both shares
reached 90%, we kept the project with more stars. The settings file records
the exclusions that `select` applies.

In the study, candidate review brought 11 additional repositories to the
threshold. The final corpus has 279 projects. Later checks on individual
commits, including squash merges, can still change their attribution groups.
