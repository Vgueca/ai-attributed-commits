#!/usr/bin/env python3
"""Canonical metric names, explicitly supported aliases and helper mappings."""

def _scoped(base):
    """Canonical scoped names: bare all-scope plus LA/LD scopes."""
    return [base, f"{base}_LA", f"{base}_LD"]


def _alias_scoped_all(base):
    """Alias scoped names with an explicit _ALL suffix."""
    return [f"{base}_LA", f"{base}_LD", f"{base}_ALL"]


def _with_summaries(base, prefixes=("Avg", "Std", "Max", "Min")):
    names = _scoped(base)
    for prefix in prefixes:
        names.extend(_scoped(f"{prefix}{base}"))
    return names


SIZE_DIFFUSION_CANONICAL = [
    # Change size and distribution across files.
    "NS", "ND", "NF", "Entropy", "LA", "LD", "LT", "Churn",
    "Entropy_LA", "Entropy_LD",
    "ChurnPerFile", "LAPerFile", "LARatio", "LDPerFile", "LDRatio",
    "NET", "NSPerFile", "NSEntropy",
    "NF_LA", "NF_LD", "NewFiles", "DeletedFiles",
    "NDPerFile",
    "AvgDirectoryDepth", "MaxDirectoryDepth",
    "MinDirectoryDepth", "StdDirectoryDepth",
    "MaxLT", "MinLT", "AvgLT", "StdLT",
    "JavaFilesProportion", "JavaLinesProportion",

    # Per-file summaries for line-change distributions.
    "MaxLAPerFile", "MinLAPerFile", "StdLAPerFile",
    "MaxLDPerFile", "MinLDPerFile", "StdLDPerFile",
    "MaxChurnPerFile", "MinChurnPerFile", "StdChurnPerFile",
    "AvgNETPerFile", "MaxNETPerFile", "MinNETPerFile", "StdNETPerFile",

    # Hunk fragmentation metrics. Computed by the inline handler, but
    # conceptually part of size/diffusion.
    "AvgHunksPerFile", "AvgHunksPerFile_LA", "AvgHunksPerFile_LD",
    "StdHunksPerFile", "MaxHunksPerFile", "MinHunksPerFile",
    "AvgHunkLength", "StdHunkLength", "MaxHunkLength", "MinHunkLength",
]


SIZE_DIFFUSION_ALIAS_METRICS = {
    "Entropy_added_only", "Entropy_deleted_only",
    "ChurnperFile", "LAperFILE", "LAratio", "LDperFILE", "LDratio",
    "NSperFile", "NF_added_only", "NF_deleted_only",
    "NDperFile", "NDAvgDepth",
    "maxLT", "minLT",
    "AvgHunkPerFile_LA", "AvgHunkPerFile_LD", "AvgHunkPerFile_ALL",
    "StdHunkPerFile", "maxHunkLength", "minHunkLength",
    "maxHunksPerFile", "minHunksPerFile",
}


HISTORY_EXPERIENCE_CANONICAL = [
    "EXP", "REXP", "NormREXP", "SEXP", "AGE", "NUC", "NDEV",
    "MaxAGE", "MinAGE", "StdAGE",
    "AvgNDEVPerFile", "MaxNDEVPerFile", "MinNDEVPerFile", "StdNDEVPerFile",
    "AvgSEXPPerSubsystem", "MaxSEXPPerSubsystem",
    "MinSEXPPerSubsystem", "StdSEXPPerSubsystem",
]


HISTORY_EXPERIENCE_ALIAS_METRICS = {
    "normREXP",
    "maxAGE", "minAGE",
    "maxNDEV", "minNDEV", "StdNDEV",
    "maxSEXP", "minSEXP", "StdSEXP",
}


CODE_COMPLEXITY_CANONICAL = [
    "AvgCyclomaticComplexity", "StdCyclomaticComplexity",
    "MaxCyclomaticComplexity", "MinCyclomaticComplexity",
    "AvgNestingDepth", "StdNestingDepth", "MaxNestingDepth", "MinNestingDepth",
    "AvgMeanNestingDepth", "StdMeanNestingDepth",
    "MaxMeanNestingDepth", "MinMeanNestingDepth",
    "AvgInternalBranchingFactor", "StdInternalBranchingFactor",
    "MaxInternalBranchingFactor", "MinInternalBranchingFactor",
    "AvgBranchingFactor", "StdBranchingFactor",
    "MaxBranchingFactor", "MinBranchingFactor",
    "AvgSecurityPatterns", "StdSecurityPatterns",
    "MaxSecurityPatterns", "MinSecurityPatterns",
    "MaxAbsSecurityPatternsDelta", "SecurityPatterns_LA",
]


CODE_COMPLEXITY_ALIAS_METRICS = {
    "MaxCC", "MinCC",
    "nestingDepth",
    "BranchingFactor",
    "SecurityPatterns",
    "SecurityPatterns_added_only",
    "maxSecurityPatterns",
}


LEXICAL_STYLE_CANONICAL = [
    # Token density and method-call families.
    *_with_summaries("KeywordDensity"),
    *_with_summaries("LiteralDensity"),
    *_with_summaries("MethodCallRate"),
    *_with_summaries("MethodCallTokenDensity"),

    # Identifier length, density, wordiness, and naming.
    *_scoped("AvgIdentifierLength"),
    *_scoped("StdIdentifierLength"),
    *_scoped("MaxIdentifierLength"),
    *_scoped("MinIdentifierLength"),
    *_with_summaries("IdentifierDensity"),
    *_scoped("AvgWordsPerIdentifier"),
    *_scoped("StdWordsPerIdentifier"),
    *_scoped("MaxWordsPerIdentifier"),
    *_scoped("MinWordsPerIdentifier"),
    *_scoped("OverDescriptiveRatioGE2"),
    *_scoped("OverDescriptiveRatioGE3"),
    *_scoped("CamelCaseRatio"),
    *_scoped("SnakeCaseRatio"),
    *_scoped("EndsWithDigitsRatio"),

    # Parser-backed diff-fragment shape.
    *_scoped("AvgFunctionLength"),
    *_scoped("StdFunctionLength"),
    *_scoped("MaxFunctionLength"),
    *_scoped("MinFunctionLength"),
    *_scoped("AvgParameterCount"),
    *_scoped("StdParameterCount"),
    *_scoped("MaxParameterCount"),
    *_scoped("MinParameterCount"),
    *_with_summaries("DeclarationDensity"),
    *_with_summaries("DeclarationRate"),

    # Halstead and n-gram base scoped metrics only.
    *_scoped("Halstead_n1"),
    *_scoped("Halstead_n2"),
    *_scoped("Halstead_N1"),
    *_scoped("Halstead_N2"),
    *_scoped("HalsteadVolume"),
    *_scoped("HalsteadDifficulty"),
    *_scoped("UnigramVocabularySize"),
    *_scoped("UnigramDensity"),
    *_scoped("UnigramRepetition"),
    *_scoped("BigramEntropy"),
    *_scoped("BigramUniqueness"),
    *_scoped("TrigramEntropy"),
    *_scoped("TrigramUniqueness"),
]


