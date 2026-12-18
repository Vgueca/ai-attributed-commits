# How the attribution rules work

The detector asks whether a commit explicitly credits an AI tool. It reads
the Git author, committer and message. A second check uses GitHub pull
requests (PRs). We review ambiguous evidence and check combined changes
before assigning a commit to a comparison group.

Start with [the high-confidence rules](#2-what-establishes-high-confidence-attribution)
or [the final group assignment](#5-from-evidence-to-a-comparison-group).
For a specific account, label or expression, use the [pattern catalogue](PATTERNS.md).

## Three examples of OpenAI references

| Commit message | Detector result | Why |
|---|---|---|
| `Add support for the OpenAI API` | `0`, no match | The subject identifies a product being changed. |
| `Generated with ChatGPT` | `-1`, candidate attribution (CA) | The phrase suggests authorship and needs review. |
| `Co-authored-by: Codex <codex@openai.com>` as a final trailer | `1`, high-confidence attribution (HCA) | The address matches a known tool signature. |

[detect_ai_attribution](code/detector.py) collects **all** matches. One
approved match is enough for state `1`. If every match is ambiguous, the
state is `-1`. A commit with state `0` can still receive attribution from
its PR. The final field used for comparison is `arm`.

## 1. Read the metadata

The author wrote the change. The committer recorded it in Git. These people
can differ. The detector also reads trailers, the last contiguous block of
`Token: value` lines in the message. It ignores blank lines at the end,
a trailing cherry-pick note and a trailing Git conflicts block.

For example, the last line below is a trailer.

```text
Fix handling of empty input

Co-authored-by: Claude <noreply@anthropic.com>
```

If ordinary prose follows the same line, the line is in the message body.
The detector keeps it as a candidate. Its position matters because a message
can quote another change.

## 2. What establishes high-confidence attribution?

The following rules can establish HCA independently. The [pattern catalogue](PATTERNS.md)
lists the exact values read by the detector and PR code.

### Account and address evidence

The detector checks the author and committer, plus identities in terminal
`Co-authored-by`, `Assisted-by` and `Co-developed-by` trailers. The last of
these uses the catalogue checks only.

| Rule reported in `rules` | Evidence required |
|---|---|
| `identity:agent-account-id` | A GitHub noreply address with a known numeric agent ID. The display name can vary. |
| `identity:catalogue-agent-account` | A GitHub noreply login ending in `[bot]` whose base name is in the agent account list. |
| `identity:agent-address` | An exact recognised address, such as `codex@openai.com` or `noreply@anthropic.com`. |
| `identity:vendor-domain-model-name` | A trailer identity with both a supported provider domain and an agent or model name in the display name. |

Two additional checks run on the author, committer and the terminal
`Co-authored-by` and `Assisted-by` fields. Known automation addresses are
skipped in these checks.

- **Verified login.** The email login must match the catalogue and use GitHub's noreply domain or a domain registered for that login. For the author or committer, the normalised display name must also contain a recognised login. Trailers use the login from `Name <email>`.
- **Verified domain.** For `anthropic.com` and `cursor.com`, the author or committer needs a recognised display login. A trailer needs an agent match in the identity. The detector then checks for an exact agent address or a recognised agent or model in the display name.

The output records the field and the matching rule, for example
`author:verified-login:claude`. Two safeguards can turn an initial match
into a candidate.

| Safeguard | Example |
|---|---|
| `downgrade:generic-login-without-bot-or-id` | A GitHub user called `claude` may be human. A generic login requires `[bot]` or a recognised agent or review-bot ID to keep the verified-login match. |
| `downgrade:vendor-domain-without-agent-name` | A provider address alone cannot keep a verified-domain match. The detector checks the address and the associated name. |

A downgrade applies to one match. For example, `claude@anthropic.com` can
lose its generic-login match and still qualify through the exact address
list. An ordinary co-author such as `Lee <lee@openai.com>` triggers neither
rule by domain alone.

### Session links and project-specific trailers

| Rule | What the detector looks for |
|---|---|
| `trailer:claude-session` | A terminal `Claude-Session` value starting with `https://claude.ai/code/`. |
| `message:agent-task-link` | A Claude Code URL with a session identifier in the message. The detector handles a `Claude-Session:` line separately. Codex task links are candidates. |
| `trailer:repository-declared` | A terminal trailer whose token the project explicitly designated for AI attribution, with a recognised agent or model in the value. |

For example, `Generated-by: Claude` alone is a candidate. It becomes HCA
when a reviewed project instruction declares `Generated-by` as the credit
field. `Generated-by: build tool` still gives no match. The repository
declaration identifies where to look. The value identifies the tool.

### Credit inside a squash message

GitHub sometimes joins several commit messages and places a line of nine
hyphens (`---------`) before the final credits. The detector reads the
trailer block immediately above each separator using the initial trailer
rules. These matches carry the prefix `squash:inner-trailer` and retain
their initial strength. The two later login and domain downgrades described
above apply to ordinary first-pass matches. This special scan can therefore
find an approved inner signature even when the surrounding message would
only have produced a candidate. The combined commit still needs the checks
in section 5.

## 3. What needs review?

The rules below produce candidates if there is no independent approved match.
Examples illustrate the contexts the code looks for. Quoted text, a tool
configuration or a reference to documentation may give a misleading match.

| Where | Evidence | Example |
|---|---|---|
| Author or committer | Aider suffix on a name with an email address | `Alex (aider)` |
| Identity | Partially documented accounts or a placeholder address | `junie-eap[bot]`, `cline@example.com` |
| Final credits | An unverified agent identity, a bot marker or a recognised name without a verified address | `Assisted-by: Claude` |
| Final credits | An agent or model in a generation or tool trailer | `Generated-by: Claude`, `Made-with: ChatGPT` |
| Session reference | A GitHub session in `Agent-Logs-URL` or a Codex task link | `https://chatgpt.com/codex/tasks/task-42` |
| Message body | A matching authorship line outside the final trailer block | A co-author line followed by prose |
| Subject or branch text | Aider prefix, Copilot branch markers or a Cursor head marker | `aider: fix parser`, `from copilot/fix` |
| Tool or model field | A known tool after `Tool:` or model after `Model:` | `Tool: Copilot`, `Model: GPT-4` |
| Authorship phrase | Generated, written, created, assisted, suggested or made by or with a named tool or model | `Written with Claude` |
| Context phrase | Using, via, with the help of or thanks to a named tool or model | `Using ChatGPT` |
| Explicit AI text | AI-generated or AI-assisted wording, or a positive AI-use template field | `AI-assisted`, `Used AI: yes` |

The detector searches the message as well as the final trailer block.
One line can activate several rules. The recorded agent family describes
the matching evidence. It does not measure how much code an AI wrote.

## 4. How a pull request adds evidence

For repository selection, [pr_channel_census.py](code/pr_channel_census.py)
uses merge hashes, original PR commit hashes and a fallback for rebases
based on author email, author time and subject. The final
[PR attribution](code/pr_channel.py) uses the complete associations collected
for each commit.

1. Find associated PRs whose merge commit belongs to the saved repository history. [Select a PR](../github_collection/code/rules.py) only if exactly one qualifies. When several qualify, flag the ambiguity and leave this route unused.
2. Check the selected PR's head branch prefix, labels and author. Any recognised prefix, catalogue label, project-declared AI label or recognised bot author is sufficient to identify an agent PR.
3. Check who wrote the individual commit. The author must match the PR author or be a recognised agent account. Compare numeric IDs when both are available, otherwise compare logins without regard to case.

For instance, a change by the PR author on `copilot/fix-parser` can qualify
through the PR even if the message just says `Fix parser`. A second human
contributor's change in that PR needs its own evidence.

## 5. From evidence to a comparison group

[Label assignment](../analysis/labels/assemble_labels.py) checks unknown
signatures first. The name `Agent Smith` and the noreply logins
`sentry-autofix` and `neo4jagentsmith` set `unknown_ai_like`. These commits
are excluded even if another rule fires.

For the remaining commits, attribution from Git metadata takes precedence
over PR evidence, followed by confirmed candidates. A candidate already
covered by its PR needs no separate decision. Otherwise each of two selected
models votes using its most frequent label over three runs. An invalid
answer counts as unclear and a tie gives an unclear vote. Both models must
agree on confirmation (`TP`) or rejection (`FP`) to decide automatically.
A human reviews other cases. An unresolved candidate is excluded.

### Does the evidence cover a combined change?

[squash_classes.py](code/squash_classes.py) applies the extra check to a
single-parent commit that matches the merge hash of a PR with at least two
commits and whose subject ends with the corresponding `(#N)`. A probable
squash without a confirmed match and a single-commit squash do not trigger
this extra restriction.

| Proposed group | Requirement for a confirmed multi-commit squash |
|---|---|
| AI-attributed | Every inner commit has HCA in a complete list, **or** the PR itself qualifies through its agent markers, its title or description, or a confirmed candidate in the PR text. |
| Control | The inner list is complete, no inner commit has HCA, and all inner candidates, if any, have been reviewed and rejected. |

For example, credit on just one of three inner commits is insufficient for
the AI group without evidence covering the PR. It also rules out the control
group. The combined change is excluded.

### What gets recorded?

- `rules` lists the rule IDs. `evidence` retains the scope, matched value and strength of each match. `spans` locates matched text in the message when available.
- `agents` comes from approved matches when present, otherwise from the candidates. For approved metadata, `mode` prioritises `agent_account`, then `co_author`, then `message`. If all approved matches are flagged as review-bot evidence, `submode` is `review_suggestion`.
- In the companion dataset, `ai_source` records how attribution was established. Use `arm` for the final group. A screened control with positive or unresolved evidence is excluded. Matching also removes unreviewed controls in repositories requiring expanded screening.

## Try the detector locally

Run from `replication_package/code` with the Python environment active.
This example reads only the supplied messages. It does not query GitHub.

```bash
python - <<'PY'
from ai_detection.code import detect_ai_attribution as detect

message = "Fix parser\n\nGenerated-by: Claude"
for fields in (frozenset(), frozenset({"generated-by"})):
    result = detect(message, declared_trailers=fields)
    print(result.state, result.rules)
PY
```

The first call returns `-1`. The second returns `1` and includes
`trailer:repository-declared` among the matches.

## How to read the rule names

A single commit can have multiple entries in `rules`. For example,
`trailer:generated-by:agent:claude` identifies the field, the type of name
and the tool. A prefix or suffix separated by `|` records an additional
step, such as a match inside a squash or a downgrade.

| Output pattern | Meaning |
|---|---|
| `author:` or `committer:` | The corresponding Git identity matched `verified-login`, `verified-domain` or `aider-name-suffix`. |
| `identity:` | An account, address or name matched the catalogue. The candidate rules are `partial-agent-account`, `placeholder-agent-address` and `catalogue-agent-name`. |
| `trailer:<token>:` | The named field supplied a verified login or domain, an `unverified-identity`, a `name-only` match or an agent or model name. |
| `trailer:agent-logs-url:github-session` | The trailer points to a GitHub session. |
| `message:nonterminal-` | A credit line appeared outside the final block of trailers. |
| `message:copilot-head-branch`, `message:copilot-from-branch`, `message:cursor-head-branch`, `message:aider-prefix` | The branch text or subject matched a tool convention. |
| `message:tool-marker`, `message:model-marker`, `message:explicit-attribution`, `message:explicit-context` | A field or phrase names a tool or model. |
| `message:ai-generated-assisted`, `message:template-ai-confirmed` | The message reports AI use directly or through a form. |

## Background

These studies describe evidence that coding tools can leave in repositories.

- [Robbes et al.](https://arxiv.org/abs/2601.18345) discuss how to identify coding agent activity on GitHub.
- [Khosravani and Mockus](https://arxiv.org/abs/2606.24429) examine configuration files, commit messages, author identities and bot signatures.
- [Galster et al.](https://arxiv.org/abs/2605.08435) document how projects configure coding tools.

The exact account lists, patterns and decision rules used in this study
are recorded in the [catalogue](code/agent_catalogue.py) and the
[detector](code/detector.py).
