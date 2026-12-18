#!/usr/bin/env python3
"""Join commits with observed fix and bug-inducing labels.
In the study, the evidence ladder selects the primary fixes from the wider SZZ input.
"""

import json
import argparse
import sys
import pandas as pd
from pathlib import Path
from typing import List, Dict, Set
from datetime import datetime


def load_json_file(file_path: str) -> List[Dict]:
    """Load JSON file and return its contents."""
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        print(f"Error: File not found: {file_path}", file=sys.stderr)
        sys.exit(1)
    except json.JSONDecodeError as e:
        print(f"Error: Invalid JSON in {file_path}: {e}", file=sys.stderr)
        sys.exit(1)


def load_csv_file(file_path: str) -> pd.DataFrame:
    """Load CSV file and return DataFrame."""
    try:
        df = pd.read_csv(file_path)
        return df
    except FileNotFoundError:
        print(f"Error: File not found: {file_path}", file=sys.stderr)
        sys.exit(1)
    except pd.errors.EmptyDataError:
        print(f"Error: CSV file is empty: {file_path}", file=sys.stderr)
        sys.exit(1)


def extract_fixing_commit_hashes(fixing_commits_json: List[Dict]) -> Set[str]:
    """
    Extract fixing commit hashes from fixing commits JSON.

    Args:
        fixing_commits_json: List of fixing commit dictionaries

    Returns:
        Set of fixing commit hashes
    """
    fixing_hashes = set()
    for commit in fixing_commits_json:
        fix_hash = commit.get('fix_commit_hash')
        if fix_hash:
            fixing_hashes.add(fix_hash)
    return fixing_hashes


# --- Evidence provenance -----------------------------------------------------
# The collector records how each report was linked to its commit. These columns
# keep that record next to the `fix` label: a link that GitHub asserts, or a
# regex over `git log`. They do not change `fix`.

EVIDENCE_COLUMNS = (
    'fix_source_kind',        # issue | pr_native | unknown
    'fix_keyword_tier',       # strict | broad
    'fix_link_evidence',      # native_closing | timeline | retrieval | self_referential
    'fix_discovery_source',   # collector `source`: pr | timeline_commit | github_search | git_log
    'fix_native_closing_link',  # True when GitHub's closing reference confirms it
    'fix_issue_number',
)


def extract_fixing_commit_evidence(fixing_commits_json: List[Dict]) -> Dict[str, Dict]:
    """Map fixing commit hash -> evidence provenance recorded by the collector.

    When one commit closes several reports, the strongest link wins, so a commit
    is never downgraded by a weaker duplicate record.
    """
    link_rank = {
        'native_closing': 4,
        'timeline': 3,
        'retrieval': 2,
        'self_referential': 1,
    }
    evidence: Dict[str, Dict] = {}
    for commit in fixing_commits_json:
        fix_hash = commit.get('fix_commit_hash')
        if not fix_hash:
            continue
        candidate = {
            'fix_source_kind': commit.get('source_kind'),
            'fix_keyword_tier': commit.get('keyword_tier'),
            'fix_link_evidence': commit.get('link_evidence'),
            'fix_discovery_source': commit.get('discovery_source') or commit.get('source'),
            'fix_native_closing_link': commit.get('native_closing_link'),
            'fix_issue_number': commit.get('issue_number'),
        }
        existing = evidence.get(fix_hash)
        if existing is None:
            evidence[fix_hash] = candidate
            continue
        if link_rank.get(candidate['fix_link_evidence'], 0) > link_rank.get(existing['fix_link_evidence'], 0):
            evidence[fix_hash] = candidate
    return evidence


def extract_bug_inducing_hashes(szz_output_json: List[Dict]) -> Set[str]:
    """
    Extract bug-inducing commit hashes from SZZ output.

    Args:
        szz_output_json: List of SZZ result dictionaries

    Returns:
        Set of bug-inducing commit hashes
    """
    bug_inducing_hashes = set()
    for entry in szz_output_json:
        inducing = entry.get('inducing_commit_hash', [])

        # Handle both list and single string formats
        if isinstance(inducing, list):
            bug_inducing_hashes.update(inducing)
        elif isinstance(inducing, str) and inducing:
            bug_inducing_hashes.add(inducing)

    return bug_inducing_hashes


