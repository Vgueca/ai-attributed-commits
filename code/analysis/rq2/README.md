# RQ2. Predicting AI attribution

The classifiers predict whether a commit explicitly credits an AI tool.
We start with RQ1's primary time-matched pairs. Both commits come from the
same repository, up to 14 days apart. [pairs.py](pairs.py) shuffles the
pairs with a fixed seed, keeps the first pair for each distinct control
and drops repositories with fewer than ten remaining pairs.

## Training and evaluation

Both evaluations use the same 22,480 pairs in 174 repositories. Each of ten
repeats splits pairs into five folds. Both members of a pair stay together.

- **Author-disjoint.** [folds.py](folds.py) links pairs sharing an identified developer (`principal_loose` on the AI-attributed side and `person_loose` on the control side). Linked pairs stay in one fold. Each unresolved identity receives a commit-specific identifier, so separation applies only to resolved developers.
- **Author overlap allowed.** Pairs are assigned at random within each repository. A developer can appear in both training and evaluation.

[models.py](models.py) tunes logistic regression, random forest and XGBoost
using inner folds grouped by developer. We evaluate all metrics together
and six families separately. In the disjoint setting we also refit each
model after removing one family at a time. Logistic regression recomputes
correlation groups using the training rows and keeps one representative per
group to limit redundancy. Logistic regression and random forest replace
missing values with training medians. Logistic regression also standardises
its inputs. XGBoost handles missing values directly.

The repeat seed controls random forest and XGBoost. The logistic regression
solver can yield slightly different scores across runs. `RQ2_RF_JOBS` sets
the number of training threads for random forest. Prediction uses one.

[evaluate.py](evaluate.py) scores both commits in each held-out pair.
AUROC measures how often an AI-attributed commit ranks above a control in
the same repository. We give each repository equal weight and resample
repositories for confidence intervals.

The identity-only baseline uses an identified developer's training counts.
Its score is `(n_AI + 1) / (n + 2)` for a known developer with `n_AI`
AI-attributed commits among `n` training commits. Unseen identities get
the overall training proportion, 0.5 because each pair has one commit per class.

## Run the analysis

Run in `replication_package/code` with the dependencies in `requirements.txt`.
Set `DATA` to the directory containing the companion dataset's `corpus.parquet`
and `OUT` to a fresh output location.

```bash
DATA="$HOME/Downloads/java-commits"
OUT="$HOME/rq2-new"
python -m analysis.rq2.run prepare --rq1 ../results/rq1 --corpus "$DATA/corpus.parquet" --out "$OUT"
python -m analysis.rq2.run fit --out "$OUT"
python -m analysis.rq2.run summarize --out "$OUT"
```

`prepare` creates the pairs, features, folds and `jobs.csv`. To run the
620 jobs in parallel, assign disjoint ranges using `fit --jobs 0-99` and
the remaining ranges. Run `summarize` after all jobs finish. In `rq2_summary.csv`,
filter to `repeat = mean` for scores averaged over the ten repeats.
The [study settings](../../configs/analysis.yaml) specify the model grids and seeds.
