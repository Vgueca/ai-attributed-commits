#!/usr/bin/env python3
"""Strictly merge chunked pySZZ results and their validation sidecars."""

from __future__ import annotations

import argparse
import json
import os
from collections import Counter
from pathlib import Path


def _durable_replace(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        handle.write(content)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)
    directory_fd = os.open(str(path.parent), os.O_RDONLY)
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)


def _load_list(path: Path, description: str) -> list[dict]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, list) or not all(isinstance(row, dict) for row in payload):
        raise ValueError(f"{description} is not a list of objects: {path}")
    return payload


def _validate_rszz_diff_audit(rows: list[dict], chunk_id: int) -> None:
    """Require the per-fix diff basis emitted by the R-SZZ worker."""

    invalid = []
    for row in rows:
        failed = str(row.get("szz_status", "")).startswith("failed_")
        audit_values = (
            row.get("szz_fix_parent_count"),
            row.get("szz_impacted_file_groups"),
            row.get("szz_diff_basis"),
        )
        # A case can fail before its fix commit is inspectable.  Its explicit
        # error provenance is the audit record; completed cases must always
        # carry the normal merge-diff audit.
        if failed and all(value is None for value in audit_values):
            continue
        try:
            parents = int(row.get("szz_fix_parent_count"))
            impacted = int(row.get("szz_impacted_file_groups"))
        except (TypeError, ValueError):
            invalid.append(str(row.get("fix_commit_hash", "<missing>")))
            continue
        expected_basis = "first_parent" if parents > 1 else "native"
        if parents < 0 or impacted < 0 or row.get("szz_diff_basis") != expected_basis:
            invalid.append(str(row.get("fix_commit_hash", "<missing>")))
    if invalid:
        raise ValueError(
            f"invalid R-SZZ merge-diff audit for chunk {chunk_id}: "
            + ", ".join(invalid[:10])
        )


def _case_key(row: dict) -> tuple:
    """Identity for an SZZ case, including BFC provenance when available.

    Legacy R5 inputs had only repository/SHA.  Evidence mode may legitimately
    retain the same SHA with different chronological cutoffs, so collapsing on
    the old pair would silently lose cases.
    """
    case_ids = row.get("bfc_case_ids")
    if isinstance(case_ids, list):
        return (
            row.get("repo_name"), row.get("fix_commit_hash"),
            row.get("earliest_issue_date"), tuple(case_ids),
        )
    return (row.get("repo_name"), row.get("fix_commit_hash"))


def merge_outputs(out_dir: Path, tmp_dir: Path, chunk_count: int) -> list[dict]:
    merged: list[dict] = []
    for chunk_id in range(chunk_count):
        chunk_dir = out_dir / f"chunk_{chunk_id}"
        result_files = sorted(
            path
            for path in chunk_dir.glob("bic_*.json")
            if not path.name.endswith(".validation.json")
        )
        if len(result_files) != 1:
            raise ValueError(
                f"expected one SZZ result for chunk {chunk_id}, found {len(result_files)}"
            )

        result_path = result_files[0]
        validation_path = Path(f"{result_path}.validation.json")

        expected = _load_list(tmp_dir / f"chunk_{chunk_id}.json", "SZZ input chunk")
        actual = _load_list(result_path, "SZZ output chunk")

        # A validation sidecar is optional. The pySZZ driver of this package
        # does not write it, nor the `szz_status` and merge-diff audit fields.
        #
        # The main check applies in both cases: every chunk must have produced
        # exactly one result, and its case count must match its input. This
        # check stops a silent partial merge. When a sidecar exists, it adds
        # per-case failure provenance, and the checks below use it.
        if not validation_path.is_file():
            if len(actual) != len(expected):
                raise ValueError(
                    f"chunk {chunk_id}: {len(actual)} output cases for "
                    f"{len(expected)} input cases, and no validation sidecar to "
                    f"explain the difference. Refusing to merge."
                )
            merged.extend(actual)
            continue

        validation = json.loads(validation_path.read_text(encoding="utf-8"))
        if not isinstance(validation, dict):
            raise ValueError(f"invalid SZZ validation sidecar for chunk {chunk_id}")

        validation_errors = []
        allowed_validation_statuses = {"pass", "pass_with_case_failures"}
        if validation.get("status") not in allowed_validation_statuses:
            validation_errors.append(f"status={validation.get('status')!r}")
        if validation.get("input_cases") != len(expected):
            validation_errors.append(
                f"input_cases={validation.get('input_cases')!r}, expected={len(expected)}"
            )
        if validation.get("output_cases") != len(actual):
            validation_errors.append(
                f"output_cases={validation.get('output_cases')!r}, expected={len(actual)}"
            )
        failed_rows = [
            row for row in actual
            if str(row.get("szz_status", "")).startswith("failed_")
        ]
        reported_failures = validation.get("failures") or []
        if validation.get("failed_cases") != len(failed_rows):
            validation_errors.append(
                f"failed_cases={validation.get('failed_cases')!r}, "
                f"output_failed_cases={len(failed_rows)}"
            )
        if not isinstance(reported_failures, list) or len(reported_failures) != len(failed_rows):
            validation_errors.append("failure ledger does not match failed output cases")
        if validation.get("status") == "pass" and failed_rows:
            validation_errors.append("pass status contains failed cases")
        if validation.get("status") == "pass_with_case_failures" and not failed_rows:
            validation_errors.append("case-failure status contains no failed cases")
        for row in failed_rows:
            if (
                row.get("inducing_commit_hash")
                or not row.get("szz_error_type")
                or row.get("szz_error_message") is None
            ):
                validation_errors.append("failed case lacks clean error provenance")
                break
        if validation_errors:
            raise ValueError(
                f"SZZ validation failed for chunk {chunk_id}: " + "; ".join(validation_errors)
            )

        expected_keys = [_case_key(row) for row in expected]
        actual_keys = [_case_key(row) for row in actual]
        if actual_keys != expected_keys:
            raise ValueError(f"output keys/order differ for chunk {chunk_id}")
        _validate_rszz_diff_audit(actual, chunk_id)

        merged.extend(actual)
        print(f"[merge_szz_outputs] Merged {len(actual)} entries from chunk_{chunk_id}")

    return merged


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--tmp-dir", type=Path, required=True)
    parser.add_argument("--chunk-count", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    if args.chunk_count < 0:
        raise ValueError("chunk count cannot be negative")
    merged = merge_outputs(args.out_dir, args.tmp_dir, args.chunk_count)
    _durable_replace(args.output, json.dumps(merged))
    status_counts = Counter(str(row.get("szz_status")) for row in merged)
    merged_validation = {
        "status": "pass",
        "input_cases": len(merged),
        "output_cases": len(merged),
        "szz_status_counts": dict(sorted(status_counts.items())),
        "failed_cases": sum(
            count for status, count in status_counts.items()
            if status.startswith("failed_")
        ),
    }
    validation_output = Path(f"{args.output}.validation.json")
    _durable_replace(
        validation_output,
        json.dumps(merged_validation, indent=2, sort_keys=True) + "\n",
    )
    print(f"[merge_szz_outputs] Total merged: {len(merged)} entries -> {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
