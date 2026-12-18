# Computing commit metrics

[compute_metrics.py](compute_metrics.py) reads a Git clone and adds Java
measurements to a CSV of commit hashes. It keeps the original row order.

**Looking up a column?** The [metric dictionary](METRIC_IMPLEMENTATION.md)
defines all 451 measurements by family and links each one to its implementation.
For example, [author experience](METRIC_IMPLEMENTATION.md#author-experience-8)
shows how a change to several files affects `SEXP`.

## Measure three example commits

Run from `replication_package/code` in Bash with Git installed. Install the
Python dependencies with `python -m pip install -r requirements.txt`. Set
`REPO` to a local clone with Java changes and a valid HEAD. Use a new output
directory. The input CSV needs a `commit_hash` column with full Git hashes.

```bash
REPO=/path/to/local/clone
mkdir -p ../../results_check/metrics
printf 'commit_hash\n' > ../../results_check/metrics/commits.csv
git -C "$REPO" log -3 --no-merges --format=%H -- '*.java' >> ../../results_check/metrics/commits.csv
python dataset_pipeline/code/metrics/compute_metrics.py -i ../../results_check/metrics/commits.csv \
    -r "$REPO" -m LA,LD,Churn,ChurnPerFile,EXP,SEXP -o ../../results_check/metrics/example.csv
```

`example.csv` preserves input order. `LA` and `LD` count added and deleted
Java lines. `Churn` sums them, and `ChurnPerFile` expresses change size per
file. `EXP` and `SEXP` describe the author's prior experience overall and
in the affected subsystems.

## Compute all 451 metrics

```bash
python dataset_pipeline/code/metrics/compute_metrics.py -i ../../results_check/metrics/commits.csv \
    -r "$REPO" -m ALL --opt -o ../../results_check/metrics/metrics.csv
```

`--opt` reuses extracted lines within a commit. Use `--help` for the other options.

## How history affects a measurement

The CSV selects the commits to report. By default, the engine walks local
and remote Git refs and can use earlier Java commits outside the CSV.
Checking out the saved revision alone does not restrict this walk to its
ancestors. Record the available refs when comparing runs.

For each commit, the engine measures prior experience before updating
the author and file histories. Each distinct subsystem gets one update,
even if several files in it changed. Use `--skip-historical` for a faster
run over the selected commits when you can omit the 18 history and
experience metrics.

## How to read missing values

A zero can be a valid result. For example, the normalised file entropy of
a single-file change is zero. If a value is missing, check the error log
and the following columns in the intermediate CSV.

| Flag | What happened |
|---|---|
| `large_change_metric_skip` | More than 100 Java files or 10,000 changed Java lines. The normal history walk can still compute historical metrics. Other measurements are missing. |
| `full_source_guard_triggered` | At least one file exceeded 2,000 lines before or after the change, using the default limit. Complexity measures that need entire files use the remaining files or return a missing value if none qualify. |

`full_source_guard_skipped_files` and `full_source_guard_max_file_loc` give
the count and maximum file size. The setting is `METRICS_FULL_SOURCE_GUARD_MAX_LOC`.
`SecurityPatterns_LA` reads added lines and bypasses this file limit.

The [handlers](handlers/) choose the input for each calculation. The published
`corpus.parquet` in the companion dataset retains the measurements and
16 other fields. Use `project` and `commit_hash` together to identify a row.
Some diagnostic flags appear only in the intermediate CSV.
