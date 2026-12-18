# From GitHub repositories to matched commits

This guide explains how we collected and analysed Java changes. Start here
to build a **new corpus**. To recalculate results from the companion dataset,
use the [reproduction commands](../REPRODUCE.md). Those analyses start with
the measurements and pairs already collected.

## How the study fits together

We first identify projects with evidence of AI use. We then measure the
individual commits in those projects and compare changes made under similar
conditions. The steps below use one saved Git revision per repository.

| Step | What happens | What the next step receives |
|---|---|---|
| 1. Find repositories | Search GitHub for Java projects with at least 100 stars, excluding forks. | An inventory of repositories |
| 2. Find attribution signals | Scan commit messages and identities, then look for qualifying pull requests (PRs). | Saved revisions and projects that meet or could reach the attribution threshold |
| 3. Check project rules | Review local instructions for crediting AI tools and repeat the scan with any declared signatures. | Updated evidence and dates when attribution was restricted |
| 4. Collect GitHub records | Link commits to merged PRs, issues and developer accounts. Inspect changes combined by squash merges. | PR evidence and the underlying commits for each squash |
| 5. Select projects | Check history size and overlap. Select projects with at least 50 high-confidence attributions. | The first list of projects to process |
| 6. Measure commits | Run the per-repository pipeline described below. | A table of Java changes, metrics and defect labels for each project |
| 7. Review candidates | Resolve ambiguous evidence. Process any additional projects that now qualify. | Final project list and reviewed attribution decisions |
| 8. Build the corpus | Assign groups, resolve developer identities, join measurements, select matching rules and screen controls. | Commit records and exclusions for the three analyses |

## Inside the per-repository pipeline

Step 6 calls [run_pipeline.py](dataset_pipeline/code/run_pipeline.py).
Its own step numbers appear in the logs. The numbers describe dependencies.
Some work runs in parallel.

| Pipeline step | What it does |
|---|---|
| 0–0d | Check out the saved revision, record reverts and extract authors, co-authors and repository aliases. |
| 1a and 1b | Search for possible fixes and list Java commits in parallel. The commit list also lets metric calculation begin. |
| 1c | Check which issues, PRs and commit messages support each proposed fix. |
| 2 | Run R-SZZ to trace fixes to earlier changes that may have introduced a bug. |
| 3–3c | Attach labels to the commit list and check the provisional attribution flags against a fresh scan of the same revision. |
| 4 | Join the 451 metrics to the commit rows by Git hash. One worker follows repository history while other workers measure individual changes. |

The pipeline writes `metrics/results/dataset_with_metrics.csv` for each
repository. A `SUCCESS` marker means the output passed validation. Attribution
is still provisional here. Step 8 combines the detector, PR records and
review decisions before a commit can enter either comparison group.

## How the analyses use the corpus

All three questions compare AI-attributed commits with controls from the
same repository. A control has no observed AI attribution.

- **RQ1** compares size and diffusion within a 14-day window. For the other metrics it also matches change size. Both comparisons are repeated for the same developer.
- **RQ2** keeps one pair per distinct time-matched control and evaluates prediction with and without author overlap.
- **RQ3** removes commits outside the scope of R-SZZ, matches again and compares bug-inducing label rates.

## Running a new collection

The commands below are templates. Repository instructions, candidate
attributions and flagged controls need review between commands. Keep raw
records and individual judgements in a private workspace.

### Environment and paths

Use Bash in `replication_package/code` on Linux with Git 2.23 or later,
Python 3.10.19, srcML 1.1.0 and an Ollama server for candidate review.
In an isolated Python environment install the dependencies with
`python -m pip install -r requirements.txt`. Keep private GitHub credentials
in a YAML file with a top-level `tokens` list. The GitHub and pull request
collection steps reject filenames containing a term in `GITHUB_TOKEN_POOL_DENY`.

Replace `D` with the inclusive observation end (`YYYY-MM-DD`), `TOKENS` with the token
file, `OUT` with a fresh workspace outside the packages and `PYSZZ` with the patched
[pySZZ directory](dataset_pipeline/code/SZZ/README.md). Replace other uppercase names
with the inputs described at each step. Create parent directories as needed.
Check each stage's status before continuing. Where a stage writes a provenance
manifest, run `python shared/provenance.py validate MANIFEST` with the manifest
path to verify the recorded files.

## 1. Find repositories

Use one inventory throughout the collection. [collect_repos.py](repo_collection/code/collect_repos.py)
splits the search into star ranges, retries incomplete queries and checks
that repository IDs are unique. Check `validation_summary.json` before continuing.

```bash
python repo_collection/code/collect_repos.py --tokens-file TOKENS --run-dir OUT/census
```

## 2. Find attribution signals

