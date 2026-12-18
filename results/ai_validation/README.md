# How we checked AI attribution

We checked three kinds of decisions. Some commits explicitly credit an AI
tool. Others contain ambiguous evidence that needs review. We also looked for
missed attribution among commits initially used as controls.

## Candidates that needed review

Two annotators independently labelled 400 candidate commits with ambiguous evidence. They agreed
on 387 (96.75%, Cohen's kappa 0.9142) before discussing disagreements.
Their consensus labels provided the reference for two separate samples.

- **Selection, 100 commits.** [jury_selection.csv](jury_selection.csv) compares ten models with three prompts each. Each row reports agreement with the reference (`kappa`), its 95% interval, precision among positive predictions (`tp_precision`) and invalid runs. We ranked configurations by kappa, breaking ties by precision. `in_jury = True` marks the two choices from different model families.
- **Evaluation, 300 other commits.** [jury_evaluation.csv](jury_evaluation.csv) reports how often each selected model agreed with the human reference. Both models classified the same 300 commits.

| Model | Prompt | Accuracy | Cohen's kappa |
|---|---|---:|---:|
| `muse-glimmer:30b` | Rules | 95.3% | 0.884 |
| `gemma4:26b` | Examples | 93.0% | 0.814 |

Each model's vote uses the most frequent label across three runs. An invalid
answer counts as unclear, as does a tie. The jury decides automatically only
when both models confirm attribution or both reject it. Other cases go to
human review. The table measures each model separately. Joint coverage and
precision require the individual votes.

## High-confidence attribution (HCA)

A recognised agent account, a qualifying pull request or a verified trailer
can establish attribution directly. We reviewed a separate sample from each
source. These counts describe the sampled signals.

| Evidence | Reviewed | Confirmed |
|---|---:|---:|
| AI agent as commit author | 100 | 100 |
| AI agent as committer | 67 | 67 |
| Qualifying pull request | 100 | 100 |
| Verified attribution trailer in the commit message | 100 | 100 |

## Controls with missed attribution

We sampled 1,391 of 30,549 matched controls across 198 repositories. We found
attribution evidence in **19 of the 1,391** (1.37%). We then expanded the
review in the ten affected repositories.

| Result of the review in affected repositories | Controls excluded |
|---|---:|
| Evidence of attribution, including the initial 19 | 460 |
| Unresolved evidence | 1 |
| Total | 461 |

The 1.37% refers to the initial sample. The expanded review targeted affected
repositories. When we matched again in those repositories, we allowed only
controls reviewed and cleared of attribution.
