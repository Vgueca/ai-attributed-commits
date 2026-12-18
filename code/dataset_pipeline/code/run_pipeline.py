#!/usr/bin/env python3
"""Per-repository pipeline: the dataset of one repository, read at its census snapshot.

Steps (all outputs under the repository's output directory):
  0   clone https://github.com/OWNER/REPO.git into REPOS_DIR/OWNER/REPO (kept when a valid clone exists)
  0b  pin the clone to the census snapshot (snapshot.py)
  0c  revert pairs and the default-branch log (reverts/compute_reverts.py); a failure is recorded, not fatal
  0d  identity record of the corpus commits (identity/extract_identities.py)
  1a  bug-fixing commits from the issue tracker and the message heuristic (repo_collector/bug_fix_collector.py)
  1b  every commit of the processing window (repo_collector/extract_all_commits.py)
      1a and 1b run at the same time; the metrics of step 4 start on 1b's output as soon as it is ready
  1c  `fix` evidence ladder and the SZZ input (fix_evidence/fix_ladder.py)
  2   R-SZZ: patched pySZZ with SZZ/rszz_study.yml, on chunks of the fixes in parallel, merged by
      merge_szz_outputs.py
  3   the labelled dataset (dataset_builder/create_dataset.py)
  3b  AI attribution from the detection details (dataset_builder/lookup_ai_commits.py)
  3c  detection/pipeline consistency, 0 differences required (dataset_builder/check_detection_consistency.py)
  4   commit metrics (metrics/compute_metrics.py): one worker computes the history metrics on every commit, the
      other workers compute the remaining metrics on row chunks; the result is joined onto the dataset
      (dataset_builder/merge_metrics_into_dataset.py)
  end validation of the result (validate_repo_output.py), provenance manifest (shared/provenance.py) and a
      SUCCESS marker, written only when the validation passes

One repository:
    python run_pipeline.py --owner OWNER --repo REPO --end-date D --output-dir OUT/results/OWNER_REPO \
        --frozen-head SHA --github-dir GITHUB/repos/OWNER__REPO --ai-details-dir DETECTION/results/details \
        --declared-trailers-file DECLARATIONS/declared_trailers.json --token-file TOKENS

Several repositories, one after the other (pre-flight checks first; a repository with SUCCESS is skipped, a
partial result is moved to RESULTS_DIR/failed_attempts):
    python run_pipeline.py --repos-file processing_repos.txt --end-date D --results-dir OUT/results \
        --frozen-heads FROZEN_HEADS.csv --github-stage-dir GITHUB --ai-details-dir ... \
        --declared-trailers-file ... --token-file TOKENS

The outputs do not depend on the number of workers, except the order of the cases in the merged SZZ file
(round-robin chunks; the dataset reads it as a set). The study used --szz-workers 24 --metrics-workers 16.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

CODE = Path(__file__).resolve().parent
PACKAGE_ROOT = CODE.parent.parent
sys.path.insert(0, str(CODE))
from snapshot import frozen_head_for, pin_snapshot  # noqa: E402

PY = sys.executable
SZZ_TASK_MULTIPLIER = 4  # SZZ chunks per worker
HISTORICAL_METRICS = ("EXP,REXP,NormREXP,SEXP,AGE,NUC,NDEV,MaxAGE,MinAGE,StdAGE,AvgNDEVPerFile,MaxNDEVPerFile,"
                      "MinNDEVPerFile,StdNDEVPerFile,AvgSEXPPerSubsystem,MaxSEXPPerSubsystem,MinSEXPPerSubsystem,"
                      "StdSEXPPerSubsystem")


class StepError(RuntimeError):
    pass


# --- logging and processes -------------------------------------------------------------------------------------

class Log:
    def __init__(self, path: Path):
        self.path = path
        self.lock = threading.Lock()

    def __call__(self, msg: str) -> None:
        line = f"[{datetime.now():%H:%M:%S}] {msg}"
        with self.lock:
            print(line, flush=True)
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(line + "\n")


def child_env(srcml_home: Path | None) -> dict:
    """The environment of every child process: srcml (from --srcml-home, when given) on the PATH and its library
    on LD_LIBRARY_PATH."""
    env = dict(os.environ, PYTHONUNBUFFERED="1")
    if srcml_home:
        env["PATH"] = f"{srcml_home / 'bin'}{os.pathsep}{env.get('PATH', '')}"
        lib = next((p.parent for p in srcml_home.rglob("libsrcml.so*")), None)
        if lib:
            env["LD_LIBRARY_PATH"] = f"{lib}{os.pathsep}{env.get('LD_LIBRARY_PATH', '')}"
    return env


def run(cmd: list, log_file: Path, env: dict, cwd: Path | None = None) -> int:
    """Run a command with its output appended to `log_file`; return its exit status."""
    log_file.parent.mkdir(parents=True, exist_ok=True)
    with open(log_file, "a", encoding="utf-8") as out:
        return subprocess.run([str(c) for c in cmd], cwd=cwd, env=env, stdout=out, stderr=subprocess.STDOUT).returncode


def start(cmd: list, log_file: Path, env: dict, cwd: Path | None = None) -> subprocess.Popen:
    log_file.parent.mkdir(parents=True, exist_ok=True)
    out = open(log_file, "a", encoding="utf-8")
    p = subprocess.Popen([str(c) for c in cmd], cwd=cwd, env=env, stdout=out, stderr=subprocess.STDOUT)
    p.log_handle = out  # closed by finish()
    return p


def finish(p: subprocess.Popen) -> int:
    rc = p.wait()
    p.log_handle.close()
    return rc


def tail(path: Path, n: int = 20) -> str:
    try:
        return "\n".join(path.read_text(errors="replace").splitlines()[-n:])
    except OSError:
        return ""


def publish(source: Path, target: Path) -> None:
    """Copy `source` to `target` through a temporary name, so that `target` is never half written."""
    staging = target.with_name(f"{target.name}.publishing.{os.getpid()}")
    shutil.copyfile(source, staging)
    os.replace(staging, target)


def git_clone(src: str, dst: Path, env: dict, *flags: str, lfs: bool = True) -> None:
    """git clone; with lfs=False, Git LFS objects are not downloaded (the scratch clones of SZZ and metrics read
    the history only)."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    if not lfs:
        env = dict(env, GIT_LFS_SKIP_SMUDGE="1")
    r = subprocess.run(["git", "clone", "--quiet", *flags, src, str(dst)], env=env, capture_output=True, text=True)
    if r.returncode != 0:
        raise StepError(f"git clone {src} failed: {r.stderr.strip()}")


