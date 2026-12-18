# Reviewing candidate attributions with two models

The jury decides whether a commit credits an AI tool for a change.
Each model reads the same evidence three times. Its vote is the most
frequent label. An invalid reply counts as `UNCLEAR`. Ties also give an
`UNCLEAR` vote.

| Votes | Decision |
|---|---|
| Both `TP` | Confirm attribution |
| Both `FP` | Reject attribution |
| Any other combination | Send the item to a person for review |

## 1. Choose the judges

On 100 human-labelled commits, we compared ten models with three prompts
each. We ranked the 30 configurations by Cohen's kappa against the
human reference, breaking ties by precision among positive predictions.
We kept each model's best prompt and chose two models from different families.

<details>
<summary>Prepare the files and run model selection</summary>

Start in `replication_package/code` with Bash, the Python dependencies and
Ollama available. Set `OLLAMA_BASE_URL` for a remote server. Use the same
shell throughout. Replace `OUT` with your collection workspace and `ANN`
with the directory of human annotations. Use fresh directories for
model outputs (`RUNS`) and jury decisions (`JURY`).

Split `ANN/sample.csv` by `set` into `ANN/selection.csv` and
`ANN/evaluation.csv`, keeping the headers. Keep `ANN/gold.csv` separate.
Run the command below for each model and [prompt](prompts.py) listed in
[annotation.yaml](../../../../configs/annotation.yaml). Set `MODEL`, `PROMPT`
and `BACKEND` to their actual values. Use a distinct `MODEL_PROMPT` directory
for each combination.

```bash
V=ai_detection/code/validation
mkdir -p JURY
python "$V/jury/run_judge.py" --items ANN/selection.csv --model MODEL --prompt-variant PROMPT \
    --runs 3 --input-cap evidence_window --num-ctx 20480 --num-predict 8192 \
    --backend BACKEND --out-dir RUNS/selection/MODEL_PROMPT
```

Check `judgements.csv` for three responses per item and resolve request
failures before scoring. Keep the model digest from each `run_config.json`.
After the 30 configurations finish, select the two members.

```bash
python "$V/jury/jury_stats.py" choose --gold ANN/gold.csv --sample ANN/sample.csv \
    --judgements RUNS/selection/* --members 2 --out JURY/jury.json
```

</details>

## 2. Evaluate the jury

Both judges classified the same 300 held-out commits. [Individual scores](../../../../../results/ai_validation/jury_evaluation.csv)
use all 300. Jury coverage is the share decided automatically. The jury's
kappa and precision use only those decisions. Precision is the proportion
of positive decisions confirmed by the human reference.

<details>
<summary>Run the joint evaluation</summary>

Run the two configurations in `JURY/jury.json` on `ANN/evaluation.csv`
using `run_judge.py` from step 1. Add `--expected-digest DIGEST` for each
model. Write outputs to `RUNS/evaluation/A` and `RUNS/evaluation/B`.

```bash
python "$V/jury/jury_stats.py" evaluate --gold ANN/gold.csv --sample ANN/sample.csv \
    --strata ANN/strata.csv --jury JURY/jury.json --judgements RUNS/evaluation/A RUNS/evaluation/B \
    --out JURY/evaluation.json
```

In `JURY/evaluation.json`, `jury_decided` summarises automatic decisions.
The estimates by sampling group and the weighted estimates use the
reference label for items referred to a person.

</details>

<details>
<summary>Calculate each model's accuracy and Cohen's kappa</summary>

For a new evaluation, these commands use the individual votes and reference
labels. The public CSVs contain only aggregate scores.

```bash
python - <<'PY'
from pathlib import Path
import pandas as pd
from ai_detection.code.validation.jury import jury_stats as jury
from ai_detection.code.validation.validation_metrics import evaluate_pairs

sample = pd.read_csv("ANN/sample.csv", dtype=str)
gold = pd.read_csv("ANN/gold.csv", dtype=str)
expected = (sample["set"] == "evaluation").sum()
for member in ("A", "B"):
    runs = jury.load_judgements([Path("RUNS/evaluation") / member])
    votes = jury.modal_labels(runs)
    pairs = jury.gold_pairs(gold, sample, votes, "evaluation")
    if len(pairs) != expected or not pairs["runs"].eq(3).all():
        raise ValueError(f"Check the evaluation rows for {member}")
    scores = evaluate_pairs(list(zip(pairs["gold_label"], pairs["label"])))
    print(member, scores["accuracy"], scores["cohen_kappa"])
PY
```

</details>

## 3. Apply the jury and resolve referrals

The chosen models review eligible candidates from the full collection.
For squash merges, they may also assess pull request text or individual
changes inside the merge. These extra items provide evidence about the
combined change. A human reviews referrals. Existing human reference labels
take precedence in the final file.

<details>
<summary>Build the items, run the judges and merge decisions</summary>

Prepare `ELIGIBLE.csv` with a `full_name` column for the projects returned
by `processed_repositories` in [annotation_sample.py](../annotation/annotation_sample.py).
Include projects that could reach the threshold after review.

```bash
python "$V/jury/jury_items.py" --details-dir OUT/detection_declared/details --github-dir OUT/github/repos \
    --squash OUT/attribution/squash_classes.parquet --repos ELIGIBLE.csv \
    --declared-trailers OUT/declarations/declared_trailers.json \
    --pr-channel OUT/attribution/pr_channel.parquet --out JURY/items.csv
```

Run the two judges on `JURY/items.csv`, keeping their model digests and
prompts fixed. Write responses to `RUNS/apply/A` and `RUNS/apply/B`.

```bash
python "$V/jury/jury_stats.py" apply --jury JURY/jury.json --judgements RUNS/apply/A RUNS/apply/B \
    --out JURY/automatic.csv
```

Select rows with `route = human` in `JURY/automatic.csv` and join them
to `JURY/items.csv` on `full_name` and `commit_hash`. Keep the original
item fields, including `kind`, `squash_commit` and the complete composite
keys, in `JURY/to_review.csv`.

```bash
python "$V/jury/review.py" build --to-review JURY/to_review.csv --out-dir JURY/review
```

Follow the [human protocol](../annotation/ANNOTATION_PROTOCOL.md).
Save one `item_id` and reviewed `label` per referral in `JURY/labels.csv`.

```bash
python "$V/jury/review.py" merge --verdicts JURY/automatic.csv --map JURY/review/review_map.csv \
    --labels JURY/labels.csv --gold ANN/gold.csv --sample ANN/sample.csv --out OUT/jury/verdicts.csv
```

The resulting `verdicts.csv` feeds [label assignment](../../../../analysis/labels/assemble_labels.py).
Rejected candidates still have to pass the squash and control checks.

</details>