LEXICAL_STYLE_ALIAS_METRICS = {
    # Token density and method-call alias bases / added-scope summaries.
    *_alias_scoped_all("KeywordsDensity"),
    "AvgKeywordsDensity", "StdKeywordsDensity",
    "maxKeywordsDensity", "minKeywordsDensity",
    *_alias_scoped_all("LiteralsDensity"),
    "AvgLiteralsDensity", "StdLiteralsDensity",
    "maxLiteralsDensity", "minLiteralsDensity",
    "MethodCallRate_ALL",
    "maxMethodCallRate", "minMethodCallRate",
    "MethodCallDensityTokens",
    *_alias_scoped_all("MethodCallDensityTokens"),
    "AvgMethodCallDensityTokens", "StdMethodCallDensityTokens",
    "maxMethodCallDensityTokens", "minMethodCallDensityTokens",

    # Identifier and wordiness aliases.
    "AvgIdentifierLength_ALL", "StdIdentifierLength_ALL",
    "maxIdentifierLength", "maxIdentifierLength_LA",
    "maxIdentifierLength_LD", "maxIdentifierLength_ALL",
    "minIdentifierLength", "minIdentifierLength_LA",
    "minIdentifierLength_LD", "minIdentifierLength_ALL",
    *_alias_scoped_all("IdentifiersDensity"),
    "StdIdentifiersDensity", "StdIdentifiersDensity_LA",
    "StdIdentifiersDensity_LD", "StdIdentifiersDensity_ALL",
    "maxIdentifiersDensity", "maxIdentifiersDensity_LA",
    "maxIdentifiersDensity_LD", "maxIdentifiersDensity_ALL",
    "minIdentifiersDensity", "minIdentifiersDensity_LA",
    "minIdentifiersDensity_LD", "minIdentifiersDensity_ALL",
    "AvgWordsPerIdentifier_ALL", "StdWordsPerIdentifier_ALL",
    "MaxWordsPerIdentifier_ALL",
    *_alias_scoped_all("OverDescriptiveRatio_t2"),
    *_alias_scoped_all("OverDescriptiveRatio_t3"),
    *_alias_scoped_all("camelCaseRatio"),
    *_alias_scoped_all("snakeCaseRatio"),
    *_alias_scoped_all("endsWithDigitsRatio"),

    # Function/statement aliases.
    *_alias_scoped_all("avgFunctionLength"),
    *_alias_scoped_all("avgParams"),
    *_alias_scoped_all("stdParams"),
    *_alias_scoped_all("numDeclarationsDensity"),
    *_alias_scoped_all("numDeclarationsDensityLines"),

    # Halstead and n-gram aliases.
    "Halstead_n1_ALL", "Halstead_n2_ALL",
    "Halstead_N1_ALL", "Halstead_N2_ALL",
    *_alias_scoped_all("Halstead_Volume"),
    *_alias_scoped_all("Halstead_Difficulty"),
    *_alias_scoped_all("UnigramVocabSize"),
    "UnigramDensity_ALL", "UnigramRepetition_ALL",
    "BigramEntropy_ALL", "BigramUniqueness_ALL",
    "TrigramEntropy_ALL", "TrigramUniqueness_ALL",
}


COMMENTS_FORMATTING_LAYOUT_ALIAS_METRICS = {
    "AvgLineLength_ALL",
    "StdLineLength_ALL",
    "maxLineLength_ALL", "maxLineLength_LA", "maxLineLength_LD",
    "minLineLength_ALL", "minLineLength_LA", "minLineLength_LD",
    "TabsDensity_ALL", "TabsDensity_LA", "TabsDensity_LD",
    "MaxTabs_ALL", "MaxTabs_LA", "MaxTabs_LD",
    "MinTabs_ALL", "MinTabs_LA", "MinTabs_LD",
    "SpacesDensity_ALL", "SpacesDensity_LA", "SpacesDensity_LD",
    "MaxSpaces_ALL", "MaxSpaces_LA", "MaxSpaces_LD",
    "MinSpaces_ALL", "MinSpaces_LA", "MinSpaces_LD",
    "EmptyLinesDensity_ALL", "EmptyLinesDensity_LA", "EmptyLinesDensity_LD",
    "MaxEmptyLinesConsecutives",
    "WhitespacesRatio_ALL", "WhitespacesRatio_LA", "WhitespacesRatio_LD",
    "MaxWhiteSpaces_ALL", "MaxWhiteSpaces_LA", "MaxWhiteSpaces_LD",
    "MinWhiteSpaces_ALL", "MinWhiteSpaces_LA", "MinWhiteSpaces_LD",
    "SpaceBeforeParenthesis_ALL", "SpaceBeforeParenthesis_LA", "SpaceBeforeParenthesis_LD",
    "TrailingWhiteSpace_ALL", "TrailingWhiteSpace_LA", "TrailingWhiteSpace_LD",
    "newLineBeforeOpenBrace_ALL", "newLineBeforeOpenBrace_LA", "newLineBeforeOpenBrace_LD",
    "CommentDensityChars_ALL", "CommentDensityChars_LA", "CommentDensityChars_LD",
    "CommentDensityWords_ALL", "CommentDensityWords_LA", "CommentDensityWords_LD",
    "AvgCommentLength_ALL",
    "StdCommentLength_ALL",
    "MaxCommentLength_ALL",
    "MinCommentLength_ALL",
    "AvgCommentLength_line_ALL", "AvgCommentLength_line_LA", "AvgCommentLength_line_LD",
    "AvgCommentLength_block_ALL", "AvgCommentLength_block_LA", "AvgCommentLength_block_LD",
    "AvgCommentLength_javadoc_ALL", "AvgCommentLength_javadoc_LA", "AvgCommentLength_javadoc_LD",
    "InlineCommentDensity_ALL", "InlineCommentDensity_LA", "InlineCommentDensity_LD",
    "BlockCommentDensity_ALL", "BlockCommentDensity_LA", "BlockCommentDensity_LD",
    "JavadocCommentDensity_ALL", "JavadocCommentDensity_LA", "JavadocCommentDensity_LD",
    "Comment2CodeRatio_ALL", "Comment2CodeRatio_LA", "Comment2CodeRatio_LD",
    "CharacterCount_ALL",
    "CharacterCountNoComments_ALL",
    "CharacterCountNoComments_LA",
    "CharacterCountNoComments_LD",
}

# ALL_METRICS — all available metric names, grouped by category

