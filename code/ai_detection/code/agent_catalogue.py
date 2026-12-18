"""Names, accounts and message patterns for commit and PR attribution.

The exact matching rules are documented in ai_detection/DETECTOR.md.
The catalogue keeps candidate signals separate from approved signatures.
"""
from __future__ import annotations

import re

# Names read in attribution phrases, trailers and markers (message and identity rules).

# Agent names: (agent family, pattern).
MESSAGE_AGENT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("claude", re.compile(r"\b(?:claude(?:[ _-]code)?|anthropic)\b", re.I)),
    ("copilot", re.compile(r"\b(?:(?:github[ _-])?copilot(?:[ _-]swe[ _-]agent)?)\b", re.I)),
    ("cursor", re.compile(r"\bcursor(?:[ _-](?:agent|bot|ai))?\b", re.I)),
    ("codex", re.compile(r"\b(?:(?:openai[ _-])?codex(?:[ _-](?:agent|cli))?|codex-cli)\b", re.I)),
    ("gemini", re.compile(r"\bgemini(?:[ _-]code[ _-]assist)?\b", re.I)),
    ("devin", re.compile(r"\bdevin(?:[ _-]ai[ _-]integration)?\b", re.I)),
    ("aider", re.compile(r"\baider\b", re.I)),
    ("jules", re.compile(r"\b(?:google[ _-]labs[ _-])?jules\b", re.I)),
    ("windsurf", re.compile(r"\bwindsurf(?:[ _-]bot)?\b", re.I)),
    ("factory-droid", re.compile(r"\bfactory[ _-]droid\b", re.I)),
    ("sourcery", re.compile(r"\bsourcery(?:[ _-]ai)?\b", re.I)),
    ("cline", re.compile(r"\bcline\b", re.I)),
)

# Model names: (model family, pattern). A model name alone is never approved evidence; the patterns are
# read only inside attribution phrases, trailers and model markers.
MODEL_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("qwen", re.compile(r"\bqwen(?:[ ._-]?\d+(?:\.\d+)*)?(?:[ _-]coder)?\b", re.I)),
    ("claude", re.compile(
        r"\b(?:claude[ _-]?(?:[1-9](?:\.\d+)?|opus|sonnet|haiku)|"
        r"(?:opus|sonnet|haiku)[ _-]?[1-9](?:\.\d+)?)\b", re.I,
    )),
    ("gpt", re.compile(r"\b(?:chatgpt|gpt[ _-]?(?:3(?:\.5)?|4(?:o|\.1)?|5)(?:[ _-][\w.-]+)?|o[134](?:[ _-]mini)?)\b", re.I)),
    ("gemini", re.compile(r"\bgemini[ _-]?(?:1\.5|2(?:\.0|\.5)?|3)(?:[ _-](?:pro|flash))?\b", re.I)),
    ("deepseek", re.compile(r"\bdeepseek(?:[ _-](?:coder|r1|v\d+(?:\.\d+)?))?\b", re.I)),
    ("llama", re.compile(r"\bllama[ _-]?[2-9](?:\.\d+)?(?:[ _-][\w.-]+)?\b", re.I)),
    ("mistral", re.compile(r"\b(?:mistral|codestral)(?:[ _-][\w.-]+)?\b", re.I)),
)

# The agent name reported for evidence that names only a model: the model's family, in the names used for
# agents elsewhere ("generated with ChatGPT" -> "openai-model", like an exact OpenAI address).
MODEL_AGENT_NAMES = {"gpt": "openai-model", "claude": "claude", "gemini": "gemini", "qwen": "qwen",
                     "deepseek": "deepseek", "llama": "llama", "mistral": "mistral"}

# Verified identities (message and identity rules).

