# RQ3. Bug-inducing label rates

R-SZZ traces a fix back to earlier commits that may have introduced the bug.
We compare how often AI-attributed commits and matched controls receive this
label. Both labelled and unlabelled commits enter the comparison.

## Why the directory is called `rematched`

Before forming pairs, we exclude commits with no added Java lines and changes
exceeding 10,000 changed Java lines or 100 Java files. We then rerun matching
and check which repositories qualify. A commit can receive a different control
from the one it had in RQ1.

| Sample | How we pair commits within a repository | Pairs | Repositories |
|---|---|---:|---:|
| [TMD](rematched/P0_W14_OPT3/) | At most 14 days apart | 36,511 | 169 |
| [TSMD](rematched/P1_W14_Dsum_C0p2_Slog_OPT3/) | Same time limit and similar change size | 32,243 | 155 |
| [TSMD, same author](rematched/P1_W14_Dsum_C0p2_Slog_OPT3__same_author/) | Also require the same identified developer | 14,200 | 72 |

Each directory contains `sample_summary.csv` with the repository decisions
and `matched_pairs.csv` with the two commit hashes for each retained pair.

## Why the summary has nine rows

For each of these three samples, we keep the pairs fixed and change which
fixes can lead to a label. Use `outcome` in [rq3_summary.csv](rq3_summary.csv).

| Outcome | Evidence accepted for a fix |
|---|---|
| `buggy` (primary) | An eligible bug report, a bug-labelled pull request or a qualifying commit message |
| `buggy_a1_b` | An eligible bug report or a bug-labelled pull request |
| `buggy_a1` | An eligible bug report only |

An eligible report has a bug label or type, predates the fix and comes from
someone other than its authors.

The [repository counts](rq3_repos.csv) pool to the totals for each row.
Count each use of a control. The risk difference (`rd_pp`) subtracts the
control rate from the AI-attributed rate in percentage points. The risk
ratio (`rr`) divides the AI-attributed rate by the control rate. Equal rates
give a difference of 0 and a ratio of 1. The intervals resample repositories.