ALL_METRICS = {
    # Standard / diffusion metrics
    "standard": [
        *SIZE_DIFFUSION_CANONICAL,
        *HISTORY_EXPERIENCE_CANONICAL,
    ],
    # Complexity metrics: parser-backed full-file AST deltas plus the
    # added-line security-pattern scope.
    "complexity": [
        *CODE_COMPLEXITY_CANONICAL,
    ],
    # Stylometry metrics
    "stylometry": [
        # Comments / formatting / layout canonical names.
        # Bare names mean all changed lines; _LA/_LD mean added/deleted lines.
        "AvgLineLength", "AvgLineLength_LA", "AvgLineLength_LD",
        "StdLineLength", "StdLineLength_LA", "StdLineLength_LD",
        "MaxLineLength", "MaxLineLength_LA", "MaxLineLength_LD",
        "MinLineLength", "MinLineLength_LA", "MinLineLength_LD",
        "TabDensity", "TabDensity_LA", "TabDensity_LD",
        "AvgTabCount", "AvgTabCount_LA", "AvgTabCount_LD",
        "StdTabCount", "StdTabCount_LA", "StdTabCount_LD",
        "MaxTabCount", "MaxTabCount_LA", "MaxTabCount_LD",
        "MinTabCount", "MinTabCount_LA", "MinTabCount_LD",
        "SpaceDensity", "SpaceDensity_LA", "SpaceDensity_LD",
        "AvgSpaceCount", "AvgSpaceCount_LA", "AvgSpaceCount_LD",
        "StdSpaceCount", "StdSpaceCount_LA", "StdSpaceCount_LD",
        "MaxSpaceCount", "MaxSpaceCount_LA", "MaxSpaceCount_LD",
        "MinSpaceCount", "MinSpaceCount_LA", "MinSpaceCount_LD",
        "EmptyLineDensity", "EmptyLineDensity_LA", "EmptyLineDensity_LD",
        "MaxConsecutiveEmptyLines", "MaxConsecutiveEmptyLines_LA", "MaxConsecutiveEmptyLines_LD",
        "WhitespaceToNonWhitespaceRatio", "WhitespaceToNonWhitespaceRatio_LA", "WhitespaceToNonWhitespaceRatio_LD",
        "AvgWhitespaceChars", "AvgWhitespaceChars_LA", "AvgWhitespaceChars_LD",
        "StdWhitespaceChars", "StdWhitespaceChars_LA", "StdWhitespaceChars_LD",
        "MaxWhitespaceChars", "MaxWhitespaceChars_LA", "MaxWhitespaceChars_LD",
        "MinWhitespaceChars", "MinWhitespaceChars_LA", "MinWhitespaceChars_LD",
        "SpaceBeforeParenthesisRatio", "SpaceBeforeParenthesisRatio_LA", "SpaceBeforeParenthesisRatio_LD",
        "TrailingWhitespaceRatio", "TrailingWhitespaceRatio_LA", "TrailingWhitespaceRatio_LD",
        "NewLineBeforeOpenBraceRatio", "NewLineBeforeOpenBraceRatio_LA", "NewLineBeforeOpenBraceRatio_LD",
        "CommentCharDensity", "CommentCharDensity_LA", "CommentCharDensity_LD",
        "CommentWordDensity", "CommentWordDensity_LA", "CommentWordDensity_LD",
        "AvgCommentLength", "AvgCommentLength_LA", "AvgCommentLength_LD",
        "StdCommentLength", "StdCommentLength_LA", "StdCommentLength_LD",
        "MaxCommentLength", "MaxCommentLength_LA", "MaxCommentLength_LD",
        "MinCommentLength", "MinCommentLength_LA", "MinCommentLength_LD",
        "AvgLineCommentLength", "AvgLineCommentLength_LA", "AvgLineCommentLength_LD",
        "StdLineCommentLength", "StdLineCommentLength_LA", "StdLineCommentLength_LD",
        "MaxLineCommentLength", "MaxLineCommentLength_LA", "MaxLineCommentLength_LD",
        "MinLineCommentLength", "MinLineCommentLength_LA", "MinLineCommentLength_LD",
        "AvgBlockCommentLength", "AvgBlockCommentLength_LA", "AvgBlockCommentLength_LD",
        "StdBlockCommentLength", "StdBlockCommentLength_LA", "StdBlockCommentLength_LD",
        "MaxBlockCommentLength", "MaxBlockCommentLength_LA", "MaxBlockCommentLength_LD",
        "MinBlockCommentLength", "MinBlockCommentLength_LA", "MinBlockCommentLength_LD",
        "AvgJavadocCommentLength", "AvgJavadocCommentLength_LA", "AvgJavadocCommentLength_LD",
        "StdJavadocCommentLength", "StdJavadocCommentLength_LA", "StdJavadocCommentLength_LD",
        "MaxJavadocCommentLength", "MaxJavadocCommentLength_LA", "MaxJavadocCommentLength_LD",
        "MinJavadocCommentLength", "MinJavadocCommentLength_LA", "MinJavadocCommentLength_LD",
        "LineCommentCharShare", "LineCommentCharShare_LA", "LineCommentCharShare_LD",
        "BlockCommentCharShare", "BlockCommentCharShare_LA", "BlockCommentCharShare_LD",
        "JavadocCommentCharShare", "JavadocCommentCharShare_LA", "JavadocCommentCharShare_LD",
        "CommentWordShare", "CommentWordShare_LA", "CommentWordShare_LD",
        "CharacterCount", "CharacterCount_LA", "CharacterCount_LD",
        "CodeCharacterCount", "CodeCharacterCount_LA", "CodeCharacterCount_LD",
        # Lexical style canonical names.
        # Bare names mean all changed lines; _LA/_LD mean added/deleted lines.
        *LEXICAL_STYLE_CANONICAL,
        # Diff-based identifier metrics — bare names
        "AvgIdentifierLengthDiff", "AvgWordsPerIdentifierDiff",
        "OverDescriptiveRatioDiff",
        # KeywordsDensity variants
        "KeywordsDensity_LA", "KeywordsDensity_LD", "KeywordsDensity_ALL",
        "AvgKeywordsDensity", "StdKeywordsDensity",
        "maxKeywordsDensity", "minKeywordsDensity",
        # LiteralsDensity variants
        "LiteralsDensity_LA", "LiteralsDensity_LD", "LiteralsDensity_ALL",
        "AvgLiteralsDensity", "StdLiteralsDensity",
        "maxLiteralsDensity", "minLiteralsDensity",
        # MethodCallRate variants (rate per non-empty line, unbounded)
        "MethodCallRate_LA", "MethodCallRate_LD", "MethodCallRate_ALL",
        "AvgMethodCallRate", "StdMethodCallRate",
        "maxMethodCallRate", "minMethodCallRate",
        # MethodCallDensityTokens variants
        "MethodCallDensityTokens", "MethodCallDensityTokens_LA",
        "MethodCallDensityTokens_LD", "MethodCallDensityTokens_ALL",
        "AvgMethodCallDensityTokens", "StdMethodCallDensityTokens",
        "maxMethodCallDensityTokens", "minMethodCallDensityTokens",
        # AvgIdentifierLength variants
        "AvgIdentifierLength_LA", "AvgIdentifierLength_LD", "AvgIdentifierLength_ALL",
        "StdIdentifierLength", "maxIdentifierLength", "minIdentifierLength",
        "StdIdentifierLength_LA", "StdIdentifierLength_LD", "StdIdentifierLength_ALL",
        "maxIdentifierLength_LA", "maxIdentifierLength_LD", "maxIdentifierLength_ALL",
        "minIdentifierLength_LA", "minIdentifierLength_LD", "minIdentifierLength_ALL",
        # IdentifiersDensity variants
        "IdentifiersDensity_LA", "IdentifiersDensity_LD", "IdentifiersDensity_ALL",
        "StdIdentifiersDensity", "maxIdentifiersDensity", "minIdentifiersDensity",
        "StdIdentifiersDensity_LA", "StdIdentifiersDensity_LD", "StdIdentifiersDensity_ALL",
        "maxIdentifiersDensity_LA", "maxIdentifiersDensity_LD", "maxIdentifiersDensity_ALL",
        "minIdentifiersDensity_LA", "minIdentifiersDensity_LD", "minIdentifiersDensity_ALL",
        # AvgWordsPerIdentifier variants
        "AvgWordsPerIdentifier_LA", "AvgWordsPerIdentifier_LD", "AvgWordsPerIdentifier_ALL",
        "StdWordsPerIdentifier", "MaxWordsPerIdentifier",
        "StdWordsPerIdentifier_LA", "StdWordsPerIdentifier_LD", "StdWordsPerIdentifier_ALL",
        "MaxWordsPerIdentifier_LA", "MaxWordsPerIdentifier_LD", "MaxWordsPerIdentifier_ALL",
        # OverDescriptiveRatio variants
        "OverDescriptiveRatio_t2_LA", "OverDescriptiveRatio_t2_LD", "OverDescriptiveRatio_t2_ALL",
        "OverDescriptiveRatio_t3_LA", "OverDescriptiveRatio_t3_LD", "OverDescriptiveRatio_t3_ALL",
        # FunctionMetrics variants
        "avgFunctionLength_LA", "avgFunctionLength_LD", "avgFunctionLength_ALL",
        "avgParams_LA", "avgParams_LD", "avgParams_ALL",
        "stdParams_LA", "stdParams_LD", "stdParams_ALL",
        # StatementMetrics variants
        "numDeclarationsDensity_LA", "numDeclarationsDensity_LD", "numDeclarationsDensity_ALL",
        "numDeclarationsDensityLines_LA", "numDeclarationsDensityLines_LD", "numDeclarationsDensityLines_ALL",
        # NamingConvention variants
        "camelCaseRatio_LA", "camelCaseRatio_LD", "camelCaseRatio_ALL",
        "snakeCaseRatio_LA", "snakeCaseRatio_LD", "snakeCaseRatio_ALL",
        "endsWithDigitsRatio_LA", "endsWithDigitsRatio_LD", "endsWithDigitsRatio_ALL",
        # Halstead metrics
        "Halstead_n1_LA", "Halstead_n1_LD", "Halstead_n1_ALL",
        "Halstead_n2_LA", "Halstead_n2_LD", "Halstead_n2_ALL",
        "Halstead_N1_LA", "Halstead_N1_LD", "Halstead_N1_ALL",
        "Halstead_N2_LA", "Halstead_N2_LD", "Halstead_N2_ALL",
        "Halstead_Volume_LA", "Halstead_Volume_LD", "Halstead_Volume_ALL",
        "Halstead_Difficulty_LA", "Halstead_Difficulty_LD", "Halstead_Difficulty_ALL",
        # Unigram metrics
        "UnigramVocabSize_LA", "UnigramVocabSize_LD", "UnigramVocabSize_ALL",
        "UnigramDensity_LA", "UnigramDensity_LD", "UnigramDensity_ALL",
        "UnigramRepetition_LA", "UnigramRepetition_LD", "UnigramRepetition_ALL",
        # N-gram (bigram / trigram) metrics
        "BigramEntropy_LA", "BigramEntropy_LD", "BigramEntropy_ALL",
        "BigramUniqueness_LA", "BigramUniqueness_LD", "BigramUniqueness_ALL",
        "TrigramEntropy_LA", "TrigramEntropy_LD", "TrigramEntropy_ALL",
        "TrigramUniqueness_LA", "TrigramUniqueness_LD", "TrigramUniqueness_ALL",
    ]
}

