# How we checked AI attribution

A commit can mention an AI tool without crediting it for the change. When
the detector found ambiguous evidence, we treated the commit as a
**candidate** and checked what the evidence meant.

| Stage | What we did | Where to start |
|---|---|---|
| Human annotation | Two people independently labelled 400 candidates using the [protocol](annotation/ANNOTATION_PROTOCOL.md). They resolved disagreements to produce a reference label for each commit. | [Human annotation](annotation/README.md) |
| Jury selection | We used 100 of those commits to choose two models and their prompts. | [Selection procedure](jury/README.md#1-choose-the-judges) |
| Evaluation | Both models judged the remaining 300 commits. We measured how often they reached the same definite decision and how well those decisions agreed with the human reference. | [Scoring and review](jury/README.md#2-evaluate-the-jury) |

When applying the jury to new items, we sent disagreements and unclear votes
for human review. We also audited a separate sample of [high-confidence attributions](annotation/README.md#audit-of-high-confidence-attributions)
and [screened matched controls](../../../analysis/screening.py) for missed evidence.

The [published results](../../../../results/ai_validation/README.md) contain
aggregate scores and counts. Running these programs on a new collection
requires the commit evidence, human labels and model responses.
