# Code for the commit study

These programs collect Java commits, identify AI attribution, measure
changes and analyse matched pairs. To repeat the study, use the supplied
pairs and the separate companion dataset.

## Where to start

- To check an AI attribution, start with the [examples and decision rules](ai_detection/DETECTOR.md) or look up a [specific pattern](ai_detection/PATTERNS.md).
- To find a measurement and the function that computes it, open the [metric dictionary](dataset_pipeline/code/metrics/METRIC_IMPLEMENTATION.md).
- To follow a project from Git history to the result tables, start with the [collection overview](EXECUTION_FLOW.md).
- To recalculate a published result, use the commands below.

## Setup

Open a Bash terminal in this directory (`code`). The study used Python 3.10.19
and the library versions in [requirements.txt](requirements.txt).

```bash
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
```

## Try the code locally

These commands need only the installed libraries. The detector treats the first
message as a product mention (`0`) and the second as a candidate for review (`-1`).
The settings give the matching balance limit and bootstrap count.

```bash
python - <<'PY'
from ai_detection.code import detect_ai_attribution
from analysis import settings

for message in ("Add support for the OpenAI API", "Generated with ChatGPT"):
    print(detect_ai_attribution(message).state, message)

config = settings.load()
print(settings.get(config, "matching.acceptance.max_asmd"))
print(settings.get(config, "inference.bootstrap_iterations"))
PY
```

Use `--help` to list each program's inputs, for example
`python dataset_pipeline/code/metrics/compute_metrics.py --help`.

## Recalculate a result

Set `DATA` to the directory containing `corpus.parquet` from the companion
dataset. This command recalculates the metric differences using the supplied
pairs. It prints `verified` for each of the two main designs and each of their
same-author variants.

```bash
DATA="$HOME/Downloads/java-commits"
python -m analysis.rq1.replay --data "$DATA"
```

The [analysis programs](analysis/) also train classifiers for AI attribution
(RQ2) and compare bug-inducing label rates (RQ3). The
[reproduction guide](../REPRODUCE.md) gives complete commands for all three
questions, including how to create new pairs.

## Where the data come from

| Directory | What it produces |
|---|---|
| [repo_collection](repo_collection/) | An inventory of GitHub repositories matching the Java and star filters |
| [ai_detection](ai_detection/) | Attribution evidence from commits and pull requests, plus review decisions for ambiguous cases |
| [selection](selection/) | The list of repositories that meet the study criteria |
| [github_collection](github_collection/) | Commit, pull request and issue records at each repository snapshot |
| [dataset_pipeline](dataset_pipeline/) | Commit measurements and links between bug fixes and earlier changes |
| [analysis](analysis/) | Final labels, developer identities, matched pairs and estimates for each research question |
| [configs](configs/) and [shared](shared/) | Study settings and utilities for repository snapshots and run records |

## Collect new data

For a new collection you will need Linux, Git 2.23 or later, a private GitHub token file, human
annotations and an Ollama server for candidate review. Tracing fixes also
requires srcML 1.1.0 and an external pySZZ v2 checkout with the
[study patch](dataset_pipeline/code/SZZ/pyszz_v2.patch).

Record the snapshot and Git refs used to measure history. Keep credentials,
raw messages, names and email addresses private. Public commit hashes can
still be linked to individuals.

## Licence

The [MIT licence](LICENSE) covers the study code and documentation.
The patch to pySZZ is distributed under GPL-3.0. Obtain pySZZ separately.