# Alias/retired metric names are excluded from normal ALL runs and RQ feature
# selection. Dispatchable aliases remain accepted for explicit requests.
ALIAS_METRICS = {
    "avgLineLength",
    "stdDevLineLength",
    "TabsDensity",
    "SpacesDensity",
    "EmptyLinesDensity",
    "whiteSpaceRatio",
    "CommentDensityChars",
    "CommentDensityWords",
    "newLineBeforeOpenBrace",
    "AvgIdentifierLengthDiff",
    "AvgWordsPerIdentifierDiff",
    "OverDescriptiveRatioDiff",
    "maxLineLength",
    "minLineLength",
    "MaxTabs",
    "MinTabs",
    "MaxSpaces",
    "MinSpaces",
    "MaxWhiteSpaces",
    "MinWhiteSpaces",
    "AvgCommentLength_line",
    "AvgCommentLength_block",
    "AvgCommentLength_javadoc",
    "MethodCallDensityTokens",
    "maxIdentifierLength",
    "minIdentifierLength",
    "StdIdentifiersDensity",
    "maxIdentifiersDensity",
    "minIdentifiersDensity",
}

ALIAS_METRICS.update(LEXICAL_STYLE_ALIAS_METRICS)
ALIAS_METRICS.update(COMMENTS_FORMATTING_LAYOUT_ALIAS_METRICS)
ALIAS_METRICS.update(SIZE_DIFFUSION_ALIAS_METRICS)
ALIAS_METRICS.update(HISTORY_EXPERIENCE_ALIAS_METRICS)
ALIAS_METRICS.update(CODE_COMPLEXITY_ALIAS_METRICS)

for _category, _metrics in ALL_METRICS.items():
    _seen = set()
    ALL_METRICS[_category] = [
        m for m in _metrics
        if m not in ALIAS_METRICS and not (m in _seen or _seen.add(m))
    ]

# Flat list of canonical metric names used by --metrics ALL.
ALL_METRICS_LIST = [m for category in ALL_METRICS.values() for m in category]


# Metric-type routing sets (used by the orchestrator loop)

HISTORICAL_METRICS = {
    *HISTORY_EXPERIENCE_CANONICAL,
    # History/experience aliases accepted for explicit dispatch.
    *HISTORY_EXPERIENCE_ALIAS_METRICS,
}