Skip blocklisted repositories and those last pushed before 2022.
The first successful scan records the default-branch revision (`frozen_head_sha`) for subsequent collection.
The first pass defers repositories above 2,000,000 KB. Run the second pass in a separate
directory if needed, then combine the summaries and details. Resolve any remaining failures
before using the counts.

```bash
python ai_detection/code/run_detection.py --repo-csv OUT/census/repositories.csv \
    --run-id detection_D --mode final --observation-end D --results-dir OUT/detection_first
python ai_detection/code/run_detection.py --repo-csv OUT/census/repositories.csv \
    --run-id detection_D_large --mode final --observation-end D --results-dir OUT/detection_large \
    --large-retry-only --workers 1 --clone-timeout 3600
python ai_detection/code/merge_detection_passes.py --passes OUT/detection_first OUT/detection_large --out OUT/detection
python ai_detection/code/export_frozen_heads.py --summary OUT/detection/summary.csv --output OUT/frozen_heads.csv
python ai_detection/code/pr_channel_census.py --repos OUT/frozen_heads.csv --observation-end D \
    --token-file TOKENS --work-dir OUT/work --out-dir OUT/pr_channel_census
python selection/select_repositories.py candidates --detection-dir OUT/detection \
    --census-channel OUT/pr_channel_census/pr_channel_census.parquet --out OUT/candidates.csv
```

The detector records high-confidence attribution (HCA) and ambiguous
candidates for review (CA). A qualifying pull request (PR) can establish
attribution independently. Count the union of HCA and PR evidence once per
commit. `candidates.csv` marks projects with at least 50 such commits (wave 1)
and those that could reach 50 through candidate review (borderline).
`candidate_heads.csv` lists both groups and their Git revisions.

## 3. Check project rules

Some repositories prohibit AI signatures, disable them, require an alternative
trailer or ask for a specific pull request (PR) label. Review each detected
instruction in `config_events_to_classify.csv`. Save the reviewed file as
`CLASSIFIED.csv`. Fill in `class` for each row, use `redirect_tokens` for
alternative attribution trailers and `pro_labels` for project-specific PR
labels. Separate multiple values with a semicolon. Keep dates for prohibitions
and disabled attribution to restrict later matching.

```bash
python ai_detection/code/config_scan.py --repos OUT/candidate_heads.csv --work-dir OUT/work --out-dir OUT/config
# Save the reviewed class column in CLASSIFIED.csv before continuing.
python ai_detection/code/build_declarations.py --events CLASSIFIED.csv --out-dir OUT/declarations
```

Repeat the detection passes at the recorded snapshots, adding `--frozen-heads OUT/frozen_heads.csv`
and `--declared-trailers OUT/declarations/declared_trailers.json`. Use new run IDs and output
directories. Call the combined detection directory `OUT/detection_declared`. If processing
only affected repositories, retain the unaffected rows and details in the combined directory.
Rerun the census PR channel with `--repo-labels OUT/declarations/pr_labels.json` in a fresh
directory. Repeat `candidates` with both updated inputs. Use the resulting `candidates.csv` and
`candidate_heads.csv` in subsequent commands, keeping the initial versions separately.

## 4. Collect GitHub records

Collect records for both groups of projects. The full PR associations let us
check which commits came from the PR author and inspect the original changes
inside each multi-commit squash.

```bash
python github_collection/code/collect.py --repos OUT/candidate_heads.csv --observation-end D --token-file TOKENS \
    --work-dir OUT/work --out-dir OUT/github --repo-labels OUT/declarations/pr_labels.json
python ai_detection/code/pr_channel.py --github-dir OUT/github/repos --out OUT/attribution/pr_channel.parquet \
    --repo-labels OUT/declarations/pr_labels.json
python ai_detection/code/squash_classes.py --github-dir OUT/github/repos --out OUT/attribution/squash_classes.parquet \
    --repo-labels OUT/declarations/pr_labels.json --declared-trailers OUT/declarations/declared_trailers.json
```

## 5. Select projects

```bash
python selection/select_repositories.py describe --candidates OUT/candidates.csv --github-dir OUT/github/repos \
    --detection-dir OUT/detection_declared --pr-channel OUT/attribution/pr_channel.parquet \
    --config-events CLASSIFIED.csv --out-dir OUT/selection_tables
```

Review the size and shared-history tables before applying the
[selection settings](configs/selection.yaml). The study excluded projects
above 50,000 Java commits. When two histories overlapped by at least 90%
in each direction, we retained the project with more stars. The named
exclusions in the settings refer to the study inventory. For new projects,
record decisions from the new tables before running `select`.

```bash
python selection/select_repositories.py select --candidates OUT/candidates.csv --tables-dir OUT/selection_tables \
    --config configs/selection.yaml --out-dir OUT/selection
```

