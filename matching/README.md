# How we chose comparable commits

A pair contains one AI-attributed commit and one control without observed AI
attribution from the same repository. We first maximise the number of matched
AI-attributed commits, then minimise total distance. Each control may appear
in up to three pairs.

## The two designs

| Design | Which commits can form a pair? | Directory name in the results |
|---|---|---|
| Time-matched (TMD) | Commit times differ by at most 14 days. | `P0_W14_OPT3` |
| Time- and size-matched (TSMD) | The same time limit applies. The difference in `log(1 + Churn)` must also be at most 0.20 standard deviations. | `P1_W14_Dsum_C0p2_Slog_OPT3` |

`Churn` counts added and deleted Java lines. TMD minimises time differences.
TSMD adds the normalised time and size differences. A `__same_author` suffix
requires both commits to have the same identified human developer.

For each design we keep repositories with at least 50 matched AI-attributed
commits. The effective number of controls after accounting for reuse must be
at least 25. Each matching variable must have an absolute standardised mean
difference of at most 0.10 between the groups.

## Read the files

[design_candidates.csv](design_candidates.csv) compares 104 choices of time
window, distance and size constraints. `shortlisted` marks the candidates that
passed the selection rules. Filter on `selected = True` to find the two chosen
designs. The pair counts here precede the additional review of controls.
The final pairs for each question are in [results](../results/).

Two lists identify commits left out of matching by repository (`full_name`)
and Git hash (`commit_hash`). These commits remain in the companion dataset.

- [contamination.csv](exclusions/contamination.csv) covers commits from the first observed date a repository prohibited or disabled AI attribution.
- [unscreened_controls.csv](exclusions/unscreened_controls.csv) lists controls that were never reviewed in repositories where extra screening was required.

RQ3 also checks whether the defect analysis can process each commit before
running the matching algorithm again.
