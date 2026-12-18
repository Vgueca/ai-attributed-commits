# Figures and their data

The four PDFs show when we observed AI attribution, how we selected the
repositories, how mature those projects were and which metrics differed
between matched commits.

| Figure | How to check the plotted values |
|---|---|
| [Weekly AI-attributed commits](weekly_ai_timeline.pdf) | [weekly_ai_commits.csv](weekly_ai_commits.csv) counts commits by week starting on Monday in UTC. The counts sum to 67,165. |
| [Repository selection](corpus_threshold_ladder.pdf) | In [threshold_ladder.csv](threshold_ladder.csv), `t` is the minimum number of high-confidence attributions per repository. At `t = 50`, 268 repositories retain 65,540 such commits. |
| [Repository maturity](repository_maturity.pdf) | In the companion dataset's `repositories.csv`, use `age_at_first_ai_commit_years` and `commits_before_first_ai_commit` for the 279 study repositories. |
| [Metric differences (RQ1)](fig_RQ1.pdf) | In [time matching](../results/rq1/P0_W14_OPT3/) and [time and size matching](../results/rq1/P1_W14_Dsum_C0p2_Slog_OPT3/), use `metric_records.csv` for individual repositories and `bootstrap_cis.csv` for the median Cliff's delta and its interval. |

The first two figures count commits at different stages. Repository selection
uses high-confidence signals after excluding oversized and near-duplicate
projects. The weekly series uses the final corpus after candidate review and
commit-level checks.
