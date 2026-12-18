"""Read the requested columns one repository at a time.

Drop rows missing every metric before projecting columns. A cache marked
metric_rows_prefiltered has already passed this step.
"""

from __future__ import annotations

from pathlib import Path
from typing import Iterator

import pandas as pd
import pyarrow.parquet as pq

from analysis.outcome_metrics import metric_columns

PREFILTER_KEY = "metric_rows_prefiltered"


def iter_repos(cache: Path, columns: list[str], *, drop_all_nan: bool = True,
               only: set[str] | None = None) -> Iterator[tuple[str, pd.DataFrame]]:
    pf = pq.ParquetFile(cache)
    names = pf.schema_arrow.names
    if (pf.schema_arrow.metadata or {}).get(PREFILTER_KEY.encode()) == b"1":
        drop_all_nan = False
    need = list(dict.fromkeys(["project", *columns]))
    missing = [c for c in need if c not in names]
    if missing:
        raise KeyError(f"columns not in cache: {missing}")
    current, parts = None, []
    for i in range(pf.num_row_groups):
        head = pf.read_row_group(i, columns=["project"]).column("project")
        projects = set(head.unique().to_pylist())
        if only is not None and not (projects & only):
            continue
        df = pf.read_row_group(i).to_pandas() if drop_all_nan else pf.read_row_group(i, columns=need).to_pandas()
        if drop_all_nan:
            metric_cols = metric_columns(df.columns)
            df = df.loc[~df[metric_cols].isna().all(axis=1), need]
        for project, g in df.groupby("project", sort=False):
            if only is not None and project not in only:
                continue
            if project != current:
                if current is not None:
                    yield current, pd.concat(parts, ignore_index=True)
                current, parts = project, []
            parts.append(g.reset_index(drop=True))
    if current is not None:
        yield current, pd.concat(parts, ignore_index=True)