The `describe` step writes a diagnostic ladder before repository exclusions. For the paper figure use
`python -m selection.figure_ladder --data .. --out ../../results_check/threshold_ladder.csv` with the archived inventory.
This removes oversized and near-duplicate repositories before counting HCA signals at each threshold.

## 6. Measure commits

Use the repository list from step 5. The program checks the inputs, end
date and tools before processing repositories in sequence.

```bash
python dataset_pipeline/code/run_pipeline.py --repos-file OUT/selection/processing_repos.txt --end-date D \
    --results-dir OUT/results --repos-dir OUT/repos --frozen-heads OUT/frozen_heads.csv --github-stage-dir OUT/github \
    --ai-details-dir OUT/detection_declared/details --declared-trailers-file OUT/declarations/declared_trailers.json \
    --token-file TOKENS --pyszz-dir PYSZZ --szz-workers 24 --metrics-workers 16
```

The study used 24 SZZ workers and 16 metrics workers. Record the local
and remote Git refs available to the history walk. On restart, the pipeline
skips completed repositories and moves partial runs to `OUT/results/failed_attempts/`.

For one project, replace the four batch inputs (`--repos-file`, `--results-dir`,
`--frozen-heads` and `--github-stage-dir`) with `--owner OWNER --repo REPO`,
`--output-dir OUT/results/OWNER_REPO`, `--frozen-head SHA` and
`--github-dir OUT/github/repos/OWNER__REPO`.

## 7. Review candidates and complete the project list

Review eligible candidate commits from both initial and borderline
repositories. Omit unrecognised signatures and commits already attributed
through a PR. Two language models assess the evidence independently.
Accept a joint positive (`TP`) or negative (`FP`) decision. Refer other
cases to human review. The [annotation guide](ai_detection/code/validation/annotation/README.md)
explains how to create the human reference. The [jury guide](ai_detection/code/validation/jury/README.md)
covers model selection, evaluation and the final verdicts.

For repository selection, prepare `JUDGED.csv` with one row per eligible CA commit
(`full_name`, `commit_hash`, `judged_ai`). Encode `judged_ai` as numeric 1 for a TP and 0
otherwise. Omit PR-text and inner-commit items. Keep these items in the full verdicts file
for the squash checks in step 8.

```bash
python selection/select_repositories.py select --candidates OUT/candidates.csv --tables-dir OUT/selection_tables \
    --config configs/selection.yaml --ca-judged JUDGED.csv --out-dir OUT/final_selection
```

Repeat step 6 with `--repos-file OUT/final_selection/processing_repos.txt`.
Keep the same snapshots and results directory. The pipeline skips completed
projects and processes the new ones. Step 8 reads the final project list
in `OUT/final_selection/processing.csv` and the outputs under `OUT/results`.

## 8. Build the corpus and select pairs

### Assign labels and join the measurements

Use the final list from step 7 and the [analysis settings](configs/analysis.yaml).
Prepare `COMMITS` as a CSV with one row per commit from the per-repository
tables, identified by `full_name` and `commit_hash`. Check each repository
for missing GitHub and identity records before combining the tables.

```bash
python analysis/labels/assemble_labels.py --commits COMMITS --details-dir OUT/detection_declared/details \
    --pr-channel OUT/attribution/pr_channel.parquet --squash OUT/attribution/squash_classes.parquet \
    --verdicts OUT/jury/verdicts.csv --out OUT/analysis/labels.parquet
python -m analysis.identity.persons --results OUT/results --github-dir OUT/github/repos --repos OUT/final_selection/processing.csv \
    --labels OUT/analysis/labels.parquet --out OUT/analysis/persons.parquet
python -m analysis.exclusions no-github-row --commits COMMITS --github-dir OUT/github/repos \
    --out OUT/analysis/exclusions/no_github_row.csv
python -m analysis.exclusions no-identity --commits COMMITS --persons OUT/analysis/persons.parquet \
    --out OUT/analysis/exclusions/no_identity.csv
python -m analysis.corpus.build --results OUT/results --repos OUT/final_selection/processing.csv --labels OUT/analysis/labels.parquet \
    --persons OUT/analysis/persons.parquet --out OUT/analysis/corpus.parquet \
    --exclude-commits OUT/analysis/exclusions/no_github_row.csv OUT/analysis/exclusions/no_identity.csv
```

### Choose the matching rules

Group correlated metrics for reporting and remove periods when projects
restricted attribution. Compare candidate designs using retention and balance.
In `configs/analysis.yaml`, check the Churn transformation and the selected
designs against the outputs of `scale` and `shortlist` before screening.

