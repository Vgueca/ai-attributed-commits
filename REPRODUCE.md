# Reproduce the analyses

Use the supplied pairs to recalculate the estimates in the paper. These
commands read the code and results in this replication package and the
commit records in the separate companion dataset. They do not require
GitHub access, a new review of AI attribution or a new bug search.

After setup, choose any research question. To repeat the matching itself,
use the optional commands at the end.

## Setup

Use Bash and Python 3.10.19, the version used for the study. Start at the
root of the replication package. Replace `DATA` with the absolute path where
you saved the companion dataset and choose a new location for `OUT`.

```bash
cd code
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
DATA="$HOME/Downloads/java-commits"
OUT="$HOME/commit-study-results"
mkdir "$OUT"
ls "$DATA/corpus.parquet" "$DATA/bug_inducing_labels.parquet"
```

Keep this terminal open in `code`. All three analyses read `corpus.parquet`.
RQ3 also uses `bug_inducing_labels.parquet` to identify links to fixes.
The paths beginning with `..` point to files at the package root.

## RQ1. Compare commit metrics

This command reads the study pairs and recalculates the metric differences
within each repository. It then checks the statistical tests and confidence
intervals against the [RQ1 results](results/rq1/).

```bash
python -m analysis.rq1.replay --data "$DATA"
```

Expect `verified` four times. Time matching (TMD) compares commits from
the same repository up to 14 days apart. Time and size matching (TSMD)
also requires a similar number of changed Java lines. The program checks
both designs and repeats each with the same identified author on both sides.
It stops if a comparison fails.

## RQ2. Predict AI attribution

The program takes the time-matched pairs from RQ1, keeps one pair per
distinct control, assigns training and test folds and lists the model runs.
Both evaluations use the same pairs. One keeps identified developers separate
between training and evaluation. The other allows author overlap.

```bash
python -m analysis.rq2.run prepare --rq1 ../results/rq1 \
    --corpus "$DATA/corpus.parquet" --out "$OUT/rq2"
```

Expect 22,480 pairs from 174 repositories and 620 jobs across ten repeats.
Training can take considerable time. To split the work, add `--jobs 0-99`
to `fit` and assign the remaining jobs in disjoint ranges covering `jobs.csv`.
Run `summarize` after all jobs finish.

```bash
python -m analysis.rq2.run fit --out "$OUT/rq2"
python -m analysis.rq2.run summarize --out "$OUT/rq2"
```

Compare the `repeat = mean` rows in `$OUT/rq2/rq2_summary.csv` with the [reported scores](results/rq2/rq2_summary.csv).
The `auroc_macro` column gives each repository equal weight. A value of 0.5
corresponds to chance ranking. Model tuning and the logistic regression solver
can vary across environments.

## RQ3. Compare bug-inducing label rates

The supplied pairs in `results/rq3/rematched` were formed after excluding
commits with no added Java lines and changes exceeding 100 Java files or
10,000 changed Java lines. The option is called `--rq1-rematched` because
RQ3 reuses the matching program written for RQ1. It expects the RQ3 pairs.

```bash
python -m analysis.rq3.run --rq1-rematched ../results/rq3/rematched \
    --outcomes "$DATA/bug_inducing_labels.parquet" \
    --corpus "$DATA/corpus.parquet" --out "$OUT/rq3"
```

Compare `$OUT/rq3/rq3_summary.csv` with the [reported rates](results/rq3/rq3_summary.csv)
by `design` and `outcome`. Expect nine rows. The three samples use time
matching, time and size matching, and time and size matching within author.
Each sample has three definitions of a fix. We accept all qualifying evidence
(`buggy`), require a bug report or bug-labelled pull request (`buggy_a1_b`),
or require a bug report (`buggy_a1`). The underlying counts are in
`$OUT/rq3/rq3_repos.csv`.

## Check the dataset and repository counts

To check the files in the companion dataset, run this optional command
from the same terminal in `code`.

```bash
(cd "$DATA" && sha256sum -c SHA256SUMS)
```

To rebuild the repository counts in the [threshold figure](figures/corpus_threshold_ladder.pdf),
use the [repository inventory](repositories/repositories.csv) in this replication
package. Here `..` points to the package root.

```bash
python -m selection.figure_ladder --data .. --out "$OUT/threshold_ladder.csv"
```

Compare the output with [threshold_ladder.csv](figures/threshold_ladder.csv).

## Build new pairs

When several assignments have the same total distance, numerical differences
across environments can change which commits are paired. Even with the same
sample size, this can affect individual metric estimates. For a direct check
of the paper, use the supplied pairs as shown above.

New runs save intermediate pairs for all repositories. When comparing them
with the supplied pairs, first keep only repositories with `accepted = True`
in the corresponding `sample_summary.csv`.

### RQ1

Exclude commits affected by restrictions on attribution and controls that
still needed review. Use the study's metric groups. The output includes
`$OUT/rq1/rq1_summary.csv`.

```bash
python -m analysis.rq1.run --corpus "$DATA/corpus.parquet" --out "$OUT/rq1" \
    --exclusions ../matching/exclusions/contamination.csv ../matching/exclusions/unscreened_controls.csv \
    --metric-groups ../results/metric_groups.csv
```

### RQ3

First create a third exclusion list from the `structural` field. It identifies
commits with no added Java lines (`zero_added_lines`) and commits beyond
the processing limits (`over_cap`).

```bash
python - "$DATA" "$OUT" <<'PY'
from pathlib import Path
import sys
import pandas as pd

data, out = map(Path, sys.argv[1:])
rows = pd.read_parquet(data / "bug_inducing_labels.parquet",
                       columns=["full_name", "commit_hash", "structural"])
excluded = rows.loc[rows["structural"].fillna("").ne("")]
excluded.rename(columns={"structural": "reason"}).to_csv(out / "structural.csv", index=False)
PY
```

Run the matching program with all three lists and the three RQ3 designs.
Then calculate rates with these new pairs in `$OUT/rq3_fresh`.

```bash
python -m analysis.rq1.run --corpus "$DATA/corpus.parquet" --out "$OUT/rematched" \
    --exclusions ../matching/exclusions/contamination.csv ../matching/exclusions/unscreened_controls.csv \
    "$OUT/structural.csv" --designs P0_W14_OPT3 P1_W14_Dsum_C0p2_Slog_OPT3 P1_W14_Dsum_C0p2_Slog_OPT3__same_author
python -m analysis.rq3.run --rq1-rematched "$OUT/rematched" \
    --outcomes "$DATA/bug_inducing_labels.parquet" \
    --corpus "$DATA/corpus.parquet" --out "$OUT/rq3_fresh"
```
