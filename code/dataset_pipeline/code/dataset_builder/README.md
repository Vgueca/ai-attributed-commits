# Building one row per Java commit

This step joins the repository's commit history with evidence about bug fixes,
earlier changes linked to those fixes, attribution evidence and commit metrics.
Each repository is processed separately. The join key is `commit_hash`.

## Build the defect labels

Run from `replication_package/code` with the pipeline's commit list
(`all_commits.csv`), candidate fix list (`POOL_pyszz.json`), R-SZZ links
(`bic_rszz_merged.json`) and evidence table (`fix_evidence.parquet`).
Replace the example paths with the actual files for the same repository.

```bash
python dataset_pipeline/code/dataset_builder/create_dataset.py --all-commits all_commits.csv --fixing-commits POOL_pyszz.json \
    --szz-output bic_rszz_merged.json --fix-evidence fix_evidence.parquet --output complete_dataset.csv
```

[create_dataset.py](create_dataset.py) marks a commit as `fix` when it has an
eligible bug report (A1), a bug-labelled pull request (B) or a qualifying
commit message (C). A commit is `buggy` when R-SZZ links it to at least one
of those fixes. The evidence columns retain the individual criteria so that
the analysis can use stricter definitions.

## Add attribution and measurements

- [lookup_ai_commits.py](lookup_ai_commits.py) reads `explicit_ai_used` and `ai_keywords` from the detection records. This flag is provisional. Final group assignment also considers pull requests, candidate reviews, unknown signatures and squash merges.
- [check_detection_consistency.py](check_detection_consistency.py) reruns detection at the saved revision. Any discrepancy stops the pipeline.
- [merge_metrics_into_dataset.py](merge_metrics_into_dataset.py) joins the measurements for each commit using its hash.
