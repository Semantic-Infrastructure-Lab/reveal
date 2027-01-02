---
title: Markdown Support - Complete Guide
category: guide
help_topic: markdown
help_description: Markdown feature guide
help_category: feature_guides
---
# Markdown Support - Complete Guide

## Directory queries

`reveal markdown PATH` takes its controls as flags:

```bash
reveal markdown docs/ --where 'status=draft' --match retry --columns author,date
reveal markdown docs/ --view links
reveal markdown docs/ --view aggregate --field status
reveal markdown docs/ --backlinks guide.md
```

| Parameter | Description |
|-----------|-------------|
| `where` | Frontmatter expressions, ANDed; repeat for multiple bounds |
| `match` | Body terms, ANDed; repeated values preserve every term |
| `view` | `list`, `links`, `aggregate` or `lint` |
| `field` | Field counted by `view=aggregate` |
| `backlinks` | Existing reverse-link target lookup; a doc that is not in the tree exits 2 naming it |
| `columns` | Additional frontmatter columns; `fields=` remains a URI alias |
| `explain` | Per-term evidence for body relevance scores; needs `match` (without one it exits 2) |
| `sort` | Frontmatter field; prefix `-` for descending |
| `limit` | Rows of any view (documents, backlinks each way, link-graph nodes, lint issues, aggregated values); `0` = no cap, every row (it used to return an empty page). Text stops at 100 rows unless told otherwise; JSON holds every row |
| `offset` | Answer rows skipped after sorting |
| `lint-fields` | Required frontmatter fields for `view=lint` |

The older selectors `link-graph`, `lint` and `aggregate=FIELD` are replaced by `view=links`, `view=lint` and
`view=aggregate&field=FIELD`: each exits 2 naming the replacement.

Each control is read by the answers it applies to: the listing reads `where`, `match`, `columns`, `explain`,
`sort`, `limit` and `offset`; `view=aggregate` reads `field`, `where` and `match`; lint reads `lint-fields`; the link
graph and backlinks read none of them. Any other answer exits 2 naming the controls it reads.

`--fields` picks JSON fields, as on every command; `--columns` adds frontmatter columns to the
listing. `--match TEXT` searches the body (it replaced `body-contains`, which exits 2 naming it);
repeated `--match` values are ANDed. From Python, the same options are keywords, and empty lists,
zero and `False` count as given. A missing directory exits 2 (the Python API raises
`FileNotFoundError`), and paths are taken literally, `?` and `%` included.

Each answer records which files it read. A file that could not be read makes the answer exit 3
with the rest still shown; over MCP a partial answer comes back with its warning and a scan
that read nothing is an error. Lint findings are data in `--view lint`, not `reveal check`
findings.

## Overview

Reveal treats Markdown files as structured documents with queryable entities: headings, links, and code blocks. Using tree-sitter for accurate parsing, reveal can extract document structure, validate links, analyze code examples, and support documentation workflows.

**Core Philosophy**: Progressive disclosure of markdown structure - start with headings, drill down to specific elements.

## Quick Start

```bash
# View document structure (headings)
reveal README.md

# Extract specific section
reveal README.md "Installation"

# Extract all links
reveal README.md --links

# Extract code blocks
reveal README.md --code

# Hierarchical outline view
reveal README.md --outline

# JSON output for programmatic use
reveal README.md --links --format json
```

## Features at a Glance

| Feature | Command | Use Case |
|---------|---------|----------|
| Document Structure | `reveal doc.md` | See all headings |
| Hierarchical Outline | `reveal doc.md --outline` | **Tree view of document** |
| Section Extraction | `reveal doc.md "Section"` or `--section` | Extract specific content |
| Link Extraction | `reveal doc.md --links` | Find all hyperlinks |
| Link Filtering | `reveal doc.md --links --link-type external` | External links only |
| Domain Filtering | `reveal doc.md --links --domain github.com` | Links to specific domain |
| Code Block Extraction | `reveal doc.md --code` | Extract code examples |
| Language Filtering | `reveal doc.md --code --language python` | Python code only |
| **Front Matter Extraction** | `reveal doc.md --frontmatter --format json` | **Extract YAML metadata (requires JSON)** |
| Broken Link Detection | `reveal doc.md --links` | **Find broken internal links** |
| Progressive Disclosure | `reveal doc.md --head 5` | First 5 headings |
| Cross-File Link Graph | `reveal markdown docs/ --view links` | Whole-tree forward links, backlinks, orphans |
| Single-Doc Backlinks | `reveal markdown docs/ --backlinks file.md` | Who links to this doc, before you rename it |
| Ranked Body Search | `reveal markdown docs/ --match x --explain` | Multi-doc search, best match first, with a score breakdown |
| Frontmatter Lint Queue | `reveal markdown docs/ --view lint` | Malformed YAML / missing frontmatter across a tree |

