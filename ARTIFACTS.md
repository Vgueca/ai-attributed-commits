# How to check a reported result

The study compares commits that explicitly credit an AI tool with controls
without observed attribution. This guide follows one example from each research
question. All paths start at the root of the replication package.

## How to identify a pair

A row in `matched_pairs.csv` gives the repository (`full_name`) and two Git
hashes (`ai_commit` and `control_commit`). To inspect either change, open
`corpus.parquet` in the separate companion dataset. Match `full_name` to
`project`, then look up each hash in `commit_hash` within that project.

**Time matching (TMD)** pairs commits up to 14 days apart within a repository.
**Time and size matching (TSMD)** also requires a similar number of changed
Java lines. In a `__same_author` run, `principal_strict` on the AI-attributed
side must match `person_strict` on the control side. An unresolved principal
(`-1`) cannot form such a pair.

## RQ1. Metric differences

**Example.** Do AI-attributed commits add more net content per file?
We use TMD here so that size can vary between the two commits.

1. Find `AvgNETPerFile` in [the TMD estimates](results/rq1/P0_W14_OPT3/statistical_tests.csv). The median Cliff's delta across 174 repositories is 0.108. Its positive sign means values tend to be higher for AI-attributed commits.
2. In [the repository records](results/rq1/P0_W14_OPT3/metric_records.csv), filter to the same metric. Each row gives the usable pair count, both group medians and the repository's delta. The median of these deltas gives the estimate above.
3. In [the bootstrap intervals](results/rq1/P0_W14_OPT3/bootstrap_cis.csv), read `ci_low_median` and `ci_high_median`. We resampled repositories 15,000 times.

Each metric needs at least five pairs with two finite values per repository.
This is why `n_repos` can vary. The paper uses `q_bh`, the Wilcoxon p-value
adjusted by Benjamini–Hochberg within the comparison. The tables also report
alternative adjustments and mean deltas.

### How the figure represents related measures

The analysis covers 56 size and diffusion metrics under TMD and 395 other
metrics under TSMD. The [RQ1 figure](figures/fig_RQ1.pdf) displays one measure
per represented correlation group to avoid repeating similar metrics.

[metric_groups.csv](results/metric_groups.csv) lists each metric's family and
group. The [grouping code](code/analysis/metric_groups.py) targeted 40,000
commits and sampled 39,928. Average-linkage clustering on
`1 − |Spearman correlation|` with a distance cutoff of 0.30 produced 113 groups
without using attribution labels. `medoid` identifies the member with the
highest mean absolute correlation to the others, or the only member.

## RQ2. Predicting AI attribution

**Example.** How well does XGBoost rank commits when identified developers
are kept separate between training and evaluation?

Start with [rq2_summary.csv](results/rq2/rq2_summary.csv). Select
`model = xgb`, `feature_set = all`, `evaluation = author_disjoint` and
`repeat = mean`. The resulting `auroc_macro` is 0.566. Within a repository,
AUROC measures how often an AI-attributed commit ranks above a control,
counting ties as half. We average across repositories with equal weight
and report the mean over ten repeats. Chance ranking gives 0.5.

Change only `evaluation` to `author_overlap` to allow the same developer in
training and evaluation. Both settings use [the same 22,480 pairs](results/rq2/pairs.csv),
one per distinct TMD control. The disjoint setting uses `principal_loose` and
`person_loose` to link pairs involving the same identified developer.
Unresolved identities receive separate commit-level identifiers.

## RQ3. Bug-inducing labels

**Example.** How large is the difference when we match on time and size?
R-SZZ traces a fix back to earlier commits that may have introduced the bug.
We exclude commits with no added Java lines and changes exceeding 100 Java files
or 10,000 changed Java lines, then match the remaining commits again.

In [rq3_summary.csv](results/rq3/rq3_summary.csv), select `design = TSMD`
and `outcome = buggy`. This accepts fixes identified through eligible bug
reports, bug-labelled pull requests or qualifying commit messages.

The [repository counts](results/rq3/rq3_repos.csv) sum to 739 labels on the
AI-attributed side and 764 on the control side across 32,243 pairs. Each
appearance of a control contributes once. The rates are 2.29% and 2.37%.

- **Risk difference.** `100 × (739 − 764) / 32,243` gives −0.08 percentage points (`rd_pp`).
- **Risk ratio.** `739 / 764` gives 0.967 (`rr`). The estimated rate is 3.3% lower relative to controls.

Both 95% confidence intervals include the value for equal rates, 0 for
the difference and 1 for the ratio. The direction remains uncertain.

## Why the two corpus figures show different counts

The [repository threshold figure](figures/corpus_threshold_ladder.pdf) counts
high-confidence attributions before candidate review. At 50 such commits,
268 projects account for 65,540 of 78,800. Candidate review added 11 projects.

With complete pull request associations, the 279 selected projects contained
66,087 high-confidence attributions and 4,944 candidates. We confirmed
4,530 candidates. A squash merge can combine changes with different evidence,
so we checked whether attribution covered the combined change.

| Source | Confirmed before final checks | Set aside | Retained |
|---|---:|---|---:|
| High confidence | 66,087 | 3,113 squash merges and 3 unrecognised signatures | 62,971 |
| Candidate review | 4,530 | 336 squash merges | 4,194 |

The two retained groups add up to the 67,165 commits in the
[weekly series](figures/weekly_ai_commits.csv).
