#!/usr/bin/env python3
"""Identify attribution evidence in Git identities, trailers and messages.

Approved matches take precedence. Report unknown signatures separately.
PR evidence, candidate review and eligibility are handled downstream.
"""
from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

try:
    from . import agent_catalogue as C
except ImportError:  # direct script execution
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import agent_catalogue as C  # type: ignore[no-redef]

APPROVED, CANDIDATE, NOT_ATTRIBUTED = 1, -1, 0


@dataclass(frozen=True)
class Evidence:
    rule_id: str
    scope: str          # author, committer, trailer or message
    agent: str          # agent family; "" when only a model is named
    model: str          # model family; "" when an agent is named
    strength: str       # "approved" or "ambiguous" (candidate)
    value: str = ""


@dataclass
class Detection:
    state: int                                     # 1, -1 or 0
    rules: list = field(default_factory=list)      # every rule id that fired ("rule|reason" for a downgrade)
    agents: list = field(default_factory=list)     # agents behind the deciding evidence
    mode: str = ""                                 # HCA only: agent_account, co_author or message
    submode: str = ""                              # "review_suggestion" when only an AI review bot attributes it
    unknown_ai_like: bool = False                  # unidentifiable AI-like signature: held out of both arms
    evidence: list = field(default_factory=list)   # [{rule_id, scope, agent, strength, value}]; agent = the
                                                   # model family when only a model is named
    spans: list = field(default_factory=list)      # [[start, end, rule_id]] character offsets in the message

    def evidence_json(self) -> str:
        return json.dumps(self.evidence, sort_keys=True)

    def spans_json(self) -> str:
        return json.dumps(self.spans)


# Stage 1: message and identity rules.

_TRAILER = re.compile(r"^(?P<token>[A-Za-z][A-Za-z0-9-]*):[ \t]+(?P<value>\S.*)$")
_NAME_EMAIL = re.compile(r"^(?P<name>.*?)\s*<(?P<email>[^<>]+)>\s*$")
_CHERRY_PICK = re.compile(r"^\(cherry picked from commit [0-9a-f]{7,64}\)$", re.I)
_AUTHORSHIP_LINE = re.compile(
    r"^(?P<token>co-authored-by|assisted-by|generated-by|made-with):[ \t]+(?P<value>\S.*)$", re.I | re.M)
_MERGE_BRANCHES: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    ("message:copilot-head-branch", "copilot", re.compile(r"\bhead:copilot/", re.I)),
    ("message:copilot-from-branch", "copilot", re.compile(r"\bfrom\s+copilot/", re.I)),
    ("message:cursor-head-branch", "cursor", re.compile(r"\bhead:cursor/", re.I)),
)
_ATTRIBUTION_PHRASE = re.compile(
    r"\b(?:generated|written|created|assisted|suggested|made)(?:[\s_-]+)(?:by|with)\s*:?\s*(?P<value>.{1,100})", re.I)
_CONTEXT_PHRASE = re.compile(
    r"\b(?:using|via|with\s+(?:the\s+)?help\s+of|thanks\s+to)\s*:?\s*(?P<value>.{1,100})", re.I)
_TOOL_MARKER = re.compile(r"\btool\s*:\s*(?P<value>[^\n]{1,100})", re.I)
_MODEL_MARKER = re.compile(r"\bmodel\s*:\s*(?P<value>[^\n]{1,100})", re.I)
_AI_GENERATED = re.compile(r"\bai[\s-](?:generated|assisted)\b", re.I)
_AI_TEMPLATE = re.compile(
    r"(?:used\s+ai|ai\s+used|with\s+ai|via\s+ai|using\s+ai|ai\s+tools?)"
    r"[^\w]{0,4}[\s:=\-]{0,4}(?:yes|true|✓|x|1|\[x\])\b", re.I | re.S)
_AIDER_PREFIX = re.compile(r"^\s*aider:\s+", re.I)
_AIDER_NAME_SUFFIX = re.compile(r"(?:^|\s)\(aider\)\s*$", re.I)


def _email_domain(email: str) -> str:
    parts = (email or "").strip().lower().rsplit("@", 1)
    return parts[1] if len(parts) == 2 else ""