## The Problem This Solves

### Classic Scenario

```
Developer: "I need to audit all external links in our documentation"
```

**Before Reveal**:
```bash
grep -r "https://" docs/  # Misses [text](url) format
# Manual parsing of markdown link syntax
# False positives from code blocks
# ... 30 minutes later ...
```

**With Reveal**:
```bash
ls docs/*.md | reveal --stdin --links --link-type external
```

Output shows:
- ✅ All markdown-formatted links
- ✅ Grouped by type (external, internal, email)
- ✅ Line numbers for easy navigation
- ⚠️ **BROKEN** markers for dead internal links

## Document Structure

### Viewing Headings (Default)

The default behavior shows all headings in a document:

```bash
$ reveal README.md

File: README.md (651B, 52 lines)

Headings (8):
  :11     Project Title
    :15     Installation
      :17     Prerequisites
      :21     Quick Install
    :28     Usage
    :42     Bug 11 Analysis
      :46     Bug 11 Details
    :50     Background


Next: reveal README.md --section 'Project Title'  # Extract this section
```

Each row is `:LINE  Heading`, indented two spaces per heading level.

### Hierarchical Outline View (NEW in v0.22.0)

See document structure as a tree:

```bash
$ reveal README.md --outline

File: README.md

Project Title (README.md:1, 50 lines)
  ├─ Installation (line 5, 10 lines)
  │  ├─ Prerequisites (line 7, 3 lines)
  │  └─ Quick Install (line 12, 3 lines)
  ├─ Usage (line 15, 10 lines)
  │  ├─ Basic Example (line 17, 3 lines)
  │  └─ Advanced Usage (line 21, 4 lines)
  ├─ Configuration (line 25, 10 lines)
  └─ API Reference (line 35, 16 lines)
     ├─ Core Functions (line 37, 7 lines)
     └─ Utilities (line 45, 6 lines)
```

**Use Cases**:
- Understand document organization at a glance
- Navigate complex nested documentation
- Verify heading hierarchy (H1 → H2 → H3)

### Section Extraction

Extract specific sections by heading name:

```bash
# Positional argument (same pattern as extracting code elements)
$ reveal README.md "Installation"

# Explicit flag (clearer for scripts/automation)
$ reveal README.md --section "Installation"

# Installation

## Prerequisites

- Python 3.11+
- pip

## Quick Install

```bash
pip install myproject
```
```

**Workflow**: Use default view to see all headings, then extract specific sections by name.

### OR-Pattern Section Extraction

Use `|` to extract multiple sections in a single call — all matching sections are
returned concatenated in document order:

```bash
# Two specific sections
$ reveal CHANGELOG.md "Breaking Changes|Migration Guide"

# Three sections
$ reveal doc.md "Open Issues|Action Items|Known Gaps"

# grep-style \| escaping also works (useful when calling from shell scripts)
$ reveal doc.md "Bug 11\|social_repost_log\|Action Items"

# Spaces around | are trimmed
$ reveal doc.md "Open Issues | Action Items"
```

Each `|`-separated term follows the same matching rules as single-term extraction:
exact match first (case-insensitive), falling back to substring match.  A term that
matches multiple headings via substring includes all of them, but a section inside
another returned section is not repeated.

```bash
# 'Bug 11' is in '# Bug 11 Analysis' and in its own '## Bug 11 Details':
# the Analysis section is returned once, with Details inside it
$ reveal doc.md "Background|Bug 11"
```

**Why this matters for agents**: eliminates the need for multiple sequential `reveal`
calls when you know which sections you want, reducing round-trips by N−1.

## Link Extraction

### Basic Link Extraction

```bash
$ reveal docs/README.md --links

File: README.md (651B, 52 lines)

Links (5):

  External (3):
    Line 10   [Project Website](https://example.com)
             -> example.com
    Line 15   [Documentation](https://docs.example.com)
             -> docs.example.com
    Line 20   [GitHub](https://github.com/user/repo)
             -> github.com

  Internal (2):
    Line 25   [API Guide](./api.md)
    X Line 30   [Tutorial](./docs/tutorial.md) [BROKEN]
```

**Key Features**:
- **Grouped by type**: External, Internal, Email, Other
- **Domain display**: Quick domain identification
- **Broken link detection**: an `X` marker and `[BROKEN]` for missing internal files
- **Line numbers**: Easy navigation to source

### Link Types

Reveal classifies links into four kinds:

1. **External**: Full URLs (http://, https://), and `//host/path`
   ```markdown
   [GitHub](https://github.com)
   ```

2. **Internal**: Relative paths (./file.md, ../doc.md)
   ```markdown
   [API Reference](./api.md)
   ```

3. **Email**: mailto: links
   ```markdown
   [Contact](mailto:support@example.com)
   ```

4. **Other**: any other scheme (tel:, ftp:, javascript:). It names no file, so it is never broken
   ```markdown
   [Call us](tel:+15550100)
   ```

### Filtering Links

#### Filter by Link Type

```bash
# External links only
reveal README.md --links --link-type external

# Internal links only (useful for validation)
reveal README.md --links --link-type internal

# Email addresses
reveal README.md --links --link-type email

# Any other scheme (tel:, ftp:, ...)
reveal README.md --links --link-type other
```

#### Filter by Domain

Find all links to a specific domain:

```bash
# All GitHub links
reveal README.md --links --domain github.com

# All documentation site links
reveal README.md --links --domain docs.python.org
```

### Broken Link Detection

Reveal automatically validates internal links:

```bash
$ reveal README.md --links --link-type internal

File: README.md (651B, 52 lines)

Links (3):

  Internal (3):
    Line 10   [Installation](./docs/install.md)
    Line 15   [Usage Guide](./docs/usage.md)
    X Line 20   [API Reference](./docs/api.md) [BROKEN]
```

**Use Cases**:
- Validate documentation after restructuring
- Find broken links before publishing
- Audit internal documentation consistency

### JSON Output for Programmatic Use

```bash
$ reveal README.md --links --format json

{
  "analyzer": {"type": "explicit", "language": "markdown"},
  "file": "README.md",
  "meta": {...},
  "structure": {
    "links": [
      {
        "line": 30,
        "text": "GitHub",
        "url": "https://github.com/user/repo",
        "type": "external",
        "protocol": "https",
        "domain": "github.com",
        "column": 5,
        "file": "README.md"
      },
      {
        "line": 32,
        "text": "Tutorial",
        "url": "./docs/tutorial.md",
        "type": "internal",
        "target": "./docs/tutorial.md",
        "broken": true,
        "column": 37,
        "file": "README.md"
      }
    ],
    ...
  },
  "type": "file_structure"
}
```

Internal links carry `target` and `broken`; external links have `protocol` and `domain` and no
`broken` (they are not checked); email links carry `email`.

## Code Block Extraction

### Extract All Code Blocks

```bash
$ reveal README.md --code

File: README.md (651B, 52 lines)

Code_blocks (2):

  Bash (1 blocks):
    Lines 23-26 (2 lines)
      pip install myproject
      myproject --version

  Python (1 blocks):
    Lines 34-40 (5 lines)
      import myproject
      result = myproject.run()
      print(result)
      ... (2 more lines)
```

`Lines` spans the opening and closing fence; the count is the code inside.

**Features**:
- **Grouped by language**: Easy navigation
- **Line ranges**: Jump to source location
- **Preview**: First 3 lines of each block
- **Accurate parsing**: Tree-sitter ignores # in code fences

### Filter by Language

```bash
# Python code blocks only
reveal README.md --code --language python

# Bash/shell examples
reveal README.md --code --language bash

# JSON examples
reveal README.md --code --language json
```

### Include Inline Code

By default, only fenced code blocks (```) are extracted. Include inline code:

```bash
$ reveal README.md --code --inline

File: README.md (651B, 52 lines)

Code_blocks (3):

  Bash (1 blocks):
    [... fenced blocks ...]

  Inline code (1 snippets):
    Line 13   `import sys`
```

Inline spans inside fenced blocks are not reported again.

## Front Matter Extraction

Extract YAML front matter metadata from markdown files. Front matter is metadata at the beginning of a file, delimited by `---`:

```markdown
---
title: Document Title
author: Author Name
date: 2025-12-13
topics:
  - topic1
  - topic2
tags: [tag1, tag2]
---

# Document Content
```

### Basic Front Matter Extraction

**Important**: Frontmatter extraction requires `--format json` to display the parsed YAML data. Text format shows document structure only.

```bash
# Get frontmatter data (requires JSON format)
reveal README.md --frontmatter --format json
```

**Output**:
```json
{
  "structure": {
    "frontmatter": {
      "data": {
        "title": "Document Title",
        "author": "Author Name",
        "date": "2025-12-13",
        "topics": ["topic1", "topic2"],
        "tags": ["tag1", "tag2"]
      },
      "line_start": 1,
      "line_end": 8,
      "raw": "title: Document Title\nauthor: Author Name\n..."
    }
  }
}
```

A YAML value JSON has no form for is written as one it has: a date is ISO text, also as a key; `.nan` and `.inf` are
`null`; `!!binary` is its base64 text; a `!!set` is a sorted list. `raw` is the block as written.

**Text format behavior**:
```bash
# Text format shows document structure, not frontmatter data
reveal README.md --frontmatter

# Output:
# Headings (4):
#   :7      Main Title
#   ...
```

**Querying frontmatter across many files?** Stop here and use `reveal markdown` instead of
`--frontmatter --format json` in a loop — it's the native, purpose-built adapter for exactly
this, not a fallback:

```bash
reveal markdown docs/ --view aggregate --field tags          # frequency table of tag values across all docs
reveal markdown docs/ --where tags=tutorial           # find docs by tag/category/any field
reveal markdown docs/ --columns author,date      # extra columns per matched file
```

See the "CLI Flags" section below (`--match`, `--columns`) or
`reveal help://schemas/markdown` for the full query syntax. The "Advanced Examples" below cover
the rare case where you need per-file JSON (e.g. `.raw` frontmatter text) that `reveal markdown`
doesn't expose.

### JSON Output (Required for Frontmatter Data)

**Note**: JSON format is required to access parsed frontmatter data programmatically.

```bash
reveal README.md --frontmatter --format json
```

**Output**:
```json
{
  "structure": {
    "frontmatter": {
      "data": {
        "title": "Document Title",
        "author": "Author Name",
        "date": "2025-12-13",
        "topics": ["topic1", "topic2"],
        "tags": ["tag1", "tag2"]
      },
      "line_start": 1,
      "line_end": 8,
      "raw": "title: Document Title\nauthor: Author Name\n..."
    }
  }
}
```

### Advanced Examples

#### Aggregate Metadata Across Documents

Use `reveal markdown` — a single query, no shell loop, no `jq`:

```bash
# Count tag frequency across all docs
reveal markdown docs/ --view aggregate --field tags

# Find all unique authors
reveal markdown docs/ --view aggregate --field author

# Validate required fields are present (per file, via missing-field filter)
reveal markdown docs/ --where '!title'    # docs missing a title field
```

#### Find Documents by Metadata

```bash
# Find all tutorial documents
reveal markdown docs/ --where tags=tutorial

# Find documents by category
reveal markdown docs/ --where category=api
```

#### Real-World Integration Example

```bash
# Extract tags/topics for indexing — topic index in one call
reveal markdown docs/ --view aggregate --field tags
```

This pattern works well for building topic indexes, documentation search, and content categorization.

#### Per-File JSON Fallback (rare)

`reveal markdown` covers frontmatter *field* queries. If you need something it doesn't expose —
the raw frontmatter text (`.raw`), line offsets, or programmatic access to a single file's
parsed YAML — fall back to per-file JSON:

```bash
find docs/ -name "*.md" | while read f; do
  reveal "$f" --frontmatter --format=json 2>/dev/null | \
    jq -r '.structure.frontmatter.data.tags[]?' 2>/dev/null
done | sort | uniq -c | sort -rn
```

### Combined with Other Features

In text mode `--frontmatter` prints a note and the headings; the parsed data needs `--format json`:

```bash
reveal README.md --frontmatter
# Note: --frontmatter needs --format json to show parsed YAML data (text mode shows structure only). ...
# then the headings
```

Combine with other features:

```bash
# Front matter + links
reveal README.md --frontmatter --links --format=json

# Front matter + code blocks (text shows the code blocks; front matter needs --format json)
reveal README.md --frontmatter --code
```

### Error Handling

Reveal handles malformed front matter gracefully:

- **Missing closing delimiter**: Returns `null`
- **Invalid YAML syntax**: Returns `null` (does not crash)
- **Not at file start**: Front matter must begin at line 1
- **Non-dict content**: Only dict-style YAML is recognized

```bash
# File without front matter
reveal no-frontmatter.md --frontmatter
# Output: the headings (text); `structure.frontmatter` is `null` in JSON.
```

### Use Cases

1. **Metadata Validation**: Audit front matter consistency across documentation
2. **Topic Analysis**: Extract and analyze `tags` distribution across files
3. **Bibliography Generation**: Collect author/date metadata for citations
4. **Documentation Indexes**: Build metadata-driven navigation
5. **Quality Checks**: Ensure required fields present in all docs

## Progressive Disclosure

Limit output to specific ranges of headings/links/code blocks:

```bash
# First 5 headings
reveal README.md --head 5

# Last 3 headings
reveal README.md --tail 3

# Headings 2-4 (headings, not lines; lines are reveal README.md :10-15)
reveal README.md --range 2-4

# Works with all features
reveal README.md --links --head 10
reveal README.md --code --tail 5
```

On an extracted section the flags count its lines instead:
`reveal README.md "Installation" --head 20` prints the section's first 20 lines and
says how many it left out (`⚠ Truncated source: showing 20 of 85`).

A long section that has subsections (150+ lines, typically an H1 that is the whole
document) is shown as the text under its own heading plus a `Subsections` outline with
line numbers, so one call can't dump the document. A heading with no text of its own
shows the outline alone. The truncation note gives the `:N-M` line range that returns
the whole section; `--head`, `--tail`, `--range` and `:N-M` requests are never collapsed.

**Note**: Slicing applies to each category independently. With `--head 5`:
- Shows first 5 headings
- AND first 5 links (if --links specified)
- AND first 5 code blocks (if --code specified)

## Workflows

### Workflow 1: Documentation Quality Audit

```bash
# 1. Check structure
reveal README.md --outline

# 2. Validate all links
reveal README.md --links --link-type internal

# 3. Verify code examples
reveal README.md --code --language python

# 4. Find all external references
reveal README.md --links --link-type external
```

### Workflow 2: Extract Code Examples for Testing

```bash
# Extract all Python code blocks
reveal README.md --code --language python --format json | \
  jq -r '.structure.code_blocks[] | .source' > examples.py

# Test the examples
python examples.py
```

### Workflow 3: Link Validation Across Multiple Files

```bash
# Find all broken links in documentation
for file in docs/*.md; do
  echo "Checking $file..."
  reveal "$file" --links --link-type internal | grep "BROKEN"
done
```

### Workflow 4: Aggregate Link Analysis

```bash
# Find all external links in project
find . -name "*.md" | while read f; do
  reveal "$f" --links --link-type external --format json
done | jq -r '.structure.links[]? | "\(.domain)\t\(.url)"' | sort | uniq -c | sort -rn
```

## Multi-Shot Examples for LLM Context

These examples provide concrete input/output patterns for AI agents:

### Example 1: Basic Structure Inspection

**Input**:
```bash
reveal example.md
```

**File Content** (example.md):
```markdown
# Main Title
Introduction text.

## Section One
Content here.

### Subsection 1.1
More content.

## Section Two
Final content.
```

**Output**:
```
File: example.md (127B, 11 lines)

Headings (4):
  :1      Main Title
    :4      Section One
      :7      Subsection 1.1
    :10     Section Two


Next: reveal example.md --section 'Main Title'  # Extract this section
```

### Example 2: Link Extraction with Mixed Types

**Input**:
```bash
reveal example.md --links
```

**File Content** (example.md):
```markdown
# Project

Visit our [website](https://example.com) for details.

See the [configuration guide](../guides/CONFIGURATION_GUIDE.md) for usage.

Contact us at [support@example.com](mailto:support@example.com).
```

**Output**:
```
File: example.md (127B, 11 lines)

Links (3):

  External (1):
    Line 3    [website](https://example.com)
             -> example.com

  Internal (1):
    Line 5    [configuration guide](../guides/CONFIGURATION_GUIDE.md)

  Email (1):
    Line 7    [support@example.com](mailto:support@example.com)
```

### Example 3: Hierarchical Outline

**Input**:
```bash
reveal example.md --outline
```

**File Content** (example.md):
```markdown
# Guide
## Installation
### Linux
### macOS
## Usage
### Basic
### Advanced
```

**Output**:
```
File: example.md (76B, 7 lines)

Guide (example.md:1, 7 lines)
  ├─ Installation (line 2, 3 lines)
  │  ├─ Linux (line 3, 1 line)
  │  └─ macOS (line 4, 1 line)
  └─ Usage (line 5, 3 lines)
     ├─ Basic (line 6, 1 line)
     └─ Advanced (line 7, 1 line)
```

## Edge Cases & Limitations

### Bare URLs Not Extracted

Reveal only extracts markdown-formatted links `[text](url)`, not bare URLs:

```markdown
Check out https://example.com for details.  ❌ Not extracted
Visit [our site](https://example.com).      ✅ Extracted
```

**Rationale**: Bare URLs create noise (version numbers, examples) and aren't semantic markdown.

### Code Fences vs Inline Code

- **Fenced code blocks** (```) are always extracted with `--code`
- **Inline code** (`) requires `--inline` flag
- Headings inside code fences are correctly ignored (tree-sitter parsing)

### Heading Levels

- Reveal extracts H1-H6 (levels 1-6)
- Level information included in JSON output
- Outline view uses levels for indentation

### Section Name Matching

Section extraction is **case-insensitive**.  Matching applies the following
priority rules, in order:

1. **Exact match** (case-insensitive) — returns that section.  A heading that
   occurs more than once (every release's `### Fixed` in a changelog) returns
   its first copy, and a note on stderr gives an address for each copy: its
   shortest unique heading path (`'Release 1.0::Fixed'`), or `:N-M` when two
   copies sit under the same parents.
2. **Heading path** — `Parent::Child` picks the section whose place in the
   outline ends with those headings (`reveal CHANGELOG.md 'Release 1.0::Fixed'`,
   `reveal doc.md 'Guide::Upgrade::Notes'`), each part compared as a heading is.
   It is tried after an exact full heading, so a heading that itself contains
   `::` stays reachable.
3. **Substring match** — if the query appears inside exactly one heading,
   that section is returned.  If it appears in multiple headings, all are
   returned, each with its own line numbers; a section nested inside another
   matched section is not repeated.

Headings are compared on their visible text: inline formatting (`` ` `` `*` `_`),
link syntax (`[text](url)` matches as `text`), HTML entities, a trailing `{#id}`
and a closing `##` are ignored.  A leading `#` marker in the query is dropped, so
`reveal doc.md "## Install"` works.  A heading that looks like a line number or
an ordinal (`## 2026`, `## Phase:1`) is found by name; an explicit `:N` is always
a line.

```bash
reveal doc.md "installation"   # ✅ Matches "## Installation" (case-insensitive)
reveal doc.md "Install"        # ✅ Substring match → "## Installation"
reveal doc.md "Bug"            # ✅ Substring match → every "## Bug *" section
```

When multiple sections match, a count prefix is shown, and each block is labelled
with the heading it matched:

```
# 3 sections matched "Bug" — showing all

doc.md:45-80 | Bug 9: retries
...
```

Every section read names where the section sits: the text header is its heading
path (`doc.md:11-13 | Guide::Upgrade::Notes`) and `--format json` carries it as
`heading_path`, whichever route found the section (name, path, `:N`).

**A line number to its section**: `:N --scope` lists the sections enclosing line N,
outermost first, and ends with the command that reads the innermost one, as it
names the enclosing function for code. JSON gives each section's `heading_path`
and `address`:

```bash
reveal doc.md :17 --scope
# H1      L1→L35          Guide
#   H2      L9→L18          Upgrade
#     H3      L11→L18         Notes
#
#       ▶ L17: upgrade notes
#
# Read the section: reveal doc.md Upgrade::Notes
```

A name that matches nothing exits 2 with a "Did you mean" from the file's
headings and the first few heading names.

**Survey a section before reading it**: `--outline` with a section name lists the
headings inside that section instead of its text (`--depth N` collapses deeper
levels, `--format json` gives the heading list):

```bash
reveal CURRENT_FOCUS.md "Current Focus" --outline   # its table of contents
reveal CURRENT_FOCUS.md "Current Focus"             # then the full text, or a subsection
```

**OR-alternation with `|`**: use pipe-separated terms to pull multiple named
sections in one call:

```bash
reveal doc.md "Open Issues|Action Items"           # exact or substring per term
reveal doc.md "Bug 11\|social_repost_log\|Action"  # grep-style \| also accepted
```

Each term is resolved independently; results are deduplicated and returned in
document order.

**Label-only hint**: when a section has no body of its own (its heading is
followed directly by the next heading at its level), reveal says so on stderr and
names the next section.

## Output Formats

### Text Format (Default)

Human-readable output with grouping and formatting:

```bash
$ reveal README.md --links

File: README.md (651B, 52 lines)

Links (3):
  External (2):
    Line 10   [GitHub](https://github.com/user/repo)
    ...
```

### JSON Format

Structured output for programmatic use:

```bash
$ reveal README.md --links --format json

{
  "analyzer": {"type": "explicit", "language": "markdown"},
  "file": "README.md",
  "meta": {...},
  "structure": {
    "links": [
      {"line": 30, "text": "GitHub", "url": "https://github.com/user/repo", "type": "external", ...}
    ],
    ...
  },
  "type": "file_structure"
}
```

### Grep Format

One `path:line:text` row to a line, and nothing else on stdout, for another program to read:

```bash
$ reveal README.md --links --format grep
README.md:30:https://github.com/user/repo
README.md:30:https://docs.example.com/x
README.md:32:./docs/api.md
README.md:32:./docs/tutorial.md
```

Every view of a file prints such rows: the outline its headings, `--code` the first line of each block, an element read
(`reveal README.md Install --format grep`) its source lines, and `--related` a row such as `README.md:4:docs/api.md:EXISTS`, at the line
where the front matter names the document. A notice, such as what `--head` left out, is on stderr.

## Integration with Documentation Workflows

Progressive disclosure pattern for documentation exploration:

```bash
# Orient: Discover structure
reveal docs/README.md                       # See all headings

# Navigate: Explore specific sections
reveal docs/README.md --outline             # Hierarchical view
reveal docs/README.md "API Reference"       # Extract section

# Focus: Extract specific elements
reveal docs/README.md --links --domain github.com   # GitHub links
reveal docs/README.md --code --language python      # Python examples
```

## Advanced Use Cases

### Documentation Consistency Checks

```bash
# Ensure all docs have "Installation" section
for f in docs/*.md; do
  reveal "$f" | grep -q "Installation" || echo "Missing: $f"
done
```

### Extract Table of Contents

```bash
# Generate TOC from headings
reveal README.md --format json | \
  jq -r '.structure.headings[] | "\("#" * .level) \(.name)"'
```

### Find Undocumented APIs

```bash
# Compare code examples with actual API
reveal README.md --code --language python --format json | \
  jq -r '.structure.code_blocks[] | .source' | \
  grep -o 'api\.\w\+' | sort | uniq > documented.txt

# Compare with actual API
python -c "import api; print(dir(api))" > actual.txt
diff documented.txt actual.txt
```

## CLI Flags

These flags apply specifically to markdown files:

| Flag | Description |
|------|-------------|
| `--links` | Extract all hyperlinks |
| `--link-type internal\|external\|email\|other\|all` | Filter links by type |
| `--domain DOMAIN` | Filter links by domain (e.g., `--domain github.com`) |
| `--code` | Extract code blocks |
| `--language LANG` | Filter code blocks by language (requires `--code`) |
| `--inline` | Include inline code snippets (requires `--code`) |
| `--frontmatter` | Extract YAML front matter |
| `--related` | Show related documents from front matter |
| `--related-depth N` | Traversal depth for `--related` (default: 1, 0=unlimited) |
| `--related-all` | Follow all related links (equivalent to `--related --related-depth 0`) |
| `--related-flat` | With `--related` or `--related-all`: output related docs as flat path list, for `xargs` (with `--format grep`: a `path:line:name:EXISTS` row for each) |
| `--related-limit N` | Max files to traverse for `--related` or `--related-all` (default: 100) |
| `--section NAME` | Extract section by heading name |

For directory queries with flags: `reveal markdown /path/ --where type=guide`

### Body Text Search (`--match`)

Search file body content (text after frontmatter) rather than frontmatter fields:

```bash
# Find docs mentioning "nginx" in the body
reveal markdown docs/ --match nginx

# AND — both terms must appear
reveal markdown docs/ --match nginx --match ssl

# Combine with frontmatter filter + limit
reveal markdown docs/ --where type=guide --match nginx --limit 10
```

- Case-insensitive substring match
- Repeated `--match` terms are AND'd (all must appear)
- Unicode lowercase matching is supported (for example, `CAFÉ` matches `café`).
  This does not normalize composed/decomposed accents or equate `Straße` with `STRASSE`.
- LF, CRLF and CR line endings share the body reader's `\n` view, including multiline queries.
- Files without frontmatter are also matched
- Combines with all frontmatter filters and result control (`--sort`, `--limit`, `--offset`)
- `--sort FIELD` reads a row field or the document's front matter and puts a file whose field is `null` or missing
  last, ascending or descending (`--sort=-status` lists the files with no status at the end, in path order); a list
  field sorts by its first element
- A field that holds numbers in some files and text in others sorts the numbers first and the text after them, in both
  directions, and a `sort_mixed` warning says so; a quoted number counts as a number there

A search exits `0` when complete (no matches included), `2` for an invalid path or option,
and `3` when a file or directory could not be read, a file's front matter does not parse or a requested output failed; the
matches found are still shown, with the paths named. Front matter that does not parse reads as no fields: `--where type=guide`
misses the file and `--where '!type'` lists it. Its `analysis_failed` warning names it, and `--view lint` says what is wrong. A file
with no front matter at all is no loss. Over MCP a partial answer keeps its
warnings, and a search where nothing could be read is a tool error.

JSON `analysis` counts the files found, the files read (a file that was read but did not
match counts as read), the files that failed and the directories that could not be listed,
before any filter or page. Each file is decoded once for body matching, frontmatter filters and
relevance scoring. See the [output contract](../development/OUTPUT_CONTRACT.md#declared-execution-policy)
for the exact counts and Python API behavior.

`--view aggregate --field FIELD` follows the same exit codes and carries the same `analysis`
counts. An unreadable file is never counted as matched or as missing the field; a readable file
with no frontmatter, or frontmatter that does not parse or is not a mapping, counts as missing it (the last two with a warning
and exit `3`). List values
count each item, duplicates included, so frequency totals can exceed the number of files.
When a file could not be read, the frequencies found are still shown, with the warning. A field no scanned document's
front matter has, in `--field` or in any `--where` term, carries the `unknown_filter_field` warning (a likely typo), exit `0`.

Backlinks, the link graph, lint and plain listings carry the same counts and exit codes. One
request selects one answer: two different selections (`--view links --backlinks a.md`) exit `2`
naming both. `--stdin` batches keep their own exit rules.

### Extra Frontmatter Columns (`--columns`, legacy `fields=`)

Add arbitrary frontmatter fields as inline columns in listing output:

```bash
# Show book and cohort for each matched primitive
reveal markdown primitives/ --where type=framework --columns book,cohort

# Output:
# Matched: 3 of 47 files
#
#   primitives/gsbs-kernel.md [framework] - The Kernel of Good Strategy book=good-strategy-bad-strategy cohort=strategy
#   primitives/kahneman-system2.md [framework] - System 2 Thinking book=thinking-fast-and-slow cohort=decision-making
```

- Fields missing from a file's frontmatter are silently omitted
- In JSON each row holds the fields its file has, and a top-level `columns` lists what `--columns` asked for,
  in that order (`["book", "cohort"]`); without `--columns` the key is absent
- List-valued fields are rendered as `field=v1,v2`
- Combines with all filters and result control

### Cross-File Link Graph (`--view links`, `--backlinks`)

A directory that cannot be listed is an `analysis_incomplete` warning in JSON, text and grep
output, and the answer exits `3`: the counts cover the documents and links reveal saw, and the
number of files it missed is unknown, so an empty backlink list then does not prove a rename is
safe. Such an answer is never cached, so the next run after access is restored answers in full. See the [output contract](../development/OUTPUT_CONTRACT.md#declared-execution-policy).

Two related but distinct queries over the tree's `[text](path)` link structure:

```bash
# Whole-tree bidirectional graph: forward links, backlinks, orphans
reveal markdown docs/ --view links

# Single doc: who links to it, before you rename/restructure it
reveal markdown docs/ --backlinks auth.md
```

- `--view links` builds and returns the full graph for every markdown file
  under the queried directory — use it to survey overall doc connectivity or
  find orphans: `orphans` lists every doc nothing links to, `isolated` the ones that also
  link nowhere (the text prints one count per word and a `Rules:` pointer to the definitions in JSON
  `meta.known_limits`). An entry doc such as the root `README.md` is an orphan by construction.
- `--backlinks DOC` returns just the one node you asked about — cheaper when
  you only need "who references this doc" as a pre-edit staleness check.
  Accepts either a path relative to the queried directory or a bare filename
  (resolved by basename if unambiguous; flagged as `ambiguous` with
  `candidates` listed otherwise). A doc that is not in the tree exits `2` naming it and the tree searched.
  `--limit N` caps the files listed each way; the headings keep the full counts.
- Both are a live regex parse of `[text](path)` link syntax — no persisted
  index, so results always reflect the current filesystem state.

### Ranked Body Search (`--match`, `--explain`)

`--match` results sort best-first by relevance, not file order:

```bash
# Multi-term AND search, ranked best-first
reveal markdown docs/ --match auth --match token

# Same, with a per-term score breakdown
reveal markdown docs/ --match auth --match token --explain
```

- `relevance_score` combines term frequency with a heading-proximity boost
  (a term appearing in a heading counts extra) — simpler than Beth's full
  phrase/authority ranking model, but enough to stop common terms from
  flooding results in file-listing order.
- `--explain` adds `relevance_explain` (`term_counts`, `heading_hits`) to each
  result so you can see why one doc outranked another. It needs `--match` (alone it exits `2`).
- The text answer points to this ranking rule with one `Rules:` line (JSON `meta.known_limits`).
- An explicit `--sort` still overrides ranking when you want plain
  alphabetical/recency order instead.

### Frontmatter Maintenance Queue (`--view lint`, `--lint-fields`)

A corpus-wide frontmatter health check, one list instead of one-file-at-a-time:

```bash
# Malformed YAML and files with no frontmatter at all
reveal markdown docs/ --view lint

# Same, also flagging files missing required fields
reveal markdown docs/ --view lint --lint-fields title,type
```

- Four issue types: `no_frontmatter` (file has none), `empty_frontmatter` (a `---` block
  with no fields, F002's finding), `malformed_yaml` (a block that fails to parse), and — only when `--lint-fields` is
  given — `missing_fields` (frontmatter parses fine but lacks a named field).
- A clean corpus reports zero issues rather than an empty ambiguous list.
- Mirrors the maintenance-queue shape of Beth's `quality frontmatter-lint`,
  scoped to what a live per-call scan can check (no fake-metric or
  oversized-frontmatter heuristics — those stay Beth-side).

## Notes

- **Accurate Parsing**: Tree-sitter ensures `#` in code fences aren't treated as headings
- **Link Validation**: Internal links checked against filesystem
- **Language Detection**: Uses code fence language tags (```python, ```bash, etc.)
- **Performance**: Efficient for large markdown files (progressive disclosure recommended)

## See Also

- **help://tricks** - Cool tricks and hidden features
- **reveal --help** - CLI reference