def json_is_valid(path: Path) -> bool:
    try:
        return path.stat().st_size > 0 and json.loads(path.read_text(encoding="utf-8")) is not None
    except (OSError, ValueError):
        return False


def csv_has_rows(path: Path) -> bool:
    try:
        with open(path, "rb") as f:
            return sum(1 for _ in f) > 1
    except OSError:
        return False


# --- R-SZZ on chunks -------------------------------------------------------------------------------------------

def split_szz_input(data: list, workers: int, task_multiplier: int = SZZ_TASK_MULTIPLIER) -> list[list]:
    """Round-robin chunks of the fixes: max(workers, workers * task_multiplier) chunks, at most one per fix."""
    if not data:
        return []
    workers = max(1, min(workers, len(data)))
    count = min(len(data), max(workers, workers * task_multiplier))
    chunks = [[] for _ in range(count)]
    for i, item in enumerate(data):
        chunks[i % count].append(item)
    return [c for c in chunks if c]


def run_szz(input_json: Path, conf: Path, repos_base: Path, out_dir: Path, workers: int, pyszz_dir: Path,
            scratch: Path, env: dict, log: Log) -> Path:
    """R-SZZ on round-robin chunks of the fixes, `workers` chunks at a time, each worker on its own clone (shared
    objects); the chunk outputs are checked and merged by merge_szz_outputs.py into bic_rszz_merged.json."""
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="szz_parallel_io.", dir=scratch))
    local_out = tmp / "worker_outputs"
    local_out.mkdir()
    work = Path(tempfile.mkdtemp(prefix="szz_parallel_work.", dir=scratch))
    env = dict(env, PYSZZ_TEMP_WORKING_DIR=str(work / "_szztemp"))
    (work / "_szztemp").mkdir()
    data = json.loads(input_json.read_text())
    chunks = split_szz_input(data, workers)
    for i, chunk in enumerate(chunks):
        with open(tmp / f"chunk_{i}.json", "w") as f:
            json.dump(chunk, f)
    log(f"SZZ: {len(data)} fixes in {len(chunks)} chunks, {workers} workers")

    if chunks:
        repo_name = data[0].get("repo_name", "")
        slots = max(1, min(workers, len(chunks)))
        source = repos_base / repo_name
        if repo_name and (source / ".git").is_dir():
            base = work / "repo_source" / repo_name
            git_clone(str(source), base, env, "--shared", lfs=False)
            slot_bases = []
            for s in range(slots):
                git_clone(str(base), work / f"slot_{s}" / "repos" / repo_name, env, "--shared", lfs=False)
                slot_bases.append(work / f"slot_{s}" / "repos")
        else:
            log(f"SZZ: no local clone at {source}; the workers read {repos_base}")
            slot_bases = [repos_base] * slots
        running: dict[int, tuple[subprocess.Popen, int]] = {}
        failed, next_chunk, done = [], 0, 0
        while done < len(chunks):
            for s in range(slots):
                if s not in running and next_chunk < len(chunks):
                    (local_out / f"chunk_{next_chunk}").mkdir()
                    p = start([PY, "main.py", tmp / f"chunk_{next_chunk}.json", conf, slot_bases[s],
                               local_out / f"chunk_{next_chunk}"], tmp / f"chunk_{next_chunk}.log", env, cwd=pyszz_dir)
                    running[s] = (p, next_chunk)
                    next_chunk += 1
            for s, (p, c) in list(running.items()):
                if p.poll() is not None:
                    if finish(p) != 0:
                        failed.append(c)
                        log(f"SZZ: chunk {c} failed:\n{tail(tmp / f'chunk_{c}.log')}")
                    del running[s]
                    done += 1
            if done < len(chunks):
                time.sleep(2)
        logs = "".join(p.read_text(errors="replace") for p in sorted(tmp.glob("chunk_*.log")))
        log(f"SZZ: srcml retries with array type annotations blanked: "
            f"{logs.count('retrying with array type annotations blanked')}; srcml failures: "
            f"{sum(1 for line in logs.splitlines() if 'srcml could not run' in line or 'srcml timeout after' in line)}")
        if failed:
            raise StepError(f"SZZ chunks {failed} failed; no partial merge (logs kept in {tmp})")

    merged = tmp / "bic_rszz_merged.json"
    rc = subprocess.run([PY, CODE / "merge_szz_outputs.py", "--out-dir", local_out, "--tmp-dir", tmp,
                         "--chunk-count", str(len(chunks)), "--output", merged], env=env).returncode
    sidecar = Path(f"{merged}.validation.json")
    if rc != 0 or not merged.is_file() or not sidecar.is_file():
        raise StepError(f"merge_szz_outputs.py failed (outputs kept in {tmp})")
    for f in (merged, sidecar):
        publish(f, out_dir / f.name)
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.rmtree(work, ignore_errors=True)
    return out_dir / merged.name


