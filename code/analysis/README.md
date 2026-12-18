# From commit records to study results

This directory contains two parts of the study. One joins the records
collected for each Java repository. The other compares AI-attributed
commits with matched controls and produces the results for the paper.

The companion dataset already contains the combined table, `corpus.parquet`.
Each row represents one commit within a repository. The `arm` field identifies
commits with explicit attribution (`ai`), possible controls (`control`) and
changes excluded from both groups (`excluded`). RQ3 also uses links to fixes
in `bug_inducing_labels.parquet`.

## How the questions use the data

| Program | Sample | Output |
|---|---|---|
| [RQ1](rq1/) | Match within 14 days for size and diffusion. Also match on size for other metrics. Repeat both comparisons with the same author. | Metric differences by repository and across repositories |
| [RQ2](rq2/) | Keep one pair per distinct control from time matching. Evaluate with and without author overlap. | Prediction scores by model, feature set and repository |
| [RQ3](rq3/) | Remove commits outside the scope of the bug analysis and match again. | Bug-inducing label rates, differences and ratios under three definitions of a fix |

Use the supplied pairs to recalculate the estimates. To create new pairs,
start with the commit records and the exclusions for the chosen question.
[analysis.yaml](../configs/analysis.yaml) records the matching rules,
inference settings, random seeds and model grids.

## How new records are prepared

- [Label assignment](labels/assemble_labels.py) combines attribution evidence and review decisions. [Developer identification](identity/persons.py) links records for the same person.
- [Corpus assembly](corpus/build.py) joins the tables by repository and hash. [Exclusions](exclusions.py) record missing source records and restrictions on attribution.
- [Matching](matching/) constructs pairs and checks balance. [Control screening](screening.py) looks for missed attribution and expands review in affected repositories before matching again.
- [Metric assignment](outcome_metrics.py) determines which measures to compare. [Correlation groups](metric_groups.py) help us display distinct measures in the RQ1 figure.

## What the developer IDs mean

The **person** identifies the author record. For AI-attributed changes, the
**principal** identifies the human developer when one can be resolved.
A human author is the principal. For an agent author, the code looks for
a single identifiable human co-author. Otherwise the principal is `-1`.

- **Strict IDs** link human records using GitHub account IDs, email addresses and project aliases in `.mailmap`. The code excludes placeholder addresses, avoids joining bot or agent records to humans and skips accounts with more than 20 distinct names when linking by account. Same-author matching uses these IDs.
- **Loose IDs** also link equal normalised full names within one repository when they contain at least two words, each at least three characters long. RQ2 uses these broader links to reduce the chance of putting one developer in both training and evaluation.
