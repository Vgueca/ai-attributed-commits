# RQ3. Comparing bug-inducing label rates

R-SZZ traces a fix to earlier commits that may have introduced a bug.
A commit receives a label if at least one qualifying fix points to it.
Both labelled and unlabelled commits enter the comparison.

## Use the study pairs

Run in `replication_package/code` with the packages in `requirements.txt`.
Set `DATA` to the directory containing the two Parquet files in the companion
dataset and choose a new output location.

```bash
DATA="$HOME/Downloads/java-commits"
python -m analysis.rq3.run --rq1-rematched ../results/rq3/rematched \
    --outcomes "$DATA/bug_inducing_labels.parquet" \
    --corpus "$DATA/corpus.parquet" --out "$HOME/rq3-new"
```

The option `--rq1-rematched` refers to the program used to build the pairs.
For RQ3 we removed commits with no added Java lines and changes exceeding
10,000 changed Java lines or 100 Java files **before** rerunning that program.
The analysis reads three new samples from `rematched`.

- **TMD** pairs commits within the same repository at most 14 days apart.
- **TSMD** adds a size constraint of 0.20 standard deviations on `log(1 + Churn)`, where `Churn` counts added and deleted Java lines.
- **Same-author TSMD** also requires the same identified human developer.

## Read the output

[run.py](run.py) keeps each sample fixed while changing which fixes count.
The primary label (`buggy`) accepts eligible bug reports, bug-labelled pull
requests and qualifying commit messages. `buggy_a1_b` requires a report or
labelled pull request. `buggy_a1` requires a report.

`rq3_repos.csv` records counts per repository. [stats.py](stats.py) pools
the counts, including every use of a control. In `rq3_summary.csv`, `rd_pp`
subtracts the control rate from the AI-attributed rate in percentage points.
`rr` divides those rates. The 95% intervals resample repositories with all
their pairs. A draw with zero control events is omitted from the ratio interval.

## Start from a new collection

[outcomes.py](outcomes.py) takes the per-repository pipeline output and the
CSV of selected repositories. Replace `RESULTS` and `processing.csv` with
those paths. Choose a new output file.

```bash
python -m analysis.rq3.outcomes --results RESULTS --repos processing.csv --out rq3_outcomes.parquet
```

This creates the outcome table and `rq3_outcomes_structural.csv`. Include
the latter with the attribution and control exclusions when matching again.
The [matching commands](../../../REPRODUCE.md#build-new-pairs) give the
three design identifiers and the order of the steps.
