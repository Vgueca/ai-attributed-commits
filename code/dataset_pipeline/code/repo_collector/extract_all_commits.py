#!/usr/bin/env python3
"""
Extract all commits from a repository for metrics computation.

This script extracts ALL commits from a repository (or a filtered subset)
and creates a CSV file that can be used with compute_metrics.py.

The idea is to compute metrics for ALL commits upfront, independently of
whether they are buggy, clean, or fixing commits. Later, you can match
the commit_hash from SZZ results with the metrics.

This approach:
- Computes metrics once for all commits (more efficient)
- Works independently of SZZ results
- Allows filtering/matching later by commit_hash
"""

import argparse
import sys
import pandas as pd
from pathlib import Path
from pydriller import Repository
from typing import Optional, List
from datetime import datetime, timezone


def extract_all_commits(
    repo_path: str,
    output_csv: str,
    file_extensions: Optional[List[str]] = None,
    java_only: bool = False,
    max_commits: Optional[int] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    repo_name: Optional[str] = None
) -> pd.DataFrame:
    """
    Extract all commits from repository.

    Args:
        repo_path: Path to git repository
        output_csv: Output CSV file path
        file_extensions: List of file extensions to filter (e.g., ['.java', '.py', '.ts'])
                        If None, includes all commits regardless of file types
        java_only: Legacy parameter - if True, sets file_extensions to ['.java']
        max_commits: Maximum number of commits to extract (None = all)
        start_date: Start date filter (YYYY-MM-DD format)
        end_date: End date filter (YYYY-MM-DD format)
        repo_name: Repository name (e.g., "microsoft/typespec")

    Returns:
        DataFrame with columns: commit_hash, project, date
    """
    print(f"Extracting commits from repository: {repo_path}")

    if not Path(repo_path).exists():
        print(f"Error: Repository not found: {repo_path}", file=sys.stderr)
        sys.exit(1)

    # Handle legacy java_only parameter
    if java_only and file_extensions is None:
        file_extensions = ['.java']

    # Normalize extensions to lowercase and ensure they start with '.'
    if file_extensions:
        file_extensions = [
            ext.lower() if ext.startswith('.') else f'.{ext.lower()}'
            for ext in file_extensions
        ]
        filter_desc = f"files with extensions: {', '.join(file_extensions)}"
    else:
        filter_desc = "all files (no extension filter)"

    commits = []

    # Parse date filters if provided
    start_datetime = None
    end_datetime = None
    if start_date:
        start_datetime = datetime.strptime(start_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)   # 00:00 UTC
    if end_date:
        end_datetime = datetime.strptime(end_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        # Include entire end date
        end_datetime = end_datetime.replace(hour=23, minute=59, second=59)

    # Build Repository with filters
    # Note: Repository by default processes only the main/master branch
    mining_args = {"path_to_repo": str(repo_path)}
    if start_datetime:
        mining_args["since"] = start_datetime
    if end_datetime:
        mining_args["to"] = end_datetime

    repo = Repository(**mining_args)
    print(f"  Repository initialized (processing main branch by default)")
    print(f"  Filter: commits that modify {filter_desc}")

    total_processed = 0
    commits_added = 0
    skipped_no_match = 0

    print("Traversing repository commits...")
    print("  (This may take a while for large repositories)")

    for commit in repo.traverse_commits():
        total_processed += 1

        # Filter by file extensions if specified
        if file_extensions:
            # PyDriller 2.0: use commit.modified_files (returns list of ModifiedFile objects)
            matching_mods = [
                m for m in commit.modified_files
                if hasattr(m, 'filename') and m.filename and
                any(m.filename.lower().endswith(ext) for ext in file_extensions)
            ]
            if not matching_mods:
                skipped_no_match += 1
                # Show progress even for skipped commits
                if total_processed % 500 == 0:
                    print(f"  [Progress] Processed: {total_processed} | Extracted: {commits_added} | Skipped (no matching files): {skipped_no_match}")
                continue

        # Add commit
        commits.append({
            "commit_hash": commit.hash,
            "project": repo_name or "",
            "date": commit.committer_date.timestamp() if commit.committer_date else None
        })
        commits_added += 1

        # Progress reporting - more frequent for better feedback
        if commits_added % 100 == 0:
            print(f"  [Progress] Processed: {total_processed} | Extracted: {commits_added} | Skipped (no matching files): {skipped_no_match}")
        elif total_processed % 1000 == 0:
            print(f"  [Progress] Processed: {total_processed} | Extracted: {commits_added} | Skipped (no matching files): {skipped_no_match}")

        # Stop if max_commits reached
        if max_commits and commits_added >= max_commits:
            print(f"  [Info] Reached max_commits limit ({max_commits})")
            break

    print(f"\n{'='*60}")
    print("Extraction complete:")
    print(f"  Total commits processed: {total_processed}")
    print(f"  Commits extracted: {commits_added}")
    if file_extensions:
        print(f"  Commits skipped (no matching files): {skipped_no_match}")
        print(f"  File extensions filter: {', '.join(file_extensions)}")
    print(f"{'='*60}")

    # Create DataFrame
    df = pd.DataFrame(commits)

    if len(df) == 0:
        print("Warning: No commits extracted!", file=sys.stderr)
        return df

    # Save to CSV
    output_path = Path(output_csv)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    df.to_csv(output_path, index=False)
    print(f"\n✓ Commits saved to: {output_csv}")
    print(f"  File size: {output_path.stat().st_size:,} bytes")

    return df


def main():
    parser = argparse.ArgumentParser(
        description="Extract all commits from repository for metrics computation",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
This script extracts ALL commits from a repository and creates a CSV file
that can be used with compute_metrics.py. The metrics will be computed
independently of whether commits are buggy, clean, or fixing commits.

Later, you can match commit_hash from SZZ results with the metrics using
a simple join/match operation.

Examples:
  # Extract all commits that modify Java files
  python extract_all_commits.py \\
      --repo ../repos/apache/spark \\
      --output results/all_commits.csv \\
      --repo-name apache/spark \\
      --extensions .java

  # Extract commits that modify Java or Python files
  python extract_all_commits.py \\
      --repo ../repos/microsoft/typespec \\
      --output results/all_commits.csv \\
      --repo-name microsoft/typespec \\
      --extensions .java .py

  # Extract ALL commits (no file type filter)
  python extract_all_commits.py \\
      --repo ../repos/microsoft/typespec \\
      --output results/all_commits.csv \\
      --repo-name microsoft/typespec

  # Extract commits with date filter
  python extract_all_commits.py \\
      --repo ../repos/microsoft/typespec \\
      --output results/all_commits.csv \\
      --repo-name microsoft/typespec \\
      --extensions .ts .js \\
      --start-date YYYY-MM-DD \\
      --end-date YYYY-MM-DD

  # Extract first 10000 commits (for testing)
  python extract_all_commits.py \\
      --repo ../repos/microsoft/typespec \\
      --output results/all_commits_sample.csv \\
      --repo-name microsoft/typespec \\
      --max-commits 10000
        """
    )

    parser.add_argument(
        "--repo", "-r",
        type=str,
        required=True,
        help="Path to git repository"
    )

    parser.add_argument(
        "--output", "-o",
        type=str,
        required=True,
        help="Output CSV file path"
    )

    parser.add_argument(
        "--repo-name",
        type=str,
        help="Repository name (e.g., 'microsoft/typespec')"
    )

    parser.add_argument(
        "--extensions", "-ext",
        nargs='+',
        type=str,
        help="File extensions to filter (e.g., .java .py .ts). If not specified, includes all commits."
    )

    parser.add_argument(
        "--java-only",
        action="store_true",
        help="(Legacy) Only include commits that modify Java files. Same as --extensions .java"
    )

    parser.add_argument(
        "--max-commits",
        type=int,
        help="Maximum number of commits to extract (default: all)"
    )

    parser.add_argument(
        "--start-date",
        type=str,
        help="Start date filter (YYYY-MM-DD format)"
    )

    parser.add_argument(
        "--end-date",
        type=str,
        help="End date filter (YYYY-MM-DD format)"
    )

    args = parser.parse_args()

    df = extract_all_commits(
        repo_path=args.repo,
        output_csv=args.output,
        file_extensions=args.extensions,
        java_only=args.java_only,
        max_commits=args.max_commits,
        start_date=args.start_date,
        end_date=args.end_date,
        repo_name=args.repo_name
    )

    print("\n" + "="*60)
    print("Next steps:")
    print("="*60)
    print(f"1. Compute metrics for all commits:")
    print(f"   python compute_metrics.py \\")
    print(f"     --input {args.output} \\")
    print(f"     --repo {args.repo} \\")
    print(f"     --metrics ALL \\")
    print(f"     --output {Path(args.output).stem}_metrics.csv")
    print()
    print("2. After SZZ, match bug-inducing commits with metrics:")
    print("   Use pandas merge/join on commit_hash column")
    print("="*60)


if __name__ == "__main__":
    main()
