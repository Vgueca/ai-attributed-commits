# RQ1. Which commit metrics differ?

We compare AI-attributed commits with controls from the same repository.
The two primary designs answer different parts of the question.

- **Time matching (TMD, P0)** allows at most 14 days between commits. We use it for the 56 size and diffusion metrics so that change size can vary.
- **Time and size matching (TSMD, P1)** also requires a similar number of changed Java lines. We use it for the other 395 metrics.

The two `__same_author` runs repeat these comparisons, requiring
`principal_strict` for the AI-attributed commit to equal `person_strict` for
the control. An unresolved developer cannot form such a pair.

## Recalculate the published estimates

Run from `replication_package/code` with the dependencies in `requirements.txt`.
Set `DATA` to the directory containing the companion dataset's `corpus.parquet`.

```bash
DATA="$HOME/Downloads/java-commits"
python -m analysis.rq1.replay --data "$DATA"
```

[replay.py](replay.py) reads the supplied pairs. It calculates the estimates
from the commit measurements before comparing them with the archived values.
Expect `verified` for each of the four runs.

## How to interpret a difference

[effects.py](effects.py) keeps pairs with two finite measurements.
A repository needs at least five such pairs to contribute to that metric.
Cliff's delta compares every retained AI-attributed value with every retained
control value in that repository. A reused control contributes once per use.
A positive value means the AI-attributed side tends to have larger values.

[inference.py](inference.py) reports the median delta across repositories and
a 95% interval from 15,000 repository resamples. A two-sided Wilcoxon signed-rank
test compares the repository deltas with zero. A test requires at least five
repositories and three nonzero deltas. We adjust p-values using
Benjamini–Hochberg within each run. Grouping correlated measures for display
does not reduce the number of metrics in this adjustment.

## Match again

To build new pairs, choose a fresh output location. The two exclusions cover
attribution restrictions and controls that required further review.

```bash
python -m analysis.rq1.run --corpus "$DATA/corpus.parquet" --out "$HOME/rq1-new" \
    --exclusions ../matching/exclusions/contamination.csv ../matching/exclusions/unscreened_controls.csv \
    --metric-groups ../results/metric_groups.csv
```

[run.py](run.py) saves diagnostics for every repository. Keep rows with
`accepted = True` in `sample_summary.csv` when comparing pair lists.
The [settings](../../configs/analysis.yaml) require at least 50 matched
AI-attributed commits, a control effective sample size of at least 25 and
an absolute standardised mean difference of at most 0.10 on each matching
variable. Tied distances can lead to different pairs across environments.
