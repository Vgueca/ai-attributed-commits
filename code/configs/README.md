# Study settings

These YAML files record the choices used to build the study sample and
analyse matched commits. Their values apply at different stages.

| File | When it is used | What it controls |
|---|---|---|
| [selection.yaml](selection.yaml) | After inspecting repository histories | Maximum number of Java commits and the named projects excluded after comparing shared history |
| [annotation.yaml](annotation.yaml) | When reviewing candidate AI attributions | Sampling rules, human calibration, model candidates, prompts and the two-member jury |
| [analysis.yaml](analysis.yaml) | When comparing commits | Matching and balance, screening of controls, confidence intervals and prediction settings |

For example, `processing_size_limit` limits the size of the repository
history we process. Later, `min_matched_ai_commits` specifies how many
AI-attributed commits in a repository must actually receive a control.
These thresholds apply to different populations.

To reproduce the study, keep the supplied settings. For a new collection,
review the named exclusions against the new repository inventory.
The [R-SZZ settings](../dataset_pipeline/code/SZZ/rszz_study.yml) separately
control how fixes are traced to earlier Java changes.
