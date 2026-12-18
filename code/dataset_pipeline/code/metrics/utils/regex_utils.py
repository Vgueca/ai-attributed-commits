#!/usr/bin/env python3
"""
utils/regex_utils.py
--------------------
Compiled regular expressions shared across all metric helpers.
All patterns are compiled once at module load time.
"""
import re

# Java comment extraction
_RE_SINGLE_LINE_COMMENT = re.compile(r"//.*$", re.MULTILINE)
_RE_MULTI_LINE_COMMENT  = re.compile(r"/\*.*?\*/", re.DOTALL)

# Comment-type extraction (javadoc vs block vs line)
_RE_JAVADOC_COMMENT = re.compile(r"/\*\*.*?\*/", re.DOTALL)
_RE_BLOCK_COMMENT   = re.compile(r"/\*(?!\*).*?\*/", re.DOTALL)  # /* but not /**
_RE_LINE_COMMENT    = re.compile(r"//.*$", re.MULTILINE)

# SpaceBeforeParenthesis detection
_RE_SPACE_BEFORE_PAREN    = re.compile(r"\b\w+\s+\(")   # identifier <space> (
_RE_NO_SPACE_BEFORE_PAREN = re.compile(r"\b\w+\(")      # identifier(

# Hunk header parsing
_RE_HUNK_HEADER = re.compile(r"^@@.*?@@", re.MULTILINE)

# Lines that are purely comment content (no code on the line)
# Matches lines whose non-whitespace content starts with // /* * or */
_RE_COMMENT_ONLY = re.compile(r"^\s*(//|/\*|\*)")