HISTORY_EXPERIENCE_METRICS = set(HISTORY_EXPERIENCE_CANONICAL)

SIMPLE_METRICS = {
    "NS", "ND", "NF", "Entropy", "LA", "LD", "LT", "Churn",
    "Entropy_LA", "Entropy_LD",
    "ChurnPerFile", "LAPerFile", "LARatio", "LDPerFile", "LDRatio", "NET",
    "NSPerFile", "NSEntropy",
    "NF_LA", "NF_LD", "NewFiles", "DeletedFiles",
    "NDPerFile",
    "AvgDirectoryDepth", "MaxDirectoryDepth", "MinDirectoryDepth", "StdDirectoryDepth",
    "MaxLT", "MinLT", "AvgLT", "StdLT",
    "JavaFilesProportion", "JavaLinesProportion",
    "MaxLAPerFile", "MinLAPerFile", "StdLAPerFile",
    "MaxLDPerFile", "MinLDPerFile", "StdLDPerFile",
    "MaxChurnPerFile", "MinChurnPerFile", "StdChurnPerFile",
    "AvgNETPerFile", "MaxNETPerFile", "MinNETPerFile", "StdNETPerFile",
    # Size/diffusion aliases accepted for direct/internal dispatch.
    "Entropy_added_only", "Entropy_deleted_only",
    "ChurnperFile", "LAperFILE", "LAratio", "LDperFILE", "LDratio", "NET",
    "NSperFile", "NSEntropy",
    "NF_added_only", "NF_deleted_only", "NewFiles", "DeletedFiles",
    "NDperFile", "NDAvgDepth",
    "maxLT", "minLT", "AvgLT", "StdLT",
    "JavaFilesProportion", "JavaLinesProportion",
}

SIZE_DIFFUSION_METRICS = set(SIZE_DIFFUSION_CANONICAL)

COMPLEXITY_METRICS = {
    *CODE_COMPLEXITY_CANONICAL,
    # Code-complexity aliases accepted for direct/internal dispatch.
    *CODE_COMPLEXITY_ALIAS_METRICS,
}

CODE_COMPLEXITY_METRICS = set(CODE_COMPLEXITY_CANONICAL)

# Metrics that receive full lines (including comment lines) rather than code-only lines
COMMENT_METRICS = {
    "CommentCharDensity", "CommentCharDensity_LA", "CommentCharDensity_LD",
    "CommentWordDensity", "CommentWordDensity_LA", "CommentWordDensity_LD",
    "AvgCommentLength", "AvgCommentLength_LA", "AvgCommentLength_LD",
    "StdCommentLength", "StdCommentLength_LA", "StdCommentLength_LD",
    "MaxCommentLength", "MaxCommentLength_LA", "MaxCommentLength_LD",
    "MinCommentLength", "MinCommentLength_LA", "MinCommentLength_LD",
    "AvgLineCommentLength", "AvgLineCommentLength_LA", "AvgLineCommentLength_LD",
    "StdLineCommentLength", "StdLineCommentLength_LA", "StdLineCommentLength_LD",
    "MaxLineCommentLength", "MaxLineCommentLength_LA", "MaxLineCommentLength_LD",
    "MinLineCommentLength", "MinLineCommentLength_LA", "MinLineCommentLength_LD",
    "AvgBlockCommentLength", "AvgBlockCommentLength_LA", "AvgBlockCommentLength_LD",
    "StdBlockCommentLength", "StdBlockCommentLength_LA", "StdBlockCommentLength_LD",
    "MaxBlockCommentLength", "MaxBlockCommentLength_LA", "MaxBlockCommentLength_LD",
    "MinBlockCommentLength", "MinBlockCommentLength_LA", "MinBlockCommentLength_LD",
    "AvgJavadocCommentLength", "AvgJavadocCommentLength_LA", "AvgJavadocCommentLength_LD",
    "StdJavadocCommentLength", "StdJavadocCommentLength_LA", "StdJavadocCommentLength_LD",
    "MaxJavadocCommentLength", "MaxJavadocCommentLength_LA", "MaxJavadocCommentLength_LD",
    "MinJavadocCommentLength", "MinJavadocCommentLength_LA", "MinJavadocCommentLength_LD",
    "LineCommentCharShare", "LineCommentCharShare_LA", "LineCommentCharShare_LD",
    "BlockCommentCharShare", "BlockCommentCharShare_LA", "BlockCommentCharShare_LD",
    "JavadocCommentCharShare", "JavadocCommentCharShare_LA", "JavadocCommentCharShare_LD",
    # Comment metric aliases accepted for explicit requests.
    "CommentDensityChars", "CommentDensityChars_LA", "CommentDensityChars_LD", "CommentDensityChars_ALL",
    "CommentDensityWords", "CommentDensityWords_LA", "CommentDensityWords_LD", "CommentDensityWords_ALL",
    "AvgCommentLength", "AvgCommentLength_LA", "AvgCommentLength_LD", "AvgCommentLength_ALL",
    "StdCommentLength", "MaxCommentLength", "MinCommentLength",
    "StdCommentLength_LA", "StdCommentLength_LD", "StdCommentLength_ALL",
    "MaxCommentLength_LA", "MaxCommentLength_LD", "MaxCommentLength_ALL",
    "MinCommentLength_LA", "MinCommentLength_LD", "MinCommentLength_ALL",
    "AvgCommentLength_line", "AvgCommentLength_block", "AvgCommentLength_javadoc",
    "AvgCommentLength_line_LA", "AvgCommentLength_line_LD", "AvgCommentLength_line_ALL",
    "AvgCommentLength_block_LA", "AvgCommentLength_block_LD", "AvgCommentLength_block_ALL",
    "AvgCommentLength_javadoc_LA", "AvgCommentLength_javadoc_LD", "AvgCommentLength_javadoc_ALL",
    "InlineCommentDensity_LA", "InlineCommentDensity_LD", "InlineCommentDensity_ALL",
    "BlockCommentDensity_LA", "BlockCommentDensity_LD", "BlockCommentDensity_ALL",
    "JavadocCommentDensity_LA", "JavadocCommentDensity_LD", "JavadocCommentDensity_ALL",
}


# DIFF_EXTENDED — compact family registry, auto-generated dispatch table
#
# Each entry: (family_prefix, module_name, helper_fn, scope_suffixes, agg_prefixes)
#
# scope_suffixes : list of suffix variants to register as family+suffix
# agg_prefixes   : list of aggregation prefixes to register as prefix+family