# --- metrics on chunks -----------------------------------------------------------------------------------------

def split_metrics_input(df: pd.DataFrame, workers: int) -> list[pd.DataFrame]:
    """Round-robin row chunks; each row keeps its position in __row_id."""
    if "__row_id" not in df.columns:
        df["__row_id"] = range(len(df))
    workers = max(1, min(workers, len(df)))
    return [c for c in (df.iloc[i::workers].copy() for i in range(workers)) if not c.empty]


def merge_metrics_results(chunk_results: list[Path], historical: Path, input_csv: Path, output_csv: Path,
                          log: Log) -> None:
    """The chunk results in their original row order, then the history metrics joined on commit_hash; the commit
    order and count must equal the input's."""
    nonhist = pd.concat([pd.read_csv(p) for p in chunk_results], ignore_index=True)
    if "__row_id" in nonhist.columns:
        nonhist = nonhist.sort_values("__row_id").reset_index(drop=True)
    hist = pd.read_csv(historical)
    new_cols = [c for c in hist.columns if c != "commit_hash" and c not in nonhist.columns]
    final = nonhist.merge(hist[["commit_hash"] + new_cols], on="commit_hash", how="left")
    if "__row_id" in final.columns:
        final = final.sort_values("__row_id").reset_index(drop=True).drop(columns=["__row_id"])
    expected = pd.read_csv(input_csv, usecols=["commit_hash"], dtype={"commit_hash": str})["commit_hash"].astype(str)
    if final["commit_hash"].astype(str).tolist() != expected.tolist():
        raise StepError(f"metrics: merged commit order or count differs from the input ({len(final)} rows, "
                        f"{len(expected)} expected)")
    final.to_csv(output_csv, index=False)
    log(f"metrics: {len(final)} rows, {len(final.columns)} columns")