def _login_from_display_name(name: str) -> str:
    normalized = (name or "").strip().lower().replace("[bot]", "")
    normalized = re.sub(r"[^a-z0-9]+", "-", normalized).strip("-")
    if normalized in C.AGENT_LOGINS:
        return normalized
    for login in sorted(C.AGENT_LOGINS, key=len, reverse=True):
        if re.search(rf"(?:^|-){re.escape(login)}(?:-|$)", normalized):
            return login
    return ""


def _is_verified_login(login: str, email: str) -> bool:
    login = (login or "").lower()
    if login not in C.AGENT_LOGINS:
        return False
    domain = _email_domain(email)
    return domain in C.NOREPLY_DOMAINS or domain in C.AGENT_LOGIN_DOMAINS.get(login, frozenset())


def _agents_in(text: str) -> list[str]:
    return [agent for agent, pattern in C.MESSAGE_AGENT_PATTERNS if pattern.search(text or "")]


def _models_in(text: str) -> list[str]:
    return [model for model, pattern in C.MODEL_PATTERNS if pattern.search(text or "")]


def _first_agent(text: str) -> str:
    agents = _agents_in(text)
    return agents[0] if agents else ""


def extract_terminal_trailers(message: str) -> list[tuple[str, str]]:
    """The final contiguous ``Token: value`` block of a message, as (lower-case token, value) pairs.

    A trailing ``(cherry picked from commit ...)`` line and a trailing ``# Conflicts:`` block are skipped.
    """
    lines = (message or "").splitlines()
    while lines and not lines[-1].strip():
        lines.pop()
    if lines and _CHERRY_PICK.match(lines[-1].strip()):
        lines.pop()
        while lines and not lines[-1].strip():
            lines.pop()
    if lines and lines[-1].lstrip().startswith("#"):
        conflict_block: list[str] = []
        while lines and lines[-1].lstrip().startswith("#"):
            conflict_block.append(lines.pop().strip())
        if not any(line.lower().startswith("# conflicts:") for line in conflict_block):
            lines.extend(reversed(conflict_block))

    trailers: list[tuple[str, str]] = []
    started = False
    for raw_line in reversed(lines):
        stripped = raw_line.strip()
        if not stripped:
            if started:
                break
            continue
        match = _TRAILER.match(stripped)
        if not match:
            break
        started = True
        trailers.append((match.group("token").lower(), match.group("value").strip()))
    trailers.reverse()
    return trailers


def _add(store: list[Evidence], item: Evidence) -> None:
    if item not in store:
        store.append(item)


def _identity_evidence(role: str, name: str, email: str) -> list[Evidence]:
    """Author or committer: a verified agent login or agent domain (approved), or Aider's name suffix."""
    if not email or C.is_automation_email(email):
        return []
    email_login = C.login_from_email(email)
    display_login = _login_from_display_name(name)
    agent = _first_agent(f"{name} {email}")
    if display_login and email_login in C.AGENT_LOGINS and _is_verified_login(email_login, email):
        return [Evidence(f"{role}:verified-login:{email_login}", role, agent or display_login, "", "approved",
                         email.lower())]
    domain = _email_domain(email)
    if display_login and domain in C.AGENT_DOMAINS:
        return [Evidence(f"{role}:verified-domain:{domain}", role, agent or display_login, "", "approved",
                         email.lower())]
    if _AIDER_NAME_SUFFIX.search(name or ""):
        return [Evidence(f"{role}:aider-name-suffix", role, "aider", "", "ambiguous", name)]
    return []


def _named_evidence(rule_prefix: str, scope: str, value: str) -> list[Evidence]:
    """One candidate evidence per agent name and per model name in ``value``."""
    evidence = [Evidence(f"{rule_prefix}:agent:{agent}", scope, agent, "", "ambiguous", value)
                for agent in _agents_in(value)]
    evidence += [Evidence(f"{rule_prefix}:model:{model}", scope, "", model, "ambiguous", value)
                 for model in _models_in(value)]
    return evidence


