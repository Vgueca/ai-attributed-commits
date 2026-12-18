#!/usr/bin/env python3
"""Find candidate reports and the commits that may have fixed them.

Step 1a searches closed issues and follows links through pull requests,
issue timelines, GitHub commit search and the local log. It writes the
linked reports and candidate fixes. Step 1c checks which evidence to
use for the study's defect labels.
"""

import argparse
import json
import os
import sys
from collections import Counter
from dataclasses import asdict
from typing import Optional

# Force a 60 s default socket timeout. Then ssl.read() and SSL handshakes that
# stall mid-connection raise socket.timeout and do not hang forever.
# urllib3.Retry catches the timeout, and the outer retry layers take over.
import socket
socket.setdefaulttimeout(60)

from colorama import Fore, Style

from bug_report_collector import BugReportCollector
from fixing_commit_collector import FixingCommitCollector
from utils import ColoredLogger, TokenManager, safe_get_repo

# Keep credentials outside the package. Use the token file or environment.
GITHUB_TOKEN = None


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Collect bug-fixing commits from a GitHub repository")
    parser.add_argument("--owner", type=str, default="microsoft", help="Repository owner")
    parser.add_argument("--repo", type=str, default="typespec", help="Repository name")
    parser.add_argument("--repo-path", type=str, help="Path to local git repository (required for --file-extensions)")
    parser.add_argument("--start-date", type=str, default="2015-01-01", help="Start date (YYYY-MM-DD)")
    parser.add_argument("--end-date", type=str, help="End date (YYYY-MM-DD), default: today")
    parser.add_argument("--max-issues", type=int, help="Maximum number of issues to process")
    parser.add_argument("--output", type=str, default="fixing_commits.json", help="Output JSON file")
    parser.add_argument("--bug-reports-output", type=str, help="Output file for bug reports (optional)")
    parser.add_argument("--file-extensions", "--extensions", nargs='+', type=str,
                        help="Filter commits by file extensions (e.g. .java .py)")
    parser.add_argument("--token-file", type=str,
                        help="Path to file containing GitHub tokens (plain text or YAML)")
    parser.add_argument("--issue-workers", type=int, default=0,
                        help="Parallel workers for fixing-commit discovery (0 = auto by token count)")
    parser.add_argument(
        "--exclude-test-only-fixes",
        action="store_true",
        default=True,
        help="Exclude fixes that only touch test/doc/build files from the pySZZ input (default: True).",
    )
    parser.add_argument(
        "--include-test-only-fixes",
        dest="exclude_test_only_fixes",
        action="store_false",
        help="Disable the test-only fix exclusion.",
    )
    parser.add_argument(
        "--native-links",
        dest="native_links",
        action="store_true",
        default=True,
        help="Fetch GitHub's own issue<->PR closing references over GraphQL and "
             "record whether they confirm each link (annotation only; default: True).",
    )
    parser.add_argument(
        "--no-native-links",
        dest="native_links",
        action="store_false",
        help="Do not fetch the closing references. The link annotations then stay unset.",
    )
    return parser


def _save_json(path: str, payload, label: str) -> None:
    """Write `payload` as JSON to `path` and log size; raise on failure."""
    try:
        ColoredLogger.step(f"Writing {label} to {path}...")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
        if os.path.exists(path):
            file_size = os.path.getsize(path)
            ColoredLogger.success(f"{label} saved: {path} ({file_size:,} bytes)")
        else:
            ColoredLogger.error(f"File was not created: {path}")
            raise FileNotFoundError(f"Output file not found: {path}")
    except (IOError, OSError) as e:
        ColoredLogger.error(f"Failed to save {label}: {e}")
        raise


def _pick_earliest(issue_date: Optional[str], pr_date: Optional[str]) -> Optional[str]:
    """Earliest of issue_date / pr_date (ISO-8601 strings sort chronologically)."""
    if issue_date and pr_date:
        try:
            return min(issue_date, pr_date)
        except TypeError:
            return issue_date
    return issue_date or pr_date


