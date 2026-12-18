"""What each candidate rule family of the detector looks for, in plain words (shared by the annotation
dashboard and the LLM judge, so that people and models read the same explanation)."""

GLOSSES = [
    ("message:explicit-attribution", "The message says that an AI tool made or helped to make a change."),
    ("message:agent-task-link", "The message links to an AI agent task or session."),
    ("message:explicit-context", "The message names an AI tool or model in a sentence that may describe how the "
                                 "change was made."),
    ("message:model-marker", "The message names an AI model."),
    ("message:ai-generated-assisted", "The message contains a term such as 'AI-generated' or 'AI-assisted'."),
    ("message:nonterminal-", "An attribution line (such as Co-authored-by) inside the message body, not in the final "
                             "trailer block: for example in the list of commits of a squash."),
    ("trailer:co-authored-by", "A Co-authored-by trailer whose identity is not a verified AI account."),
    ("trailer:assisted-by", "An Assisted-by trailer."),
    ("trailer:made-with", "A Made-with trailer."),
    ("trailer:generated-by", "A Generated-by trailer."),
    ("author:", "The author identity looks like an AI tool or agent, but it is not a verified agent account."),
    ("committer:", "The committer identity looks like an AI tool or agent, but it is not a verified agent account."),
    ("identity:", "An author, committer or co-author identity looks like an AI tool or agent, but it is not a verified "
                  "agent account."),
]


def gloss(rule: str) -> str:
    for prefix, text in GLOSSES:
        if rule.startswith(prefix):
            return text
    return "A candidate rule of the detector."