def _trailer_evidence(token: str, value: str) -> list[Evidence]:
    """Evidence of one trailer line (lower-case token)."""
    agents = _agents_in(value)
    if token in {"co-authored-by", "assisted-by"}:
        identity = _NAME_EMAIL.match(value)
        if identity:
            name = identity.group("name").strip()
            email = identity.group("email").strip()
            if C.is_automation_email(email):
                return []
            login = C.login_from_email(email)
            agent = _first_agent(f"{name} {email}")
            if login in C.AGENT_LOGINS and _is_verified_login(login, email):
                return [Evidence(f"trailer:{token}:verified-login:{login}", "trailer", agent or login, "",
                                 "approved", email.lower())]
            domain = _email_domain(email)
            if domain in C.AGENT_DOMAINS and agent:
                return [Evidence(f"trailer:{token}:verified-domain:{domain}", "trailer", agent, "", "approved",
                                 email.lower())]
            if agents or "[bot]" in email.lower():
                return [Evidence(f"trailer:{token}:unverified-identity", "trailer", agent or "unknown-bot", "",
                                 "ambiguous", value)]
        elif agents or "[bot]" in value.lower():
            return [Evidence(f"trailer:{token}:name-only", "trailer", agents[0] if agents else "unknown-bot", "",
                             "ambiguous", value)]
    if token in {"generated-by", "made-with"}:
        return _named_evidence(f"trailer:{token}", "trailer", value)
    if token == "agent-logs-url" and "github.com" in value.lower() and "/sessions/" in value.lower():
        return [Evidence("trailer:agent-logs-url:github-session", "trailer", "copilot", "", "ambiguous", value)]
    return []


def _message_evidence(message: str) -> list[Evidence]:
    """Candidate evidence in the message text: authorship lines outside the final trailer block, agent branch
    names, attribution and context phrases, tool and model markers, "AI-generated" and AI-use templates."""
    evidence: list[Evidence] = []
    terminal = set(extract_terminal_trailers(message))

    for match in _AUTHORSHIP_LINE.finditer(message):
        token = match.group("token").lower()
        value = match.group("value").strip()
        if (token, value) in terminal:
            continue
        for item in _trailer_evidence(token, value):
            _add(evidence, Evidence(f"message:nonterminal-{token}:{item.agent or item.model or 'unknown'}",
                                    "message", item.agent, item.model, "ambiguous", value))

    for rule_id, agent, pattern in _MERGE_BRANCHES:
        if pattern.search(message):
            _add(evidence, Evidence(rule_id, "message", agent, "", "ambiguous", ""))

    if _AIDER_PREFIX.search(message):
        _add(evidence, Evidence("message:aider-prefix", "message", "aider", "", "ambiguous",
                                message.splitlines()[0]))

    for match in _TOOL_MARKER.finditer(message):
        for item in _named_evidence("message:tool-marker", "message", match.group("value")):
            if item.agent:
                _add(evidence, item)

    for match in _MODEL_MARKER.finditer(message):
        for item in _named_evidence("message:model-marker", "message", match.group("value")):
            if item.model:
                _add(evidence, item)

    for match in _ATTRIBUTION_PHRASE.finditer(message):
        for item in _named_evidence("message:explicit-attribution", "message", match.group(0)):
            _add(evidence, item)

    for match in _CONTEXT_PHRASE.finditer(message):
        for item in _named_evidence("message:explicit-context", "message", match.group(0)):
            if item.agent or item.model:
                _add(evidence, item)

    found = _AI_GENERATED.search(message)
    if found:
        _add(evidence, Evidence("message:ai-generated-assisted", "message", "", "", "ambiguous", found.group(0)))
    found = _AI_TEMPLATE.search(message)
    if found:
        _add(evidence, Evidence("message:template-ai-confirmed", "message", "", "", "ambiguous", found.group(0)))
    return evidence


def _stage1(message: str, author_name: str, author_email: str, committer_name: str,
            committer_email: str) -> list[Evidence]:
    evidence: list[Evidence] = []
    for item in _identity_evidence("author", author_name, author_email):
        _add(evidence, item)
    for item in _identity_evidence("committer", committer_name, committer_email):
        _add(evidence, item)
    for token, value in extract_terminal_trailers(message):
        for item in _trailer_evidence(token, value):
            _add(evidence, item)
    for item in _message_evidence(message):
        _add(evidence, item)
    return evidence


# Stage 2: catalogue rules.

_IDENTITY_TOKENS = ("co-authored-by", "assisted-by", "co-developed-by")