```bash
python -m analysis.metric_groups --corpus OUT/analysis/corpus.parquet --out OUT/analysis/metric_group_table.csv
python -m analysis.exclusions contamination --corpus OUT/analysis/corpus.parquet --regimes OUT/declarations/regimes.csv \
    --out OUT/analysis/exclusions/contamination.csv
python -m analysis.matching.selection scale --cache OUT/analysis/corpus.parquet
python -m analysis.matching.diagnostics --cache OUT/analysis/corpus.parquet --out OUT/analysis/diagnostics \
    --exclusions OUT/analysis/exclusions/contamination.csv
python -m analysis.matching.selection shortlist --diagnostics OUT/analysis/diagnostics --out OUT/analysis/selection
```

### Screen matched controls

Check for missed attribution in the preliminary pairs. The first
matching pass uses the contamination list. Save the pairs separately from the final results.
`RQ1_PAIRS` below stands for this preliminary output directory.

```bash
python -m analysis.rq1.run --corpus OUT/analysis/corpus.parquet --out RQ1_PAIRS \
    --exclusions OUT/analysis/exclusions/contamination.csv \
    --designs P0_W14_OPT3 P1_W14_Dsum_C0p2_Slog_OPT3
```

```bash
python -m analysis.screening controls --rq1 RQ1_PAIRS --runs P0_W14_OPT3 P1_W14_Dsum_C0p2_Slog_OPT3 --out controls.csv
python -m analysis.screening sample --controls controls.csv --out stage1.csv
python -m analysis.screening items --controls stage1.csv --frozen-heads OUT/frozen_heads.csv --work-dir OUT/work \
    --out round_01/items.csv
```

Review `round_01/items.csv` with the same two models and human reviewers
as in step 7. Save `full_name`, `commit_hash` and `final_label` in
`round_01/control_verdicts.csv`. The next command identifies the controls
that need further review.

```bash
python -m analysis.screening expand --controls controls.csv --verdicts round_*/control_verdicts.csv \
    --out stage2.csv
```

For each additional round, use `stage2.csv` as the input to `items` and
save the verdicts in a new round directory. Include all control verdicts
alongside the candidate verdicts in `assemble_labels.py --verdicts`.
Rebuild the corpus, rerun the two designs and refresh `controls.csv`.
Repeat `expand` until there are no new controls to review. Keep `stage1.csv`
unchanged. The estimator uses that initial sample for the missed-attribution
rate and the latest `controls.csv` for coverage in affected repositories.

```bash
python -m analysis.screening estimate --sample stage1.csv --controls controls.csv \
    --verdicts round_*/control_verdicts.csv --out screening_estimate.json
python -m analysis.screening restrict --labels OUT/analysis/labels.parquet --verdicts round_*/control_verdicts.csv \
    --out OUT/analysis/exclusions/unscreened_controls.csv
```

The sampling frame for screening uses a control effective sample size
threshold of 10. Final matching requires 25.
The first stage draws controls by repository, with a minimum of five where available.
A positive (TP) or unresolved (UNCLEAR) verdict triggers review of the remaining matched controls in that
repository. Remove TP and UNCLEAR controls and rematch with the same designs.
Use `restrict` to keep only controls cleared of attribution (FP) in affected repositories.

## Run the three analyses

Use the updated corpus and both matching exclusions. RQ2 reads the time-matched
pairs from RQ1. For RQ3, `outcomes` creates an additional exclusion list
for changes with no added Java lines or changes above the processing limits.
The second call to `analysis.rq1.run` creates new pairs for RQ3.

```bash
python -m analysis.rq1.run --corpus OUT/analysis/corpus.parquet --out OUT/analysis/rq1 --exclusions OUT/analysis/exclusions/contamination.csv \
    OUT/analysis/exclusions/unscreened_controls.csv \
    --metric-groups OUT/analysis/metric_group_table.csv
python -m analysis.rq2.run prepare --rq1 OUT/analysis/rq1 --corpus OUT/analysis/corpus.parquet --out OUT/analysis/rq2
python -m analysis.rq2.run fit --out OUT/analysis/rq2
python -m analysis.rq2.run summarize --out OUT/analysis/rq2
python -m analysis.rq3.outcomes --results OUT/results --repos OUT/final_selection/processing.csv \
    --out OUT/analysis/rq3_outcomes.parquet
python -m analysis.rq1.run --corpus OUT/analysis/corpus.parquet --out OUT/analysis/rq1_rematched \
    --exclusions OUT/analysis/rq3_outcomes_structural.csv OUT/analysis/exclusions/contamination.csv \
    OUT/analysis/exclusions/unscreened_controls.csv \
    --designs P0_W14_OPT3 P1_W14_Dsum_C0p2_Slog_OPT3 P1_W14_Dsum_C0p2_Slog_OPT3__same_author
python -m analysis.rq3.run --rq1-rematched OUT/analysis/rq1_rematched --outcomes OUT/analysis/rq3_outcomes.parquet \
    --corpus OUT/analysis/corpus.parquet --out OUT/analysis/rq3
```
