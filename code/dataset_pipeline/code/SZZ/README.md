# Tracing bug fixes to earlier commits

R-SZZ traces changed Java lines in a fix to earlier commits that may have
introduced the bug. We use pySZZ v2 from Rosa et al., "A comprehensive evaluation
of SZZ variants through a developer-informed oracle", with the study patch.
We use links to fixes supported by an eligible bug report, bug-labelled pull
request or qualifying commit message for the primary bug-inducing label.

To reconstruct the links, obtain pySZZ separately and pass the patched checkout
to the pipeline with `--pyszz-dir`. To analyse the existing links, use
`bug_inducing_labels.parquet` in the companion dataset.

## Get the patched pySZZ

Use [version 1 of the pySZZ authors' replication package](https://doi.org/10.6084/m9.figshare.19586500.v1).
The file `szz-oracle-replication-package.zip` (126,338,535 bytes) contains
`tools/pyszz_v2-master.zip`. The patch is distributed under the same GNU GPL
v3 licence as pySZZ.

Run in a separate working directory containing a copy of the [patch](pyszz_v2.patch).

```bash
curl -L -o szz-oracle-replication-package.zip https://ndownloader.figshare.com/files/38333798
md5sum szz-oracle-replication-package.zip        # be7466e1d2a50439a8f948b8165a6e04
unzip -j szz-oracle-replication-package.zip tools/pyszz_v2-master.zip
unzip -q pyszz_v2-master.zip && mv pyszz_v2-master pyszz_v2
cd pyszz_v2 && git apply ../pyszz_v2.patch
```

Use the versions in [the study requirements](../../../requirements.txt). The upstream pySZZ requirements pin older versions.

srcML 1.1.0 must be on the `PATH` (https://www.srcml.org), or given to the pipeline with `--srcml-home`.

## Configuration (`rszz_study.yml`)

* R-SZZ on Java files, with the issue-date filter for fixes that have a report date.
* Cap: a commit is over the cap when it changes more than 100 Java files or more than 10,000 lines in Java
  files (`cap_counts: java_files_and_lines`, `max_change_size: 100`, `max_change_lines: 10000`).
* `over_cap_policy: stop`: when the latest candidate is over the cap, the fix has no inducer; no older commit is
  blamed instead.
* `latest_tie_break: topological`: among candidates with the same date, the one that descends from the others,
  then the largest hash.

## Changes to pySZZ (`pyszz_v2.patch`)

The study configuration enables the options in this patch. Leaving them off
preserves the original method.

| File | Change |
|---|---|
| `szz/ag_szz.py` | the cap can count Java files and Java changed lines (`cap_counts`, `max_change_lines`) |
| `szz/ma_szz.py` | `over_cap_policy: stop` keeps over-cap commits as candidates and records them, instead of re-blaming past them |
| `szz/r_szz.py` | deterministic tie-break on the latest candidate; under "stop", no inducer when the latest candidate is over the cap; the candidate set is kept |
| `main.py` | forwards these options for `szz_name: r`; writes, per fix, `candidates` [[hash, committed time]], `over_cap_met`, `reason` (`latest`, `over_cap`, `no_candidate`), `fix_commit_time` and `issue_date_filter_applied`; records errors in `szz_error`; a fix without a report date is run without the issue-date filter |

The other changes do not change any label:

| File | Change |
|---|---|
| `requirements.txt`, `szz/pd_szz.py`, `szz/common/revert_commits.py`, `szz/core/abstract_szz.py` | PyDriller 2.0 API (`Repository`, `Git`, `modified_files`) instead of 1.15 |
| `options.py` | the temporary folder can be set with `PYSZZ_TEMP_WORKING_DIR` (default `_szztemp`, as upstream) |
| `szz/core/abstract_szz.py` | caches: the content of a file at a commit (`git show`), and the comment ranges of a file version, which were computed again for every blamed line |
| `szz/core/comment_parser.py` | srcML runs with a 300 s limit; a file over the limit is parsed once more with the type annotations right before array brackets (`byte @Nullable []`) blanked, because srcML 1.1.0 does not end on that syntax. Blanking keeps every line and column, so the comment ranges are those of the original file. A file still over the limit is logged and gets no comment ranges, as any srcML failure upstream |

## Inputs and outputs

[fix_ladder.py](../fix_evidence/fix_ladder.py) supplies the repository name
(`repo_name`), fix hash (`fix_commit_hash`), evidence flags and, where available,
the earliest issue date (`earliest_issue_date`). The pipeline saves these
inputs and the configuration under `SZZ/input/` for each repository.

The pipeline splits the fix list into chunks, runs them in parallel and
merges them into `SZZ/out/bic_rszz_merged.json`. Each row gives the fix and
the earlier commit identified by R-SZZ (`inducing_commit_hash`), if any.