def main():
    """Run the bug-fix collection pipeline."""
    parser = _build_arg_parser()
    args = parser.parse_args()

    github_token = GITHUB_TOKEN if GITHUB_TOKEN != "YOUR_GITHUB_TOKEN_HERE" else os.getenv("GITHUB_TOKEN")

    ColoredLogger.header("BUG FIXING COMMIT COLLECTOR")
    ColoredLogger.info("Starting collection pipeline...")

    if args.token_file:
        ColoredLogger.info(f"GitHub token file requested: {args.token_file}")
    elif github_token:
        ColoredLogger.info("GitHub token provided explicitly or via environment.")
    else:
        ColoredLogger.info("No explicit GitHub token provided; trying token pool from config/environment.")

    # Step 1: enumerate candidate issues.
    bug_collector = BugReportCollector(
        github_token=github_token,
        owner=args.owner,
        repo=args.repo,
        token_file=args.token_file,   # needed before the first API call
    )
    # The constructor already configured the pool. Do not re-assign it here:
    # that would spend a second safe_get_repo() call on the anonymous budget
    # of 60 requests per hour.

    if bug_collector.token_manager.tokens:
        ColoredLogger.success(f"GitHub authenticated pool ready: {len(bug_collector.token_manager.tokens)} token(s)")
    else:
        ColoredLogger.warning("No GitHub tokens configured. Using unauthenticated access (lower rate limits).")

    candidate_issues = bug_collector.collect_candidate_issues(
        start_date=args.start_date,
        end_date=args.end_date,
        max_issues=args.max_issues,
    )

    file_extensions = None
    if args.file_extensions:
        file_extensions = [ext if ext.startswith('.') else f'.{ext}' for ext in args.file_extensions]
        ColoredLogger.info(f"File extension filter: {', '.join(file_extensions)}")
        if not args.repo_path:
            ColoredLogger.warning("--file-extensions requires --repo-path. Filter will be ignored.")
            file_extensions = None

    # Find a possible fixing commit for each candidate report.
    commit_collector = FixingCommitCollector(
        github_token=github_token,
        repo_path=args.repo_path or f"repos/{args.repo}",
        owner=args.owner,
        repo=args.repo,
        file_extensions=file_extensions,
        token_file=args.token_file,   # needed before the first API call
    )
    if args.token_file:
        commit_collector.token_manager = TokenManager(token_file=args.token_file)
        commit_collector.github = commit_collector.token_manager.get_github_client()
        commit_collector.repository = safe_get_repo(commit_collector.github, commit_collector.repo_full_name)

    auto_issue_workers = args.issue_workers
    if auto_issue_workers <= 0:
        auto_issue_workers = len(commit_collector.token_manager.tokens) if commit_collector.token_manager.tokens else 1
    auto_issue_workers = max(1, auto_issue_workers)
    ColoredLogger.info(f"Issue workers for fixing-commit discovery: {auto_issue_workers}")

    # Materialise GitHub's own closing references once per repository, then
    # let the collector annotate each link with them. On any failure this stays
    # None and every annotation becomes "not established" -- discovery is
    # unaffected either way.
    if getattr(args, "native_links", False):
        from native_links import fetch_closing_links
        ColoredLogger.step("Fetching native issue<->PR closing references (GraphQL)...")
        _token = commit_collector.token_manager.get_best_token()
        if _token:
            _links = fetch_closing_links(commit_collector.repo_full_name, _token)
            if _links.complete:
                commit_collector.native_links = _links
                ColoredLogger.success(
                    f"Native links: {len(_links.issue_to_pr)} issues with a native closing PR "
                    f"across {_links.pages_fetched} page(s)"
                )
            else:
                ColoredLogger.warning(f"Native links: enumeration incomplete ({_links.error}); annotations stay unset")
        else:
            ColoredLogger.warning("Native links: no usable token from the pool; annotations stay unset")

    fixing_commits, bug_reports = commit_collector.collect_fixing_commits_and_identify_bugs(
        candidate_issues,
        issue_workers=auto_issue_workers,
    )

    # Carry the candidate-report provenance recorded during enumeration
    # onto each fixing commit. This joins on issue_number and adds fields only;
    # it never removes or reorders a fixing commit.
    for commit in fixing_commits:
        commit.source_kind = bug_collector.candidate_source_kind.get(commit.issue_number)
        commit.keyword_tier = bug_collector.candidate_keyword_tier.get(commit.issue_number)

    _evidence_kinds = Counter(c.source_kind or "unrecorded" for c in fixing_commits)
    _evidence_links = Counter(c.link_evidence or "unrecorded" for c in fixing_commits)
    ColoredLogger.info(f"Evidence — source kind: {dict(_evidence_kinds)}")
    ColoredLogger.info(f"Evidence — report/commit link: {dict(_evidence_links)}")

    # Step 3: write all output artefacts to results/.
    ColoredLogger.header("STEP 3: SAVING RESULTS")

    results_dir = "results"
    try:
        os.makedirs(results_dir, exist_ok=True)
        ColoredLogger.info(f"Results directory: {results_dir}/")
    except OSError as e:
        ColoredLogger.error(f"Failed to create results directory: {e}")
        raise

    repo_name_safe = args.repo.replace("/", "_").replace("\\", "_")
    default_output = os.path.join(results_dir, f"{repo_name_safe}_fixing_commits.json")
    default_bug_reports_output = os.path.join(results_dir, f"{repo_name_safe}_bug_reports.json")

    output_path = args.output if args.output else default_output
    bug_reports_output_path = args.bug_reports_output if args.bug_reports_output else default_bug_reports_output
    extended_output_path = os.path.join(results_dir, f"{repo_name_safe}_fixing_commits_extended.json")

    if not output_path.startswith(results_dir):
        output_path = os.path.join(results_dir, os.path.basename(output_path))
    if not bug_reports_output_path.startswith(results_dir):
        bug_reports_output_path = os.path.join(results_dir, os.path.basename(bug_reports_output_path))

    _save_json(
        bug_reports_output_path,
        [asdict(br) for br in bug_reports],
        "bug reports",
    )

    output_data_llm4szz = [
        {"repo_name": commit.repo_name, "fix_commit_hash": commit.fix_commit_hash}
        for commit in fixing_commits
    ]
    output_data_extended = [
        {
            "repo_name": commit.repo_name,
            "fix_commit_hash": commit.fix_commit_hash,
            "issue_number": commit.issue_number,
            "issue_title": commit.issue_title,
            "pr_number": commit.pr_number,
            "source": commit.source,
            "commit_date": commit.commit_date,
            # Evidence provenance. These fields add to the record; they change no other field.
            "source_kind": commit.source_kind,
            "keyword_tier": commit.keyword_tier,
            "link_evidence": commit.link_evidence,
            "native_closing_link": commit.native_closing_link,
        }
        for commit in fixing_commits
    ]

    _save_json(output_path, output_data_llm4szz, "fixing commits")

    # Re-validate the LLM4SZZ output to catch silent JSON corruption.
    try:
        with open(output_path, "r", encoding="utf-8") as f:
            loaded_data = json.load(f)
            if len(loaded_data) != len(output_data_llm4szz):
                ColoredLogger.warning(
                    f"Data mismatch: saved {len(output_data_llm4szz)} items but file contains {len(loaded_data)}"
                )
            else:
                ColoredLogger.success(f"JSON validation passed: {len(loaded_data)} commits verified")
    except json.JSONDecodeError as e:
        ColoredLogger.error(f"JSON validation failed: {e}")
        raise

    try:
        _save_json(extended_output_path, output_data_extended, "extended metadata")
    except (IOError, OSError) as e:
        ColoredLogger.warning(f"Failed to save extended metadata: {e}")

    # pySZZ-format output. When a PR is linked, use min(issue_created_at, pr_created_at)
    # as the earliest_issue_date so SZZ uses the tightest valid cutoff. Test-only
    # fixes are dropped by default; they still appear in the bug reports and
    # extended/LLM4SZZ outputs.
    pyszz_output_path = os.path.join(results_dir, f"{repo_name_safe}_fixing_commits_pyszz.json")
    try:
        ColoredLogger.step(f"Saving pySZZ format to {pyszz_output_path}...")
        issue_date_map = {br.issue_number: br.created_at for br in bug_reports}
        exclude_test_only = bool(getattr(args, "exclude_test_only_fixes", True))

        output_data_pyszz = []
        pr_tightening_count = 0
        test_only_excluded = 0
        for commit in fixing_commits:
            if exclude_test_only and commit_collector._commit_is_test_only_fix(commit.fix_commit_hash):
                test_only_excluded += 1
                continue
            entry = {
                "repo_name": commit.repo_name,
                "fix_commit_hash": commit.fix_commit_hash,
                # Evidence provenance travels with the pySZZ input so that
                # create_dataset.py can emit it alongside the `fix` label.
                # pySZZ reads repo_name / fix_commit_hash / earliest_issue_date
                # and ignores unknown keys.
                "source_kind": commit.source_kind,
                "keyword_tier": commit.keyword_tier,
                "link_evidence": commit.link_evidence,
                "native_closing_link": commit.native_closing_link,
                "discovery_source": commit.source,
                "issue_number": commit.issue_number,
            }
            issue_date = issue_date_map.get(commit.issue_number) if commit.issue_number else None
            pr_date = commit.pr_created_at
            earliest = _pick_earliest(issue_date, pr_date)
            if earliest:
                entry["earliest_issue_date"] = earliest
                if pr_date and issue_date and pr_date < issue_date:
                    pr_tightening_count += 1
            output_data_pyszz.append(entry)

        if pr_tightening_count:
            ColoredLogger.info(
                f"PR-date cutoff tightened earliest_issue_date for {pr_tightening_count}/{len(fixing_commits)} fixes"
            )
        if test_only_excluded:
            ColoredLogger.info(
                f"Excluded {test_only_excluded}/{len(fixing_commits)} test-only fixes from pySZZ input"
            )

        with open(pyszz_output_path, "w", encoding="utf-8") as f:
            json.dump(output_data_pyszz, f, indent=2, ensure_ascii=False)

        if os.path.exists(pyszz_output_path):
            file_size = os.path.getsize(pyszz_output_path)
            ColoredLogger.success(f"pySZZ format saved: {pyszz_output_path} ({file_size:,} bytes)")
    except (IOError, OSError) as e:
        ColoredLogger.warning(f"Failed to save pySZZ format: {e}")

    # Stats: counts by discovery source.
    source_counts = {}
    for commit in fixing_commits:
        source = commit.source or "unknown"
        source_counts[source] = source_counts.get(source, 0) + 1

    ColoredLogger.info(f"Total fixing commits: {Fore.GREEN}{len(output_data_llm4szz)}{Style.RESET_ALL}")
    ColoredLogger.info("Source breakdown:")
    for source, count in sorted(source_counts.items(), key=lambda x: x[1], reverse=True):
        ColoredLogger.info(f"  {Fore.CYAN}{source}{Style.RESET_ALL}: {count}")
    ColoredLogger.info(f"Total bug reports: {Fore.GREEN}{len(bug_reports)}{Style.RESET_ALL}")

    # Surface silent degradation of the primary-branch filter (no merge-base check available).
    pb_disabled = getattr(commit_collector, "_primary_branch_filter_disabled_count", 0)
    if pb_disabled:
        ColoredLogger.warning(
            f"Primary-branch filter was disabled for {pb_disabled} commit checks "
            f"(filter could not run; commits accepted by fallback)."
        )

    ColoredLogger.header("COLLECTION COMPLETE")
    ColoredLogger.success("Pipeline finished successfully!")
    ColoredLogger.info(f"All results saved in: {Fore.CYAN}{os.path.abspath(results_dir)}{Style.RESET_ALL}")


if __name__ == "__main__":
    main()