# --- `fix` evidence ladder -------------------------------------------------------
# With the ladder (fix_evidence/fix_ladder.py), SZZ runs on a pool of candidate fixes and `fix` is the
# primary set A1 or B or C. `buggy` is then the set of inducers of the primary fixes only; the SZZ output
# keeps every fix of the pool with its candidates, so another set can be derived without reprocessing.

LADDER_COLUMNS = {
    'a1': 'fix_a1', 'a2': 'fix_a2', 'b': 'fix_b', 'c': 'fix_c', 'c_subject': 'fix_c_subject', 'd': 'fix_d',
    'cites_issue': 'fix_cites_issue', 'step1a': 'fix_step1a', 'excluded': 'fix_excluded',
    'report_date': 'fix_report_date', 'step1a_link_evidence': 'fix_step1a_link_evidence',
    'step1a_source_kind': 'fix_step1a_source_kind',
}


def extract_bug_inducing_hashes_for(szz_output_json: List[Dict], fixes: Set[str]) -> Set[str]:
    """Inducers of the SZZ rows whose fix is in ``fixes``."""
    return extract_bug_inducing_hashes([e for e in szz_output_json if e.get('fix_commit_hash') in fixes])


def create_complete_dataset(
    all_commits_csv: str,
    fixing_commits_json: str,
    szz_output_json: str,
    output_csv: str,
    fix_evidence: str = None,
) -> pd.DataFrame:
    """
    Create complete dataset with buggy/clean/fix labels.

    Args:
        all_commits_csv: Path to all_commits.csv from extract_all_commits.py
        fixing_commits_json: Path to fixing commits JSON (filtered by extensions)
        szz_output_json: Path to SZZ output JSON
        output_csv: Path to output CSV file

    Returns:
        DataFrame with complete dataset
    """
    print("="*60)
    print("CREATING COMPLETE JIT-SDP DATASET")
    print("="*60)

    # Load all commits
    print(f"\n[1/3] Loading all commits from: {all_commits_csv}")
    all_commits_df = load_csv_file(all_commits_csv)
    print(f"  ✓ Loaded {len(all_commits_df)} commits")

    # Verify required columns
    if 'commit_hash' not in all_commits_df.columns:
        print("Error: all_commits.csv must have 'commit_hash' column", file=sys.stderr)
        sys.exit(1)

    # Load fixing commits
    print(f"\n[2/3] Loading fixing commits from: {fixing_commits_json}")
    fixing_commits = load_json_file(fixing_commits_json)
    ladder = None
    if fix_evidence:
        ladder = pd.read_parquet(fix_evidence)
        fixing_hashes = set(ladder.loc[ladder['primary'].astype(bool), 'commit_hash'])
        print(f"  ✓ Found {len(fixing_hashes)} primary fixes (A1, B or C) in a pool of "
              f"{len(extract_fixing_commit_hashes(fixing_commits))}")
    else:
        fixing_hashes = extract_fixing_commit_hashes(fixing_commits)
        print(f"  ✓ Found {len(fixing_hashes)} fixing commits")

    # Load SZZ output
    print(f"\n[3/3] Loading SZZ results from: {szz_output_json}")
    szz_output = load_json_file(szz_output_json)
    if ladder is not None:
        bug_inducing_hashes = extract_bug_inducing_hashes_for(szz_output, fixing_hashes)
    else:
        bug_inducing_hashes = extract_bug_inducing_hashes(szz_output)
    print(f"  ✓ Found {len(bug_inducing_hashes)} bug-inducing commits")

    # Validate: Check for lost commits (critical)
    print("\n" + "="*60)
    print("VALIDATING COMMIT CONSISTENCY")
    print("="*60)
    
    all_commits_set = set(all_commits_df['commit_hash'].values)
    
    # Check fixing commits
    lost_fixing = fixing_hashes - all_commits_set
    if lost_fixing:
        print(f"\n\033[91m⚠ CRITICAL: {len(lost_fixing)} fixing commits are NOT in all_commits.csv\033[0m")
        print(f"  These commits will be LOST from the dataset!")
        print(f"  First 10 lost fixing commits:")
        for i, commit_hash in enumerate(list(lost_fixing)[:10], 1):
            print(f"    {i}. {commit_hash}")
        if len(lost_fixing) > 10:
            print(f"    ... and {len(lost_fixing) - 10} more")
        print(f"\n  Possible causes:")
        print(f"    - Inconsistent file extension filters between steps 1a and 1b")
        print(f"    - Date range filters in extract_all_commits.py")
        print(f"    - Repository processing errors")
    else:
        print(f"\n✓ All {len(fixing_hashes)} fixing commits are present in all_commits.csv")
    
    # Check bug-inducing commits
    lost_buggy = bug_inducing_hashes - all_commits_set
    if lost_buggy:
        print(f"\n\033[91m⚠ CRITICAL: {len(lost_buggy)} bug-inducing commits are NOT in all_commits.csv\033[0m")
        print(f"  These commits will be LOST from the dataset!")
        print(f"  First 10 lost bug-inducing commits:")
        for i, commit_hash in enumerate(list(lost_buggy)[:10], 1):
            print(f"    {i}. {commit_hash}")
        if len(lost_buggy) > 10:
            print(f"    ... and {len(lost_buggy) - 10} more")
        print(f"\n  Possible causes:")
        print(f"    - Inconsistent file extension filters between steps 1a, 1b, and SZZ")
        print(f"    - Date range filters in extract_all_commits.py")
        print(f"    - SZZ identified commits outside the filtered range")
    else:
        print(f"✓ All {len(bug_inducing_hashes)} bug-inducing commits are present in all_commits.csv")
    
    if lost_fixing or lost_buggy:
        print(f"\n\033[91m{'='*60}\033[0m")
        print(f"\033[91m⚠ WARNING: Dataset will be incomplete due to lost commits!\033[0m")
        print(f"\033[91m{'='*60}\033[0m")
    else:
        print(f"\n✓ All commits are consistent - no data loss detected")
    
    print("="*60)

    # Create labels
    print("\nLabeling commits...")
    all_commits_df['buggy'] = all_commits_df['commit_hash'].isin(bug_inducing_hashes)
    all_commits_df['fix'] = all_commits_df['commit_hash'].isin(fixing_hashes)

    if ladder is not None:
        # Every rung of every corpus commit, from the ladder.
        cols = ladder.set_index('commit_hash')[list(LADDER_COLUMNS)].rename(columns=LADDER_COLUMNS)
        all_commits_df = all_commits_df.join(cols, on='commit_hash')
        print("\nFix-label evidence (ladder):")
        for column in ('fix_a1', 'fix_a2', 'fix_b', 'fix_c', 'fix_step1a'):
            print(f"  {column}: {int(all_commits_df[column].fillna(False).astype(bool).sum())}")

    # Attach evidence provenance for the `fix` label. Non-fix rows get NA,
    # never a default value that could be mistaken for observed evidence.
    # (With the ladder, the STEP 1a provenance is in fix_step1a_link_evidence / fix_step1a_source_kind.)
    fix_evidence = {} if ladder is not None else extract_fixing_commit_evidence(fixing_commits)
    if ladder is None:
        for column in EVIDENCE_COLUMNS:
            all_commits_df[column] = all_commits_df['commit_hash'].map(
                lambda h, col=column: fix_evidence.get(h, {}).get(col)
            )
    if fix_evidence:
        print("\nFix-label evidence provenance:")
        for column in ('fix_source_kind', 'fix_keyword_tier', 'fix_link_evidence', 'fix_discovery_source'):
            counts = all_commits_df.loc[all_commits_df['fix'], column].value_counts(dropna=False)
            print(f"  {column}: {counts.to_dict()}")

    # Count categories
    buggy_count = all_commits_df['buggy'].sum()
    fix_count = all_commits_df['fix'].sum()
    both_count = ((all_commits_df['buggy']) & (all_commits_df['fix'])).sum()
    clean_count = (~all_commits_df['buggy'] & ~all_commits_df['fix']).sum()

    print(f"\n{'='*60}")
    print("DATASET STATISTICS")
    print(f"{'='*60}")
    print(f"Total commits:           {len(all_commits_df):>8,}")
    print(f"Bug-inducing (buggy):    {buggy_count:>8,} ({buggy_count/len(all_commits_df)*100:>5.1f}%)")
    print(f"Fixing commits (fix):    {fix_count:>8,} ({fix_count/len(all_commits_df)*100:>5.1f}%)")
    print(f"Both buggy and fix:      {both_count:>8,} ({both_count/len(all_commits_df)*100:>5.1f}%)")
    print(f"Clean commits:           {clean_count:>8,} ({clean_count/len(all_commits_df)*100:>5.1f}%)")
    print(f"{'='*60}")

    # Warnings
    if both_count > 0:
        print(f"\n⚠ Warning: {both_count} commits are both buggy AND fixing")
        print("  This is rare but possible (a commit fixes a bug and introduces another)")

    if buggy_count == 0:
        print("\n⚠ Warning: No bug-inducing commits found!")
        print("  Check that SZZ ran successfully and produced results")

    if fix_count == 0:
        print("\n⚠ Warning: No fixing commits found!")
        print("  Check that fixing_commits JSON is correct")

    # Save dataset
    print(f"\nSaving complete dataset to: {output_csv}")
    output_path = Path(output_csv)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    all_commits_df.to_csv(output_path, index=False)
    file_size = output_path.stat().st_size
    print(f"✓ Dataset saved: {output_csv} ({file_size:,} bytes)")

    return all_commits_df


