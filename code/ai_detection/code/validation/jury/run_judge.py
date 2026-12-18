#!/usr/bin/env python3
"""Run one Ollama model and prompt on blind input rows.

Each item receives --runs judgements at temperature zero. The run records
model and prompt identifiers. Use --expected-digest to check the model
before inference. An invalid reply counts as UNCLEAR. A failed request
without a reply can be retried on resume.

The jury README gives the study settings for each run.
Keep the raw responses and commit metadata private.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

from prompts import LABELS, ROLE_LABEL, get_prompt, get_schema  # noqa: E402
from rule_glosses import gloss  # noqa: E402

csv.field_size_limit(2**31 - 1 if sys.platform == "win32" else sys.maxsize)
FORBIDDEN = ("label", "note", "gold", "reviewer", "manual", "verdict")
# The user message: what the human annotators saw in the dashboard.
USER_TEMPLATE = (
    "Repository: {repo}\n"
    "Commit date: {date}\n"
    "Author: {author}\n"
    "Committer: {committer}\n\n"
    "Why the detector flagged this commit:\n{evidence}\n\n"
    "=== COMMIT MESSAGE{note} ===\n{message}\n"
)
CUT = "\n...[CUT]...\n"
WINDOW = 700                      # characters on each side of a matched text (evidence_window)
TRAILER = re.compile(r"^[A-Za-z][A-Za-z0-9-]*: ")


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def trailer_block(message: str) -> str:
    """The last paragraph of the message when it holds trailers ("Key: value" lines), else empty."""
    last = message.rstrip().rsplit("\n\n", 1)[-1]
    return last if any(TRAILER.match(line) for line in last.splitlines()) else ""


def fit_message(message: str, spans_json: str, max_chars: int, option: str) -> tuple[str | None, str]:
    """(message to send, or None when excluded; what was done)."""
    if len(message) <= max_chars or option == "full":
        return message, "whole"
    if option == "exclude":
        return None, "excluded_over_cap"
    if option == "head_tail":
        half = max_chars // 2
        return message[:half] + CUT + message[-half:], "head_tail"
    if option == "evidence_window":
        subject = message.split("\n", 1)[0]
        trailers = trailer_block(message)[: max_chars // 4]
        spans = sorted((int(s[0]), int(s[1])) for s in json.loads(spans_json or "[]") if s and s[0] is not None)
        windows: list[list[int]] = []
        for start, end in spans:
            lo, hi = max(0, start - WINDOW), min(len(message), end + WINDOW)
            if windows and lo <= windows[-1][1]:
                windows[-1][1] = max(windows[-1][1], hi)
            else:
                windows.append([lo, hi])
        budget = max_chars - len(subject) - len(trailers)
        parts = [subject]
        for lo, hi in windows:
            if budget <= 0:
                break
            parts.append(message[lo:min(hi, lo + budget)])
            budget -= hi - lo
        if trailers:
            parts.append(trailers)
        return CUT.join(parts), "evidence_window"
    raise ValueError(f"unknown judge input option: {option}")


def user_message(row: dict, message: str, fitted: str) -> str:
    evidence = [e for e in json.loads(row.get("ai_evidence_json") or "[]") if e.get("strength") == "ambiguous"]
    lines = []
    for e in evidence:
        rule = (e.get("rule_id") or "").split("|")[0]
        lines.append(f"- {rule}: {gloss(rule)} Matched text: {str(e.get('value') or '')[:300]}")
    who = lambda n, m: f"{row.get(n) or ''} <{row.get(m) or ''}>".strip()  # noqa: E731
    note = "" if fitted == "whole" else " (excerpts of a long message; [CUT] marks the cuts)"
    return USER_TEMPLATE.format(repo=row["full_name"], date=str(row.get("commit_date", ""))[:19],
                                author=who("author_name", "author_email"),
                                committer=who("committer_name", "committer_email"),
                                evidence="\n".join(lines) or "- (none)", note=note, message=message)


def read_items(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        fields = list(reader.fieldnames or [])
        rows = list(reader)
    leaks = [f for f in fields if f.lower().startswith("llm_") or f.upper() == "FP"
             or any(x in f.lower() for x in FORBIDDEN)]
    if leaks:
        raise SystemExit(f"the judge input is not blind: {leaks}")
    for need in ("full_name", "commit_hash", "commit_message", "ai_evidence_json"):
        if need not in fields:
            raise SystemExit(f"the judge input lacks {need}")
    keys = [(r["full_name"], r["commit_hash"]) for r in rows]
    if len(set(keys)) != len(keys):
        raise SystemExit("the judge input has duplicate commits")
    return rows


def api(endpoint: str, route: str, payload: dict | None, timeout: int) -> dict:
    req = urllib.request.Request(endpoint.rstrip("/") + route, method="GET" if payload is None else "POST",
                                 data=None if payload is None else json.dumps(payload).encode(),
                                 headers={"content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def resolve(endpoint: str, model: str, timeout: int) -> dict:
    tags = api(endpoint, "/api/tags", None, timeout).get("models") or []
    hit = next((m for m in tags if model in (m.get("name"), m.get("model"))), None)
    if hit is None:
        raise SystemExit(f"model {model!r} is not installed")
    shown = api(endpoint, "/api/show", {"model": model}, timeout)
    details = hit.get("details") or shown.get("details") or {}
    return {"model": model, "digest": hit.get("digest", ""), "family": details.get("family", ""),
            "capabilities": shown.get("capabilities") or [],
            "families": details.get("families"), "parameter_size": details.get("parameter_size"),
            "quantization": details.get("quantization_level"),
            "template_sha256": sha256(str(shown.get("template", ""))),
            "ollama_version": api(endpoint, "/api/version", None, timeout).get("version")}


def parse(text: str) -> dict:
    """The judgement in the answer: label and reason, and the role (hybrid prompt). A role that disagrees with the
    label gives UNCLEAR, recorded with role_mismatch."""
    for m in re.finditer(r"\{", text or ""):
        try:
            value, _ = json.JSONDecoder().raw_decode(text[m.start():])
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            label = str(value.get("label", "")).strip().upper()
            if label not in LABELS:
                continue
            out = {"label": label, "reason": str(value.get("reason", ""))[:500], "role": "", "role_mismatch": False}
            if "role" in value:
                role = str(value.get("role", "")).strip().lower()
                out["role"] = role
                if ROLE_LABEL.get(role) != label:
                    out.update(label="UNCLEAR", role_mismatch=True)
            return out
    raise ValueError("no valid judgement in the response")


def think_mode(option: str, capabilities: list) -> bool | None:
    """True or False to send as `think`, or None to leave it out (a model without thinking may refuse the key)."""
    can = "thinking" in (capabilities or [])
    if option == "auto":
        return True if can else None
    return (option == "on") if can else None


def judge(endpoint: str, payload: dict, retries: int, timeout: int) -> dict:
    last = None
    for attempt in range(retries):
        try:
            return api(endpoint, "/api/generate", payload, timeout)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last = exc
            time.sleep(2 ** attempt)
    raise last


def run(items: list[dict], cfg: dict, out: Path, endpoint: str) -> list[dict]:
    system = get_prompt(cfg["prompt_variant"])
    schema = get_schema(cfg["prompt_variant"])
    resolved = resolve(endpoint, cfg["model"], cfg["timeout"])
    if cfg.get("expected_digest") and resolved["digest"] != cfg["expected_digest"]:
        raise SystemExit(f"digest {resolved['digest']} differs from the frozen {cfg['expected_digest']}")
    think = think_mode(cfg.get("think", "auto"), resolved.get("capabilities"))
    freeze = {**cfg, **resolved, "prompt_sha256": sha256(system), "schema": schema, "temperature": 0.0,
              "think_sent": think, "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    (out / "done").mkdir(parents=True, exist_ok=True)
    (out / "run_config.json").write_text(json.dumps(freeze, indent=2) + "\n")

    def one(item: dict, k: int) -> dict:
        key = sha256(item["full_name"] + "\0" + item["commit_hash"])[:16]
        ck = out / "done" / f"{key}_r{k}.json"
        if ck.exists():
            return json.loads(ck.read_text())
        message, fitted = fit_message(item.get("commit_message") or "", item.get("ai_spans_json", ""),
                                      cfg["max_chars"], cfg["input_cap"])
        rec = {"full_name": item["full_name"], "commit_hash": item["commit_hash"], "run": k,
               "model": resolved["model"], "digest": resolved["digest"], "family": resolved["family"],
               "prompt_variant": cfg["prompt_variant"], "prompt_sha256": freeze["prompt_sha256"],
               "input": fitted, "message_chars": len(item.get("commit_message") or "")}
        if message is None:
            rec.update(llm_label="", status="excluded_over_cap")
        else:
            user = user_message(item, message, fitted)
            payload = {"model": cfg["model"], "system": system, "prompt": user, "stream": False,
                       "format": schema, "keep_alive": "30m",
                       "options": {"temperature": 0.0, "seed": cfg["seed"], "num_ctx": cfg["num_ctx"],
                                   "num_predict": cfg["num_predict"]}}
            if think is not None:
                payload["think"] = think
            try:
                resp = judge(endpoint, payload, cfg["retries"], cfg["timeout"])
            except Exception as exc:  # noqa: BLE001 -- no answer from the server: not kept, asked again on resume
                rec.update(llm_label="", status=f"error: {type(exc).__name__}: {str(exc)[:200]}")
                return rec
            rec.update(user_sha256=sha256(user), prompt_tokens=resp.get("prompt_eval_count"),
                       output_tokens=resp.get("eval_count"), thinking_chars=len(resp.get("thinking") or ""),
                       done_reason=resp.get("done_reason"),
                       context_full=bool((resp.get("prompt_eval_count") or 0) >= cfg["num_ctx"]))
            try:
                j = parse(resp.get("response", ""))
                rec.update(llm_label=j["label"], llm_reason=j["reason"], llm_role=j["role"],
                           role_mismatch=j["role_mismatch"], status="ok")
            except ValueError:
                # The model answered without a valid judgement: one attempt, kept, counted as an UNCLEAR vote.
                rec.update(llm_label="", status="invalid_answer", response_head=(resp.get("response") or "")[:300])
        ck.write_text(json.dumps(rec) + "\n")
        return rec

    tasks = [(item, k) for item in items for k in range(1, cfg["runs"] + 1)]
    with ThreadPoolExecutor(max_workers=max(1, int(cfg.get("concurrency", 1)))) as ex:
        rows = list(ex.map(lambda t: one(*t), tasks))
    with (out / "judgements.csv").open("w", newline="", encoding="utf-8") as fh:
        fields = sorted({k for r in rows for k in r})
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    return rows


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--items", type=Path, required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--prompt-variant", required=True)
    ap.add_argument("--runs", type=int, required=True)
    ap.add_argument("--input-cap", required=True, choices=["full", "evidence_window", "head_tail", "exclude"])
    ap.add_argument("--max-chars", type=int, default=20000)
    ap.add_argument("--num-ctx", type=int, default=16384)
    ap.add_argument("--num-predict", type=int, default=4096, help="output limit, thinking included")
    ap.add_argument("--think", choices=["auto", "on", "off"], default="auto",
                    help="auto: think when the model can (Ollama capabilities); recorded in run_config.json")
    ap.add_argument("--concurrency", type=int, default=1, help="requests at a time (OLLAMA_NUM_PARALLEL)")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--expected-digest", default=None, help="the frozen digest (required when applying the jury)")
    ap.add_argument("--retries", type=int, default=3)
    ap.add_argument("--timeout", type=int, default=900)
    ap.add_argument("--endpoint", default=os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434"))
    ap.add_argument("--backend", default="", help="the inference backend reported by the server, recorded")
    ap.add_argument("--out-dir", type=Path, required=True)
    a = ap.parse_args()
    cfg = {"model": a.model, "prompt_variant": a.prompt_variant, "runs": a.runs, "input_cap": a.input_cap,
           "max_chars": a.max_chars, "num_ctx": a.num_ctx, "num_predict": a.num_predict, "seed": a.seed,
           "expected_digest": a.expected_digest, "retries": a.retries, "timeout": a.timeout, "think": a.think,
           "concurrency": a.concurrency, "backend": a.backend}
    rows = run(read_items(a.items), cfg, a.out_dir, a.endpoint)
    errors = sum(r["status"].startswith("error") for r in rows)
    invalid = sum(r["status"] == "invalid_answer" for r in rows)
    print(f"{len(rows)} judgements, {invalid} invalid answers, {errors} errors -> {a.out_dir}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
