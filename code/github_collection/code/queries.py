"""GraphQL queries of the GitHub collection stage."""
from __future__ import annotations

import json

ACTOR = "email name user { databaseId login }"
ISSUE = "number title createdAt author { login } labels(first: 20) { nodes { name } } issueType { name }"

# Commits: account IDs of author, committer and co-authors (4a) and the complete PR association (4f).
COMMIT = f"""fragment C on Commit {{
  oid
  author {{ {ACTOR} }}
  committer {{ {ACTOR} }}
  authors(first: 10) {{ totalCount nodes {{ {ACTOR} }} }}
  associatedPullRequests(first: 10) {{ totalCount nodes {{ number state merged mergedAt baseRefName mergeCommit {{ oid }} }} }}
}}"""

# Every PR of the repository (4b), one page of 100.
PR_LIST = """query($owner: String!, $name: String!, $after: String, $first: Int!) {
  rateLimit { cost remaining }
  repository(owner: $owner, name: $name) {
    defaultBranchRef { name }
    pullRequests(first: $first, after: $after, orderBy: {field: CREATED_AT, direction: ASC}) {
      pageInfo { hasNextPage endCursor }
      nodes {
        number title state merged mergedAt createdAt headRefName baseRefName isCrossRepository
        author { __typename login ... on User { databaseId } ... on Bot { databaseId } }
        mergeCommit { oid author { user { login databaseId } } }
        commits { totalCount }
        labels(first: 20) { nodes { name } }
      }
    }
  }
}"""

# Details of a PR: description, closing issues, timeline links (4e); with inner commits for squashes (4c).
def detail_fragments(timeline: int = 50, commits: int = 100, authors: int = 10) -> tuple[str, str]:
    """The fragments D (a PR's details) and S (the same with its inner commits), with these page sizes."""
    detail = f"""fragment D on PullRequest {{
  number title body
  closingIssuesReferences(first: 10) {{ totalCount nodes {{ {ISSUE} }} }}
  timelineItems(first: {timeline}, itemTypes: [CONNECTED_EVENT, CROSS_REFERENCED_EVENT]) {{ nodes {{ __typename
    ... on ConnectedEvent {{ subject {{ __typename ... on Issue {{ {ISSUE} }} }} }}
    ... on CrossReferencedEvent {{ source {{ __typename ... on Issue {{ {ISSUE} }} }} }}
  }} }}
}}"""
    with_commits = detail + f"""
fragment S on PullRequest {{
  ...D
  commits(first: {commits}) {{ totalCount nodes {{ commit {{
    oid message
    author {{ {ACTOR} }}
    committer {{ {ACTOR} }}
    authors(first: {authors}) {{ nodes {{ {ACTOR} }} }}
  }} }} }}
}}"""
    return detail, with_commits


DETAIL, DETAIL_WITH_COMMITS = detail_fragments()
# For a single PR that GitHub cannot serve with the full page sizes (HTTP 502/503/504): smaller, then minimal.
DETAIL_REDUCED, DETAIL_WITH_COMMITS_REDUCED = detail_fragments(timeline=10, commits=25, authors=3)
DETAIL_MINIMAL, DETAIL_WITH_COMMITS_MINIMAL = detail_fragments(timeline=5, commits=5, authors=1)

# Commits of an agent PR, for the census-scale PR channel (hash, and author e-mail, time and subject for
# rebased copies; the author's account for the attribution rule).
AGENT_PR_COMMITS = f"""fragment A on PullRequest {{
  number
  commits(first: 250) {{ totalCount nodes {{ commit {{ oid messageHeadline authoredDate author {{ {ACTOR} }} }} }} }}
}}"""

# Issue or PR cited as #N (4e and the resolution of #N in commit messages).
ISSUE_OR_PR = f"""fragment I on IssueOrPullRequest {{
  __typename
  ... on Issue {{ {ISSUE} }}
  ... on PullRequest {{ number title createdAt author {{ login }} labels(first: 20) {{ nodes {{ name }} }} }}
}}"""


def repo_query(owner: str, name: str, body: str, fragments: str) -> str:
    return (f"query {{ rateLimit {{ cost remaining }} repository(owner: {json.dumps(owner)}, name: {json.dumps(name)}) "
            f"{{ {body} }} }} {fragments}")


def commits_body(oids: list[str]) -> str:
    return " ".join(f'c{i}: object(oid: "{o}") {{ ...C }}' for i, o in enumerate(oids))


def prs_body(numbers: list[int], with_commits: bool) -> str:
    frag = "S" if with_commits else "D"
    return " ".join(f"p{i}: pullRequest(number: {int(n)}) {{ ...{frag} }}" for i, n in enumerate(numbers))


def agent_prs_body(numbers: list[int]) -> str:
    return " ".join(f"p{i}: pullRequest(number: {int(n)}) {{ ...A }}" for i, n in enumerate(numbers))


def issues_body(numbers: list[int]) -> str:
    return " ".join(f"i{i}: issueOrPullRequest(number: {int(n)}) {{ ...I }}" for i, n in enumerate(numbers))
