# Annotation protocol: was this commit made with an AI coding tool?

## 1. Your task

An automatic detector flagged each commit in the sample because its message, a trailer, or the author or committer
identity *may* show that an AI coding tool helped to make it. AI coding tools are assistants and agents such as
Claude Code, GitHub Copilot, Cursor, Codex or ChatGPT, Gemini Code Assist, Aider, Devin, Junie, Windsurf and Cody.

The detector is loose on purpose: many flagged commits are **not** AI-made. You give each commit one label.

Some samples also hold two other kinds of item:

* **PR description:** the title and description of a pull request that was merged as one squash commit. Label TP
  when the text says that an AI coding tool wrote, generated or suggested code of this pull request (a template
  declaration counts only when it says yes, rule 8). The link opens the squash commit, which links to the pull request.
* **Inner commit:** a commit of such a pull request before the squash. Label it as any other commit.

## 2. The three labels

| Label | Meaning |
|---|---|
| **TP** | An AI coding tool took part in making **the change in this commit**: it wrote, co-wrote or generated the change, and the commit says so. |
| **FP** | The flagged text does not attribute this commit's change to an AI coding tool. |
| **UNCLEAR** | The evidence is insufficient or contradictory, even after you look at the commit on GitHub. |

Use **UNCLEAR** only when you really cannot tell, not when you lean one way.

## 3. How to decide

1. Read the **evidence**: the rule that flagged the commit, what the rule looks for, and the matched text in the
   message. It tells you *why the commit is here*. It is not proof of AI use.
2. Read the whole message. Attribution lines are often at the end.
3. Ask: **which role does the AI tool play for this commit?**

| Role of the AI tool | Example | Label |
|---|---|---|
| **Author or co-author** of the change | `Co-authored-by: Claude <noreply@anthropic.com>`; "Generated with Cursor"; `Assisted-by: GitHub Copilot`; a committer name such as `Jane Doe (aider)` | **TP** |
| **Subject** of the change: the code adds, fixes or configures something that uses AI | "Add OpenAI client support"; "Fix token count for GPT-4o"; "Add MistralAiChatModel" | **FP** |
| **Reviewer** only: an AI bot commented or summarised, but did not write the code | "Summary by CodeRabbit"; a review-bot report | **FP** |
| **Name collision**: the word is not the AI tool | "Fix cursor position"; a person called Devin or Claude; "AI" of a game opponent | **FP** |
| **Automation bot**, not a coding AI | Dependabot, Renovate, release or infrastructure bots, even when they bump a package named `openai` | **FP** |
| **Attribution of another commit**, quoted or referred to | "Revert the change Copilot suggested in #123", with no sign that AI made this revert | **FP** |

**Squash commits** bundle several commits into one; their message often lists the bundled commits. If the list
shows that one or more of them were made with an AI tool (for example a `Co-authored-by: Claude` line inside it),
label **TP**: AI-made code is part of this commit's change.

## 4. Common evidence types

* **Co-authored-by, Assisted-by, Made-with and Generated-by trailers.** TP when the named co-author or tool is an AI
  coding tool (`noreply@anthropic.com`, `…+Copilot@users.noreply.github.com`, `cursoragent@cursor.com`, a model
  name). FP when it is a person or a non-coding bot, or when `Generated-by` names a code generator such as
  openapi-generator.
* **Phrases in the message** ("AI-generated", "written with ChatGPT", "using Claude Opus"). TP when they describe how
  this change was made. FP when they describe what the code does.
* **Identity** (the author or committer looks like an AI tool or an agent account). Judge from the name, the e-mail
  address and the message together. A human account whose login happens to be `claude` is FP.
* **Links to an agent task or session** (for example a Claude Code, Copilot or Cursor session link). Usually TP.

## 5. Which information to use

* **Use** everything the annotation tool shows: the message, the evidence, the author, the committer, the
  repository and the date. Most commits are decided from this alone.
* **You may** open the commit on GitHub, and the pull request it links to, when the
  message alone is not enough.
* **You may** search the web to find out what a tool, bot, account or model named in the evidence is (for example
  its website, its documentation, or its GitHub profile or app page), to check whether it is a generative AI coding
  tool. A bot account is not an AI coding tool just because its name contains "ai".
* Write in the notes what you checked or found.
* **Do not** use AI assistants or chatbots to decide or to look things up.
* **Do not** look at the other annotator's labels, and do not discuss specific commits with anyone until both of
  you have sent your labels.

## 6. Rules settled in the calibration session

1. **AI as reviewer only.** An AI tool that reviewed the change, found the bug or left a comment, while a person
   wrote the code, does not make the commit TP: label **FP**. The same holds when an AI tool wrote only the commit
   message.
2. **AI code suggestions in the change.** A tool or bot that generates, assists with or suggests code makes the
   commit **TP** when its code is part of the change, for example an accepted code suggestion that makes it a
   co-author.
3. **Configuration for AI tools.** A commit that adds or edits configuration or instructions for an AI tool
   (`CLAUDE.md`, `AGENTS.md`, `.cursor/rules`) is **FP**, unless the commit itself is attributed to an AI tool.
4. **A model named as the means of the change** ("… using gpt-5.5", "generated with Claude Sonnet") is **TP**. A
   model named as the subject of the change ("Add GPT-5.5 support") is **FP**. Whether a repository makes its
   commits in batch is not part of the label.
5. **AI-made code that is cleaned up.** **TP** when the AI-made code is part of this commit's change (for example,
   the same pull request or squash generated it and then cleaned it). **FP** when the commit only cleans up or
   fixes AI-made code of an earlier commit. **UNCLEAR** when the commit does not tell.
6. **Accounts and bots.** Check every account or bot you do not know: its documentation or website, its GitHub
   profile or app page, and the people involved in the commit. An organisation's account named after an AI coding
   tool (for example `Claude <svc-…-claude@company.com>`) is **TP**. A bot that does not generate, assist with or
   suggest code (infrastructure, CI, release or dependency bots) is **FP**. Check bots carefully: "ai" in a name
   proves nothing. Do your best with the documentation you find, and write in the notes what you found.
7. **Squash commits** are **TP** when one or more of the bundled commits were made with an AI tool, even if the
   others were not.
8. **AI-use declarations of a pull-request template** (a section or a checkbox such as "AI-assisted: [ ] yes
   [ ] no"): **TP** only when the declaration says that AI was used; **FP** when it says no or is left empty;
   **UNCLEAR** when it is ambiguous.
9. **UNCLEAR is rare.** Before you choose it, try everything you can to find a signal: the commit and its pull
   request on GitHub, and the documentation of a named tool or bot. Do not force a label without a signal, but do
   not choose UNCLEAR when you lean one way.

## 7. Ground rules

* Judge each commit on its own. Do not go back to make your labels consistent with a pattern you think you see.
* There is no target number of TPs. Do not try to balance the labels.
