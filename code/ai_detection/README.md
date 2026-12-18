# How we identify AI-attributed commits

We look for explicit credit to an AI tool in Git records and pull requests
(PRs). A developer might credit a tool in a co-author line, for example.
A commit without such evidence may still contain AI-assisted work.

This directory covers how we find the evidence and decide which commits
to review. The [detection rules](DETECTOR.md) explain each decision with
examples. The [pattern catalogue](PATTERNS.md) lists the exact accounts,
addresses, names, message patterns and PR markers used by the code.

## What happens to a commit?

1. **Scan Git metadata.** Read the author, committer, message and attribution lines at the end of the message. An approved match gives high-confidence attribution (HCA). Ambiguous evidence alone gives candidate attribution (CA).
2. **Check the pull request.** A qualifying merged PR can establish attribution independently. A change by another contributor in that PR does not automatically inherit the label.
3. **Review ambiguous cases.** For a candidate still lacking high-confidence evidence, two models assess the message and metadata. A person reviews disagreements and uncertain decisions. The [validation guide](code/validation/README.md) explains how we tested the two models.
4. **Check the scope of attribution.** Set aside unknown signatures. For a squash merge combining several changes, check whether the evidence covers the combined change.
5. **Check possible controls.** Look for missed attribution in a sample of matched controls and expand the review in affected repositories before matching again.

## What the initial scan covers

[run_detection.py](code/run_detection.py) reads a GitHub repository inventory.
The study searched for Java repositories with at least 100 stars, excluding
forks. The first successful scan saves the default-branch revision as
`frozen_head_sha`. Subsequent scans use the saved revisions.

| Status in `summary.csv` | How the scan handles it |
|---|---|
| `skipped_blocklisted` | Exclude projects on the safety blocklist. |
| `skipped_inactive_pre2022` | Exclude projects last pushed before January 2022. |
| `skipped_large` | Defer projects above 2,000,000 KB to a separate `--large-retry-only` pass. Both passes retain the full history. |
| `skipped_too_many_commits` | Optional scan cap. The study applied its 50,000-commit limit later, during repository selection. |

Git selects non-merge changes touching `*.java` with `--full-history`
and `--since=2022-01-01`, using committer time for that cutoff. The scan
skips empty messages and unparseable dates. Among the returned changes, it
counts author dates from 1 January 2022 through the observation end and
checks attribution from 21 June 2022 onward. The per-project details contain
HCA, CA and unknown signatures. Ordinary commits without a signal are absent.

Check clone failures and timeouts before [combining passes](code/merge_detection_passes.py).
A completed scan may find zero Java changes.

## How repository instructions affect detection

[config_scan.py](code/config_scan.py) finds possible instructions in the
repository. Reviewers classify them before [build_declarations.py](code/build_declarations.py)
creates the following inputs.

| Instruction | Effect |
|---|---|
| `REDIRECT` | Add the specified alternative trailer to `declared_trailers.json`. Its value must still name a recognised agent or model. |
| `PRO` | Add a declared PR label to `pr_labels.json` when the project specifies one. |
| `BAN` or `OFF` | Record when the project prohibited attribution or disabled it in `regimes.csv`. Matching excludes both groups from that date. |
| `PARTIAL`, `CONFIG-ONLY` or `NOISE` | These instructions alone do not assign an attribution label. |

Repeat the scan and PR search at the saved revisions with the reviewed
declarations. A configuration file by itself cannot establish that a
particular commit used AI.

## How to read the final groups

For repository selection, count the union of `ai_state == 1` and
`pr_channel_ai` once per repository and commit hash. The initial PR search
is refined later using the full GitHub associations.

For the actual comparisons, use `arm` in the companion dataset's
`corpus.parquet`. [Label assignment](../analysis/labels/assemble_labels.py)
records the first applicable source in `ai_source`, in order of precedence.

| Source | Meaning |
|---|---|
| `hca` | The commit metadata met an approved rule. |
| `pr_channel` | The associated PR and the commit author met the PR rules. |
| `ca_confirmed` | Review confirmed a candidate attribution. |

A commit can have a source and still be excluded by the squash checks.
`arm = ai` and `arm = control` identify the comparison groups.
`arm = excluded` belongs to neither. The additional [matching exclusions](../../matching/exclusions/)
apply before pairs are formed.
