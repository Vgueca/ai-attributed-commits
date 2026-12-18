# Characterizing AI-Attributed Commits in Human-AI Hybrid Repositories

**Replication package**

Juan Valentin Guerrero Cano¹, Hui Chen² and Kostadin Damevski¹

¹ Virginia Commonwealth University<br>
² CUNY Brooklyn College

For correspondence, contact [Juan Valentin Guerrero Cano](mailto:guerrerocajv@vcu.edu).

This repository contains the collection and analysis code, matched pairs,
results and figures for the study. Start with the [worked examples](ARTIFACTS.md)
to check a result or the [reproduction guide](REPRODUCE.md) to rerun an analysis.

## What we studied

We studied 1,124,875 commits across 279 Java repositories. Of these commits,
67,165 have explicit AI attribution in Git metadata or an associated pull request.

We compare each matched **AI-attributed commit** with a **control** from the
same repository, at most 14 days apart. A control has no observed AI attribution.
Its author may still have used AI. Some comparisons also require a similar
change size or the same identified developer.

## Find a result

| Question | Open this file | What to look for |
|---|---|---|
| RQ1. Which commit metrics differ? | [Metric summary](results/rq1/rq1_summary.csv) | The two `primary` rows report how many metrics differ after adjustment for multiple comparisons. The other rows repeat the analysis for the same developer. |
| RQ2. Can metrics predict AI attribution? | [Prediction scores](results/rq2/rq2_summary.csv) | Filter to `repeat = mean`. Compare model scores when developers are kept separate between training and evaluation and when overlap is allowed. |
| RQ3. Do bug-inducing label rates differ? | [Label rates](results/rq3/rq3_summary.csv) | Start with `outcome = buggy`. Compare the two rates and their difference in percentage points (`rd_pp`). |

## What each directory contains

- [repositories](repositories/) records how the initial GitHub search led to the 279 study repositories.
- [matching](matching/) explains how we chose comparable commits and which commits we left out.
- [results](results/) contains the attribution checks, matched pairs and estimates for each question.
- [figures](figures/) contains the four figures and identifies the data behind each one.
- [code](code/) contains the collection and analysis programs, their settings and Python dependencies.

## Work with the data

The [companion dataset on Figshare](https://doi.org/10.6084/m9.figshare.35397724)
contains the commit records, 451 metrics, attribution and bug-inducing labels,
and pseudonymous developer IDs. Use it to look up individual commits or rerun the analyses. The
[metric dictionary](code/dataset_pipeline/code/metrics/METRIC_IMPLEMENTATION.md)
links each measurement to its implementation.

In the guides, `replication_package/code` refers to the [code](code/)
directory at the root of this repository, regardless of the clone's name.

## Licences

The [data licence](LICENSE-DATA) covers the study data and result tables.
The [MIT licence](code/LICENSE) covers the code and its documentation.
The [pySZZ patch](code/dataset_pipeline/code/SZZ/pyszz_v2.patch) is distributed under GPL-3.0.

## AI assistance

The authors received AI assistance in writing, reviewing and testing parts
of the code and in preparing the documentation. They take responsibility
for the implementation and the reported results.