_DIFF_FAMILY_REGISTRY = [
    # family                    module                      helper_fn                                               scopes                   aggs
    ("KeywordDensity",          "KeywordDensityDiff",        "_calculate_keyword_density_from_lines",               ["","_LA","_LD","_ALL"], ["Avg","Std","Max","Min"]),
    ("LiteralDensity",          "LiteralsDensityDiff",       "_calculate_literals_density_from_lines",              ["","_LA","_LD","_ALL"], ["Avg","Std","Max","Min"]),
    ("MethodCallRate",          "MethodCallDensityDiff",     "_calculate_method_call_rate_from_lines",              ["","_LA","_LD","_ALL"], ["Avg","Std","Max","Min"]),
    ("MethodCallTokenDensity",  "MethodCallDensityDiff",     "_calculate_method_call_density_tokens_from_lines",    ["","_LA","_LD","_ALL"], ["Avg","Std","Max","Min"]),
    ("AvgIdentifierLength",     "AvgIdentifierLengthDiff",   "_extract_identifiers_from_lines",                     ["","_LA","_LD","_ALL"], []),
    ("StdIdentifierLength",     "AvgIdentifierLengthDiff",   "_extract_identifiers_from_lines",                     ["","_LA","_LD","_ALL"], []),
    ("MaxIdentifierLength",     "AvgIdentifierLengthDiff",   "_extract_identifiers_from_lines",                     ["","_LA","_LD","_ALL"], []),
    ("MinIdentifierLength",     "AvgIdentifierLengthDiff",   "_extract_identifiers_from_lines",                     ["","_LA","_LD","_ALL"], []),
    ("IdentifierDensity",       "AvgIdentifierLengthDiff",   "_extract_identifiers_from_lines",                     ["","_LA","_LD","_ALL"], ["Avg","Std","Max","Min"]),
    ("AvgWordsPerIdentifier",   "AvgWordsPerIdentifierDiff", "_calculate_avg_words_per_identifier_from_lines",      ["","_LA","_LD","_ALL"], []),
    ("StdWordsPerIdentifier",   "AvgWordsPerIdentifierDiff", "_calculate_avg_words_per_identifier_from_lines",      ["","_LA","_LD","_ALL"], []),
    ("MaxWordsPerIdentifier",   "AvgWordsPerIdentifierDiff", "_calculate_avg_words_per_identifier_from_lines",      ["","_LA","_LD","_ALL"], []),
    ("MinWordsPerIdentifier",   "AvgWordsPerIdentifierDiff", "_calculate_avg_words_per_identifier_from_lines",      ["","_LA","_LD","_ALL"], []),
    ("OverDescriptiveRatioGE2", "OverDescriptiveRatioDiff",  "_calculate_over_descriptive_ratio_t2_from_lines",     ["","_LA","_LD","_ALL"], []),
    ("OverDescriptiveRatioGE3", "OverDescriptiveRatioDiff",  "_calculate_over_descriptive_ratio_from_lines",        ["","_LA","_LD","_ALL"], []),
    ("CamelCaseRatio",          "NamingConventionDiff",      "_calculate_camel_case_ratio_from_lines",              ["","_LA","_LD","_ALL"], []),
    ("SnakeCaseRatio",          "NamingConventionDiff",      "_calculate_snake_case_ratio_from_lines",              ["","_LA","_LD","_ALL"], []),
    ("EndsWithDigitsRatio",     "NamingConventionDiff",      "_calculate_ends_with_digits_ratio_from_lines",        ["","_LA","_LD","_ALL"], []),
    ("AvgFunctionLength",       "FunctionMetricsDiff",       "_calculate_avg_function_length_from_lines",           ["","_LA","_LD","_ALL"], []),
    ("StdFunctionLength",       "FunctionMetricsDiff",       "_calculate_std_function_length_from_lines",           ["","_LA","_LD","_ALL"], []),
    ("MaxFunctionLength",       "FunctionMetricsDiff",       "_calculate_max_function_length_from_lines",           ["","_LA","_LD","_ALL"], []),
    ("MinFunctionLength",       "FunctionMetricsDiff",       "_calculate_min_function_length_from_lines",           ["","_LA","_LD","_ALL"], []),
    ("AvgParameterCount",       "FunctionMetricsDiff",       "_calculate_avg_params_from_lines",                    ["","_LA","_LD","_ALL"], []),
    ("StdParameterCount",       "FunctionMetricsDiff",       "_calculate_std_params_from_lines",                    ["","_LA","_LD","_ALL"], []),
    ("MaxParameterCount",       "FunctionMetricsDiff",       "_calculate_max_params_from_lines",                    ["","_LA","_LD","_ALL"], []),
    ("MinParameterCount",       "FunctionMetricsDiff",       "_calculate_min_params_from_lines",                    ["","_LA","_LD","_ALL"], []),
    ("DeclarationDensity",      "StatementMetricsDiff",      "_calculate_num_declarations_density_from_lines",      ["","_LA","_LD","_ALL"], ["Avg","Std","Max","Min"]),
    ("DeclarationRate",         "StatementMetricsDiff",      "_calculate_num_declarations_density_lines_from_lines",["","_LA","_LD","_ALL"], ["Avg","Std","Max","Min"]),
    ("CommentWordShare",        "Comment2CodeRatioDiff",     "_calculate_comment2code_ratio_from_lines",            ["","_LA","_LD","_ALL"], []),
    ("Comment2CodeRatio",       "Comment2CodeRatioDiff",     "_calculate_comment2code_ratio_from_lines",            ["_LA","_LD","_ALL"],    []),
    ("CharacterCount",          "CharacterCountDiff",        "_calculate_character_count_from_lines",               ["","_LA","_LD","_ALL"], []),
    ("CodeCharacterCount",      "CharacterCountDiff",        "_calculate_character_count_no_comments_from_lines",   ["","_LA","_LD","_ALL"], []),
    ("CharacterCountNoComments","CharacterCountDiff",        "_calculate_character_count_no_comments_from_lines",   ["_LA","_LD","_ALL"],    []),
    # Halstead metrics
    ("Halstead_n1",             "HalsteadDiff",              "_calculate_halstead_n1_from_lines",                   ["","_LA","_LD","_ALL"], []),
    ("Halstead_n2",             "HalsteadDiff",              "_calculate_halstead_n2_from_lines",                   ["","_LA","_LD","_ALL"], []),
    ("Halstead_N1",             "HalsteadDiff",              "_calculate_halstead_N1_from_lines",                   ["","_LA","_LD","_ALL"], []),
    ("Halstead_N2",             "HalsteadDiff",              "_calculate_halstead_N2_from_lines",                   ["","_LA","_LD","_ALL"], []),
    ("HalsteadVolume",          "HalsteadDiff",              "_calculate_halstead_volume_from_lines",               ["","_LA","_LD","_ALL"], []),
    ("HalsteadDifficulty",      "HalsteadDiff",              "_calculate_halstead_difficulty_from_lines",           ["","_LA","_LD","_ALL"], []),
    # Unigram metrics
    ("UnigramVocabularySize",   "NgramMetricsDiff",          "_calculate_unigram_vocab_size_from_lines",            ["","_LA","_LD","_ALL"], []),
    ("UnigramDensity",          "NgramMetricsDiff",          "_calculate_unigram_density_from_lines",               ["","_LA","_LD","_ALL"], []),
    ("UnigramRepetition",       "NgramMetricsDiff",          "_calculate_unigram_repetition_from_lines",            ["","_LA","_LD","_ALL"], []),
    # N-gram (bigram / trigram) metrics
    ("BigramEntropy",           "NgramMetricsDiff",          "_calculate_bigram_entropy_from_lines",                ["","_LA","_LD","_ALL"], []),
    ("BigramUniqueness",        "NgramMetricsDiff",          "_calculate_bigram_uniqueness_from_lines",             ["","_LA","_LD","_ALL"], []),
    ("TrigramEntropy",          "NgramMetricsDiff",          "_calculate_trigram_entropy_from_lines",               ["","_LA","_LD","_ALL"], []),
    ("TrigramUniqueness",       "NgramMetricsDiff",          "_calculate_trigram_uniqueness_from_lines",            ["","_LA","_LD","_ALL"], []),
    # Lexical aliases accepted for explicit requests.
    ("KeywordsDensity",         "KeywordDensityDiff",        "_calculate_keyword_density_from_lines",               ["_LA","_LD","_ALL"],    ["Avg","Std","max","min"]),
    ("LiteralsDensity",         "LiteralsDensityDiff",       "_calculate_literals_density_from_lines",              ["_LA","_LD","_ALL"],    ["Avg","Std","max","min"]),
    ("MethodCallDensityTokens", "MethodCallDensityDiff",     "_calculate_method_call_density_tokens_from_lines",    ["_LA","_LD","_ALL"],    ["Avg","Std","max","min"]),
    ("IdentifiersDensity",      "AvgIdentifierLengthDiff",   "_extract_identifiers_from_lines",                     ["_LA","_LD","_ALL"],    ["Std","max","min"]),
    ("OverDescriptiveRatio_t2", "OverDescriptiveRatioDiff",  "_calculate_over_descriptive_ratio_t2_from_lines",     ["_LA","_LD","_ALL"],    []),
    ("OverDescriptiveRatio_t3", "OverDescriptiveRatioDiff",  "_calculate_over_descriptive_ratio_from_lines",        ["_LA","_LD","_ALL"],    []),
    ("camelCaseRatio",          "NamingConventionDiff",      "_calculate_camel_case_ratio_from_lines",              ["_LA","_LD","_ALL"],    []),
    ("snakeCaseRatio",          "NamingConventionDiff",      "_calculate_snake_case_ratio_from_lines",              ["_LA","_LD","_ALL"],    []),
    ("endsWithDigitsRatio",     "NamingConventionDiff",      "_calculate_ends_with_digits_ratio_from_lines",        ["_LA","_LD","_ALL"],    []),
    ("avgFunctionLength",       "FunctionMetricsDiff",       "_calculate_avg_function_length_from_lines",           ["_LA","_LD","_ALL"],    []),
    ("avgParams",               "FunctionMetricsDiff",       "_calculate_avg_params_from_lines",                    ["_LA","_LD","_ALL"],    []),
    ("stdParams",               "FunctionMetricsDiff",       "_calculate_std_params_from_lines",                    ["_LA","_LD","_ALL"],    []),
    ("numDeclarationsDensity",  "StatementMetricsDiff",      "_calculate_num_declarations_density_from_lines",      ["_LA","_LD","_ALL"],    []),
    ("numDeclarationsDensityLines","StatementMetricsDiff",   "_calculate_num_declarations_density_lines_from_lines",["_LA","_LD","_ALL"],    []),
    ("Halstead_Volume",         "HalsteadDiff",              "_calculate_halstead_volume_from_lines",               ["_LA","_LD","_ALL"],    []),
    ("Halstead_Difficulty",     "HalsteadDiff",              "_calculate_halstead_difficulty_from_lines",           ["_LA","_LD","_ALL"],    []),
    ("UnigramVocabSize",        "NgramMetricsDiff",          "_calculate_unigram_vocab_size_from_lines",            ["_LA","_LD","_ALL"],    []),
]

