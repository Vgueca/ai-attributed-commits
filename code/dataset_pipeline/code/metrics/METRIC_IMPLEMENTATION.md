# Metric dictionary

Each row gives a column in the companion dataset's `corpus.parquet`,
its definition and a link to the Python implementation. Numbers follow
the [metric registry](registry.py). Search for a name or select a family.

| Family | Columns | RQ1 comparison |
|---|---:|---|
| [Size and diffusion](#size-and-diffusion-56) | 56 | Time matching (TMD) |
| [Author experience](#author-experience-8) | 8 | Time and size matching (TSMD) |
| [File history](#file-history-10) | 10 | TSMD |
| [Code complexity](#code-complexity-26) | 26 | TSMD |
| [Comments, formatting and patch layout](#comments-formatting-and-patch-layout-144) | 144 | TSMD |
| [Lexical style](#lexical-style-207) | 207 | TSMD |

The engine processes author experience and file history together. RQ2
evaluates them separately. In [metric_groups.csv](../../../../results/metric_groups.csv),
`family` identifies the concept being measured, `group` identifies correlated
metrics and `medoid` marks the representative of each group.

**Reading names.** `_LA` and `_LD` restrict a measure to added or deleted
lines. Where a combined measure exists, the bare name covers both.
Some commands accept `_ALL` as an alias. `LA` and `LD` by themselves count lines.
`Avg`, `Std`, `Max` and `Min` give the mean, population standard deviation,
maximum and minimum over the units named in the definition.

**Missing values.** Keep missing measurements separate from zero.
Changes above 100 Java files or 10,000 changed Java lines skip non-history
measures. Full-source complexity has a default file limit of 2,000 lines.

## Size and diffusion (56)

These measures use Java modifications. The two Java proportions also use non-Java files in their denominator.
For normalised entropy, take positive weights only, divide each by their sum and compute
`-sum(p * log2(p)) / log2(n)` over the `n` positive weights. Return zero for fewer than two.
A diff hunk is a block introduced by a hunk header. Its length excludes context lines.

| # | Metric | Definition | Implementation |
|---:|---|---|---|
| 1 | `NS` | Distinct subsystems touched | [simple](handlers/simple.py) |
| 2 | `ND` | Distinct parent directories touched | [simple](handlers/simple.py) |
| 3 | `NF` | Number of modified files | [simple](handlers/simple.py) |
| 4 | `Entropy` | Normalised entropy of churn across files | [simple](handlers/simple.py) |
| 5 | `LA` | Lines added | [simple](handlers/simple.py) |
| 6 | `LD` | Lines deleted | [simple](handlers/simple.py) |
| 7 | `LT` | Total lines in the pre-change versions of touched files | [simple](handlers/simple.py) |
| 8 | `Churn` | Added plus deleted lines | [simple](handlers/simple.py) |
| 9 | `Entropy_LA` | Normalised entropy of added lines across files | [simple](handlers/simple.py) |
| 10 | `Entropy_LD` | Normalised entropy of deleted lines across files | [simple](handlers/simple.py) |
| 11 | `ChurnPerFile` | Churn divided by NF | [simple](handlers/simple.py) |
| 12 | `LAPerFile` | LA divided by NF | [simple](handlers/simple.py) |
| 13 | `LARatio` | LA divided by Churn | [simple](handlers/simple.py) |
| 14 | `LDPerFile` | LD divided by NF | [simple](handlers/simple.py) |
| 15 | `LDRatio` | LD divided by Churn | [simple](handlers/simple.py) |
| 16 | `NET` | Added minus deleted lines | [simple](handlers/simple.py) |
| 17 | `NSPerFile` | NS divided by NF | [simple](handlers/simple.py) |
| 18 | `NSEntropy` | Normalised entropy of modified file counts across subsystems | [simple](handlers/simple.py) |
| 19 | `NF_LA` | Files with at least one added line | [simple](handlers/simple.py) |
| 20 | `NF_LD` | Files with at least one deleted line | [simple](handlers/simple.py) |
| 21 | `NewFiles` | Files added | [simple](handlers/simple.py) |
| 22 | `DeletedFiles` | Files deleted | [simple](handlers/simple.py) |
| 23 | `NDPerFile` | ND divided by NF | [simple](handlers/simple.py) |
| 24 | `AvgDirectoryDepth` | Mean of number of parent directory components per file | [simple](handlers/simple.py) |
| 25 | `MaxDirectoryDepth` | Maximum of number of parent directory components per file | [simple](handlers/simple.py) |
| 26 | `MinDirectoryDepth` | Minimum of number of parent directory components per file | [simple](handlers/simple.py) |
| 27 | `StdDirectoryDepth` | Standard deviation of number of parent directory components per file | [simple](handlers/simple.py) |
| 28 | `MaxLT` | Maximum of line count across files with nonempty pre-change source | [simple](handlers/simple.py) |
| 29 | `MinLT` | Minimum of line count across files with nonempty pre-change source | [simple](handlers/simple.py) |
| 30 | `AvgLT` | Mean of line count across files with nonempty pre-change source | [simple](handlers/simple.py) |
| 31 | `StdLT` | Standard deviation of line count across files with nonempty pre-change source | [simple](handlers/simple.py) |
| 32 | `JavaFilesProportion` | Java modifications divided by all file modifications | [simple](handlers/simple.py) |
| 33 | `JavaLinesProportion` | Java churn divided by churn across all files | [simple](handlers/simple.py) |
| 34 | `MaxLAPerFile` | Maximum of added lines per file | [simple](handlers/simple.py) |
| 35 | `MinLAPerFile` | Minimum of added lines per file | [simple](handlers/simple.py) |
| 36 | `StdLAPerFile` | Standard deviation of added lines per file | [simple](handlers/simple.py) |
| 37 | `MaxLDPerFile` | Maximum of deleted lines per file | [simple](handlers/simple.py) |
| 38 | `MinLDPerFile` | Minimum of deleted lines per file | [simple](handlers/simple.py) |
| 39 | `StdLDPerFile` | Standard deviation of deleted lines per file | [simple](handlers/simple.py) |
| 40 | `MaxChurnPerFile` | Maximum of churn per file | [simple](handlers/simple.py) |
| 41 | `MinChurnPerFile` | Minimum of churn per file | [simple](handlers/simple.py) |
| 42 | `StdChurnPerFile` | Standard deviation of churn per file | [simple](handlers/simple.py) |
| 43 | `AvgNETPerFile` | Mean of net line change per file | [simple](handlers/simple.py) |
| 44 | `MaxNETPerFile` | Maximum of net line change per file | [simple](handlers/simple.py) |
| 45 | `MinNETPerFile` | Minimum of net line change per file | [simple](handlers/simple.py) |
| 46 | `StdNETPerFile` | Standard deviation of net line change per file | [simple](handlers/simple.py) |
| 47 | `AvgHunksPerFile` | Mean of hunks per file | [stylometry_inline](handlers/stylometry_inline.py) |
| 48 | `AvgHunksPerFile_LA` | Mean number of hunks containing additions per modified file | [stylometry_inline](handlers/stylometry_inline.py) |
| 49 | `AvgHunksPerFile_LD` | Mean number of hunks containing deletions per modified file | [stylometry_inline](handlers/stylometry_inline.py) |
| 50 | `StdHunksPerFile` | Standard deviation of hunks per file | [stylometry_inline](handlers/stylometry_inline.py) |
| 51 | `MaxHunksPerFile` | Maximum of hunks per file | [stylometry_inline](handlers/stylometry_inline.py) |
| 52 | `MinHunksPerFile` | Minimum of hunks per file | [stylometry_inline](handlers/stylometry_inline.py) |
| 53 | `AvgHunkLength` | Mean of added plus deleted lines per hunk | [stylometry_inline](handlers/stylometry_inline.py) |
| 54 | `StdHunkLength` | Standard deviation of added plus deleted lines per hunk | [stylometry_inline](handlers/stylometry_inline.py) |
| 55 | `MaxHunkLength` | Maximum of added plus deleted lines per hunk | [stylometry_inline](handlers/stylometry_inline.py) |
| 56 | `MinHunkLength` | Minimum of added plus deleted lines per hunk | [stylometry_inline](handlers/stylometry_inline.py) |

## Author experience (8)

The history key is the Git author name, falling back to email and then `unknown`. It is separate from
the resolved developer IDs used in matching and prediction. A subsystem is a top-level directory or
`root` for a file at the repository root. The history walk includes local and remote refs and reads prior records before updating them with the current change.

For example, one previous commit by the same author touched two files in `src` and one in `test`.
If the current change touches both subsystems and there are no other prior commits, `EXP = 1`,
`SEXP = 2` and `MaxSEXPPerSubsystem = 1`. Multiple files in `src` contribute only once.

| # | Metric | Definition | Implementation |
|---:|---|---|---|
| 57 | `EXP` | Prior commits by this author touching Java | [historical](handlers/historical.py) |
| 58 | `REXP` | Sum over those commits of `1 / (1 + floor(max(0, age_days) / 365.25))` using committer dates | [historical](handlers/historical.py) |
| 59 | `NormREXP` | REXP divided by the larger of EXP and one | [historical](handlers/historical.py) |
| 60 | `SEXP` | Sum of prior author commit counts over the distinct subsystems touched | [historical](handlers/historical.py) |
| 71 | `AvgSEXPPerSubsystem` | Mean of prior author commit counts per touched subsystem | [historical](handlers/historical.py) |
| 72 | `MaxSEXPPerSubsystem` | Maximum of prior author commit counts per touched subsystem | [historical](handlers/historical.py) |
| 73 | `MinSEXPPerSubsystem` | Minimum of prior author commit counts per touched subsystem | [historical](handlers/historical.py) |
| 74 | `StdSEXPPerSubsystem` | Standard deviation of prior author commit counts per touched subsystem | [historical](handlers/historical.py) |

## File history (10)

History is read before the current commit is applied. Look up the new path first, then the old path
for a rename. Age uses the signed difference in whole days between committer timestamps. Files
without a previous observation are omitted from age summaries and contribute zero prior authors.

| # | Metric | Definition | Implementation |
|---:|---|---|---|
| 61 | `AGE` | Mean days since the last change across files with history | [historical](handlers/historical.py) |
| 62 | `NUC` | Distinct most recent prior commit hashes across files with history | [historical](handlers/historical.py) |
| 63 | `NDEV` | Distinct prior authors across the files touched | [historical](handlers/historical.py) |
| 64 | `MaxAGE` | Maximum of days since the last change across files with history | [historical](handlers/historical.py) |
| 65 | `MinAGE` | Minimum of days since the last change across files with history | [historical](handlers/historical.py) |
| 66 | `StdAGE` | Standard deviation of days since the last change across files with history | [historical](handlers/historical.py) |
| 67 | `AvgNDEVPerFile` | Mean of prior author counts per file | [historical](handlers/historical.py) |
| 68 | `MaxNDEVPerFile` | Maximum of prior author counts per file | [historical](handlers/historical.py) |
| 69 | `MinNDEVPerFile` | Minimum of prior author counts per file | [historical](handlers/historical.py) |
| 70 | `StdNDEVPerFile` | Standard deviation of prior author counts per file | [historical](handlers/historical.py) |

## Code complexity (26)

Compute a value on each side of a file change, then summarise the **per-file differences**.
An added file contributes its after value and a deletion contributes the negative before value.
A modification contributes after minus before when both values are available and zero if only
one is available. If neither is available the difference is missing. Aggregation skips missing
differences and returns a missing value when all differences are missing.

The full-file security ratio counts `try`, `throw`, `assert` and `synchronized` statement nodes
(including try-with-resources) and declared exception type identifiers, divided by the counted
statement nodes. `SecurityPatterns_LA` counts the words `try`, `throw`, `throws`, `assert` and `synchronized`
in cleaned additions. Neither measure detects vulnerabilities.

| # | Metric | Definition | Implementation |
|---:|---|---|---|
| 75 | `AvgCyclomaticComplexity` | Mean of per-file change in total cyclomatic complexity | [cyclomatic_complexity](primitives/cyclomatic_complexity.py) `_calculate_cyclomatic_complexity` |
| 76 | `StdCyclomaticComplexity` | Standard deviation of per-file change in total cyclomatic complexity | [cyclomatic_complexity](primitives/cyclomatic_complexity.py) `_calculate_cyclomatic_complexity` |
| 77 | `MaxCyclomaticComplexity` | Maximum of per-file change in total cyclomatic complexity | [cyclomatic_complexity](primitives/cyclomatic_complexity.py) `_calculate_cyclomatic_complexity` |
| 78 | `MinCyclomaticComplexity` | Minimum of per-file change in total cyclomatic complexity | [cyclomatic_complexity](primitives/cyclomatic_complexity.py) `_calculate_cyclomatic_complexity` |
| 79 | `AvgNestingDepth` | Mean of per-file change in maximum nesting depth | [nesting_depth](primitives/nesting_depth.py) `_calculate_nesting_depth` |
| 80 | `StdNestingDepth` | Standard deviation of per-file change in maximum nesting depth | [nesting_depth](primitives/nesting_depth.py) `_calculate_nesting_depth` |
| 81 | `MaxNestingDepth` | Maximum of per-file change in maximum nesting depth | [nesting_depth](primitives/nesting_depth.py) `_calculate_nesting_depth` |
| 82 | `MinNestingDepth` | Minimum of per-file change in maximum nesting depth | [nesting_depth](primitives/nesting_depth.py) `_calculate_nesting_depth` |
| 83 | `AvgMeanNestingDepth` | Mean of per-file change in mean depth of nesting nodes | [avg_nesting_depth](primitives/avg_nesting_depth.py) `_calculate_avg_nesting_depth` |
| 84 | `StdMeanNestingDepth` | Standard deviation of per-file change in mean depth of nesting nodes | [avg_nesting_depth](primitives/avg_nesting_depth.py) `_calculate_avg_nesting_depth` |
| 85 | `MaxMeanNestingDepth` | Maximum of per-file change in mean depth of nesting nodes | [avg_nesting_depth](primitives/avg_nesting_depth.py) `_calculate_avg_nesting_depth` |
| 86 | `MinMeanNestingDepth` | Minimum of per-file change in mean depth of nesting nodes | [avg_nesting_depth](primitives/avg_nesting_depth.py) `_calculate_avg_nesting_depth` |
| 87 | `AvgInternalBranchingFactor` | Mean of per-file change in mean named children per internal syntax node | [branching_factor](primitives/branching_factor.py) `_calculate_avg_branching_factor` |
| 88 | `StdInternalBranchingFactor` | Standard deviation of per-file change in mean named children per internal syntax node | [branching_factor](primitives/branching_factor.py) `_calculate_avg_branching_factor` |
| 89 | `MaxInternalBranchingFactor` | Maximum of per-file change in mean named children per internal syntax node | [branching_factor](primitives/branching_factor.py) `_calculate_avg_branching_factor` |
| 90 | `MinInternalBranchingFactor` | Minimum of per-file change in mean named children per internal syntax node | [branching_factor](primitives/branching_factor.py) `_calculate_avg_branching_factor` |
| 91 | `AvgBranchingFactor` | Mean of per-file change in maximum named children per syntax node | [branching_factor](primitives/branching_factor.py) `_calculate_branching_factor` |
| 92 | `StdBranchingFactor` | Standard deviation of per-file change in maximum named children per syntax node | [branching_factor](primitives/branching_factor.py) `_calculate_branching_factor` |
| 93 | `MaxBranchingFactor` | Maximum of per-file change in maximum named children per syntax node | [branching_factor](primitives/branching_factor.py) `_calculate_branching_factor` |
| 94 | `MinBranchingFactor` | Minimum of per-file change in maximum named children per syntax node | [branching_factor](primitives/branching_factor.py) `_calculate_branching_factor` |
| 95 | `AvgSecurityPatterns` | Mean of per-file change in the security ratio | [SecurityPatterns](primitives/SecurityPatterns.py) `_calculate_security_ratio` |
| 96 | `StdSecurityPatterns` | Standard deviation of per-file change in the security ratio | [SecurityPatterns](primitives/SecurityPatterns.py) `_calculate_security_ratio` |
| 97 | `MaxSecurityPatterns` | Maximum of per-file change in the security ratio | [SecurityPatterns](primitives/SecurityPatterns.py) `_calculate_security_ratio` |
| 98 | `MinSecurityPatterns` | Minimum of per-file change in the security ratio | [SecurityPatterns](primitives/SecurityPatterns.py) `_calculate_security_ratio` |
| 99 | `MaxAbsSecurityPatternsDelta` | Signed change in the security ratio with the largest absolute value across files | [SecurityPatterns](primitives/SecurityPatterns.py) `_calculate_security_ratio` |
| 100 | `SecurityPatterns_LA` | Pattern matches in cleaned added lines divided by lines ending in `;` or `{` after excluding package, import and type declarations from the denominator | [complexity](handlers/complexity.py) |

## Comments, formatting and patch layout (144)

For these measures the scope is all changed lines unless the name ends in `_LA` (added)
or `_LD` (deleted). Comment matches include their delimiters. Comment lengths trim outer
whitespace. The character shares use only comment characters as their denominator.
For example, `CommentCharDensity_LA` divides the length of matched comments by
the length of the joined additions. `LineCommentCharShare_LA` instead divides
line-comment characters by all comment characters in those additions.
Formatting measures generally use comment-stripped lines. Trailing whitespace uses the raw diff.

| # | Metric | Definition | Implementation |
|---:|---|---|---|
| 101 | `AvgLineLength` | Mean of characters per nonblank line | [stylometry_inline](handlers/stylometry_inline.py) |
| 102 | `AvgLineLength_LA` | Mean of characters per nonblank line (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 103 | `AvgLineLength_LD` | Mean of characters per nonblank line (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 104 | `StdLineLength` | Standard deviation of characters per nonblank line | [stylometry_inline](handlers/stylometry_inline.py) |
| 105 | `StdLineLength_LA` | Standard deviation of characters per nonblank line (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 106 | `StdLineLength_LD` | Standard deviation of characters per nonblank line (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 107 | `MaxLineLength` | Maximum of characters per nonblank line | [stylometry_inline](handlers/stylometry_inline.py) |
| 108 | `MaxLineLength_LA` | Maximum of characters per nonblank line (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 109 | `MaxLineLength_LD` | Maximum of characters per nonblank line (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 110 | `MinLineLength` | Minimum of characters per nonblank line | [stylometry_inline](handlers/stylometry_inline.py) |
| 111 | `MinLineLength_LA` | Minimum of characters per nonblank line (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 112 | `MinLineLength_LD` | Minimum of characters per nonblank line (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 113 | `TabDensity` | Tabs divided by characters excluding line separators | [stylometry_inline](handlers/stylometry_inline.py) |
| 114 | `TabDensity_LA` | Tabs divided by characters excluding line separators (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 115 | `TabDensity_LD` | Tabs divided by characters excluding line separators (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 116 | `AvgTabCount` | Mean of tabs per nonempty line | [stylometry_inline](handlers/stylometry_inline.py) |
| 117 | `AvgTabCount_LA` | Mean of tabs per nonempty line (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 118 | `AvgTabCount_LD` | Mean of tabs per nonempty line (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 119 | `StdTabCount` | Standard deviation of tabs per nonempty line | [stylometry_inline](handlers/stylometry_inline.py) |
| 120 | `StdTabCount_LA` | Standard deviation of tabs per nonempty line (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 121 | `StdTabCount_LD` | Standard deviation of tabs per nonempty line (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 122 | `MaxTabCount` | Maximum of tabs per nonempty line | [stylometry_inline](handlers/stylometry_inline.py) |
| 123 | `MaxTabCount_LA` | Maximum of tabs per nonempty line (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 124 | `MaxTabCount_LD` | Maximum of tabs per nonempty line (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 125 | `MinTabCount` | Minimum of tabs per nonempty line | [stylometry_inline](handlers/stylometry_inline.py) |
| 126 | `MinTabCount_LA` | Minimum of tabs per nonempty line (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 127 | `MinTabCount_LD` | Minimum of tabs per nonempty line (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 128 | `SpaceDensity` | Spaces divided by characters excluding line separators | [stylometry_inline](handlers/stylometry_inline.py) |
| 129 | `SpaceDensity_LA` | Spaces divided by characters excluding line separators (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 130 | `SpaceDensity_LD` | Spaces divided by characters excluding line separators (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 131 | `AvgSpaceCount` | Mean of spaces per nonempty line | [stylometry_inline](handlers/stylometry_inline.py) |
| 132 | `AvgSpaceCount_LA` | Mean of spaces per nonempty line (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 133 | `AvgSpaceCount_LD` | Mean of spaces per nonempty line (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 134 | `StdSpaceCount` | Standard deviation of spaces per nonempty line | [stylometry_inline](handlers/stylometry_inline.py) |
| 135 | `StdSpaceCount_LA` | Standard deviation of spaces per nonempty line (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 136 | `StdSpaceCount_LD` | Standard deviation of spaces per nonempty line (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 137 | `MaxSpaceCount` | Maximum of spaces per nonempty line | [stylometry_inline](handlers/stylometry_inline.py) |
| 138 | `MaxSpaceCount_LA` | Maximum of spaces per nonempty line (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 139 | `MaxSpaceCount_LD` | Maximum of spaces per nonempty line (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 140 | `MinSpaceCount` | Minimum of spaces per nonempty line | [stylometry_inline](handlers/stylometry_inline.py) |
| 141 | `MinSpaceCount_LA` | Minimum of spaces per nonempty line (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 142 | `MinSpaceCount_LD` | Minimum of spaces per nonempty line (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 143 | `EmptyLineDensity` | Fraction of lines empty after trimming | [stylometry_inline](handlers/stylometry_inline.py) |
| 144 | `EmptyLineDensity_LA` | Fraction of lines empty after trimming (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 145 | `EmptyLineDensity_LD` | Fraction of lines empty after trimming (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 146 | `MaxConsecutiveEmptyLines` | Longest run of blank lines | [stylometry_inline](handlers/stylometry_inline.py) |
| 147 | `MaxConsecutiveEmptyLines_LA` | Longest run of blank lines (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 148 | `MaxConsecutiveEmptyLines_LD` | Longest run of blank lines (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 149 | `WhitespaceToNonWhitespaceRatio` | Spaces, tabs and joining newlines divided by other characters | [stylometry_inline](handlers/stylometry_inline.py) |
| 150 | `WhitespaceToNonWhitespaceRatio_LA` | Spaces, tabs and joining newlines divided by other characters (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 151 | `WhitespaceToNonWhitespaceRatio_LD` | Spaces, tabs and joining newlines divided by other characters (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 152 | `AvgWhitespaceChars` | Mean of spaces plus tabs per nonempty line | [stylometry_inline](handlers/stylometry_inline.py) |
| 153 | `AvgWhitespaceChars_LA` | Mean of spaces plus tabs per nonempty line (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 154 | `AvgWhitespaceChars_LD` | Mean of spaces plus tabs per nonempty line (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 155 | `StdWhitespaceChars` | Standard deviation of spaces plus tabs per nonempty line | [stylometry_inline](handlers/stylometry_inline.py) |
| 156 | `StdWhitespaceChars_LA` | Standard deviation of spaces plus tabs per nonempty line (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 157 | `StdWhitespaceChars_LD` | Standard deviation of spaces plus tabs per nonempty line (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 158 | `MaxWhitespaceChars` | Maximum of spaces plus tabs per nonempty line | [stylometry_inline](handlers/stylometry_inline.py) |
| 159 | `MaxWhitespaceChars_LA` | Maximum of spaces plus tabs per nonempty line (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 160 | `MaxWhitespaceChars_LD` | Maximum of spaces plus tabs per nonempty line (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 161 | `MinWhitespaceChars` | Minimum of spaces plus tabs per nonempty line | [stylometry_inline](handlers/stylometry_inline.py) |
| 162 | `MinWhitespaceChars_LA` | Minimum of spaces plus tabs per nonempty line (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 163 | `MinWhitespaceChars_LD` | Minimum of spaces plus tabs per nonempty line (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 164 | `SpaceBeforeParenthesisRatio` | Fraction of word and opening-parenthesis matches with intervening whitespace | [stylometry_inline](handlers/stylometry_inline.py) |
| 165 | `SpaceBeforeParenthesisRatio_LA` | Fraction of word and opening-parenthesis matches with intervening whitespace (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 166 | `SpaceBeforeParenthesisRatio_LD` | Fraction of word and opening-parenthesis matches with intervening whitespace (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 167 | `TrailingWhitespaceRatio` | Fraction of raw changed lines ending in whitespace | [stylometry_inline](handlers/stylometry_inline.py) |
| 168 | `TrailingWhitespaceRatio_LA` | Fraction of raw changed lines ending in whitespace (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 169 | `TrailingWhitespaceRatio_LD` | Fraction of raw changed lines ending in whitespace (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 170 | `NewLineBeforeOpenBraceRatio` | Fraction of opening braces at the start of a line after optional spaces or tabs | [stylometry_inline](handlers/stylometry_inline.py) |
| 171 | `NewLineBeforeOpenBraceRatio_LA` | Fraction of opening braces at the start of a line after optional spaces or tabs (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 172 | `NewLineBeforeOpenBraceRatio_LD` | Fraction of opening braces at the start of a line after optional spaces or tabs (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 173 | `CommentCharDensity` | Comment characters divided by all characters in the joined text | [stylometry_inline](handlers/stylometry_inline.py) |
| 174 | `CommentCharDensity_LA` | Comment characters divided by all characters in the joined text (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 175 | `CommentCharDensity_LD` | Comment characters divided by all characters in the joined text (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 176 | `CommentWordDensity` | Comment words divided by comment plus code words using whitespace splitting after comment extraction | [stylometry_inline](handlers/stylometry_inline.py) |
| 177 | `CommentWordDensity_LA` | Comment words divided by comment plus code words using whitespace splitting after comment extraction (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 178 | `CommentWordDensity_LD` | Comment words divided by comment plus code words using whitespace splitting after comment extraction (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 179 | `AvgCommentLength` | Mean of characters per comment | [stylometry_inline](handlers/stylometry_inline.py) |
| 180 | `AvgCommentLength_LA` | Mean of characters per comment (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 181 | `AvgCommentLength_LD` | Mean of characters per comment (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 182 | `StdCommentLength` | Standard deviation of characters per comment | [stylometry_inline](handlers/stylometry_inline.py) |
| 183 | `StdCommentLength_LA` | Standard deviation of characters per comment (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 184 | `StdCommentLength_LD` | Standard deviation of characters per comment (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 185 | `MaxCommentLength` | Maximum of characters per comment | [stylometry_inline](handlers/stylometry_inline.py) |
| 186 | `MaxCommentLength_LA` | Maximum of characters per comment (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 187 | `MaxCommentLength_LD` | Maximum of characters per comment (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 188 | `MinCommentLength` | Minimum of characters per comment | [stylometry_inline](handlers/stylometry_inline.py) |
| 189 | `MinCommentLength_LA` | Minimum of characters per comment (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 190 | `MinCommentLength_LD` | Minimum of characters per comment (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 191 | `AvgLineCommentLength` | Mean of characters per line comment | [stylometry_inline](handlers/stylometry_inline.py) |
| 192 | `AvgLineCommentLength_LA` | Mean of characters per line comment (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 193 | `AvgLineCommentLength_LD` | Mean of characters per line comment (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 194 | `StdLineCommentLength` | Standard deviation of characters per line comment | [stylometry_inline](handlers/stylometry_inline.py) |
| 195 | `StdLineCommentLength_LA` | Standard deviation of characters per line comment (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 196 | `StdLineCommentLength_LD` | Standard deviation of characters per line comment (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 197 | `MaxLineCommentLength` | Maximum of characters per line comment | [stylometry_inline](handlers/stylometry_inline.py) |
| 198 | `MaxLineCommentLength_LA` | Maximum of characters per line comment (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 199 | `MaxLineCommentLength_LD` | Maximum of characters per line comment (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 200 | `MinLineCommentLength` | Minimum of characters per line comment | [stylometry_inline](handlers/stylometry_inline.py) |
| 201 | `MinLineCommentLength_LA` | Minimum of characters per line comment (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 202 | `MinLineCommentLength_LD` | Minimum of characters per line comment (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 203 | `AvgBlockCommentLength` | Mean of characters per non-Javadoc block comment | [stylometry_inline](handlers/stylometry_inline.py) |
| 204 | `AvgBlockCommentLength_LA` | Mean of characters per non-Javadoc block comment (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 205 | `AvgBlockCommentLength_LD` | Mean of characters per non-Javadoc block comment (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 206 | `StdBlockCommentLength` | Standard deviation of characters per non-Javadoc block comment | [stylometry_inline](handlers/stylometry_inline.py) |
| 207 | `StdBlockCommentLength_LA` | Standard deviation of characters per non-Javadoc block comment (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 208 | `StdBlockCommentLength_LD` | Standard deviation of characters per non-Javadoc block comment (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 209 | `MaxBlockCommentLength` | Maximum of characters per non-Javadoc block comment | [stylometry_inline](handlers/stylometry_inline.py) |
| 210 | `MaxBlockCommentLength_LA` | Maximum of characters per non-Javadoc block comment (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 211 | `MaxBlockCommentLength_LD` | Maximum of characters per non-Javadoc block comment (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 212 | `MinBlockCommentLength` | Minimum of characters per non-Javadoc block comment | [stylometry_inline](handlers/stylometry_inline.py) |
| 213 | `MinBlockCommentLength_LA` | Minimum of characters per non-Javadoc block comment (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 214 | `MinBlockCommentLength_LD` | Minimum of characters per non-Javadoc block comment (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 215 | `AvgJavadocCommentLength` | Mean of characters per Javadoc comment | [stylometry_inline](handlers/stylometry_inline.py) |
| 216 | `AvgJavadocCommentLength_LA` | Mean of characters per Javadoc comment (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 217 | `AvgJavadocCommentLength_LD` | Mean of characters per Javadoc comment (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 218 | `StdJavadocCommentLength` | Standard deviation of characters per Javadoc comment | [stylometry_inline](handlers/stylometry_inline.py) |
| 219 | `StdJavadocCommentLength_LA` | Standard deviation of characters per Javadoc comment (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 220 | `StdJavadocCommentLength_LD` | Standard deviation of characters per Javadoc comment (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 221 | `MaxJavadocCommentLength` | Maximum of characters per Javadoc comment | [stylometry_inline](handlers/stylometry_inline.py) |
| 222 | `MaxJavadocCommentLength_LA` | Maximum of characters per Javadoc comment (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 223 | `MaxJavadocCommentLength_LD` | Maximum of characters per Javadoc comment (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 224 | `MinJavadocCommentLength` | Minimum of characters per Javadoc comment | [stylometry_inline](handlers/stylometry_inline.py) |
| 225 | `MinJavadocCommentLength_LA` | Minimum of characters per Javadoc comment (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 226 | `MinJavadocCommentLength_LD` | Minimum of characters per Javadoc comment (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 227 | `LineCommentCharShare` | Fraction of comment characters in line comments | [stylometry_inline](handlers/stylometry_inline.py) |
| 228 | `LineCommentCharShare_LA` | Fraction of comment characters in line comments (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 229 | `LineCommentCharShare_LD` | Fraction of comment characters in line comments (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 230 | `BlockCommentCharShare` | Fraction of comment characters in non-Javadoc block comments | [stylometry_inline](handlers/stylometry_inline.py) |
| 231 | `BlockCommentCharShare_LA` | Fraction of comment characters in non-Javadoc block comments (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 232 | `BlockCommentCharShare_LD` | Fraction of comment characters in non-Javadoc block comments (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 233 | `JavadocCommentCharShare` | Fraction of comment characters in Javadoc comments | [stylometry_inline](handlers/stylometry_inline.py) |
| 234 | `JavadocCommentCharShare_LA` | Fraction of comment characters in Javadoc comments (added lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 235 | `JavadocCommentCharShare_LD` | Fraction of comment characters in Javadoc comments (deleted lines) | [stylometry_inline](handlers/stylometry_inline.py) |
| 236 | `CommentWordShare` | Fraction of words in comments using the line-aware parser that also recognises comment continuation lines | [Comment2CodeRatioDiff](primitives/Comment2CodeRatioDiff.py) `_calculate_comment2code_ratio_from_lines` |
| 237 | `CommentWordShare_LA` | Fraction of words in comments using the line-aware parser that also recognises comment continuation lines (added lines) | [Comment2CodeRatioDiff](primitives/Comment2CodeRatioDiff.py) `_calculate_comment2code_ratio_from_lines` |
| 238 | `CommentWordShare_LD` | Fraction of words in comments using the line-aware parser that also recognises comment continuation lines (deleted lines) | [Comment2CodeRatioDiff](primitives/Comment2CodeRatioDiff.py) `_calculate_comment2code_ratio_from_lines` |
| 239 | `CharacterCount` | Characters including comments, excluding line separators | [CharacterCountDiff](primitives/CharacterCountDiff.py) `_calculate_character_count_from_lines` |
| 240 | `CharacterCount_LA` | Characters including comments, excluding line separators (added lines) | [CharacterCountDiff](primitives/CharacterCountDiff.py) `_calculate_character_count_from_lines` |
| 241 | `CharacterCount_LD` | Characters including comments, excluding line separators (deleted lines) | [CharacterCountDiff](primitives/CharacterCountDiff.py) `_calculate_character_count_from_lines` |
| 242 | `CodeCharacterCount` | Characters after comment removal, excluding line separators | [CharacterCountDiff](primitives/CharacterCountDiff.py) `_calculate_character_count_no_comments_from_lines` |
| 243 | `CodeCharacterCount_LA` | Characters after comment removal, excluding line separators (added lines) | [CharacterCountDiff](primitives/CharacterCountDiff.py) `_calculate_character_count_no_comments_from_lines` |
| 244 | `CodeCharacterCount_LD` | Characters after comment removal, excluding line separators (deleted lines) | [CharacterCountDiff](primitives/CharacterCountDiff.py) `_calculate_character_count_no_comments_from_lines` |

## Lexical style (207)

The scope is all changed lines unless the name ends in `_LA` (added) or `_LD` (deleted).
A pooled rate uses the whole scope. Per-file summaries give each contributing file equal weight.
For example, `KeywordDensity_LD` uses pooled deleted tokens and `MaxKeywordDensity_LD`
selects the highest file-level fraction. Function summaries pool detected declarations from
separately parsed added and deleted fragments for the combined scope. The
[Java parser](utils/ts_function_metrics.py) counts method declarations with a body and
constructors. The line span includes the signature. Parameter counts include varargs
and are zero for compact constructors without an explicit parameter list.

Halstead counts distinguish literal values. The n-gram tokenizer collapses literals.
N-gram entropy uses base 2 without the size family's normalisation.

| # | Metric | Definition | Implementation |
|---:|---|---|---|
| 245 | `KeywordDensity` | Pooled keywords per token | [KeywordDensityDiff](primitives/KeywordDensityDiff.py) `_calculate_keyword_density_from_lines` |
| 246 | `KeywordDensity_LA` | Pooled keywords per token (added lines) | [KeywordDensityDiff](primitives/KeywordDensityDiff.py) `_calculate_keyword_density_from_lines` |
| 247 | `KeywordDensity_LD` | Pooled keywords per token (deleted lines) | [KeywordDensityDiff](primitives/KeywordDensityDiff.py) `_calculate_keyword_density_from_lines` |
| 248 | `AvgKeywordDensity` | Mean of per-file values of keywords per token | [KeywordDensityDiff](primitives/KeywordDensityDiff.py) `_calculate_keyword_density_from_lines` |
| 249 | `AvgKeywordDensity_LA` | Mean of per-file values of keywords per token (added lines) | [KeywordDensityDiff](primitives/KeywordDensityDiff.py) `_calculate_keyword_density_from_lines` |
| 250 | `AvgKeywordDensity_LD` | Mean of per-file values of keywords per token (deleted lines) | [KeywordDensityDiff](primitives/KeywordDensityDiff.py) `_calculate_keyword_density_from_lines` |
| 251 | `StdKeywordDensity` | Standard deviation of per-file values of keywords per token | [KeywordDensityDiff](primitives/KeywordDensityDiff.py) `_calculate_keyword_density_from_lines` |
| 252 | `StdKeywordDensity_LA` | Standard deviation of per-file values of keywords per token (added lines) | [KeywordDensityDiff](primitives/KeywordDensityDiff.py) `_calculate_keyword_density_from_lines` |
| 253 | `StdKeywordDensity_LD` | Standard deviation of per-file values of keywords per token (deleted lines) | [KeywordDensityDiff](primitives/KeywordDensityDiff.py) `_calculate_keyword_density_from_lines` |
| 254 | `MaxKeywordDensity` | Maximum of per-file values of keywords per token | [KeywordDensityDiff](primitives/KeywordDensityDiff.py) `_calculate_keyword_density_from_lines` |
| 255 | `MaxKeywordDensity_LA` | Maximum of per-file values of keywords per token (added lines) | [KeywordDensityDiff](primitives/KeywordDensityDiff.py) `_calculate_keyword_density_from_lines` |
| 256 | `MaxKeywordDensity_LD` | Maximum of per-file values of keywords per token (deleted lines) | [KeywordDensityDiff](primitives/KeywordDensityDiff.py) `_calculate_keyword_density_from_lines` |
| 257 | `MinKeywordDensity` | Minimum of per-file values of keywords per token | [KeywordDensityDiff](primitives/KeywordDensityDiff.py) `_calculate_keyword_density_from_lines` |
| 258 | `MinKeywordDensity_LA` | Minimum of per-file values of keywords per token (added lines) | [KeywordDensityDiff](primitives/KeywordDensityDiff.py) `_calculate_keyword_density_from_lines` |
| 259 | `MinKeywordDensity_LD` | Minimum of per-file values of keywords per token (deleted lines) | [KeywordDensityDiff](primitives/KeywordDensityDiff.py) `_calculate_keyword_density_from_lines` |
| 260 | `LiteralDensity` | Pooled literals per token | [LiteralsDensityDiff](primitives/LiteralsDensityDiff.py) `_calculate_literals_density_from_lines` |
| 261 | `LiteralDensity_LA` | Pooled literals per token (added lines) | [LiteralsDensityDiff](primitives/LiteralsDensityDiff.py) `_calculate_literals_density_from_lines` |
| 262 | `LiteralDensity_LD` | Pooled literals per token (deleted lines) | [LiteralsDensityDiff](primitives/LiteralsDensityDiff.py) `_calculate_literals_density_from_lines` |
| 263 | `AvgLiteralDensity` | Mean of per-file values of literals per token | [LiteralsDensityDiff](primitives/LiteralsDensityDiff.py) `_calculate_literals_density_from_lines` |
| 264 | `AvgLiteralDensity_LA` | Mean of per-file values of literals per token (added lines) | [LiteralsDensityDiff](primitives/LiteralsDensityDiff.py) `_calculate_literals_density_from_lines` |
| 265 | `AvgLiteralDensity_LD` | Mean of per-file values of literals per token (deleted lines) | [LiteralsDensityDiff](primitives/LiteralsDensityDiff.py) `_calculate_literals_density_from_lines` |
| 266 | `StdLiteralDensity` | Standard deviation of per-file values of literals per token | [LiteralsDensityDiff](primitives/LiteralsDensityDiff.py) `_calculate_literals_density_from_lines` |
| 267 | `StdLiteralDensity_LA` | Standard deviation of per-file values of literals per token (added lines) | [LiteralsDensityDiff](primitives/LiteralsDensityDiff.py) `_calculate_literals_density_from_lines` |
| 268 | `StdLiteralDensity_LD` | Standard deviation of per-file values of literals per token (deleted lines) | [LiteralsDensityDiff](primitives/LiteralsDensityDiff.py) `_calculate_literals_density_from_lines` |
| 269 | `MaxLiteralDensity` | Maximum of per-file values of literals per token | [LiteralsDensityDiff](primitives/LiteralsDensityDiff.py) `_calculate_literals_density_from_lines` |
| 270 | `MaxLiteralDensity_LA` | Maximum of per-file values of literals per token (added lines) | [LiteralsDensityDiff](primitives/LiteralsDensityDiff.py) `_calculate_literals_density_from_lines` |
| 271 | `MaxLiteralDensity_LD` | Maximum of per-file values of literals per token (deleted lines) | [LiteralsDensityDiff](primitives/LiteralsDensityDiff.py) `_calculate_literals_density_from_lines` |
| 272 | `MinLiteralDensity` | Minimum of per-file values of literals per token | [LiteralsDensityDiff](primitives/LiteralsDensityDiff.py) `_calculate_literals_density_from_lines` |
| 273 | `MinLiteralDensity_LA` | Minimum of per-file values of literals per token (added lines) | [LiteralsDensityDiff](primitives/LiteralsDensityDiff.py) `_calculate_literals_density_from_lines` |
| 274 | `MinLiteralDensity_LD` | Minimum of per-file values of literals per token (deleted lines) | [LiteralsDensityDiff](primitives/LiteralsDensityDiff.py) `_calculate_literals_density_from_lines` |
| 275 | `MethodCallRate` | Pooled detected calls per retained line | [MethodCallDensityDiff](primitives/MethodCallDensityDiff.py) `_calculate_method_call_rate_from_lines` |
| 276 | `MethodCallRate_LA` | Pooled detected calls per retained line (added lines) | [MethodCallDensityDiff](primitives/MethodCallDensityDiff.py) `_calculate_method_call_rate_from_lines` |
| 277 | `MethodCallRate_LD` | Pooled detected calls per retained line (deleted lines) | [MethodCallDensityDiff](primitives/MethodCallDensityDiff.py) `_calculate_method_call_rate_from_lines` |
| 278 | `AvgMethodCallRate` | Mean of per-file values of detected calls per retained line | [MethodCallDensityDiff](primitives/MethodCallDensityDiff.py) `_calculate_method_call_rate_from_lines` |
| 279 | `AvgMethodCallRate_LA` | Mean of per-file values of detected calls per retained line (added lines) | [MethodCallDensityDiff](primitives/MethodCallDensityDiff.py) `_calculate_method_call_rate_from_lines` |
| 280 | `AvgMethodCallRate_LD` | Mean of per-file values of detected calls per retained line (deleted lines) | [MethodCallDensityDiff](primitives/MethodCallDensityDiff.py) `_calculate_method_call_rate_from_lines` |
| 281 | `StdMethodCallRate` | Standard deviation of per-file values of detected calls per retained line | [MethodCallDensityDiff](primitives/MethodCallDensityDiff.py) `_calculate_method_call_rate_from_lines` |
| 282 | `StdMethodCallRate_LA` | Standard deviation of per-file values of detected calls per retained line (added lines) | [MethodCallDensityDiff](primitives/MethodCallDensityDiff.py) `_calculate_method_call_rate_from_lines` |
| 283 | `StdMethodCallRate_LD` | Standard deviation of per-file values of detected calls per retained line (deleted lines) | [MethodCallDensityDiff](primitives/MethodCallDensityDiff.py) `_calculate_method_call_rate_from_lines` |
| 284 | `MaxMethodCallRate` | Maximum of per-file values of detected calls per retained line | [MethodCallDensityDiff](primitives/MethodCallDensityDiff.py) `_calculate_method_call_rate_from_lines` |
| 285 | `MaxMethodCallRate_LA` | Maximum of per-file values of detected calls per retained line (added lines) | [MethodCallDensityDiff](primitives/MethodCallDensityDiff.py) `_calculate_method_call_rate_from_lines` |
| 286 | `MaxMethodCallRate_LD` | Maximum of per-file values of detected calls per retained line (deleted lines) | [MethodCallDensityDiff](primitives/MethodCallDensityDiff.py) `_calculate_method_call_rate_from_lines` |
| 287 | `MinMethodCallRate` | Minimum of per-file values of detected calls per retained line | [MethodCallDensityDiff](primitives/MethodCallDensityDiff.py) `_calculate_method_call_rate_from_lines` |
| 288 | `MinMethodCallRate_LA` | Minimum of per-file values of detected calls per retained line (added lines) | [MethodCallDensityDiff](primitives/MethodCallDensityDiff.py) `_calculate_method_call_rate_from_lines` |
| 289 | `MinMethodCallRate_LD` | Minimum of per-file values of detected calls per retained line (deleted lines) | [MethodCallDensityDiff](primitives/MethodCallDensityDiff.py) `_calculate_method_call_rate_from_lines` |
| 290 | `MethodCallTokenDensity` | Pooled detected calls per token | [MethodCallDensityDiff](primitives/MethodCallDensityDiff.py) `_calculate_method_call_density_tokens_from_lines` |
| 291 | `MethodCallTokenDensity_LA` | Pooled detected calls per token (added lines) | [MethodCallDensityDiff](primitives/MethodCallDensityDiff.py) `_calculate_method_call_density_tokens_from_lines` |
| 292 | `MethodCallTokenDensity_LD` | Pooled detected calls per token (deleted lines) | [MethodCallDensityDiff](primitives/MethodCallDensityDiff.py) `_calculate_method_call_density_tokens_from_lines` |
| 293 | `AvgMethodCallTokenDensity` | Mean of per-file values of detected calls per token | [MethodCallDensityDiff](primitives/MethodCallDensityDiff.py) `_calculate_method_call_density_tokens_from_lines` |
| 294 | `AvgMethodCallTokenDensity_LA` | Mean of per-file values of detected calls per token (added lines) | [MethodCallDensityDiff](primitives/MethodCallDensityDiff.py) `_calculate_method_call_density_tokens_from_lines` |
| 295 | `AvgMethodCallTokenDensity_LD` | Mean of per-file values of detected calls per token (deleted lines) | [MethodCallDensityDiff](primitives/MethodCallDensityDiff.py) `_calculate_method_call_density_tokens_from_lines` |
| 296 | `StdMethodCallTokenDensity` | Standard deviation of per-file values of detected calls per token | [MethodCallDensityDiff](primitives/MethodCallDensityDiff.py) `_calculate_method_call_density_tokens_from_lines` |
| 297 | `StdMethodCallTokenDensity_LA` | Standard deviation of per-file values of detected calls per token (added lines) | [MethodCallDensityDiff](primitives/MethodCallDensityDiff.py) `_calculate_method_call_density_tokens_from_lines` |
| 298 | `StdMethodCallTokenDensity_LD` | Standard deviation of per-file values of detected calls per token (deleted lines) | [MethodCallDensityDiff](primitives/MethodCallDensityDiff.py) `_calculate_method_call_density_tokens_from_lines` |
| 299 | `MaxMethodCallTokenDensity` | Maximum of per-file values of detected calls per token | [MethodCallDensityDiff](primitives/MethodCallDensityDiff.py) `_calculate_method_call_density_tokens_from_lines` |
| 300 | `MaxMethodCallTokenDensity_LA` | Maximum of per-file values of detected calls per token (added lines) | [MethodCallDensityDiff](primitives/MethodCallDensityDiff.py) `_calculate_method_call_density_tokens_from_lines` |
| 301 | `MaxMethodCallTokenDensity_LD` | Maximum of per-file values of detected calls per token (deleted lines) | [MethodCallDensityDiff](primitives/MethodCallDensityDiff.py) `_calculate_method_call_density_tokens_from_lines` |
| 302 | `MinMethodCallTokenDensity` | Minimum of per-file values of detected calls per token | [MethodCallDensityDiff](primitives/MethodCallDensityDiff.py) `_calculate_method_call_density_tokens_from_lines` |
| 303 | `MinMethodCallTokenDensity_LA` | Minimum of per-file values of detected calls per token (added lines) | [MethodCallDensityDiff](primitives/MethodCallDensityDiff.py) `_calculate_method_call_density_tokens_from_lines` |
| 304 | `MinMethodCallTokenDensity_LD` | Minimum of per-file values of detected calls per token (deleted lines) | [MethodCallDensityDiff](primitives/MethodCallDensityDiff.py) `_calculate_method_call_density_tokens_from_lines` |
| 305 | `AvgIdentifierLength` | Mean of characters per extracted identifier | [AvgIdentifierLengthDiff](primitives/AvgIdentifierLengthDiff.py) `_extract_identifiers_from_lines` |
| 306 | `AvgIdentifierLength_LA` | Mean of characters per extracted identifier (added lines) | [AvgIdentifierLengthDiff](primitives/AvgIdentifierLengthDiff.py) `_extract_identifiers_from_lines` |
| 307 | `AvgIdentifierLength_LD` | Mean of characters per extracted identifier (deleted lines) | [AvgIdentifierLengthDiff](primitives/AvgIdentifierLengthDiff.py) `_extract_identifiers_from_lines` |
| 308 | `StdIdentifierLength` | Standard deviation of characters per extracted identifier | [AvgIdentifierLengthDiff](primitives/AvgIdentifierLengthDiff.py) `_extract_identifiers_from_lines` |
| 309 | `StdIdentifierLength_LA` | Standard deviation of characters per extracted identifier (added lines) | [AvgIdentifierLengthDiff](primitives/AvgIdentifierLengthDiff.py) `_extract_identifiers_from_lines` |
| 310 | `StdIdentifierLength_LD` | Standard deviation of characters per extracted identifier (deleted lines) | [AvgIdentifierLengthDiff](primitives/AvgIdentifierLengthDiff.py) `_extract_identifiers_from_lines` |
| 311 | `MaxIdentifierLength` | Maximum of characters per extracted identifier | [AvgIdentifierLengthDiff](primitives/AvgIdentifierLengthDiff.py) `_extract_identifiers_from_lines` |
| 312 | `MaxIdentifierLength_LA` | Maximum of characters per extracted identifier (added lines) | [AvgIdentifierLengthDiff](primitives/AvgIdentifierLengthDiff.py) `_extract_identifiers_from_lines` |
| 313 | `MaxIdentifierLength_LD` | Maximum of characters per extracted identifier (deleted lines) | [AvgIdentifierLengthDiff](primitives/AvgIdentifierLengthDiff.py) `_extract_identifiers_from_lines` |
| 314 | `MinIdentifierLength` | Minimum of characters per extracted identifier | [AvgIdentifierLengthDiff](primitives/AvgIdentifierLengthDiff.py) `_extract_identifiers_from_lines` |
| 315 | `MinIdentifierLength_LA` | Minimum of characters per extracted identifier (added lines) | [AvgIdentifierLengthDiff](primitives/AvgIdentifierLengthDiff.py) `_extract_identifiers_from_lines` |
| 316 | `MinIdentifierLength_LD` | Minimum of characters per extracted identifier (deleted lines) | [AvgIdentifierLengthDiff](primitives/AvgIdentifierLengthDiff.py) `_extract_identifiers_from_lines` |
| 317 | `IdentifierDensity` | Pooled extracted identifiers per counted token | [AvgIdentifierLengthDiff](primitives/AvgIdentifierLengthDiff.py) `_extract_identifiers_from_lines` |
| 318 | `IdentifierDensity_LA` | Pooled extracted identifiers per counted token (added lines) | [AvgIdentifierLengthDiff](primitives/AvgIdentifierLengthDiff.py) `_extract_identifiers_from_lines` |
| 319 | `IdentifierDensity_LD` | Pooled extracted identifiers per counted token (deleted lines) | [AvgIdentifierLengthDiff](primitives/AvgIdentifierLengthDiff.py) `_extract_identifiers_from_lines` |
| 320 | `AvgIdentifierDensity` | Mean of per-file values of extracted identifiers per counted token | [AvgIdentifierLengthDiff](primitives/AvgIdentifierLengthDiff.py) `_extract_identifiers_from_lines` |
| 321 | `AvgIdentifierDensity_LA` | Mean of per-file values of extracted identifiers per counted token (added lines) | [AvgIdentifierLengthDiff](primitives/AvgIdentifierLengthDiff.py) `_extract_identifiers_from_lines` |
| 322 | `AvgIdentifierDensity_LD` | Mean of per-file values of extracted identifiers per counted token (deleted lines) | [AvgIdentifierLengthDiff](primitives/AvgIdentifierLengthDiff.py) `_extract_identifiers_from_lines` |
| 323 | `StdIdentifierDensity` | Standard deviation of per-file values of extracted identifiers per counted token | [AvgIdentifierLengthDiff](primitives/AvgIdentifierLengthDiff.py) `_extract_identifiers_from_lines` |
| 324 | `StdIdentifierDensity_LA` | Standard deviation of per-file values of extracted identifiers per counted token (added lines) | [AvgIdentifierLengthDiff](primitives/AvgIdentifierLengthDiff.py) `_extract_identifiers_from_lines` |
| 325 | `StdIdentifierDensity_LD` | Standard deviation of per-file values of extracted identifiers per counted token (deleted lines) | [AvgIdentifierLengthDiff](primitives/AvgIdentifierLengthDiff.py) `_extract_identifiers_from_lines` |
| 326 | `MaxIdentifierDensity` | Maximum of per-file values of extracted identifiers per counted token | [AvgIdentifierLengthDiff](primitives/AvgIdentifierLengthDiff.py) `_extract_identifiers_from_lines` |
| 327 | `MaxIdentifierDensity_LA` | Maximum of per-file values of extracted identifiers per counted token (added lines) | [AvgIdentifierLengthDiff](primitives/AvgIdentifierLengthDiff.py) `_extract_identifiers_from_lines` |
| 328 | `MaxIdentifierDensity_LD` | Maximum of per-file values of extracted identifiers per counted token (deleted lines) | [AvgIdentifierLengthDiff](primitives/AvgIdentifierLengthDiff.py) `_extract_identifiers_from_lines` |
| 329 | `MinIdentifierDensity` | Minimum of per-file values of extracted identifiers per counted token | [AvgIdentifierLengthDiff](primitives/AvgIdentifierLengthDiff.py) `_extract_identifiers_from_lines` |
| 330 | `MinIdentifierDensity_LA` | Minimum of per-file values of extracted identifiers per counted token (added lines) | [AvgIdentifierLengthDiff](primitives/AvgIdentifierLengthDiff.py) `_extract_identifiers_from_lines` |
| 331 | `MinIdentifierDensity_LD` | Minimum of per-file values of extracted identifiers per counted token (deleted lines) | [AvgIdentifierLengthDiff](primitives/AvgIdentifierLengthDiff.py) `_extract_identifiers_from_lines` |
| 332 | `AvgWordsPerIdentifier` | Mean word count per identifier in the pooled scope | [AvgWordsPerIdentifierDiff](primitives/AvgWordsPerIdentifierDiff.py) `_calculate_avg_words_per_identifier_from_lines` |
| 333 | `AvgWordsPerIdentifier_LA` | Mean word count per identifier in the pooled scope (added lines) | [AvgWordsPerIdentifierDiff](primitives/AvgWordsPerIdentifierDiff.py) `_calculate_avg_words_per_identifier_from_lines` |
| 334 | `AvgWordsPerIdentifier_LD` | Mean word count per identifier in the pooled scope (deleted lines) | [AvgWordsPerIdentifierDiff](primitives/AvgWordsPerIdentifierDiff.py) `_calculate_avg_words_per_identifier_from_lines` |
| 335 | `StdWordsPerIdentifier` | Standard deviation of per-file mean word count per identifier | [AvgWordsPerIdentifierDiff](primitives/AvgWordsPerIdentifierDiff.py) `_calculate_avg_words_per_identifier_from_lines` |
| 336 | `StdWordsPerIdentifier_LA` | Standard deviation of per-file mean word count per identifier (added lines) | [AvgWordsPerIdentifierDiff](primitives/AvgWordsPerIdentifierDiff.py) `_calculate_avg_words_per_identifier_from_lines` |
| 337 | `StdWordsPerIdentifier_LD` | Standard deviation of per-file mean word count per identifier (deleted lines) | [AvgWordsPerIdentifierDiff](primitives/AvgWordsPerIdentifierDiff.py) `_calculate_avg_words_per_identifier_from_lines` |
| 338 | `MaxWordsPerIdentifier` | Maximum of per-file mean word count per identifier | [AvgWordsPerIdentifierDiff](primitives/AvgWordsPerIdentifierDiff.py) `_calculate_avg_words_per_identifier_from_lines` |
| 339 | `MaxWordsPerIdentifier_LA` | Maximum of per-file mean word count per identifier (added lines) | [AvgWordsPerIdentifierDiff](primitives/AvgWordsPerIdentifierDiff.py) `_calculate_avg_words_per_identifier_from_lines` |
| 340 | `MaxWordsPerIdentifier_LD` | Maximum of per-file mean word count per identifier (deleted lines) | [AvgWordsPerIdentifierDiff](primitives/AvgWordsPerIdentifierDiff.py) `_calculate_avg_words_per_identifier_from_lines` |
| 341 | `MinWordsPerIdentifier` | Minimum of per-file mean word count per identifier | [AvgWordsPerIdentifierDiff](primitives/AvgWordsPerIdentifierDiff.py) `_calculate_avg_words_per_identifier_from_lines` |
| 342 | `MinWordsPerIdentifier_LA` | Minimum of per-file mean word count per identifier (added lines) | [AvgWordsPerIdentifierDiff](primitives/AvgWordsPerIdentifierDiff.py) `_calculate_avg_words_per_identifier_from_lines` |
| 343 | `MinWordsPerIdentifier_LD` | Minimum of per-file mean word count per identifier (deleted lines) | [AvgWordsPerIdentifierDiff](primitives/AvgWordsPerIdentifierDiff.py) `_calculate_avg_words_per_identifier_from_lines` |
| 344 | `OverDescriptiveRatioGE2` | Fraction of identifiers split into at least two words | [OverDescriptiveRatioDiff](primitives/OverDescriptiveRatioDiff.py) `_calculate_over_descriptive_ratio_t2_from_lines` |
| 345 | `OverDescriptiveRatioGE2_LA` | Fraction of identifiers split into at least two words (added lines) | [OverDescriptiveRatioDiff](primitives/OverDescriptiveRatioDiff.py) `_calculate_over_descriptive_ratio_t2_from_lines` |
| 346 | `OverDescriptiveRatioGE2_LD` | Fraction of identifiers split into at least two words (deleted lines) | [OverDescriptiveRatioDiff](primitives/OverDescriptiveRatioDiff.py) `_calculate_over_descriptive_ratio_t2_from_lines` |
| 347 | `OverDescriptiveRatioGE3` | Fraction of identifiers split into at least three words | [OverDescriptiveRatioDiff](primitives/OverDescriptiveRatioDiff.py) `_calculate_over_descriptive_ratio_from_lines` |
| 348 | `OverDescriptiveRatioGE3_LA` | Fraction of identifiers split into at least three words (added lines) | [OverDescriptiveRatioDiff](primitives/OverDescriptiveRatioDiff.py) `_calculate_over_descriptive_ratio_from_lines` |
| 349 | `OverDescriptiveRatioGE3_LD` | Fraction of identifiers split into at least three words (deleted lines) | [OverDescriptiveRatioDiff](primitives/OverDescriptiveRatioDiff.py) `_calculate_over_descriptive_ratio_from_lines` |
| 350 | `CamelCaseRatio` | Fraction of identifiers starting lowercase, containing an uppercase letter and no underscore | [NamingConventionDiff](primitives/NamingConventionDiff.py) `_calculate_camel_case_ratio_from_lines` |
| 351 | `CamelCaseRatio_LA` | Fraction of identifiers starting lowercase, containing an uppercase letter and no underscore (added lines) | [NamingConventionDiff](primitives/NamingConventionDiff.py) `_calculate_camel_case_ratio_from_lines` |
| 352 | `CamelCaseRatio_LD` | Fraction of identifiers starting lowercase, containing an uppercase letter and no underscore (deleted lines) | [NamingConventionDiff](primitives/NamingConventionDiff.py) `_calculate_camel_case_ratio_from_lines` |
| 353 | `SnakeCaseRatio` | Fraction of identifiers containing an underscore | [NamingConventionDiff](primitives/NamingConventionDiff.py) `_calculate_snake_case_ratio_from_lines` |
| 354 | `SnakeCaseRatio_LA` | Fraction of identifiers containing an underscore (added lines) | [NamingConventionDiff](primitives/NamingConventionDiff.py) `_calculate_snake_case_ratio_from_lines` |
| 355 | `SnakeCaseRatio_LD` | Fraction of identifiers containing an underscore (deleted lines) | [NamingConventionDiff](primitives/NamingConventionDiff.py) `_calculate_snake_case_ratio_from_lines` |
| 356 | `EndsWithDigitsRatio` | Fraction of identifiers ending in a digit | [NamingConventionDiff](primitives/NamingConventionDiff.py) `_calculate_ends_with_digits_ratio_from_lines` |
| 357 | `EndsWithDigitsRatio_LA` | Fraction of identifiers ending in a digit (added lines) | [NamingConventionDiff](primitives/NamingConventionDiff.py) `_calculate_ends_with_digits_ratio_from_lines` |
| 358 | `EndsWithDigitsRatio_LD` | Fraction of identifiers ending in a digit (deleted lines) | [NamingConventionDiff](primitives/NamingConventionDiff.py) `_calculate_ends_with_digits_ratio_from_lines` |
| 359 | `AvgFunctionLength` | Mean of line span of detected functions | [FunctionMetricsDiff](primitives/FunctionMetricsDiff.py) `_calculate_avg_function_length_all_from_lines` |
| 360 | `AvgFunctionLength_LA` | Mean of line span of detected functions (added lines) | [FunctionMetricsDiff](primitives/FunctionMetricsDiff.py) `_calculate_avg_function_length_from_lines` |
| 361 | `AvgFunctionLength_LD` | Mean of line span of detected functions (deleted lines) | [FunctionMetricsDiff](primitives/FunctionMetricsDiff.py) `_calculate_avg_function_length_from_lines` |
| 362 | `StdFunctionLength` | Standard deviation of line span of detected functions | [FunctionMetricsDiff](primitives/FunctionMetricsDiff.py) `_calculate_std_function_length_all_from_lines` |
| 363 | `StdFunctionLength_LA` | Standard deviation of line span of detected functions (added lines) | [FunctionMetricsDiff](primitives/FunctionMetricsDiff.py) `_calculate_std_function_length_from_lines` |
| 364 | `StdFunctionLength_LD` | Standard deviation of line span of detected functions (deleted lines) | [FunctionMetricsDiff](primitives/FunctionMetricsDiff.py) `_calculate_std_function_length_from_lines` |
| 365 | `MaxFunctionLength` | Maximum of line span of detected functions | [FunctionMetricsDiff](primitives/FunctionMetricsDiff.py) `_calculate_max_function_length_all_from_lines` |
| 366 | `MaxFunctionLength_LA` | Maximum of line span of detected functions (added lines) | [FunctionMetricsDiff](primitives/FunctionMetricsDiff.py) `_calculate_max_function_length_from_lines` |
| 367 | `MaxFunctionLength_LD` | Maximum of line span of detected functions (deleted lines) | [FunctionMetricsDiff](primitives/FunctionMetricsDiff.py) `_calculate_max_function_length_from_lines` |
| 368 | `MinFunctionLength` | Minimum of line span of detected functions | [FunctionMetricsDiff](primitives/FunctionMetricsDiff.py) `_calculate_min_function_length_all_from_lines` |
| 369 | `MinFunctionLength_LA` | Minimum of line span of detected functions (added lines) | [FunctionMetricsDiff](primitives/FunctionMetricsDiff.py) `_calculate_min_function_length_from_lines` |
| 370 | `MinFunctionLength_LD` | Minimum of line span of detected functions (deleted lines) | [FunctionMetricsDiff](primitives/FunctionMetricsDiff.py) `_calculate_min_function_length_from_lines` |
| 371 | `AvgParameterCount` | Mean of parameter count per detected function | [FunctionMetricsDiff](primitives/FunctionMetricsDiff.py) `_calculate_avg_params_all_from_lines` |
| 372 | `AvgParameterCount_LA` | Mean of parameter count per detected function (added lines) | [FunctionMetricsDiff](primitives/FunctionMetricsDiff.py) `_calculate_avg_params_from_lines` |
| 373 | `AvgParameterCount_LD` | Mean of parameter count per detected function (deleted lines) | [FunctionMetricsDiff](primitives/FunctionMetricsDiff.py) `_calculate_avg_params_from_lines` |
| 374 | `StdParameterCount` | Standard deviation of parameter count per detected function | [FunctionMetricsDiff](primitives/FunctionMetricsDiff.py) `_calculate_std_params_all_from_lines` |
| 375 | `StdParameterCount_LA` | Standard deviation of parameter count per detected function (added lines) | [FunctionMetricsDiff](primitives/FunctionMetricsDiff.py) `_calculate_std_params_from_lines` |
| 376 | `StdParameterCount_LD` | Standard deviation of parameter count per detected function (deleted lines) | [FunctionMetricsDiff](primitives/FunctionMetricsDiff.py) `_calculate_std_params_from_lines` |
| 377 | `MaxParameterCount` | Maximum of parameter count per detected function | [FunctionMetricsDiff](primitives/FunctionMetricsDiff.py) `_calculate_max_params_all_from_lines` |
| 378 | `MaxParameterCount_LA` | Maximum of parameter count per detected function (added lines) | [FunctionMetricsDiff](primitives/FunctionMetricsDiff.py) `_calculate_max_params_from_lines` |
| 379 | `MaxParameterCount_LD` | Maximum of parameter count per detected function (deleted lines) | [FunctionMetricsDiff](primitives/FunctionMetricsDiff.py) `_calculate_max_params_from_lines` |
| 380 | `MinParameterCount` | Minimum of parameter count per detected function | [FunctionMetricsDiff](primitives/FunctionMetricsDiff.py) `_calculate_min_params_all_from_lines` |
| 381 | `MinParameterCount_LA` | Minimum of parameter count per detected function (added lines) | [FunctionMetricsDiff](primitives/FunctionMetricsDiff.py) `_calculate_min_params_from_lines` |
| 382 | `MinParameterCount_LD` | Minimum of parameter count per detected function (deleted lines) | [FunctionMetricsDiff](primitives/FunctionMetricsDiff.py) `_calculate_min_params_from_lines` |
| 383 | `DeclarationDensity` | Pooled detected declarations per token | [StatementMetricsDiff](primitives/StatementMetricsDiff.py) `_calculate_num_declarations_density_from_lines` |
| 384 | `DeclarationDensity_LA` | Pooled detected declarations per token (added lines) | [StatementMetricsDiff](primitives/StatementMetricsDiff.py) `_calculate_num_declarations_density_from_lines` |
| 385 | `DeclarationDensity_LD` | Pooled detected declarations per token (deleted lines) | [StatementMetricsDiff](primitives/StatementMetricsDiff.py) `_calculate_num_declarations_density_from_lines` |
| 386 | `AvgDeclarationDensity` | Mean of per-file values of detected declarations per token | [StatementMetricsDiff](primitives/StatementMetricsDiff.py) `_calculate_num_declarations_density_from_lines` |
| 387 | `AvgDeclarationDensity_LA` | Mean of per-file values of detected declarations per token (added lines) | [StatementMetricsDiff](primitives/StatementMetricsDiff.py) `_calculate_num_declarations_density_from_lines` |
| 388 | `AvgDeclarationDensity_LD` | Mean of per-file values of detected declarations per token (deleted lines) | [StatementMetricsDiff](primitives/StatementMetricsDiff.py) `_calculate_num_declarations_density_from_lines` |
| 389 | `StdDeclarationDensity` | Standard deviation of per-file values of detected declarations per token | [StatementMetricsDiff](primitives/StatementMetricsDiff.py) `_calculate_num_declarations_density_from_lines` |
| 390 | `StdDeclarationDensity_LA` | Standard deviation of per-file values of detected declarations per token (added lines) | [StatementMetricsDiff](primitives/StatementMetricsDiff.py) `_calculate_num_declarations_density_from_lines` |
| 391 | `StdDeclarationDensity_LD` | Standard deviation of per-file values of detected declarations per token (deleted lines) | [StatementMetricsDiff](primitives/StatementMetricsDiff.py) `_calculate_num_declarations_density_from_lines` |
| 392 | `MaxDeclarationDensity` | Maximum of per-file values of detected declarations per token | [StatementMetricsDiff](primitives/StatementMetricsDiff.py) `_calculate_num_declarations_density_from_lines` |
| 393 | `MaxDeclarationDensity_LA` | Maximum of per-file values of detected declarations per token (added lines) | [StatementMetricsDiff](primitives/StatementMetricsDiff.py) `_calculate_num_declarations_density_from_lines` |
| 394 | `MaxDeclarationDensity_LD` | Maximum of per-file values of detected declarations per token (deleted lines) | [StatementMetricsDiff](primitives/StatementMetricsDiff.py) `_calculate_num_declarations_density_from_lines` |
| 395 | `MinDeclarationDensity` | Minimum of per-file values of detected declarations per token | [StatementMetricsDiff](primitives/StatementMetricsDiff.py) `_calculate_num_declarations_density_from_lines` |
| 396 | `MinDeclarationDensity_LA` | Minimum of per-file values of detected declarations per token (added lines) | [StatementMetricsDiff](primitives/StatementMetricsDiff.py) `_calculate_num_declarations_density_from_lines` |
| 397 | `MinDeclarationDensity_LD` | Minimum of per-file values of detected declarations per token (deleted lines) | [StatementMetricsDiff](primitives/StatementMetricsDiff.py) `_calculate_num_declarations_density_from_lines` |
| 398 | `DeclarationRate` | Pooled detected declarations per nonempty line | [StatementMetricsDiff](primitives/StatementMetricsDiff.py) `_calculate_num_declarations_density_lines_from_lines` |
| 399 | `DeclarationRate_LA` | Pooled detected declarations per nonempty line (added lines) | [StatementMetricsDiff](primitives/StatementMetricsDiff.py) `_calculate_num_declarations_density_lines_from_lines` |
| 400 | `DeclarationRate_LD` | Pooled detected declarations per nonempty line (deleted lines) | [StatementMetricsDiff](primitives/StatementMetricsDiff.py) `_calculate_num_declarations_density_lines_from_lines` |
| 401 | `AvgDeclarationRate` | Mean of per-file values of detected declarations per nonempty line | [StatementMetricsDiff](primitives/StatementMetricsDiff.py) `_calculate_num_declarations_density_lines_from_lines` |
| 402 | `AvgDeclarationRate_LA` | Mean of per-file values of detected declarations per nonempty line (added lines) | [StatementMetricsDiff](primitives/StatementMetricsDiff.py) `_calculate_num_declarations_density_lines_from_lines` |
| 403 | `AvgDeclarationRate_LD` | Mean of per-file values of detected declarations per nonempty line (deleted lines) | [StatementMetricsDiff](primitives/StatementMetricsDiff.py) `_calculate_num_declarations_density_lines_from_lines` |
| 404 | `StdDeclarationRate` | Standard deviation of per-file values of detected declarations per nonempty line | [StatementMetricsDiff](primitives/StatementMetricsDiff.py) `_calculate_num_declarations_density_lines_from_lines` |
| 405 | `StdDeclarationRate_LA` | Standard deviation of per-file values of detected declarations per nonempty line (added lines) | [StatementMetricsDiff](primitives/StatementMetricsDiff.py) `_calculate_num_declarations_density_lines_from_lines` |
| 406 | `StdDeclarationRate_LD` | Standard deviation of per-file values of detected declarations per nonempty line (deleted lines) | [StatementMetricsDiff](primitives/StatementMetricsDiff.py) `_calculate_num_declarations_density_lines_from_lines` |
| 407 | `MaxDeclarationRate` | Maximum of per-file values of detected declarations per nonempty line | [StatementMetricsDiff](primitives/StatementMetricsDiff.py) `_calculate_num_declarations_density_lines_from_lines` |
| 408 | `MaxDeclarationRate_LA` | Maximum of per-file values of detected declarations per nonempty line (added lines) | [StatementMetricsDiff](primitives/StatementMetricsDiff.py) `_calculate_num_declarations_density_lines_from_lines` |
| 409 | `MaxDeclarationRate_LD` | Maximum of per-file values of detected declarations per nonempty line (deleted lines) | [StatementMetricsDiff](primitives/StatementMetricsDiff.py) `_calculate_num_declarations_density_lines_from_lines` |
| 410 | `MinDeclarationRate` | Minimum of per-file values of detected declarations per nonempty line | [StatementMetricsDiff](primitives/StatementMetricsDiff.py) `_calculate_num_declarations_density_lines_from_lines` |
| 411 | `MinDeclarationRate_LA` | Minimum of per-file values of detected declarations per nonempty line (added lines) | [StatementMetricsDiff](primitives/StatementMetricsDiff.py) `_calculate_num_declarations_density_lines_from_lines` |
| 412 | `MinDeclarationRate_LD` | Minimum of per-file values of detected declarations per nonempty line (deleted lines) | [StatementMetricsDiff](primitives/StatementMetricsDiff.py) `_calculate_num_declarations_density_lines_from_lines` |
| 413 | `Halstead_n1` | Distinct operators | [HalsteadDiff](primitives/HalsteadDiff.py) `_calculate_halstead_n1_from_lines` |
| 414 | `Halstead_n1_LA` | Distinct operators (added lines) | [HalsteadDiff](primitives/HalsteadDiff.py) `_calculate_halstead_n1_from_lines` |
| 415 | `Halstead_n1_LD` | Distinct operators (deleted lines) | [HalsteadDiff](primitives/HalsteadDiff.py) `_calculate_halstead_n1_from_lines` |
| 416 | `Halstead_n2` | Distinct operands | [HalsteadDiff](primitives/HalsteadDiff.py) `_calculate_halstead_n2_from_lines` |
| 417 | `Halstead_n2_LA` | Distinct operands (added lines) | [HalsteadDiff](primitives/HalsteadDiff.py) `_calculate_halstead_n2_from_lines` |
| 418 | `Halstead_n2_LD` | Distinct operands (deleted lines) | [HalsteadDiff](primitives/HalsteadDiff.py) `_calculate_halstead_n2_from_lines` |
| 419 | `Halstead_N1` | Total operator occurrences | [HalsteadDiff](primitives/HalsteadDiff.py) `_calculate_halstead_N1_from_lines` |
| 420 | `Halstead_N1_LA` | Total operator occurrences (added lines) | [HalsteadDiff](primitives/HalsteadDiff.py) `_calculate_halstead_N1_from_lines` |
| 421 | `Halstead_N1_LD` | Total operator occurrences (deleted lines) | [HalsteadDiff](primitives/HalsteadDiff.py) `_calculate_halstead_N1_from_lines` |
| 422 | `Halstead_N2` | Total operand occurrences | [HalsteadDiff](primitives/HalsteadDiff.py) `_calculate_halstead_N2_from_lines` |
| 423 | `Halstead_N2_LA` | Total operand occurrences (added lines) | [HalsteadDiff](primitives/HalsteadDiff.py) `_calculate_halstead_N2_from_lines` |
| 424 | `Halstead_N2_LD` | Total operand occurrences (deleted lines) | [HalsteadDiff](primitives/HalsteadDiff.py) `_calculate_halstead_N2_from_lines` |
| 425 | `HalsteadVolume` | `(N1 + N2) * log2(n1 + n2)` | [HalsteadDiff](primitives/HalsteadDiff.py) `_calculate_halstead_volume_from_lines` |
| 426 | `HalsteadVolume_LA` | `(N1 + N2) * log2(n1 + n2)` (added lines) | [HalsteadDiff](primitives/HalsteadDiff.py) `_calculate_halstead_volume_from_lines` |
| 427 | `HalsteadVolume_LD` | `(N1 + N2) * log2(n1 + n2)` (deleted lines) | [HalsteadDiff](primitives/HalsteadDiff.py) `_calculate_halstead_volume_from_lines` |
| 428 | `HalsteadDifficulty` | `(n1 / 2) * (N2 / n2)` | [HalsteadDiff](primitives/HalsteadDiff.py) `_calculate_halstead_difficulty_from_lines` |
| 429 | `HalsteadDifficulty_LA` | `(n1 / 2) * (N2 / n2)` (added lines) | [HalsteadDiff](primitives/HalsteadDiff.py) `_calculate_halstead_difficulty_from_lines` |
| 430 | `HalsteadDifficulty_LD` | `(n1 / 2) * (N2 / n2)` (deleted lines) | [HalsteadDiff](primitives/HalsteadDiff.py) `_calculate_halstead_difficulty_from_lines` |
| 431 | `UnigramVocabularySize` | Distinct tokens | [NgramMetricsDiff](primitives/NgramMetricsDiff.py) `_calculate_unigram_vocab_size_from_lines` |
| 432 | `UnigramVocabularySize_LA` | Distinct tokens (added lines) | [NgramMetricsDiff](primitives/NgramMetricsDiff.py) `_calculate_unigram_vocab_size_from_lines` |
| 433 | `UnigramVocabularySize_LD` | Distinct tokens (deleted lines) | [NgramMetricsDiff](primitives/NgramMetricsDiff.py) `_calculate_unigram_vocab_size_from_lines` |
| 434 | `UnigramDensity` | Distinct tokens divided by all tokens | [NgramMetricsDiff](primitives/NgramMetricsDiff.py) `_calculate_unigram_density_from_lines` |
| 435 | `UnigramDensity_LA` | Distinct tokens divided by all tokens (added lines) | [NgramMetricsDiff](primitives/NgramMetricsDiff.py) `_calculate_unigram_density_from_lines` |
| 436 | `UnigramDensity_LD` | Distinct tokens divided by all tokens (deleted lines) | [NgramMetricsDiff](primitives/NgramMetricsDiff.py) `_calculate_unigram_density_from_lines` |
| 437 | `UnigramRepetition` | One minus unigram density for nonempty input, zero otherwise | [NgramMetricsDiff](primitives/NgramMetricsDiff.py) `_calculate_unigram_repetition_from_lines` |
| 438 | `UnigramRepetition_LA` | One minus unigram density for nonempty input, zero otherwise (added lines) | [NgramMetricsDiff](primitives/NgramMetricsDiff.py) `_calculate_unigram_repetition_from_lines` |
| 439 | `UnigramRepetition_LD` | One minus unigram density for nonempty input, zero otherwise (deleted lines) | [NgramMetricsDiff](primitives/NgramMetricsDiff.py) `_calculate_unigram_repetition_from_lines` |
| 440 | `BigramEntropy` | Shannon entropy of adjacent token pairs in bits | [NgramMetricsDiff](primitives/NgramMetricsDiff.py) `_calculate_bigram_entropy_from_lines` |
| 441 | `BigramEntropy_LA` | Shannon entropy of adjacent token pairs in bits (added lines) | [NgramMetricsDiff](primitives/NgramMetricsDiff.py) `_calculate_bigram_entropy_from_lines` |
| 442 | `BigramEntropy_LD` | Shannon entropy of adjacent token pairs in bits (deleted lines) | [NgramMetricsDiff](primitives/NgramMetricsDiff.py) `_calculate_bigram_entropy_from_lines` |
| 443 | `BigramUniqueness` | Distinct adjacent token pairs divided by all pairs | [NgramMetricsDiff](primitives/NgramMetricsDiff.py) `_calculate_bigram_uniqueness_from_lines` |
| 444 | `BigramUniqueness_LA` | Distinct adjacent token pairs divided by all pairs (added lines) | [NgramMetricsDiff](primitives/NgramMetricsDiff.py) `_calculate_bigram_uniqueness_from_lines` |
| 445 | `BigramUniqueness_LD` | Distinct adjacent token pairs divided by all pairs (deleted lines) | [NgramMetricsDiff](primitives/NgramMetricsDiff.py) `_calculate_bigram_uniqueness_from_lines` |
| 446 | `TrigramEntropy` | Shannon entropy of adjacent token triples in bits | [NgramMetricsDiff](primitives/NgramMetricsDiff.py) `_calculate_trigram_entropy_from_lines` |
| 447 | `TrigramEntropy_LA` | Shannon entropy of adjacent token triples in bits (added lines) | [NgramMetricsDiff](primitives/NgramMetricsDiff.py) `_calculate_trigram_entropy_from_lines` |
| 448 | `TrigramEntropy_LD` | Shannon entropy of adjacent token triples in bits (deleted lines) | [NgramMetricsDiff](primitives/NgramMetricsDiff.py) `_calculate_trigram_entropy_from_lines` |
| 449 | `TrigramUniqueness` | Distinct adjacent token triples divided by all triples | [NgramMetricsDiff](primitives/NgramMetricsDiff.py) `_calculate_trigram_uniqueness_from_lines` |
| 450 | `TrigramUniqueness_LA` | Distinct adjacent token triples divided by all triples (added lines) | [NgramMetricsDiff](primitives/NgramMetricsDiff.py) `_calculate_trigram_uniqueness_from_lines` |
| 451 | `TrigramUniqueness_LD` | Distinct adjacent token triples divided by all triples (deleted lines) | [NgramMetricsDiff](primitives/NgramMetricsDiff.py) `_calculate_trigram_uniqueness_from_lines` |
