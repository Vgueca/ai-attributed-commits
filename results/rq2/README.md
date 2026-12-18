# RQ2. Predicting AI attribution

The target is whether a commit carries observable AI attribution. The
[pairs](pairs.csv) come from matching commits within the same repository
up to 14 days apart. We keep one pair per distinct control. This leaves
22,480 pairs in 174 repositories for both evaluations.

## Compare the two evaluations

In [rq2_summary.csv](rq2_summary.csv), filter to `repeat = mean` and
`feature_set = all`. Choose logistic regression (`lr`), random forest (`rf`)
or XGBoost (`xgb`). Compare `auroc_macro` across two settings.

- `author_disjoint` keeps identified developers separate between training and evaluation. An unresolved identity gets its own commit-level identifier.
- `author_overlap` keeps each pair together but lets a developer appear on both sides of the split.

AUROC measures how often an AI-attributed commit ranks above a control in
the same repository, counting ties as half. We average across repositories
with equal weight. A score of 0.5 corresponds to chance ranking. The numbered
rows give the ten individual repeats. `params` records the chosen model settings.

## What contributes to prediction?

- Individual family rows in the summary use only that family of metrics. The `identity` baseline uses a developer's attribution frequency in training with smoothing. Unseen identities receive the overall training frequency, 0.5.
- [rq2_drop_refits.csv](rq2_drop_refits.csv) reports the author-disjoint models retrained after removing one family at a time.
- [rq2_repositories.csv](rq2_repositories.csv) gives each repository's score averaged across repeats. To check a mean AUROC, filter to the same `evaluation`, `model` and `feature_set` and average the 174 values in `auroc`.
