"""The analysis settings (`configs/analysis.yaml`): load them and refuse to run on a value that is not set."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

PACKAGE = Path(__file__).resolve().parents[1]
DEFAULT = PACKAGE / "configs" / "analysis.yaml"


class NotSet(SystemExit):
    """A setting that a step needs is still null."""


def load(path: Path | None = None) -> dict:
    return yaml.safe_load((path or DEFAULT).read_text()) or {}


def get(settings: dict, key: str) -> Any:
    """The value at a dotted key, e.g. "matching.acceptance.max_asmd"; stops when it is missing or null."""
    node: Any = settings
    for part in key.split("."):
        if not isinstance(node, dict) or part not in node:
            raise NotSet(f"setting {key!r} is missing")
        node = node[part]
    if node is None:
        raise NotSet(f"setting {key!r} is not set yet (null in the analysis settings)")
    return node