def run_metrics(input_csv: Path, repo_path: Path, output_csv: Path, workers: int, scratch: Path, env: dict,
                log: Log) -> None:
    """compute_metrics.py: the history metrics on every commit (one worker), the other metrics on round-robin row
    chunks (`workers` workers); each worker reads its own clone (shared objects, no checkout)."""
    output_csv.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="metrics_parallel_io.", dir=scratch))
    repos = Path(tempfile.mkdtemp(prefix="metrics_parallel_repo.", dir=scratch))
    try:
        chunks = split_metrics_input(pd.read_csv(input_csv), workers)
        for i, c in enumerate(chunks):
            c.to_csv(tmp / f"chunk_{i}.csv", index=False)
        git_clone(str(repo_path), repos / "repo_base", env, "--shared", "--no-checkout", lfs=False)
        for name in [f"repo_{i}" for i in range(len(chunks))] + ["repo_hist"]:
            git_clone(str(repos / "repo_base"), repos / name, env, "--shared", "--no-checkout", lfs=False)
        log(f"metrics: {input_csv.name}, 1 history worker + {len(chunks)} workers")
        metrics_dir = CODE / "metrics"
        procs = {"hist": start([PY, "compute_metrics.py", "--input", input_csv, "--repo", repos / "repo_hist",
                                "--metrics", HISTORICAL_METRICS, "--output", tmp / "historical_result.csv"],
                               tmp / "worker_hist.log", env, cwd=metrics_dir)}
        for i in range(len(chunks)):
            procs[str(i)] = start([PY, "compute_metrics.py", "--input", tmp / f"chunk_{i}.csv", "--repo",
                                   repos / f"repo_{i}", "--metrics", "ALL", "--skip-historical", "--output",
                                   tmp / f"chunk_{i}_result.csv"], tmp / f"worker_{i}.log", env, cwd=metrics_dir)
        failed = [k for k, p in procs.items() if finish(p) != 0]
        if failed:
            for k in failed:
                log(f"metrics: worker {k} failed:\n{tail(tmp / f'worker_{k}.log')}")
            raise StepError(f"metrics workers {failed} failed; no partial merge (logs kept in {tmp})")
        local = tmp / "dataset_with_metrics.csv"
        try:
            merge_metrics_results([tmp / f"chunk_{i}_result.csv" for i in range(len(chunks))],
                                  tmp / "historical_result.csv", input_csv, local, log)
        except (OSError, ValueError, KeyError) as e:
            raise StepError(f"metrics: the worker results could not be joined: {e}") from e
        publish(local, output_csv)
        shutil.rmtree(tmp, ignore_errors=True)
    finally:
        shutil.rmtree(repos, ignore_errors=True)


# --- one repository --------------------------------------------------------------------------------------------

