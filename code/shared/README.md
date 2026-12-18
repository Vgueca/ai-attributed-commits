# Shared collection helpers

The collection programs use these helpers to read the same Git revision,
handle GitHub requests consistently and record the inputs to each stage.

| File | When it matters |
|---|---|
| [git_snapshot.py](git_snapshot.py) | A later stage needs the repository at the commit saved during collection. |
| [github_api_policy.py](github_api_policy.py) | A collector checks credentials or interprets a GitHub response. |
| [recollection_policy.py](recollection_policy.py) | A stage checks whether a repository in the inventory may be processed. |
| [provenance.py](provenance.py) | A stage records its inputs, settings and outputs in a manifest. |

To check a local run, start in `replication_package/code` and replace
`MANIFEST` with the path to the manifest written by that stage.

```bash
python shared/provenance.py validate MANIFEST
```

This checks output hashes and the input files that are still available.
