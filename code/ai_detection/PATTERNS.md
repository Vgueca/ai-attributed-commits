# Attribution patterns used in the study

This is a reference for the [commit detector](code/detector.py), the
[account and name catalogue](code/agent_catalogue.py) and the [PR rules](../github_collection/code/rules.py).
It lists the values these programs check. A name match matters only in
the field and context specified below. High-confidence attribution (HCA)
requires an approved match. Candidate attribution (CA) requires review
when no approved match or qualifying pull request establishes attribution.

- [Accounts and addresses](#accounts-and-addresses)
- [Trailers and message text](#trailers-and-message-text)
- [Pull requests](#pull-requests)
- [Automation and unresolved identities](#automation-and-unresolved-identities)

## Accounts and addresses

The detector checks the author and committer, plus identities in the
final `Co-authored-by`, `Assisted-by` and `Co-developed-by` trailers.
For GitHub noreply addresses it parses `ID+login@users.noreply.github.com`.
The numeric prefix is optional. Exact addresses and account IDs are
independent ways to identify a known signature.

### Numeric GitHub IDs

| ID | Family | Use |
|---|---|---|
| `209825114` | `claude` | HCA |
| `242468646` | `claude-partner` | HCA |
| `198982749` | `copilot` | HCA |
| `223556219` | `copilot` | HCA |
| `175728472` | `copilot-review` | Review flag and generic-login check only |
| `206951365` | `cursor` | HCA |
| `158243242` | `devin` | HCA |
| `161369871` | `jules` | HCA |
| `199612962` | `junie` | CA |
| `201638009` | `junie` | CA |
| `247260674` | `junie` | HCA |
| `219766164` | `opencode` | HCA |

### Exact addresses

These addresses produce an approved match regardless of the accompanying
display name. The family is the value attached to that match.

| Family | HCA addresses |
|---|---|
| `ai-teammate` | `agent.ai.native@gmail.com` |
| `aider` | `aider@aider.chat` |
| `amp` | `amp@ampcode.com` |
| `claude` | `assistant@anthropic.com`, `claude@anthropic.com`, `noreply@anthropic.com` |
| `codex` | `codex-bot@openai.com`, `codex@openai.com` |
| `crush` | `crush@charm.land` |
| `cursor` | `cursor@cursor.com`, `cursoragent@cursor.com`, `noreply@cursor.com` |
| `openai-model` | `noreply@openai.com` |
| `opencode` | `noreply@opencode.ai` |
| `openhands` | `openhands@all-hands.dev` |
| `qwen-code` | `qwen-coder@alibabacloud.com` |
| `roo-code` | `roomote@roocode.com` |
| `sisyphus` | `clio-agent@sisyphuslabs.ai` |
| `sketch` | `hello@sketch.dev` |

The placeholder address `cline@example.com` is a candidate.

### GitHub bot accounts

A GitHub noreply login with the suffix `[bot]` gives direct HCA
when its base login is listed here.

`anthropic-code-agent`, `claude`, `codegen-sh`, `copilot-swe-agent`, `cursoragent`,
`devin-ai-integration`, `gemini-cli`, `google-labs-jules`, `gru-agent`, `junie-agent`,
`open-swe`, `opencode-agent`, `openhands-agent`, `roomote`, `sweep-ai`

The partially documented logins `jetbrains-junie`, `junie-eap` give candidate
evidence when an approved numeric ID has not already matched.

### Verified logins

The following logins can match with `users.noreply.github.com`. Some also
have a provider domain. For an author or committer the normalised display
name must contain a recognised login as well. This check also applies to
terminal `Co-authored-by` and `Assisted-by` addresses, where the email
login is checked without a separate display-login requirement.

| Additional domain | Logins |
|---|---|
| `GitHub noreply only` | `devin`, `devin-ai-integration`, `factory-droid`, `sourcery-ai`, `windsurf`, `windsurf-bot` |
| `aider.chat` | `aider` |
| `anthropic.com` | `claude`, `claude-code` |
| `cursor.com` | `cursor`, `cursor-bot`, `cursoragent` |
| `github.com` | `copilot`, `copilot-swe-agent`, `github-advanced-security`, `github-code-quality` |
| `google.com` | `gemini-code-assist`, `google-labs-jules`, `labs-code-app` |
| `openai.com` | `chatgpt-codex-connector`, `codex` |

Generic login matches require a bot marker or a known agent or review ID.
Otherwise this specific match becomes a candidate. The generic set is
`aider`, `claude`, `cline`, `codex`, `copilot`, `cursor`, `devin`, `windsurf`.

### Domain and name checks

The initial domain rule considers `anthropic.com`, `cursor.com` with a recognised
display login for authors and committers or a matching agent identity for
the two initial credit trailers. The detector checks for an exact HCA
address or a matching name before retaining the domain match.

A separate check accepts a trailer identity at one of the following
domains when its display name matches the expression below.

| Family | Trailer domain |
|---|---|
| `claude` | `anthropic.com` |
| `cursor` | `cursor.com` |
| `gemini` | `google.com` |
| `openai-model` | `openai.com` |

The same expression searches the value of an alternative credit trailer
explicitly declared by the project. The second expression matches a whole
co-author name as a candidate when the address is outside the HCA list.

```text
Agent or model          \b(claude(?:[ _-]code)?|opus|sonnet|haiku|fable|cursor(?:[ _-]agent)?|composer|codex|chatgpt|gpt[ _-]?\d[\w.]*|o[134](?:[ _-]mini)?|gemini|copilot|devin|jules|aider|openhands|opencode|qwen(?:[ _-]coder)?|sisyphus|roo(?:[ _-]code)?|cline|kilo[ _-]code|junie|windsurf)\b
Candidate name          ^(chatgpt|gemini[ _-]2\.5[ _-](pro|flash)|kilo code|roo code|qwen-coder|open-swe|gru-agent|codegen-sh|sweep-ai)$
```

## Trailers and message text

The blocks below reproduce Python regular expressions from the detector.
The left column names each pattern. Words in the name and message patterns
are matched without regard to case. The trailer parser reads the final
contiguous block and converts the tokens to lower case.

### Structure and position

```text
Trailer line            ^(?P<token>[A-Za-z][A-Za-z0-9-]*):[ \t]+(?P<value>\S.*)$
Name and address        ^(?P<name>.*?)\s*<(?P<email>[^<>]+)>\s*$
Cherry-pick note        ^\(cherry picked from commit [0-9a-f]{7,64}\)$
Credit in body          ^(?P<token>co-authored-by|assisted-by|generated-by|made-with):[ \t]+(?P<value>\S.*)$
Squash separator        ^-{9}$
GitHub noreply          ^(?:(\d+)\+)?([^@]+)@users\.noreply\.github\.com$
Email login             (?:\d+\+)?(?P<login>[A-Za-z0-9_\-\.]+?)(?:\[bot\])?@
```

- `Co-authored-by` and `Assisted-by` support the verified identity rules. Unverified agent names or bot markers can produce candidates.
- `Co-developed-by` participates in the catalogue identity checks.
- `Generated-by` and `Made-with` produce candidates for recognised agents or models. A declared credit field can independently establish HCA.
- `Agent-Logs-URL` needs both `github.com` and `/sessions/` for a candidate match.
- A terminal `Claude-Session` field uses the session prefix below. Its value is handled separately from task links in ordinary text.
- The initial trailer checks also run on the block before a squash separator. These inner matches keep their initial strength. Eligibility of the combined change is checked separately.

### Session and task links

```text
Claude-Session (HCA)    ^https://claude\.ai/code/
claude (HCA)            https://claude\.ai/code/[\w-]+
codex (CA)              https://chatgpt\.com/codex/tasks/[\w-]+
```

### Candidate phrases and fields

The attribution and context phrases search for a tool or model in the
matched text. `Tool:` checks agent names and `Model:` checks model names.
The AI-use and template patterns can match without naming a tool.

```text
Attribution phrase      \b(?:generated|written|created|assisted|suggested|made)(?:[\s_-]+)(?:by|with)\s*:?\s*(?P<value>.{1,100})
Context phrase          \b(?:using|via|with\s+(?:the\s+)?help\s+of|thanks\s+to)\s*:?\s*(?P<value>.{1,100})
Tool field              \btool\s*:\s*(?P<value>[^\n]{1,100})
Model field             \bmodel\s*:\s*(?P<value>[^\n]{1,100})
AI-use wording          \bai[\s-](?:generated|assisted)\b
Positive template       (?:used\s+ai|ai\s+used|with\s+ai|via\s+ai|using\s+ai|ai\s+tools?)[^\w]{0,4}[\s:=\-]{0,4}(?:yes|true|✓|x|1|\[x\])\b
Aider subject           ^\s*aider:\s+
Aider identity          (?:^|\s)\(aider\)\s*$
copilot-head-branch     \bhead:copilot/
copilot-from-branch     \bfrom\s+copilot/
cursor-head-branch      \bhead:cursor/
```

### Agent names in context

```text
claude                  \b(?:claude(?:[ _-]code)?|anthropic)\b
copilot                 \b(?:(?:github[ _-])?copilot(?:[ _-]swe[ _-]agent)?)\b
cursor                  \bcursor(?:[ _-](?:agent|bot|ai))?\b
codex                   \b(?:(?:openai[ _-])?codex(?:[ _-](?:agent|cli))?|codex-cli)\b
gemini                  \bgemini(?:[ _-]code[ _-]assist)?\b
devin                   \bdevin(?:[ _-]ai[ _-]integration)?\b
aider                   \baider\b
jules                   \b(?:google[ _-]labs[ _-])?jules\b
windsurf                \bwindsurf(?:[ _-]bot)?\b
factory-droid           \bfactory[ _-]droid\b
sourcery                \bsourcery(?:[ _-]ai)?\b
cline                   \bcline\b
```

### Model names in context

```text
qwen                    \bqwen(?:[ ._-]?\d+(?:\.\d+)*)?(?:[ _-]coder)?\b
claude                  \b(?:claude[ _-]?(?:[1-9](?:\.\d+)?|opus|sonnet|haiku)|(?:opus|sonnet|haiku)[ _-]?[1-9](?:\.\d+)?)\b
gpt                     \b(?:chatgpt|gpt[ _-]?(?:3(?:\.5)?|4(?:o|\.1)?|5)(?:[ _-][\w.-]+)?|o[134](?:[ _-]mini)?)\b
gemini                  \bgemini[ _-]?(?:1\.5|2(?:\.0|\.5)?|3)(?:[ _-](?:pro|flash))?\b
deepseek                \bdeepseek(?:[ _-](?:coder|r1|v\d+(?:\.\d+)?))?\b
llama                   \bllama[ _-]?[2-9](?:\.\d+)?(?:[ _-][\w.-]+)?\b
mistral                 \b(?:mistral|codestral)(?:[ _-][\w.-]+)?\b
```

When only a model matches, its family is reported as the agent label.
For example, the GPT pattern maps to `openai-model`.
That label describes the matched text.

## Pull requests

For a selected PR merged into the saved history, the program checks three
sources in order. Any one can identify an agent PR.

1. The part of the head branch before the first slash matches a prefix below.
2. A PR label matches a listed value or a project-specific AI label from a reviewed declaration.
3. GitHub reports the PR author as type `Bot` and the login, with `[bot]` stripped, appears in the PR author list.

| PR marker | Values |
|---|---|
| `Branch prefixes` | `claude/`, `codegen-bot/`, `codex/`, `copilot/`, `cursor/`, `devin/`, `gru/`, `jules/`, `open-swe/`, `openhands/`, `sweep/` |
| `Labels` | `ai-generated`, `amp`, `codex` |

**PR author logins**

`anthropic-code-agent`, `claude`, `codegen-sh`, `codex`, `copilot`, `copilot-swe-agent`,
`cursor`, `cursoragent`, `devin-ai-integration`, `gemini-cli`, `google-labs-jules`,
`gru-agent`, `junie-agent`, `open-swe`, `opencode-agent`, `openhands-agent`, `roomote`,
`sweep-ai`

The individual commit must also come from the PR author or a recognised
agent account. For this second check, [pr_channel.py](code/pr_channel.py)
uses the HCA IDs or the narrower GitHub bot account list above. If several
associated PRs were merged into the saved history, no PR is selected.

## Automation and unresolved identities

The initial author, committer and credit-line rules skip addresses whose
email login matches the automation list. A separate match elsewhere in
the message can still contribute evidence.

`allcontributors`, `cleanthat`, `codecov-ai`, `coderabbit`, `coderabbitai`, `dependabot`,
`elastic-renovate-prod`, `fern-api`, `gcf-owl-bot`, `geo-ghci-int`, `github-action`,
`github-actions`, `gitlocalize-app`, `graphite-app`, `greptile-apps`, `laughing-train`,
`mend-for-github-com`, `mergify`, `neo4jagentsmith`, `neoforged-automation`,
`neoforged-renovate`, `opensearch-trigger-bot`, `pixeebot`, `pre-commit-ci`,
`qodo-code-review`, `qodo-merge-pro`, `refactoringjanitor`, `release-please`,
`release-please-token-provider`, `renovate`, `renovatebot-confluentinc`,
`semaphore-agent-production`, `sonarqube-agent`, `sonatype-lift`, `stripe-openapi`,
`transifex-integration`, `zeebe-bors-camunda`

The review flag checks the review ID listed above and the following login
strings. It describes an approved match and cannot establish one by itself.

`coderabbit`, `coderabbitai`, `deepsource-autofix`, `gemini-code-assist`, `sourcery-ai`

The detector independently flags display names matching
`^agent smith$` or GitHub noreply logins
`neo4jagentsmith`, `sentry-autofix`. Label assignment excludes the flagged
commit from both comparison groups.