def _coauthors(trailers) -> list[tuple[str, str]]:
    out = []
    for token, value in trailers:
        if token in _IDENTITY_TOKENS:
            m = _NAME_EMAIL.match(value)
            out.append((m.group("name").strip(), m.group("email").strip().lower()) if m else (value.strip(), ""))
    return out


def _is_review_bot(rule_id: str, value: str) -> bool:
    text = f"{rule_id} {value}".lower()
    return any(b in text for b in C.REVIEW_BOT_LOGINS) or C.noreply_parts(value)[0] in C.REVIEW_BOT_IDS


def _agent_name(ev: Evidence) -> str:
    """The agent of an evidence; the model family when only a model is named; "unknown" otherwise."""
    return ev.agent or C.MODEL_AGENT_NAMES.get(ev.model, ev.model) or "unknown"


def _catalogue_name_agent(name: str) -> str:
    low = (name or "").lower()
    for prefix, family in C.AGENT_NAMES_CA_FAMILY.items():
        if low.startswith(prefix):
            return family
    return low


def _downgrade(ev: Evidence, names_by_email: dict, author: tuple, committer: tuple) -> str | None:
    """Rule id that turns an approved stage-1 evidence into a candidate, or None if it stays approved."""
    rid, email = ev.rule_id, (ev.value or "").lower()
    if "verified-domain" in rid:
        if email in C.AGENT_ADDRESSES_HCA:
            return None
        name = names_by_email.get(email, "") if ev.scope == "trailer" else (author[0] if ev.scope == "author" else committer[0])
        return None if C.AGENT_OR_MODEL_NAME.search(name or "") else "downgrade:vendor-domain-without-agent-name"
    if "verified-login" in rid:
        login = rid.rsplit(":", 1)[-1].lower()
        if login in C.GENERIC_LOGINS:
            ident, _ = C.noreply_parts(email)
            if "[bot]" in email or (ident is not None and (ident in C.AGENT_IDS_HCA or ident in C.REVIEW_BOT_IDS)):
                return None
            return "downgrade:generic-login-without-bot-or-id"
    return None


def _squash_inner_trailers(message: str) -> list[tuple[str, str]]:
    """Trailer block of the last inner commit, right before GitHub's squash separator."""
    lines = (message or "").splitlines()
    out = []
    for i, line in enumerate(lines):
        if C.SQUASH_SEPARATOR.match(line.strip()):
            out.extend(extract_terminal_trailers("\n".join(lines[:i])))
    return out


def _spans(message: str, evidence: list[dict]) -> list[list]:
    """Offsets of each evidence value in the message (case-insensitive; first occurrence)."""
    low = (message or "").lower()
    out = []
    for ev in evidence:
        if ev["scope"] in ("author", "committer") or not ev["value"]:
            continue
        pos = low.find(ev["value"].lower())
        if pos >= 0:
            out.append([pos, pos + len(ev["value"]), ev["rule_id"]])
    return out


