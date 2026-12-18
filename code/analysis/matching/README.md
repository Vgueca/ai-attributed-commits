# Matching

Within each repository, [optimal matching](methods.py) first maximises the number of
AI-attributed commits with an eligible control, then minimises the total distance.
Each matched AI-attributed commit gets one control. A control may appear up to three
times. Time matching (TMD) uses commit time. Time and size matching (TSMD)
also uses Churn, the sum of added and deleted Java lines. The algorithm
does not use bug-inducing labels to choose pairs.

The input is `corpus.parquet` from the companion dataset. Pair `arm = ai` with `arm = control` and
omit `arm = excluded`. The [exclusion lists](../../../matching/exclusions/)
remove commits affected by restrictions on attribution and controls that
still needed review.

| Module | Role |
|---|---|
| `designs.py` | Enumerate 104 combinations of time windows, size limits and distance measures. |
| `links.py` | Find eligible controls for each AI-attributed commit and compute distances. |
| `methods.py` | Choose the pairs jointly within each repository and limit control reuse. |
| `balance.py` | Compute matching weights, balance and effective sample size. |
| `diagnostics.py` | Report the matching results for each design and repository. |
| `selection.py` | Choose the size transformation and select a design for each profile before analysing outcomes. |
| `corpus.py` | Read the measurements one repository at a time. |

The `matching` section of [analysis.yaml](../../configs/analysis.yaml) records the settings.

## How to read a design name

For example, `P1_W14_Dsum_C0p2_Slog_OPT3` pairs on time and size (`P1`)
within 14 days (`W14`). The size limit is 0.20 standard deviations (`C0p2`)
on the log scale (`Slog`). `Dsum` adds the time gap divided by 14 and the
standardised size gap. `OPT3` allows up to three uses of a control.
The suffix `__same_author` requires a shared identified developer.

## Which comparison uses each profile?

The time-only profile (P0) leaves size free to vary for the analysis of size
and diffusion. The time and size profile (P1) compares the other metrics
between changes of similar size.

## Acceptance of a repository

A repository needs at least 50 matched AI-attributed commits and a control effective
sample size of at least 25 after accounting for reuse. The absolute standardised
mean difference (ASMD) between groups must be at most 0.10 for each matching
variable.

Each matched AI-attributed commit has weight one. A control used in three
pairs has weight three. The effective number of controls is the squared
sum of the weights divided by the sum of squared weights. Reusing the same
control therefore adds less information than using independent controls.
For ASMD, divide the absolute difference in weighted means by the standard
deviation of the AI-attributed group before matching. The code uses a pooled
scale if that deviation is near zero.

## Choosing the primary design before examining outcomes

Apply the [selection procedure](selection.py) separately to each profile.

1. Evaluate the candidate windows, distances and applicable calipers. For TSMD, the
   scale rule selects log-transformed churn when median skewness across repositories
   exceeds 2 on the raw scale and the transformation reduces it.
2. Keep designs accepting at least 90% of the maximum number of repositories in that profile.
3. Within this set, keep at least 95% of the highest matched AI count in accepted
   repositories. Look for a neighbouring design within that margin, one step away
   in window or caliper at the same distance. Waive this check when no such neighbours exist.
4. Prefer tighter comparable calipers and shorter windows. The ordering by distance
   and the rank-based exception are implemented in [selection.py](selection.py).
5. Record the chosen designs in `matching.primary_designs` before evaluating outcomes.

Both study designs allow up to 14 days between commits. TSMD also limits the
difference in `log(1 + Churn)` to 0.20 standard deviations. The same-author
variants require the same identified human developer for both commits.

## Compare designs on a new collection

Run from `replication_package/code`. Replace `CORPUS` with the Parquet file
before control screening. `CONTAMINATION.csv` lists commits after attribution
was disabled or prohibited. Use fresh output directories for `DIAG` and
`SELECTION`. The second exclusion list, for unreviewed controls, applies
only after the screening step.

```bash
python -m analysis.matching.selection scale --cache CORPUS            # Check matching.churn_scale.
python -m analysis.matching.diagnostics --cache CORPUS --out DIAG --exclusions CONTAMINATION.csv
python -m analysis.matching.selection shortlist --diagnostics DIAG --out SELECTION
```
