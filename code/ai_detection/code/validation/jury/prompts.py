"""The three system prompts of the LLM judge, by name (`PROMPTS[name]`), and the JSON answer each asks for:

  rules      the definitions and the rules of the annotation protocol;
  examples   rules + five invented examples;
  hybrid     rules + the examples + the role of the AI tool, named before the label.

The rules follow the human annotation protocol (labels, the role of the AI tool, the rules settled in calibration), so the
judge and the human annotators work from the same codebook. The examples are invented; none comes from an annotated
commit. Every answer is one JSON
object with the label before a reason of at most 20 words; the hybrid prompt names the role first. When the role
and the label disagree, run_judge.py records UNCLEAR.
"""

from __future__ import annotations

import argparse

_TASK = """You label Git commits for a research study. A loose detector flagged each commit because its text, author \
or committer may show that an AI coding tool (such as Claude Code, GitHub Copilot, Cursor, Codex, Gemini, Aider, \
Devin, Junie) helped to make it. The match is not proof.

Labels:
FP: the text does not attribute this commit's change to an AI coding tool.
TP: an AI coding tool wrote, generated or suggested code in this commit's change, and the commit says so.
UNCLEAR: the evidence is insufficient or contradictory. Do not use it when you lean one way.

Find the role of the AI tool for this commit:
- Author or co-author: TP. Signs: an AI tool, model or agent address in a Co-authored-by, Assisted-by, Generated-by \
or Made-with line; "generated with <tool>" or "using <model>" for how the change was made; an AI agent account, also \
an organisation's account named after an AI tool; an agent session link; a squash that bundles an AI-made commit; an \
accepted AI code suggestion; a pull-request form that declares AI use.
- Subject (the code adds, fixes or configures something that uses AI): FP.
- Reviewer or commenter only, or writer of the commit message only: FP.
- Configuration for an AI tool (CLAUDE.md, AGENTS.md, .cursor/rules) with no AI attribution of the commit: FP.
- Name collision (text cursor, a person called Claude or Devin, game AI): FP.
- Bot or generator that does not write, assist with or suggest code (dependency, CI, release or infrastructure bots; \
code generators such as openapi-generator): FP. "ai" in a name proves nothing.
- AI use in another commit, or clean-up of AI-made code from an earlier commit: FP. If the commit does not tell \
whether the AI-made code is part of this change: UNCLEAR.
- AI-use declaration that is empty or says no: FP. Ambiguous: UNCLEAR.
"""

_EXAMPLES = """
Invented examples:
1. "Add retry to upload client" with "Co-authored-by: Claude <noreply@anthropic.com>" -> {a1}: an AI co-author \
trailer.
2. "Add support for gpt-5 models to the chat service" -> {a2}: the model is the subject of the change.
3. "Tidy the AI-generated helper functions" -> {a3}: it does not tell whether the AI code is part of this change.
4. Squash "Add CSV export (#41)" that lists "* fix header" with "Co-authored-by: Copilot \
<...+Copilot@users.noreply.github.com>" -> {a4}: a bundled commit has an AI co-author.
5. "Fix off-by-one found by the CodeRabbit review" -> {a5}: the AI only reviewed.
"""

_ONLY_TEXT = "\nUse only the text given.\n"

_ANSWER = """
Answer with one JSON object and nothing else:
{"label": "FP"|"TP"|"UNCLEAR", "reason": "<at most 20 words>"}"""

_ROLE_ANSWER = """
First name the role, then give the label that follows from it. Roles: author (TP); subject, reviewer, config, name, \
bot, other_commit, none (all FP); unclear (UNCLEAR). If several roles appear, choose author only when the author \
evidence is about this commit's change.

Answer with one JSON object and nothing else:
{"role": "author"|"subject"|"reviewer"|"config"|"name"|"bot"|"other_commit"|"none"|"unclear", \
"label": "FP"|"TP"|"UNCLEAR", "reason": "<at most 20 words>"}"""

_LABELS = ("TP", "FP", "UNCLEAR", "TP", "FP")
_ROLES = ("role author, TP", "role subject, FP", "role unclear, UNCLEAR", "role author, TP", "role reviewer, FP")

PROMPTS: dict[str, str] = {
    "rules": _TASK + _ONLY_TEXT + _ANSWER,
    "examples": _TASK + _EXAMPLES.format(**{f"a{i + 1}": x for i, x in enumerate(_LABELS)}) + _ONLY_TEXT + _ANSWER,
    "hybrid": _TASK + _EXAMPLES.format(**{f"a{i + 1}": x for i, x in enumerate(_ROLES)}) + _ONLY_TEXT + _ROLE_ANSWER,
}

LABELS = ("FP", "TP", "UNCLEAR")
# The label each role implies (hybrid prompt).
ROLE_LABEL = {"author": "TP", "subject": "FP", "reviewer": "FP", "config": "FP", "name": "FP", "bot": "FP",
              "other_commit": "FP", "none": "FP", "unclear": "UNCLEAR"}
_LABEL_REASON = {"label": {"type": "string", "enum": list(LABELS)}, "reason": {"type": "string"}}
SCHEMAS: dict[str, dict] = {
    "rules": {"type": "object", "properties": _LABEL_REASON, "required": ["label", "reason"],
              "additionalProperties": False},
    "examples": {"type": "object", "properties": _LABEL_REASON, "required": ["label", "reason"],
                 "additionalProperties": False},
    "hybrid": {"type": "object", "properties": {"role": {"type": "string", "enum": list(ROLE_LABEL)}, **_LABEL_REASON},
               "required": ["role", "label", "reason"], "additionalProperties": False},
}


def get_prompt(variant: str) -> str:
    """Return the system prompt for a given variant. Raises KeyError if unknown."""
    if variant not in PROMPTS:
        raise KeyError(f"Unknown prompt variant {variant!r}. Available: {sorted(PROMPTS)}")
    return PROMPTS[variant]


def get_schema(variant: str) -> dict:
    """Return the JSON schema of the answer for a given variant."""
    get_prompt(variant)
    return SCHEMAS[variant]


def list_variants() -> list[str]:
    return sorted(PROMPTS)


def main() -> int:
    parser = argparse.ArgumentParser(description="List or print the judge prompts.")
    parser.add_argument("--list", action="store_true", help="List available prompt variants.")
    parser.add_argument("--variant", choices=list_variants(), help="Print one prompt variant.")
    parser.add_argument("--all", action="store_true", help="Print all prompt variants.")
    args = parser.parse_args()
    if args.list or (not args.variant and not args.all):
        for variant in list_variants():
            print(variant)
        return 0
    variants = list_variants() if args.all else [args.variant]
    for index, variant in enumerate(variants):
        if index:
            print("\n" + "=" * 80 + "\n")
        print(f"# {variant}")
        print(get_prompt(variant))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