# Also register bare-name aliases (added-lines scope).
_DIFF_ALIASES = {
    "AvgIdentifierLengthDiff":   ("AvgIdentifierLengthDiff",   "_extract_identifiers_from_lines"),
    "AvgWordsPerIdentifierDiff": ("AvgWordsPerIdentifierDiff", "_calculate_avg_words_per_identifier_from_lines"),
    "OverDescriptiveRatioDiff":  ("OverDescriptiveRatioDiff",  "_calculate_over_descriptive_ratio_from_lines"),
    # MethodCallDensityTokens bare name (LA scope)
    "MethodCallDensityTokens":   ("MethodCallDensityDiff",     "_calculate_method_call_density_tokens_from_lines"),
    # Bare aggregation aliases accepted for explicit requests.
    "AvgKeywordsDensity":        ("KeywordDensityDiff",        "_calculate_keyword_density_from_lines"),
    "StdKeywordsDensity":        ("KeywordDensityDiff",        "_calculate_keyword_density_from_lines"),
    "maxKeywordsDensity":        ("KeywordDensityDiff",        "_calculate_keyword_density_from_lines"),
    "minKeywordsDensity":        ("KeywordDensityDiff",        "_calculate_keyword_density_from_lines"),
    "AvgLiteralsDensity":        ("LiteralsDensityDiff",       "_calculate_literals_density_from_lines"),
    "StdLiteralsDensity":        ("LiteralsDensityDiff",       "_calculate_literals_density_from_lines"),
    "maxLiteralsDensity":        ("LiteralsDensityDiff",       "_calculate_literals_density_from_lines"),
    "minLiteralsDensity":        ("LiteralsDensityDiff",       "_calculate_literals_density_from_lines"),
    "maxMethodCallRate":         ("MethodCallDensityDiff",     "_calculate_method_call_rate_from_lines"),
    "minMethodCallRate":         ("MethodCallDensityDiff",     "_calculate_method_call_rate_from_lines"),
    "AvgMethodCallDensityTokens":("MethodCallDensityDiff",     "_calculate_method_call_density_tokens_from_lines"),
    "StdMethodCallDensityTokens":("MethodCallDensityDiff",     "_calculate_method_call_density_tokens_from_lines"),
    "maxMethodCallDensityTokens":("MethodCallDensityDiff",     "_calculate_method_call_density_tokens_from_lines"),
    "minMethodCallDensityTokens":("MethodCallDensityDiff",     "_calculate_method_call_density_tokens_from_lines"),
    # FunctionMetrics _ALL overrides: parse LA and LD halves separately and
    # combine. Feeding the parser a concatenated added+deleted blob breaks
    # function boundaries (signatures from LA paired with bodies from LD).
    "AvgFunctionLength":  ("FunctionMetricsDiff", "_calculate_avg_function_length_all_from_lines"),
    "AvgFunctionLength_ALL":  ("FunctionMetricsDiff", "_calculate_avg_function_length_all_from_lines"),
    "StdFunctionLength":  ("FunctionMetricsDiff", "_calculate_std_function_length_all_from_lines"),
    "StdFunctionLength_ALL":  ("FunctionMetricsDiff", "_calculate_std_function_length_all_from_lines"),
    "MaxFunctionLength":  ("FunctionMetricsDiff", "_calculate_max_function_length_all_from_lines"),
    "MaxFunctionLength_ALL":  ("FunctionMetricsDiff", "_calculate_max_function_length_all_from_lines"),
    "MinFunctionLength":  ("FunctionMetricsDiff", "_calculate_min_function_length_all_from_lines"),
    "MinFunctionLength_ALL":  ("FunctionMetricsDiff", "_calculate_min_function_length_all_from_lines"),
    "AvgParameterCount":  ("FunctionMetricsDiff", "_calculate_avg_params_all_from_lines"),
    "AvgParameterCount_ALL":  ("FunctionMetricsDiff", "_calculate_avg_params_all_from_lines"),
    "StdParameterCount":  ("FunctionMetricsDiff", "_calculate_std_params_all_from_lines"),
    "StdParameterCount_ALL":  ("FunctionMetricsDiff", "_calculate_std_params_all_from_lines"),
    "MaxParameterCount":  ("FunctionMetricsDiff", "_calculate_max_params_all_from_lines"),
    "MaxParameterCount_ALL":  ("FunctionMetricsDiff", "_calculate_max_params_all_from_lines"),
    "MinParameterCount":  ("FunctionMetricsDiff", "_calculate_min_params_all_from_lines"),
    "MinParameterCount_ALL":  ("FunctionMetricsDiff", "_calculate_min_params_all_from_lines"),
    "avgFunctionLength_ALL": ("FunctionMetricsDiff", "_calculate_avg_function_length_all_from_lines"),
    "avgParams_ALL":         ("FunctionMetricsDiff", "_calculate_avg_params_all_from_lines"),
    "stdParams_ALL":         ("FunctionMetricsDiff", "_calculate_std_params_all_from_lines"),
    # AvgIdentifierLength aggregations (agg prefix drops the "Avg" part of the family name)
    "StdIdentifierLength":     ("AvgIdentifierLengthDiff", "_extract_identifiers_from_lines"),
    "maxIdentifierLength":     ("AvgIdentifierLengthDiff", "_extract_identifiers_from_lines"),
    "minIdentifierLength":     ("AvgIdentifierLengthDiff", "_extract_identifiers_from_lines"),
    "StdIdentifierLength_LA":  ("AvgIdentifierLengthDiff", "_extract_identifiers_from_lines"),
    "StdIdentifierLength_LD":  ("AvgIdentifierLengthDiff", "_extract_identifiers_from_lines"),
    "StdIdentifierLength_ALL": ("AvgIdentifierLengthDiff", "_extract_identifiers_from_lines"),
    "maxIdentifierLength_LA":  ("AvgIdentifierLengthDiff", "_extract_identifiers_from_lines"),
    "maxIdentifierLength_LD":  ("AvgIdentifierLengthDiff", "_extract_identifiers_from_lines"),
    "maxIdentifierLength_ALL": ("AvgIdentifierLengthDiff", "_extract_identifiers_from_lines"),
    "minIdentifierLength_LA":  ("AvgIdentifierLengthDiff", "_extract_identifiers_from_lines"),
    "minIdentifierLength_LD":  ("AvgIdentifierLengthDiff", "_extract_identifiers_from_lines"),
    "minIdentifierLength_ALL": ("AvgIdentifierLengthDiff", "_extract_identifiers_from_lines"),
    # IdentifiersDensity scoped aggregations (Std/max/min + scope)
    "StdIdentifiersDensity_LA":   ("AvgIdentifierLengthDiff", "_extract_identifiers_from_lines"),
    "StdIdentifiersDensity_LD":   ("AvgIdentifierLengthDiff", "_extract_identifiers_from_lines"),
    "StdIdentifiersDensity_ALL":  ("AvgIdentifierLengthDiff", "_extract_identifiers_from_lines"),
    "maxIdentifiersDensity_LA":   ("AvgIdentifierLengthDiff", "_extract_identifiers_from_lines"),
    "maxIdentifiersDensity_LD":   ("AvgIdentifierLengthDiff", "_extract_identifiers_from_lines"),
    "maxIdentifiersDensity_ALL":  ("AvgIdentifierLengthDiff", "_extract_identifiers_from_lines"),
    "minIdentifiersDensity_LA":   ("AvgIdentifierLengthDiff", "_extract_identifiers_from_lines"),
    "minIdentifiersDensity_LD":   ("AvgIdentifierLengthDiff", "_extract_identifiers_from_lines"),
    "minIdentifiersDensity_ALL":  ("AvgIdentifierLengthDiff", "_extract_identifiers_from_lines"),
    # AvgWordsPerIdentifier aggregations (agg prefix drops the "Avg" part of the family name)
    "StdWordsPerIdentifier":     ("AvgWordsPerIdentifierDiff", "_calculate_avg_words_per_identifier_from_lines"),
    "MaxWordsPerIdentifier":     ("AvgWordsPerIdentifierDiff", "_calculate_avg_words_per_identifier_from_lines"),
    "StdWordsPerIdentifier_LA":  ("AvgWordsPerIdentifierDiff", "_calculate_avg_words_per_identifier_from_lines"),
    "StdWordsPerIdentifier_LD":  ("AvgWordsPerIdentifierDiff", "_calculate_avg_words_per_identifier_from_lines"),
    "StdWordsPerIdentifier_ALL": ("AvgWordsPerIdentifierDiff", "_calculate_avg_words_per_identifier_from_lines"),
    "MaxWordsPerIdentifier_LA":  ("AvgWordsPerIdentifierDiff", "_calculate_avg_words_per_identifier_from_lines"),
    "MaxWordsPerIdentifier_LD":  ("AvgWordsPerIdentifierDiff", "_calculate_avg_words_per_identifier_from_lines"),
    "MaxWordsPerIdentifier_ALL": ("AvgWordsPerIdentifierDiff", "_calculate_avg_words_per_identifier_from_lines"),
}


def _build_diff_extended():
    """Auto-generate DIFF_EXTENDED from the compact family registry."""
    result = {}
    for family, module, fn, scopes, aggs in _DIFF_FAMILY_REGISTRY:
        for scope in scopes:
            result[f"{family}{scope}"] = (module, fn)
        for agg in aggs:
            for scope in scopes:
                result[f"{agg}{family}{scope}"] = (module, fn)
    result.update(_DIFF_ALIASES)
    return result


# The generated dispatch table: metric_name -> (module_name, helper_fn_name)
DIFF_EXTENDED = _build_diff_extended()