def main():
    parser = argparse.ArgumentParser(
        description="Create complete JIT-SDP dataset with buggy/clean/fix labels",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
This script combines outputs from:
  - repo_collector/extract_all_commits.py (all commits)
  - repo_collector/filter_fixing_commits.py (fixing commits filtered by extension)
  - SZZ/pyszz_v2 (bug-inducing commits)

To create a complete dataset ready for metrics computation.

Example:
  python create_dataset.py \\
      --all-commits ../repo_collector/results/all_commits.csv \\
      --fixing-commits ../repo_collector/results/fixing_commits_pyszz.json \\
      --szz-output ../SZZ/pyszz_v2/out/bic_rszz_issues_filter_20241204_120000.json \\
      --output results/complete_dataset.csv

The output CSV will have columns:
  - commit_hash: Commit SHA
  - project: Project name
  - date: Commit timestamp
  - buggy: True if bug-inducing, False if clean
  - fix: True if fixing commit, False otherwise
        """
    )

    parser.add_argument(
        '--all-commits',
        type=str,
        required=True,
        help='Path to all_commits.csv from extract_all_commits.py'
    )

    parser.add_argument(
        '--fixing-commits',
        type=str,
        required=True,
        help='Path to fixing commits JSON (pySZZ format, filtered by extensions)'
    )

    parser.add_argument(
        '--szz-output',
        type=str,
        required=True,
        help='Path to SZZ output JSON (e.g., bic_rszz_*.json)'
    )

    parser.add_argument(
        '--fix-evidence',
        type=str,
        default=None,
        help='fix_evidence.parquet from fix_evidence/fix_ladder.py: fix = A1 or B or C, '
             'buggy = inducers of those fixes'
    )

    parser.add_argument(
        '--output', '-o',
        type=str,
        required=True,
        help='Output CSV file path'
    )

    args = parser.parse_args()

    # Create dataset
    df = create_complete_dataset(
        all_commits_csv=args.all_commits,
        fixing_commits_json=args.fixing_commits,
        szz_output_json=args.szz_output,
        output_csv=args.output,
        fix_evidence=args.fix_evidence,
    )

    print("\n" + "="*60)
    print("NEXT STEP: COMPUTE METRICS")
    print("="*60)
    print("Now compute metrics for all commits:")
    print(f"  cd metrics")
    print(f"  python compute_metrics.py \\")
    print(f"    --input ../{args.output} \\")
    print(f"    --repo <path_to_repo> \\")
    print(f"    --metrics ALL \\")
    print(f"    --output results/dataset_with_metrics.csv")
    print("="*60)


if __name__ == "__main__":
    main()
