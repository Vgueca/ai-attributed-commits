# Turning a Git repository into a table of Java changes

[run_pipeline.py](code/run_pipeline.py) takes one saved repository revision
and builds a row for each Java commit in the processing window. Each row
describes the change, possible links to defects and preliminary evidence
of AI attribution. The main output for each repository is
`metrics/results/dataset_with_metrics.csv`. Join records by `commit_hash`
within that repository.

## Follow one commit through the pipeline

| Step in the log | What the program does |
|---|---|
| 0–0d | Check out the [saved revision](code/snapshot.py), record [reverts](code/reverts/compute_reverts.py) and extract [author identities](code/identity/extract_identities.py), including aliases and co-authors. |
| 1a | Search GitHub issues, pull requests and messages for [possible fixes](code/repo_collector/bug_fix_collector.py). |
| 1b | In parallel, list [commits touching Java](code/repo_collector/extract_all_commits.py) from 2018 through the observation end, excluding merge commits. |
| 1c | [Check the evidence](code/fix_evidence/fix_ladder.py) for each fix, including changes missed by the first search. |
| 2 | Run [R-SZZ](code/SZZ/rszz_study.yml) to trace a fix to a change that may have introduced the bug. |
| 3–3c | Attach [defect labels](code/dataset_builder/create_dataset.py) and provisional AI flags. [Repeat the scan](code/dataset_builder/check_detection_consistency.py) on the same revision and require agreement. |
| 4 | Join the [451 measurements](code/metrics/METRIC_IMPLEMENTATION.md) to the commit rows. Calculation can begin as soon as step 1b finishes. |

For example, if change B fixes a reported bug and R-SZZ traces it to earlier
change A, B receives `fix` and A receives `buggy`. A fix can qualify through
an eligible bug report, a bug-labelled pull request or a qualifying message.
These labels are independent of AI attribution.

A separate [label assignment](../analysis/labels/assemble_labels.py) combines
the scan, pull request evidence, candidate reviews and squash checks.
The companion dataset's `arm` column records the final comparison group.

## Run on a new collection

Use Bash in `replication_package/code` on Linux with the Python dependencies,
Git and srcML 1.1.0 installed. `OUT` is the workspace containing the repository
list, saved revisions, GitHub records and attribution evidence. Use the same
observation end date `D` as the original scan, a private token file `TOKENS`
and the external pySZZ checkout with the [study patch](code/SZZ/pyszz_v2.patch)
applied for `PYSZZ`.

```bash
python dataset_pipeline/code/run_pipeline.py --repos-file OUT/selection/processing_repos.txt --end-date D \
    --results-dir OUT/results --repos-dir OUT/repos --frozen-heads OUT/frozen_heads.csv --github-stage-dir OUT/github \
    --ai-details-dir OUT/detection_declared/details --declared-trailers-file OUT/declarations/declared_trailers.json \
    --token-file TOKENS --pyszz-dir PYSZZ --szz-workers 24 --metrics-workers 16
```

The worker counts in the command are the study settings.

## When is a repository complete?

The [input checks](code/preflight.py) verify revisions, dates, files and
tools before a batch starts. During processing, step 3c compares the new
scan with the stored attribution decisions for the same revision.
At the end, [validate_repo_output.py](code/validate_repo_output.py) checks
the metric columns, the provisional AI count and the defect labels.
The pipeline records the outputs in a manifest before writing `SUCCESS`.
On restart it skips completed projects.