# Agent logins. An author, committer or co-author with one of these logins is approved when its address is a
# GitHub noreply address or at the login's own domain (AGENT_LOGIN_DOMAINS).
AGENT_LOGINS = frozenset({
    "claude", "claude-code", "copilot", "copilot-swe-agent",
    "codex", "chatgpt-codex-connector",
    "cursor", "cursor-bot", "cursoragent",
    "aider", "devin", "devin-ai-integration", "gemini-code-assist",
    "google-labs-jules", "labs-code-app",
    "github-advanced-security", "github-code-quality",
    "factory-droid", "sourcery-ai", "windsurf", "windsurf-bot",
})
NOREPLY_DOMAINS = frozenset({"users.noreply.github.com"})
AGENT_LOGIN_DOMAINS: dict[str, frozenset[str]] = {
    "aider": frozenset({"aider.chat"}),
    "chatgpt-codex-connector": frozenset({"openai.com"}),
    "claude": frozenset({"anthropic.com"}),
    "claude-code": frozenset({"anthropic.com"}),
    "codex": frozenset({"openai.com"}),
    "copilot": frozenset({"github.com"}),
    "copilot-swe-agent": frozenset({"github.com"}),
    "cursor": frozenset({"cursor.com"}),
    "cursor-bot": frozenset({"cursor.com"}),
    "cursoragent": frozenset({"cursor.com"}),
    "github-advanced-security": frozenset({"github.com"}),
    "github-code-quality": frozenset({"github.com"}),
    "gemini-code-assist": frozenset({"google.com"}),
    "google-labs-jules": frozenset({"google.com"}),
    "labs-code-app": frozenset({"google.com"}),
}
# Agent domains: an identity at one of them whose display name is an agent login is approved.
AGENT_DOMAINS = frozenset({"anthropic.com", "cursor.com"})

# Skip these addresses in the initial identity and trailer checks.
AUTOMATION_LOGINS: frozenset[str] = frozenset({
    "allcontributors", "cleanthat", "dependabot", "elastic-renovate-prod",
    "gcf-owl-bot", "geo-ghci-int", "github-action", "github-actions",
    "gitlocalize-app", "graphite-app", "laughing-train",
    "mend-for-github-com", "mergify", "neoforged-automation",
    "neoforged-renovate", "opensearch-trigger-bot", "pre-commit-ci",
    "refactoringjanitor", "release-please", "release-please-token-provider",
    "renovate", "renovatebot-confluentinc", "semaphore-agent-production",
    "sonatype-lift", "stripe-openapi", "transifex-integration",
    "zeebe-bors-camunda",
    # Review and generation-from-specification tools, not code-authoring AI.
    "coderabbitai", "coderabbit",
    "codecov-ai",
    "neo4jagentsmith",
    "sonarqube-agent",
    "fern-api",
    "qodo-merge-pro", "qodo-code-review",
    "greptile-apps",
    "pixeebot",
})

# Catalogue rules.

# Agent account IDs that make an author, committer or co-author an AI agent (HCA).
AGENT_IDS_HCA: dict[int, str] = {
    198982749: "copilot",            # copilot-swe-agent / "Copilot" (cloud agent)
    242468646: "claude-partner",     # anthropic-code-agent[bot] (GitHub partner agent)
    209825114: "claude",             # claude[bot] (Claude GitHub App)
    161369871: "jules",              # google-labs-jules[bot]
    158243242: "devin",              # devin-ai-integration[bot]
    206951365: "cursor",             # cursor[bot]
    247260674: "junie",              # junie-agent
    219766164: "opencode",           # opencode-agent[bot]
    223556219: "copilot",            # "Copilot", app github-copilot-cli (Copilot CLI)
}
# AI review bots: a developer accepted a suggestion of the bot (AI-attributed, sub-mode "review suggestion").
REVIEW_BOT_IDS: dict[int, str] = {
    175728472: "copilot-review",     # "Copilot", app copilot-pull-request-reviewer ("Copilot Autofix powered by AI")
}
REVIEW_BOT_LOGINS = {"sourcery-ai", "gemini-code-assist", "coderabbitai", "coderabbit", "deepsource-autofix"}

