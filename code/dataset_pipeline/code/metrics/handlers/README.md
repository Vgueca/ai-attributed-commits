# How metrics receive their inputs

[compute_metrics.py](../compute_metrics.py) uses the [registry](../registry.py)
to select a handler for a metric. The handler reads the relevant parts of
the current [commit context](../context.py) and computes the value or calls
a helper in `primitives/`.

| Handler | Input | Examples |
|---|---|---|
| [simple.py](simple.py) | Java changes, file paths and line counts | Churn, file entropy, number of directories |
| [historical.py](historical.py) | Author and file records before the current commit | Experience, file age |
| [complexity.py](complexity.py) | Eligible files before and after the change, or added lines for `SecurityPatterns_LA` | Nesting depth, complexity deltas |
| [stylometry_diff.py](stylometry_diff.py) | Changed lines grouped by scope or file | Token repetition, keyword density |
| [stylometry_inline.py](stylometry_inline.py) | Raw lines, lines without comments, diff hunks and file records | Comment length, whitespace, hunk size |

## Line selection

| Scope | Original text | Text without comments |
|---|---|---|
| Additions | `ctx.added_lines` | `ctx.added_lines_code` |
| Deletions | `ctx.deleted_lines` | `ctx.deleted_lines_code` |
| Both | `ctx.all_lines` | `ctx.all_lines_code` |

`ctx.line_set(scope, code_only)` removes the internal separator between
added and deleted lines. Function metrics that need this boundary when
parsing both sets read `ctx.all_lines` or `ctx.all_lines_code` directly.
