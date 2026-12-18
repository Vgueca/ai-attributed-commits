# Human annotation of AI attribution

This directory contains the [protocol used by the annotators](ANNOTATION_PROTOCOL.md)
and the programs that prepared their sheets and measured agreement. Each
annotator judged whether the evidence credited an AI tool for **this change**.

- `TP` confirms attribution.
- `FP` rejects the proposed attribution.
- `UNCLEAR` means the evidence is insufficient or conflicting.

## Prepare the candidate sample

Run in Bash from `replication_package/code` with the Python dependencies installed.
Replace `OUT` with the collection workspace and `ANN` with a new directory
for the annotation files.

```bash
V=ai_detection/code/validation
python "$V/annotation/annotation_sample.py" --details-dir OUT/detection_declared/details \
    --candidates OUT/candidates.csv --selection-config configs/selection.yaml \
    --sizes OUT/selection_tables/sizes.csv --pr-channel OUT/attribution/pr_channel.parquet \
    --config configs/annotation.yaml --out-dir ANN
```

[annotation_sample.py](annotation_sample.py) includes eligible repositories
that reached the selection threshold or could reach it after review.
It skips unknown signatures and commits already attributed through a pull
request. The sampling groups follow the first matching rule, with one
repository-specific group defined in [annotation.yaml](../../../../configs/annotation.yaml).

1. Practise on `calibration.csv`. The 25 practice items stay outside the reference sample.
2. Independently fill in the `label` column in `annotator_A.csv` and `annotator_B.csv`. Keep the original `item_id` values.
3. Before discussing disagreements, run the agreement check.

```bash
python "$V/annotation/agreement.py" --sample ANN/sample.csv --a ANN/annotator_A.csv \
    --b ANN/annotator_B.csv --out ANN/agreement.json
```

`agreement.json` lists disagreements and reports raw agreement, Cohen's
kappa and Krippendorff's alpha. After discussion, save one row per item in
`ANN/gold.csv` with `item_id` and `gold_label`. Keep the original sheets.
The `set` column in `sample.csv` assigns 100 commits to model selection
and 300 to evaluation.

## Audit of high-confidence attributions

This separate check samples commits attributed through the author,
committer, a verified trailer or a pull request. After final repository
selection, choose a new output directory for `AUDIT`.

```bash
V=ai_detection/code/validation
python "$V/annotation/hca_audit.py" sample --details-dir OUT/detection_declared/details \
    --pr-channel OUT/attribution/pr_channel.parquet --repos OUT/final_selection/processing.csv \
    --config configs/annotation.yaml --out-dir AUDIT
```

Label the items in `hca_sheet.csv`. Save one `item_id` and `label` per
item in `AUDIT/labels.csv`, then estimate the error rate for each source.

```bash
python "$V/annotation/hca_audit.py" estimate --sample AUDIT/hca_sample.csv \
    --labels AUDIT/labels.csv --out AUDIT/estimates.json
```

The error rate is the fraction of `FP` labels among `TP` and `FP` decisions.
The program reports unresolved cases separately.