# Agent-like accounts whose documentation is only partial: candidates for the jury (CA).
AGENT_IDS_CA: dict[int, str] = {
    199612962: "junie",              # junie-eap[bot]
    201638009: "junie",              # jetbrains-junie[bot]
}
AGENT_LOGINS_CA = {"junie-eap", "jetbrains-junie"}

# Exact agent addresses (author, committer or co-author e-mail) that are HCA.
AGENT_ADDRESSES_HCA: dict[str, str] = {
    "noreply@anthropic.com": "claude", "claude@anthropic.com": "claude", "assistant@anthropic.com": "claude",
    "cursoragent@cursor.com": "cursor", "noreply@cursor.com": "cursor", "cursor@cursor.com": "cursor",
    "codex@openai.com": "codex", "noreply@openai.com": "openai-model", "codex-bot@openai.com": "codex",
    "aider@aider.chat": "aider", "amp@ampcode.com": "amp", "crush@charm.land": "crush",
    "openhands@all-hands.dev": "openhands", "noreply@opencode.ai": "opencode",
    "qwen-coder@alibabacloud.com": "qwen-code", "roomote@roocode.com": "roo-code", "hello@sketch.dev": "sketch",
    "clio-agent@sisyphuslabs.ai": "sisyphus",
    # The agent account of epam/dm.ai ("AI Teammate"), documented in that project's README.
    "agent.ai.native@gmail.com": "ai-teammate",
}
# Agent addresses at placeholder domains: anyone can write them, so they are only candidates (CA).
AGENT_ADDRESSES_CA: dict[str, str] = {"cline@example.com": "cline"}

# For this trailer rule the domain must be paired with an agent or model name.
VENDOR_DOMAINS = {"anthropic.com": "claude", "openai.com": "openai-model", "cursor.com": "cursor",
                  "google.com": "gemini"}
AGENT_OR_MODEL_NAME = re.compile(
    r"\b(claude(?:[ _-]code)?|opus|sonnet|haiku|fable|cursor(?:[ _-]agent)?|composer|codex|chatgpt|gpt[ _-]?\d[\w.]*|"
    r"o[134](?:[ _-]mini)?|gemini|copilot|devin|jules|aider|openhands|opencode|qwen(?:[ _-]coder)?|sisyphus|"
    r"roo(?:[ _-]code)?|cline|kilo[ _-]code|junie|windsurf)\b", re.I)
# Family of a name matched by AGENT_OR_MODEL_NAME (the agent names used by the other rules).
_FAMILIES = {"claude": "claude", "claude code": "claude", "opus": "claude", "sonnet": "claude", "haiku": "claude",
             "fable": "claude", "cursor": "cursor", "cursor agent": "cursor", "composer": "cursor", "codex": "codex",
             "chatgpt": "openai-model", "gemini": "gemini", "copilot": "copilot", "devin": "devin", "jules": "jules",
             "aider": "aider", "openhands": "openhands", "opencode": "opencode", "qwen": "qwen-code",
             "qwen coder": "qwen-code", "sisyphus": "sisyphus", "roo": "roo-code", "roo code": "roo-code",
             "kilo code": "kilo-code", "junie": "junie", "windsurf": "windsurf", "cline": "cline"}


def agent_family(name: str) -> str:
    """Family of an agent or model name: "Claude Code" and "Opus" -> "claude", "gpt-5" and "o3" -> "openai-model"."""
    key = re.sub(r"[ _-]+", " ", (name or "").strip().lower())
    if re.match(r"^(gpt ?\d|o[134]\b)", key):
        return "openai-model"
    return _FAMILIES.get(key, key)

# Catalogue agent names written as co-author names without a specific address: candidates (CA). The two model
# names among them are reported with their model family (MODEL_AGENT_NAMES).
AGENT_NAMES_CA_FAMILY = {"chatgpt": "openai-model", "gemini": "gemini"}
AGENT_NAMES_CA = re.compile(r"^(chatgpt|gemini[ _-]2\.5[ _-](pro|flash)|kilo code|roo code|qwen-coder|open-swe|"
                            r"gru-agent|codegen-sh|sweep-ai)$", re.I)