def detect_ai_attribution(message: str, author_name: str = "", author_email: str = "",
                          committer_name: str = "", committer_email: str = "", *,
                          declared_trailers: frozenset = frozenset()) -> Detection:
    """Read author, committer and message evidence for one commit.

    Pass lower-case trailer names from the repository's REDIRECT declarations.
    A declared trailer also needs a recognised agent or model in its value.
    """
    msg = message or ""
    author = (author_name or "", (author_email or "").lower())
    committer = (committer_name or "", (committer_email or "").lower())
    trailers = extract_terminal_trailers(msg)
    coauthors = _coauthors(trailers)
    names_by_email = {e: n for n, e in coauthors if e}

    approved, ambiguous, evidence = [], [], []

    def add(kind: str, scope: str, agent: str, rule_id: str, value: str, review: bool = False) -> None:
        (approved if kind == "approved" else ambiguous).append((scope, agent, review))
        evidence.append({"rule_id": rule_id, "scope": scope, "agent": agent, "strength": kind, "value": value})

    # Recheck weak identity matches before accepting them.
    for ev in _stage1(msg, author_name or "", author_email or "", committer_name or "", committer_email or ""):
        review = _is_review_bot(ev.rule_id, ev.value or "")
        agent = _agent_name(ev)
        if ev.strength == "approved":
            reason = _downgrade(ev, names_by_email, author, committer)
            if reason:
                add("ambiguous", ev.scope, agent, f"{ev.rule_id}|{reason}", ev.value or "", review)
            else:
                add("approved", ev.scope, agent, ev.rule_id, ev.value or "", review)
        else:
            add("ambiguous", ev.scope, agent, ev.rule_id, ev.value or "", review)

    # Claude Code session trailer.
    for token, value in trailers:
        if token == "claude-session" and C.CLAUDE_SESSION.match(value):
            add("approved", "trailer", "claude", "trailer:claude-session", value)

    # Agent task links anywhere in the message, except as the value of a Claude-Session trailer (read above).
    for agent, pattern, strength in C.AGENT_TASK_LINKS:
        for m in pattern.finditer(msg):
            line_start = msg.rfind("\n", 0, m.start()) + 1
            if msg[line_start:m.start()].strip().lower() == "claude-session:":
                continue
            add(strength, "message", agent, "message:agent-task-link", m.group(0))
            break

    # Trailers of the last inner commit before GitHub's squash separator, read with the stage-1 trailer rules.
    for token, value in _squash_inner_trailers(msg):
        for ev in _trailer_evidence(token, value):
            add(ev.strength, "trailer", _agent_name(ev), f"squash:inner-trailer|{ev.rule_id}",
                ev.value or value, _is_review_bot(ev.rule_id, ev.value or ""))

    # Repository-declared alternative trailers (REDIRECT): a known agent or model named in the value is HCA.
    for token, value in trailers:
        if token in declared_trailers and C.AGENT_OR_MODEL_NAME.search(value):
            add("approved", "trailer", C.agent_family(C.AGENT_OR_MODEL_NAME.search(value).group(1)),
                "trailer:repository-declared", value)

    # Identities of the author, the committer and the co-authors.
    unknown = False
    for scope, (name, email) in (("author", author), ("committer", committer), *(("trailer", c) for c in coauthors)):
        ident, login = C.noreply_parts(email)
        bare = login.replace("[bot]", "")
        if ident is not None and ident in C.AGENT_IDS_HCA:
            add("approved", scope, C.AGENT_IDS_HCA[ident], "identity:agent-account-id", email)
        elif ident is not None and ident in C.AGENT_IDS_CA:
            add("ambiguous", scope, C.AGENT_IDS_CA[ident], "identity:partial-agent-account", email)
        elif bare in C.AGENT_LOGINS_CA:
            add("ambiguous", scope, "junie", "identity:partial-agent-account", email)
        elif login.endswith("[bot]") and bare in C.AGENT_ACCOUNT_LOGINS:
            add("approved", scope, bare, "identity:catalogue-agent-account", email)
        if email in C.AGENT_ADDRESSES_HCA:
            add("approved", scope, C.AGENT_ADDRESSES_HCA[email], "identity:agent-address", email)
        elif email in C.AGENT_ADDRESSES_CA:
            add("ambiguous", scope, C.AGENT_ADDRESSES_CA[email], "identity:placeholder-agent-address", email)
        dom = email.rsplit("@", 1)[-1] if "@" in email else ""
        if scope == "trailer" and dom in C.VENDOR_DOMAINS and C.AGENT_OR_MODEL_NAME.search(name or ""):
            add("approved", scope, C.VENDOR_DOMAINS[dom], "identity:vendor-domain-model-name", email)
        if scope == "trailer" and C.AGENT_NAMES_CA.match(name or "") and email not in C.AGENT_ADDRESSES_HCA:
            add("ambiguous", scope, _catalogue_name_agent(name), "identity:catalogue-agent-name", name)
        if C.UNKNOWN_AI_LIKE_NAMES.match(name or "") or bare in C.UNKNOWN_AI_LIKE_LOGINS:
            unknown = True

    state = APPROVED if approved else (CANDIDATE if ambiguous else NOT_ATTRIBUTED)
    pool = approved if approved else ambiguous
    out = Detection(state=state, rules=sorted({e["rule_id"] for e in evidence}),
                    agents=sorted({a for _, a, _ in pool}), unknown_ai_like=unknown,
                    evidence=evidence, spans=_spans(msg, evidence))
    if approved:
        scopes = {s for s, _, _ in approved}
        out.mode = "agent_account" if scopes & {"author", "committer"} else ("co_author" if "trailer" in scopes else "message")
        if all(rb for _, _, rb in approved):
            out.submode = "review_suggestion"
    return out
