# RQ1. Differences in commit metrics

We compare AI-attributed commits with controls from the same repository.
The first two rows below answer the main question. The other two check
whether the patterns persist when both commits have the same identified
developer. Each row represents a separate matching run.

| [Matching design](rq1_summary.csv) | What we compare | Pairs | Repositories |
|---|---|---:|---:|
| [Time (TMD)](P0_W14_OPT3/) | 56 size and diffusion metrics | 38,202 | 174 |
| [Time and size (TSMD)](P1_W14_Dsum_C0p2_Slog_OPT3/) | 395 other metrics | 32,649 | 154 |
| [TMD, same author](P0_W14_OPT3__same_author/) | The same 56 metrics | 20,987 | 112 |
| [TSMD, same author](P1_W14_Dsum_C0p2_Slog_OPT3__same_author/) | The same 395 metrics | 14,707 | 76 |

TMD allows up to 14 days between commits. TSMD also constrains change size,
which is why we use TMD to study size itself.

## Read one metric

1. In `statistical_tests.csv`, find the metric by name. A positive `median_delta` means values tend to be higher for AI-attributed commits. `q_bh` is the Wilcoxon p-value adjusted across the metrics in that run using Benjamini–Hochberg.
2. In `bootstrap_cis.csv`, read `ci_low_median` and `ci_high_median` for the 95% confidence interval.
3. In `metric_records.csv`, inspect each repository's group medians and Cliff's delta. A repository needs at least five pairs with both values available for that metric.
4. Use `sample_summary.csv` to check which repositories qualified (`accepted`). `matched_pairs.csv` lists their commit hashes. A control can appear in up to three pairs.

The [correlation groups](../metric_groups.csv) help select distinct measures
for the figure. We still analyse every metric individually.