# Catalogue agent accounts that are HCA when the platform asserts them (a "[bot]" login).
AGENT_ACCOUNT_LOGINS = {"gemini-cli", "gru-agent", "open-swe", "openhands-agent", "roomote", "sweep-ai", "codegen-sh",
                        "devin-ai-integration", "google-labs-jules", "copilot-swe-agent", "cursoragent",
                        "anthropic-code-agent", "opencode-agent", "junie-agent", "claude"}

# Generic logins need a bot marker or a known ID for the verified-login rule.
GENERIC_LOGINS = {"claude", "copilot", "cursor", "codex", "devin", "aider", "windsurf", "cline"}

# AI-like signatures whose tool cannot be identified: neither AI-attributed nor control (held out of both arms).
UNKNOWN_AI_LIKE_NAMES = re.compile(r"^agent smith$", re.I)
UNKNOWN_AI_LIKE_LOGINS = {"sentry-autofix", "neo4jagentsmith"}

# Claude Code session trailer (cloud and Remote Control sessions): value prefix.
CLAUDE_SESSION = re.compile(r"^https://claude\.ai/code/", re.I)

# A Claude session link qualifies directly. A Codex task link needs review.
AGENT_TASK_LINKS: tuple[tuple[str, re.Pattern[str], str], ...] = (
    ("claude", re.compile(r"https://claude\.ai/code/[\w-]+", re.I), "approved"),
    ("codex", re.compile(r"https://chatgpt\.com/codex/tasks/[\w-]+", re.I), "ambiguous"),
)

# GitHub's squash-merge separator between the list of inner commits and the co-author block.
SQUASH_SEPARATOR = re.compile(r"^-{9}$")

# Branch prefixes and labels that identify an agent pull request.
AGENT_BRANCH_PREFIXES = {"claude": "claude", "codex": "codex", "copilot": "copilot", "cursor": "cursor",
                         "devin": "devin", "codegen-bot": "codegen", "gru": "gru", "jules": "jules",
                         "open-swe": "open-swe", "openhands": "openhands", "sweep": "sweep"}
AGENT_PR_LABELS = {"ai-generated": "ai-generated", "amp": "amp", "codex": "codex"}

# Address helpers.

NOREPLY = re.compile(r"^(?:(\d+)\+)?([^@]+)@users\.noreply\.github\.com$", re.I)
_LOGIN_FROM_EMAIL = re.compile(r"(?:\d+\+)?(?P<login>[A-Za-z0-9_\-\.]+?)(?:\[bot\])?@", re.I)


def noreply_parts(email: str) -> tuple[int | None, str]:
    """(account ID or None, login) of a GitHub noreply address; (None, '') otherwise."""
    m = NOREPLY.match((email or "").strip().lower())
    if not m:
        return None, ""
    return (int(m.group(1)) if m.group(1) else None), m.group(2)


def login_from_email(email: str) -> str:
    """Lower-case login of an address, without GitHub's numeric prefix and "[bot]" suffix.

    >>> login_from_email("49699333+dependabot[bot]@users.noreply.github.com")
    'dependabot'
    >>> login_from_email("noreply@anthropic.com")
    'noreply'
    """
    if not email:
        return ""
    m = _LOGIN_FROM_EMAIL.match(email.strip())
    return m.group("login").lower() if m else ""


def is_automation_email(email: str) -> bool:
    """True for the address of an automation account (AUTOMATION_LOGINS)."""
    return login_from_email(email) in AUTOMATION_LOGINS


def branch_agent(ref: str | None) -> str | None:
    """Agent named by a PR head branch prefix ("codex/fix-x" -> "codex"), else None."""
    if not ref or "/" not in ref:
        return None
    return AGENT_BRANCH_PREFIXES.get(ref.split("/", 1)[0].lower())
