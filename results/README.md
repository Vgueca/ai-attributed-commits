# Study results

Each question has a summary CSV and the records behind it. The samples
differ because the three questions require different comparisons.

| Question | Where to start | Which commits enter the comparison? |
|---|---|---|
| [RQ1. Metric differences](rq1/) | [Four matching runs](rq1/rq1_summary.csv) | Two main comparisons and a repeat of each with the same identified author on both sides. |
| [RQ2. Prediction](rq2/) | [Scores](rq2/rq2_summary.csv) with `repeat = mean` | One pair per distinct control from the main time-matched sample. Both author settings use these pairs. |
| [RQ3. Bug-inducing labels](rq3/) | [Rates](rq3/rq3_summary.csv) with `outcome = buggy` | We remove ineligible commits before matching again. The [new pairs](rq3/rematched/) stay fixed when we change the evidence required for a fix. |

**Time matching (TMD)** pairs an AI-attributed commit with a control from
the same repository up to 14 days apart. **Time and size matching (TSMD)**
also requires similar numbers of changed Java lines. The suffix
`__same_author` marks the extra author requirement.

## Other results

[Attribution checks](ai_validation/) cover the human annotations, model
selection, evaluation and screening of controls. [metric_groups.csv](metric_groups.csv)
lists each metric's family and correlation group. The `medoid` flag marks
the representative of a group.