class Pipeline:
    def __init__(self, a: argparse.Namespace, owner: str, repo: str, output_dir: Path, frozen_head: str | None,
                 github_dir: Path | None):
        self.a, self.owner, self.repo = a, owner, repo
        self.out = output_dir.resolve()
        self.frozen_head, self.github_dir = frozen_head, github_dir
        self.repos_base = a.repos_dir.resolve()
        self.repo_path = self.repos_base / owner / repo
        self.collector = self.out / "repo_collector"
        self.szz_dir = self.out / "SZZ"
        self.builder = self.out / "dataset_builder"
        for d in (self.collector / "results", self.builder / "results", self.out / "metrics" / "results"):
            d.mkdir(parents=True, exist_ok=True)
        r = self.collector / "results"
        self.fix_extended = r / f"{repo}_fixing_commits_extended.json"
        self.fix_pyszz = r / f"{repo}_fixing_commits_pyszz.json"
        self.fix_pool = r / f"{repo}_fixing_commits_pool_pyszz.json"
        self.bug_reports = r / f"{repo}_bug_reports.json"
        self.all_commits = r / "all_commits.csv"
        self.fix_evidence = self.out / "fix_evidence.parquet"
        self.complete = self.builder / "results" / "complete_dataset.csv"
        self.final = self.out / "metrics" / "results" / "dataset_with_metrics.csv"
        self.early_metrics = self.out / "metrics" / "results" / "all_commits_metrics_only.csv"
        self.szz_output: Path | None = None
        self.log = Log(self.out / f"pipeline_execution_{datetime.now():%Y%m%d_%H%M%S}.log")
        self.env = child_env(a.srcml_home)
        self.scratch = Path(a.scratch_dir or tempfile.gettempdir())
        self.metrics_thread: threading.Thread | None = None
        self.metrics_error: list[str] = []

    def fail(self, step: str, msg: str) -> None:
        self.log(f"ERROR in {step}: {msg}")
        if not self.a.continue_on_error:
            raise StepError(f"{step}: {msg}")
        self.log("continuing (--continue-on-error)")

    def py(self, step: str, script: Path, *args, cwd: Path | None = None, fatal: bool = True) -> bool:
        rc = run([PY, script, *args], self.out / f"{step}.log", self.env, cwd=cwd)
        if rc != 0 and fatal:
            self.fail(step, f"{script.name} exited with {rc}:\n{tail(self.out / f'{step}.log')}")
        return rc == 0

    # steps

    def clone(self) -> None:
        if (self.repo_path / ".git").is_dir() and subprocess.run(
                ["git", "-C", str(self.repo_path), "rev-parse", "--is-inside-work-tree"],
                capture_output=True).returncode == 0:
            self.log(f"step 0: clone exists at {self.repo_path}")
            return
        if self.a.skip_clone:
            self.fail("step0", f"--skip-clone given but {self.repo_path} is not a git clone")
            return
        if self.repo_path.exists():
            aside = self.repo_path.with_name(f"{self.repo}.invalid_{datetime.now():%Y%m%d_%H%M%S}")
            self.log(f"step 0: {self.repo_path} is not a git clone; moved to {aside}")
            self.repo_path.rename(aside)
        self.log(f"step 0: cloning https://github.com/{self.owner}/{self.repo}.git")
        git_clone(f"https://github.com/{self.owner}/{self.repo}.git", self.repo_path, self.env)

    def pin(self) -> None:
        if not self.frozen_head:
            self.log("step 0b: no frozen head given; the clone is read at its current HEAD, not the census snapshot")
            return
        try:
            pin_snapshot(self.repo_path, self.frozen_head)
        except RuntimeError as e:
            self.fail("step0b", f"could not pin the clone to {self.frozen_head}: {e}")
            return
        (self.out / "frozen_head_sha.txt").write_text(self.frozen_head + "\n")
        self.log(f"step 0b: HEAD = {self.frozen_head}")

    def reverts(self) -> None:
        (self.out / "reverts").mkdir(exist_ok=True)
        if self.py("step0c", CODE / "reverts" / "compute_reverts.py", "--repo-path", self.repo_path, "--rev", "HEAD",
                   "--out-dir", self.out / "reverts", fatal=False):
            self.log("step 0c: revert pairs done")
        else:
            (self.out / "reverts" / "FAILED").write_text(f"failed {datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ}\n")
            self.log("step 0c failed (recorded in reverts/FAILED); continuing")

    def identities(self) -> None:
        self.py("step0d", CODE / "identity" / "extract_identities.py", "--repo-path", self.repo_path, "--rev", "HEAD",
                "--since", self.a.start_date, "--until", self.a.end_date, "--out", self.out / "identities.parquet")
        self.log("step 0d: identity record done")

    def collection(self) -> None:
        """Steps 1a and 1b at the same time; the early metrics start when 1b is done."""
        procs = {}
        if not self.a.skip_step1a:
            tokens = ["--token-file", self.a.token_file] if self.a.token_file else []
            procs["1a"] = start([PY, "-u", CODE / "repo_collector" / "bug_fix_collector.py", "--owner", self.owner,
                                 "--repo", self.repo, "--repo-path", self.repo_path, "--start-date", self.a.start_date,
                                 "--end-date", self.a.end_date, "--issue-workers", str(self.a.issue_workers),
                                 "--file-extensions", *self.a.extensions, *tokens],
                                self.out / "step1a.log", self.env, cwd=self.collector)
        if not self.a.skip_step1b:
            procs["1b"] = start([PY, "-u", CODE / "repo_collector" / "extract_all_commits.py", "--repo", self.repo_path,
                                 "--output", "results/all_commits.csv", "--repo-name", f"{self.owner}/{self.repo}",
                                 "--extensions", *self.a.extensions, "--start-date", self.a.start_date,
                                 "--end-date", self.a.end_date], self.out / "step1b.log", self.env, cwd=self.collector)
        self.log(f"step 1: running {', '.join(sorted(procs)) or 'nothing'}")
        while procs:
            for step, p in list(procs.items()):
                if p.poll() is None:
                    continue
                rc = finish(p)
                del procs[step]
                if step == "1a":
                    if rc == 0:
                        self.log("step 1a done")
                    elif json_is_valid(self.fix_pyszz) or json_is_valid(self.fix_extended):
                        self.log(f"step 1a exited with {rc} but left valid fixing-commit files; continuing")
                    else:
                        self.fail("step1a", f"bug_fix_collector.py exited with {rc}:\n{tail(self.out / 'step1a.log')}")
                else:
                    if rc == 0:
                        self.log("step 1b done")
                    elif csv_has_rows(self.all_commits):
                        self.log(f"step 1b exited with {rc} but all_commits.csv has rows; continuing")
                    else:
                        self.fail("step1b", f"extract_all_commits.py exited with {rc}:\n{tail(self.out / 'step1b.log')}")
                        continue
                    self.start_early_metrics()
            if procs:
                time.sleep(2)
        if csv_has_rows(self.all_commits):
            self.start_early_metrics()

    def start_early_metrics(self) -> None:
        if self.a.skip_metrics or self.metrics_thread is not None or self.early_metrics.is_file():
            return

        def work() -> None:
            try:
                run_metrics(self.all_commits, self.repo_path, self.early_metrics, self.a.metrics_workers,
                            self.scratch, self.env, self.log)
            except Exception as e:  # noqa: BLE001 - reported at step 4, which falls back to the full computation
                self.metrics_error.append(str(e))

        self.log("step 4 (early): metrics on all_commits.csv while SZZ and the dataset run")
        self.metrics_thread = threading.Thread(target=work, daemon=True)
        self.metrics_thread.start()

    def fix_ladder(self) -> None:
        if self.a.skip_step2 and self.a.skip_step3:
            return
        if not self.github_dir or not (self.github_dir / "prs.parquet").is_file():
            self.fail("step1c", "--github-dir (the GitHub collection stage output of this repository) is required")
            return
        self.py("step1c", CODE / "fix_evidence" / "fix_ladder.py", "--repo-path", self.repo_path, "--rev", "HEAD",
                "--repo-name", f"{self.owner}/{self.repo}", "--corpus", self.all_commits, "--github-dir",
                self.github_dir, "--step1a-pyszz", self.fix_pyszz, "--step1a-bug-reports", self.bug_reports,
                "--out", self.fix_evidence, "--out-pyszz", self.fix_pool)
        self.fix_pyszz = self.fix_pool
        self.log(f"step 1c: {len(json.loads(self.fix_pool.read_text()))} candidate fixes for SZZ")

    def szz(self) -> None:
        out = self.szz_dir / "out"
        if self.a.skip_step2:
            found = sorted(out.glob("bic_rszz_*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
            found = [p for p in found if not p.name.endswith(".validation.json")]
            if found:
                self.szz_output = found[0]
            elif not self.fix_pyszz.is_file() or not json.loads(self.fix_pyszz.read_text()):
                out.mkdir(parents=True, exist_ok=True)
                self.szz_output = out / "bic_rszz_merged.json"
                self.szz_output.write_text("[]\n")
            else:
                self.fail("step2", "--skip-step2 given but no previous SZZ output exists")
            return
        if not self.fix_pyszz.is_file():
            self.fail("step2", f"{self.fix_pyszz} not found")
            return
        (self.szz_dir / "input").mkdir(parents=True, exist_ok=True)
        out.mkdir(parents=True, exist_ok=True)
        shutil.copy2(self.fix_pyszz, self.szz_dir / "input")
        shutil.copy2(self.a.szz_conf, self.szz_dir / "input")
        if not json.loads(self.fix_pyszz.read_text()):
            self.szz_output = out / "bic_rszz_merged.json"
            self.szz_output.write_text("[]\n")
            self.log("step 2: no candidate fixes; empty SZZ output")
            return
        if not (self.a.pyszz_dir / "main.py").is_file():
            self.fail("step2", f"no pySZZ at {self.a.pyszz_dir} (see SZZ/README.md)")
            return
        try:
            self.szz_output = run_szz(self.fix_pyszz, self.a.szz_conf.resolve(), self.repos_base, out,
                                      self.a.szz_workers, self.a.pyszz_dir.resolve(), self.scratch, self.env, self.log)
        except StepError as e:
            self.fail("step2", str(e))
            return
        inducing = {h for c in json.loads(self.szz_output.read_text()) for h in (c.get("inducing_commit_hash") or [])}
        self.log(f"step 2: {len(inducing)} bug-inducing commits")

    def dataset(self) -> None:
        if self.a.skip_step3:
            return
        missing = [p.name for p in (self.all_commits, self.fix_pyszz, self.szz_output or Path("-")) if not p.is_file()]
        if missing:
            self.fail("step3", f"missing inputs: {', '.join(missing)}")
            return
        self.py("step3", CODE / "dataset_builder" / "create_dataset.py", "--all-commits", self.all_commits,
                "--fixing-commits", self.fix_pyszz, "--szz-output", self.szz_output, "--fix-evidence",
                self.fix_evidence, "--output", self.complete, cwd=self.builder)
        self.log(f"step 3: dataset of {sum(1 for _ in open(self.complete, 'rb')) - 1} commits")

    def ai_attribution(self) -> None:
        if self.a.skip_step3b or not self.complete.is_file():
            self.log("step 3b: skipped")
            return
        details = self.a.ai_details_dir
        matches = sorted(set(details.glob(f"{self.owner}_{self.repo}__*.csv")) |
                         set(details.glob(f"{self.owner}-{self.repo}__*.csv"))) if details else []
        if len(matches) > 1:
            self.fail("step3b", f"several AI detail files (several scans): {[m.name for m in matches]}")
            return
        if not matches:
            if self.a.allow_missing_ai_details:
                self.log("step 3b: no AI detail file; continuing without AI attribution (--allow-missing-ai-details)")
            else:
                self.fail("step3b", f"no AI detail file for {self.owner}/{self.repo} in {details}")
            return
        tmp = Path(f"{self.complete}.tmp")
        if not self.py("step3b", CODE / "dataset_builder" / "lookup_ai_commits.py", "--input", self.complete,
                       "--output", tmp, "--details-dir", details, "--repo-name", f"{self.owner}/{self.repo}",
                       cwd=self.builder):
            tmp.unlink(missing_ok=True)
            return
        os.replace(tmp, self.complete)
        self.log(f"step 3b: AI attribution from {matches[0].name}")
        if self.frozen_head:
            args = ["--repo-path", self.repo_path, "--details-file", matches[0], "--observation-end", self.a.end_date,
                    "--owner", self.owner, "--repo", self.repo, "--rev", self.frozen_head,
                    "--report", self.out / "detection_consistency.json"]
            if self.a.declared_trailers_file:
                args += ["--declared-trailers-file", self.a.declared_trailers_file]
            self.py("step3c", CODE / "dataset_builder" / "check_detection_consistency.py", *args)
            self.log("step 3c: 0 differences between detection and pipeline")

    def metrics(self) -> None:
        if self.a.skip_metrics:
            return
        if not self.complete.is_file():
            self.fail("step4", f"{self.complete} not found")
            return
        if self.metrics_thread is not None:
            self.metrics_thread.join()
        if self.early_metrics.is_file() and self.py(
                "step4", CODE / "dataset_builder" / "merge_metrics_into_dataset.py", "--dataset", self.complete,
                "--metrics", self.early_metrics, "--output", self.final, fatal=False) and self.final.is_file():
            self.log("step 4: early metrics joined onto the dataset")
            return
        self.log(f"step 4: early metrics unavailable ({'; '.join(self.metrics_error) or 'join failed'}); "
                 "computing the metrics on the dataset")
        try:
            run_metrics(self.complete, self.repo_path, self.final, self.a.metrics_workers, self.scratch, self.env,
                        self.log)
        except StepError as e:
            self.fail("step4", str(e))

    def validate(self) -> bool:
        (self.out / "SUCCESS").unlink(missing_ok=True)
        args = ["--dataset", self.final, "--owner", self.owner, "--repo", self.repo,
                "--json", self.out / "final_validation.json"]
        if self.a.ai_details_dir:
            args += ["--details-dir", self.a.ai_details_dir]
        if self.a.allow_zero_ai:
            args.append("--allow-zero-ai")
        if not self.py("validation", CODE / "validate_repo_output.py", *args, fatal=False):
            self.log(f"validation FAILED; no SUCCESS marker:\n{tail(self.out / 'validation.log')}")
            return False
        m = ["write", "--stage", "dataset_pipeline", "--out-dir", self.out,
             "--code-dir", CODE, "--code-dir", PACKAGE_ROOT / "shared", "--code-dir", PACKAGE_ROOT / "ai_detection" / "code",
             "--code-dir", PACKAGE_ROOT / "github_collection" / "code", "--config", self.a.szz_conf.resolve(),
             "--snapshot", f"{self.owner}/{self.repo}={self.frozen_head or 'unpinned'}",
             "--param", f"start_date={self.a.start_date}", "--param", f"end_date={self.a.end_date}"]
        if self.github_dir:
            for n in ("repository.json", "commits.parquet", "prs.parquet", "pr_details.parquet", "issues.parquet"):
                if (self.github_dir / n).is_file():
                    m += ["--input", self.github_dir / n]
        outputs = [self.all_commits, self.fix_pyszz, self.fix_evidence, *sorted((self.szz_dir / "input").glob("*")),
                   self.szz_output, self.complete, self.final, self.out / "identities.parquet",
                   *sorted((self.out / "reverts").glob("*")), self.out / "final_validation.json"]
        for f in outputs:
            if f and Path(f).is_file():
                m += ["--output", f]
        if not self.py("manifest", PACKAGE_ROOT / "shared" / "provenance.py", *m, fatal=False):
            self.log("provenance manifest not written; no SUCCESS marker")
            return False
        (self.out / "SUCCESS").write_text("success\n")
        self.log("validation passed; manifest and SUCCESS written")
        return True

    def run(self) -> bool:
        t0 = time.time()
        self.log(f"pipeline for {self.owner}/{self.repo} on {socket.gethostname()}; window {self.a.start_date} to "
                 f"{self.a.end_date}; output {self.out}")
        if shutil.which("srcml", path=self.env["PATH"]) is None and not self.a.skip_step2:
            raise StepError("srcml is not on the PATH (or give --srcml-home)")
        if self.early_metrics.is_file():
            self.log("step 4 (early): metrics of a previous attempt found; reused")
        self.repos_base.mkdir(parents=True, exist_ok=True)
        for step in (self.clone, self.pin, self.reverts, self.identities, self.collection, self.fix_ladder, self.szz,
                     self.dataset, self.ai_attribution, self.metrics):
            step()
        ok = self.validate()
        self.log(f"pipeline {'finished' if ok else 'finished WITHOUT validation'} in {(time.time() - t0) / 3600:.2f} h")
        return ok


# --- several repositories --------------------------------------------------------------------------------------

def read_repos(path: Path) -> list[tuple[str, str]]:
    out = []
    for line in path.read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            owner, _, repo = line.replace("/", ",").partition(",")
            out.append((owner.strip(), repo.strip()))
    return out


def run_many(a: argparse.Namespace) -> int:
    import preflight
    repos = read_repos(a.repos_file)
    env = {k: str(v) for k, v in {"FROZEN_HEADS_FILE": a.frozen_heads, "GITHUB_STAGE_DIR": a.github_stage_dir,
                                  "AI_DETAILS_DIR": a.ai_details_dir,
                                  "DECLARED_TRAILERS_FILE": a.declared_trailers_file}.items() if v}
    errors, rows = preflight.check_inputs(repos, env, "full" if not a.skip_step3b else "partial", a.end_date)
    tool_errors, _ = preflight.check_tools()
    bad = [f"{name}: {'; '.join(p)}" for name, p in rows if p]
    if errors or tool_errors or bad:
        print("pre-flight FAILED; nothing run:\n  " + "\n  ".join(errors + tool_errors + bad))
        return 1
    failures = []
    for owner, repo in repos:
        out = a.results_dir / f"{owner}_{repo}"
        if (out / "SUCCESS").is_file():
            print(f"{owner}/{repo}: already validated; skipped")
            continue
        if out.exists():
            aside = a.results_dir / "failed_attempts" / f"{owner}_{repo}_{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}"
            aside.parent.mkdir(parents=True, exist_ok=True)
            out.rename(aside)
            print(f"{owner}/{repo}: previous partial result moved to {aside}")
        head = frozen_head_for(a.frozen_heads, f"{owner}/{repo}") if a.frozen_heads else None
        gh = a.github_stage_dir / "repos" / f"{owner}__{repo}" if a.github_stage_dir else None
        try:
            if not Pipeline(a, owner, repo, out, head, gh).run():
                failures.append(f"{owner}/{repo}")
        except Exception as e:  # noqa: BLE001 - one repository's failure must not stop the others
            print(f"{owner}/{repo}: FAILED: {e}")
            failures.append(f"{owner}/{repo}")
    print(f"{len(repos) - len(failures)} of {len(repos)} repositories validated; failed: {failures or 'none'}")
    return 1 if failures else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    one = ap.add_argument_group("one repository")
    one.add_argument("--owner")
    one.add_argument("--repo")
    one.add_argument("--output-dir", type=Path, help="default: results/OWNER_REPO")
    one.add_argument("--frozen-head", help="census snapshot (frozen_head_sha of the detection run)")
    one.add_argument("--github-dir", type=Path, help="GitHub collection stage output of this repository "
                                                      "(GITHUB/repos/OWNER__REPO)")
    many = ap.add_argument_group("several repositories")
    many.add_argument("--repos-file", type=Path, help="one owner/repo (or owner,repo) per line")
    many.add_argument("--results-dir", type=Path, default=Path("results"))
    many.add_argument("--frozen-heads", type=Path, help="CSV full_name,frozen_head_sha of the detection run")
    many.add_argument("--github-stage-dir", type=Path, help="--out-dir of github_collection/code/collect.py")
    ap.add_argument("--end-date", required=True, help="end of observation D (YYYY-MM-DD), the detection's")
    ap.add_argument("--start-date", default="2018-01-01")
    ap.add_argument("--extensions", nargs="+", default=[".java"])
    ap.add_argument("--repos-dir", type=Path, default=Path("repos"), help="clones, as REPOS_DIR/OWNER/REPO")
    ap.add_argument("--ai-details-dir", type=Path, help="per-repository detection details (results/details)")
    ap.add_argument("--declared-trailers-file", type=Path, help="declared trailers used by detection (JSON object)")
    ap.add_argument("--token-file", type=Path, help="GitHub tokens (step 1a)")
    ap.add_argument("--pyszz-dir", type=Path, default=CODE / "SZZ" / "pyszz_v2", help="patched pySZZ (SZZ/README.md)")
    ap.add_argument("--szz-conf", type=Path, default=CODE / "SZZ" / "rszz_study.yml")
    ap.add_argument("--srcml-home", type=Path, help="srcML installation, when srcml is not on the PATH")
    ap.add_argument("--scratch-dir", type=Path, help="temporary clones and chunks (default: the system temp dir)")
    ap.add_argument("--issue-workers", type=int, default=0, help="step 1a (0: from the number of tokens)")
    ap.add_argument("--szz-workers", type=int, default=4)
    ap.add_argument("--metrics-workers", type=int, default=4)
    ap.add_argument("--allow-missing-ai-details", action="store_true")
    ap.add_argument("--allow-zero-ai", action="store_true", help="accept a dataset without AI-attributed commits")
    ap.add_argument("--continue-on-error", action="store_true")
    for s, h in (("clone", "require an existing clone"), ("step1a", "reuse step 1a's files"),
                 ("step1b", "reuse all_commits.csv"), ("step2", "reuse the SZZ output"),
                 ("step3", "reuse the dataset"), ("step3b", "no AI attribution"), ("metrics", "no metrics")):
        ap.add_argument(f"--skip-{s}", action="store_true", help=h)
    a = ap.parse_args()
    if a.repos_file:
        return run_many(a)
    if not (a.owner and a.repo):
        ap.error("give --owner and --repo, or --repos-file")
    if not a.skip_step3b and not a.ai_details_dir:
        ap.error("--ai-details-dir is required (or --skip-step3b)")
    out = a.output_dir or Path("results") / f"{a.owner}_{a.repo}"
    try:
        return 0 if Pipeline(a, a.owner, a.repo, out, a.frozen_head, a.github_dir).run() else 1
    except StepError as e:
        print(f"pipeline stopped: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
