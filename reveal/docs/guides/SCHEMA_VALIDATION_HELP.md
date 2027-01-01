---
title: Schema Validation for Markdown Front Matter
category: guide
help_topic: schema
help_description: "Schema validation for markdown front matter (v0.29.0+)"
help_category: feature_guides
---
# Schema Validation for Markdown Front Matter

**Purpose:** Validate markdown front matter against built-in or custom schemas
**Audience:** Documentation maintainers, content creators, CI/CD pipelines

---

## Overview

Reveal validates markdown YAML front matter using **schema-aware quality rules (F001-F005)** and the `--validate-schema` flag. This ensures documentation consistency, catches missing metadata, and enforces content standards across projects.

**Core Philosophy:** Progressive validation - check front matter exists → check it's not empty → verify required fields → validate types → run custom rules.

---

## Quick Start

```bash
# Validate session README
reveal README.md --validate-schema session

# Validate Hugo blog post or static page
reveal content/posts/article.md --validate-schema hugo

# Validate Jekyll post (GitHub Pages)
reveal _posts/2026-01-03-my-post.md --validate-schema jekyll

# Validate MkDocs documentation
reveal docs/api/reference.md --validate-schema mkdocs

# Validate Obsidian note
reveal vault/notes/project.md --validate-schema obsidian

# Use custom schema
reveal document.md --validate-schema /path/to/custom-schema.yaml

# JSON output for CI/CD
reveal README.md --validate-schema session --format json

# Select specific validation rules
reveal README.md --validate-schema session --select F003,F004
```

---

## Built-in Schemas

`reveal help://schema` fills this table from the schema files.

<!-- builtin-schemas -->

### Session Schema
**Target:** Session README files
**Required:**
- `session_id` - lowercase letters, digits and hyphens (`^[a-z0-9-]+$`, e.g. `cloudy-steam-0103`)
- `topics` - List of topics (minimum 1)

**Optional:** related_docs, tags, status, date, type, project, files_modified, files_created, commits

**Custom Validation:**
- Session ID format checking
- Topic count validation

**Example:**
```yaml
---
session_id: cloudy-steam-0103
date: 2026-01-03
badge: "Schema validation release prep"
topics: [reveal, schema-validation, release-management]
type: production-execution
---
```

### Hugo Schema
**Target:** Hugo static site content (blogs, documentation)
**Required:**
- `title` - Non-empty string

**Optional:** date, draft, tags, categories, description, author, slug, weight

**Custom Validation:**
- Title length checking
- Date format validation

**Example:**
```yaml
---
title: "Getting Started with Reveal"
date: 2026-01-03
draft: false
tags: [documentation, tutorial]
---
```

### Jekyll Schema
**Target:** Jekyll sites (GitHub Pages)
**Required:**
- `layout` - Best practice enforcement (page, post, default)

**Optional:** title, date, categories, tags, author, permalink, excerpt, published

**Custom Validation:**
- Layout non-empty
- Permalink format validation
- Date format checking
- Published boolean validation

**Example:**
```yaml
---
layout: post
title: "My Blog Post"
date: 2026-01-03
categories: [tech, programming]
tags: [python, cli]
---
```

### MkDocs Schema
**Target:** MkDocs documentation (Material theme support)
**Required:** _(none - all fields optional)_

**Optional:** title, description, template, icon, status, tags, hide, authors, date

**Material Theme Support:**
- `hide`: [navigation, toc, footer]
- `status`: new, deprecated, beta, experimental

**Custom Validation:**
- Hide options validation
- Status value checking
- Date format validation
- Tags minimum count

**Example:**
```yaml
---
title: API Reference
description: Complete API documentation
status: new
hide:
  - navigation
  - toc
tags: [api, reference]
---
```

### Obsidian Schema
**Target:** Obsidian knowledge base notes
**Required:** _(none - fully optional)_

**Optional:** tags, aliases, cssclass, publish, created, modified, rating, priority

**Custom Validation:**
- Tag count validation (if specified)
- Rating range (1-5)
- Priority range (1-5)

**Example:**
```yaml
---
tags: [project, planning]
aliases: [Project Plan, Strategic Plan]
rating: 5
priority: 1
created: 2026-01-03
---
```

---

## Validation Rules (F-Series)

### F001: Missing Front Matter
**Detects:** Markdown files with no YAML front matter block

**Severity:** Low

**Example:**
```
/path/to/file.md:1:1 ℹ️  F001 Markdown file missing front matter
  💡 Add YAML front matter at the start of the file:
---
title: Document Title
---
```

**How to fix:**
```markdown
---
session_id: my-session-0103
topics: [testing]
---

# Your Content
```

### F002: Empty Front Matter
**Detects:** Front matter block exists but contains no data

**Severity:** Low

**Example:**
```
/path/to/file.md:1:1 ℹ️  F002 Front matter is empty (no fields)
  💡 Add metadata fields to front matter (title, type, tags, etc.)
```

**How to fix:**
```markdown
---
title: "My Post"
date: 2026-01-03
---
```

### F003: Required Field Missing
**Detects:** Schema requires field but it's not present

**Severity:** Medium

**Example:**
```
/path/to/file.md:1:1 ⚠️  F003 Required field 'title' missing from front matter
  💡 Add 'title' to front matter
  📝 Schema: Hugo Static Site Schema
```

**How to fix:**
```markdown
---
# Add the missing required field
title: "My Blog Post"
date: 2026-01-03
---
```

### F004: Field Type Mismatch
**Detects:** Field has wrong data type (string vs list vs dict vs integer)

**Severity:** Medium

**Example:**
```
/path/to/file.md:1:1 ⚠️  F004 Field 'tags' has wrong type (expected list, got string)
  💡 Change 'tags' to list
  📝 Schema: Hugo Static Site Schema
```

**How to fix:**
```markdown
# Wrong:
tags: single-tag

# Correct:
tags: [single-tag, another-tag]
```

### F005: Custom Validation Failed
**Detects:** Custom schema rule violations (Python expressions)

**Severity:** Medium

**Example:**
```
bad.md:1:1 ⚠️  F005 session_id should be a valid identifier (lowercase letters, numbers, hyphens)
  💡 Fix value of 'session_id' field
  📝 Schema: Session/Workflow Schema | Check: re.match(r'^[a-z0-9-]+$', value)
```

**How to fix:**
```markdown
# Wrong:
session_id: my_session_01

# Correct:
session_id: cloudy-steam-0103
```

---

## Output Formats

### Text Format (Human-Readable)
Default output for terminal use:

```bash
reveal README.md --validate-schema session
```

**Output:**
```
README.md: Found 1 issue

README.md:1:1 ⚠️  F003 Required field 'session_id' missing from front matter
  💡 Add 'session_id' to front matter
  📝 Schema: Session/Workflow Schema
```

The path is printed as given on the command line.

### Validating paths from stdin

Pass one Markdown file path per line to `--stdin --validate-schema`. The schema is loaded once, and validation
continues after an invalid or unreadable input:

```bash
find docs -name "*.md" | reveal --stdin --validate-schema hugo --format json
```

JSON is one `schema_validation_batch` document with `schema`, per-file `results`
and a `summary` of `total`, `valid`, `invalid`, `errors`, `total_issues`, `severity_counts` and `exit_code`. Each result is the file
entry `reveal check` gives: `file`, `total`, `detections` and `severity_counts`. A valid
file has `total` 0; a file that was not validated in full also has `status`: `error` with the reason in
`detail`, or `warning` when a rule crashed (`rule_errors` names it) or the page did not parse cleanly.
`meta.warnings` names those files. Text reports the same per-file outcomes.

A line that is missing, a directory or not a Markdown file is passed over, as in `reveal check --stdin`: it has no
result, is not counted and does not change the exit code. An `input_skipped` warning names it, on stderr in text. When every
line is passed over nothing was validated, and the list exits 2.

Exit 0 means every validated file is valid, and exit 1 that a file is invalid. Exit 3 means a
file could not be validated in full, whatever the others came to: it could not be read, a rule crashed, or a rule
module did not load. A list that names no file or reads none, a line that is a URI or a command line, and an unknown schema
are usage errors (exit 2). `--ext` selects which input paths to validate. Any other option is judged
as for one file: `--select`, `--ignore` and `--format` are read, and one the report does not
read (`--links`, `--limit 5`) exits 2 before a path is read.

### JSON Format (CI/CD)
Structured output for automation:

```bash
reveal README.md --validate-schema session --format json
```

**Output:**
```json
{
  "contract_version": "1.1",
  "type": "check",
  "source": "README.md",
  "source_type": "file",
  "meta": {
    "warnings": [],
    "errors": []
  },
  "files": [
    {
      "file": "README.md",
      "total": 1,
      "detections": [
        {
          "line": 1,
          "column": 1,
          "rule_code": "F003",
          "message": "Required field 'session_id' missing from front matter",
          "severity": "medium",
          "suggestion": "Add 'session_id' to front matter",
          "context": "Schema: Session/Workflow Schema"
        }
      ],
      "severity_counts": {
        "low": 0,
        "medium": 1,
        "high": 0,
        "critical": 0
      }
    }
  ],
  "summary": {
    "files_checked": 1,
    "files_with_issues": 1,
    "files_errored": 0,
    "files_degraded": 0,
    "total_issues": 1,
    "severity_counts": {
      "low": 0,
      "medium": 1,
      "high": 0,
      "critical": 0
    },
    "low_count": 0,
    "fail_on": "findings",
    "gated_issues": 1,
    "exit_code": 1,
    "scan_disclosures": [],
    "scan_budgets": [],
    "items_truncated": false
  }
}
```

This is the shape of `reveal check FILE --format json`; a detection names its rule in `rule_code` (not `code`).

### Grep Format (Pipeable)
Minimal output for scripting:

```bash
reveal README.md --validate-schema session --format grep
```

**Output:**
```
README.md:1:1:F003:Required field 'session_id' missing from front matter
```

---

## CI/CD Integration

### Exit Codes
- **0** - All validation passed
- **1** - Validation failures detected
- **2** - Unknown schema, an option the report does not read, a named file that is missing or not Markdown, or a `--stdin` list that names no file, reads none of those it names or has a line that is a URI or a command line (usage errors)
- **3** - A file was not validated in full: a rule crashed, a rule module did not load, or the file could not be read. It outranks 1, as in `reveal check`

JSON says the same number in `summary.exit_code`, for one file and for a `--stdin` list.

### GitHub Actions Example

```yaml
name: Validate Documentation
on: [push, pull_request]

jobs:
  validate:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v3
      - name: Install reveal
        run: pip install reveal-cli
      - name: Validate session READMEs
        run: |
          for file in sessions/*/README.md; do
            reveal "$file" --validate-schema session || exit 1
          done
      - name: Validate blog posts
        run: |
          for file in content/posts/*.md; do
            reveal "$file" --validate-schema hugo || exit 1
          done
```

### Pre-commit Hook

```bash
#!/bin/bash
# .git/hooks/pre-commit

# Validate staged markdown files
for file in $(git diff --cached --name-only --diff-filter=ACM | grep '\.md$'); do
  if [[ $file == sessions/*/README.md ]]; then
    reveal "$file" --validate-schema session || exit 1
  elif [[ $file == content/posts/*.md ]]; then
    reveal "$file" --validate-schema hugo || exit 1
  fi
done
```

### GitLab CI Example

```yaml
validate-docs:
  stage: test
  script:
    - pip install reveal-cli
    - find docs -name "*.md" | reveal --stdin --validate-schema mkdocs
```

---

## Custom Schemas

### Creating a Custom Schema

Create a YAML file defining your schema:

**my-schema.yaml:**
```yaml
name: "My Custom Schema"
description: "Project documentation schema"

required_fields:
  - title
  - author

optional_fields:
  - date
  - version
  - tags

field_types:
  title: string
  author: string
  date: date
  version: string
  tags: list

validation_rules:
  - code: F005
    field: title
    check: "len(value) >= 10"
    message: "Title must be at least 10 characters"
  - code: F005
    field: author
    check: "len(value) > 0"
    message: "Author cannot be empty"
```

Each rule names one `field`; its `check` expression sees that field's value as `value`.
A rule for a field the document does not have is skipped. A rule without `field` and `check` (for
example `expression: "len(title) >= 10"`) makes the whole run an invalid request: one error
(`Schema '<name>': rule '<rule>' needs both 'field' and 'check' keys`) and exit 2, before any file
is read. An unknown schema name is rejected the same way, for one file and for `--stdin`.

### Using Custom Schema

```bash
reveal document.md --validate-schema /path/to/my-schema.yaml
```

### Custom Validation Expressions

**Available functions:**
- `len()` - Length of string/list
- `re.match(pattern, string)` - Regex matching (also `re.search`, `re.fullmatch`, `re.findall`, `re.sub`)
- `isinstance(value, type)` - Type checking
- `str()`, `int()`, `bool()`, `list()`, `dict()` - Type conversions
- `all()`, `any()` - List checks

**Examples:**
```yaml
validation_rules:
  # Check minimum length
  - code: F005
    field: title
    check: "len(value) >= 10"
    message: "Title too short"

  # Regex pattern matching
  - code: F005
    field: title
    check: "re.match(r'^[A-Z]', value)"
    message: "Title must start with capital letter"

  # List validation
  - code: F005
    field: tags
    check: "len(value) >= 1"
    message: "At least one tag required"

  # Range checking
  - code: F005
    field: priority
    check: "1 <= value <= 5"
    message: "Priority must be 1-5"
```

**What a check may hold:** one Python expression of at most 200 characters, made of `value`, the functions above,
literals, comparisons, `and`/`or`/`not`, arithmetic (not `**`), `x if y else z`, indexing and comprehensions, and the
usual string methods (`value.startswith('/')`), mapping methods (`value.get('name')`) and the parts of
a date (`value.year`, `.month`, `.day`, `.weekday()`; not the time). Anything else, another function (`sorted`, `min`),
name or attribute included, is refused before a file is read (exit 2, naming what it used). A check therefore cannot
read files, use the network or run commands. It can still be slow or use much memory: a regular expression or a text
format is the schema author's own, so read a schema you did not write before you use it.

---

## Common Workflows

### Batch Validation

```bash
# Validate all session READMEs (exits 1 if any file is invalid)
find sessions -name "README.md" | reveal --stdin --validate-schema session

# Validate all blog posts
find content/posts -name "*.md" | reveal --stdin --validate-schema hugo

# Count invalid files
find docs -name "*.md" | reveal --stdin --validate-schema mkdocs --format json | \
  jq '.summary.invalid'
```

`find ... -exec reveal {} ... \;` ignores each call's exit status (find exits 0), so it
cannot fail a CI job; pipe the paths into `reveal --stdin` instead.

### Selective Rule Checking

```bash
# Only check required fields
reveal README.md --validate-schema session --select F003

# Check types and custom rules only
reveal post.md --validate-schema hugo --select F004,F005

# Skip empty front matter check
reveal note.md --validate-schema obsidian --ignore F002
```

### Format Conversion Pipeline

```bash
# Find all issues, output as JSON, filter with jq
reveal README.md --validate-schema session --format json | \
  jq '.files[].detections[] | select(.severity == "medium")'

# Count issues by rule code
reveal README.md --validate-schema session --format json | \
  jq '.files[0].detections | group_by(.rule_code) | map({code: .[0].rule_code, count: length})'
```

---

## Troubleshooting

### Schema Not Found

**Error:**
```
Error: Schema 'myschema' not found
```

**Solutions:**
1. Check spelling (case-sensitive)
2. Use full path for custom schemas: `/path/to/schema.yaml`
3. Verify schema file exists and is readable
4. List available built-in schemas: `session`, `hugo`, `jekyll`, `mkdocs`, `obsidian`

### Invalid YAML Syntax

**Error:**
```
doc.md:4:1 ❌ F001 Failed to parse front matter YAML: expected ',' or ']', but got ':'
  💡 Quote a value that holds a colon, and close every bracket
```

Reported as F001 (high) at the line of the fault, whatever `--select` says; `--ignore F001` silences it. A page that
starts with a `---` rule and then text that is not YAML (no `key:` line first) is reported as missing front matter.

**Solutions:**
1. Check YAML syntax (use YAML linter)
2. Ensure proper indentation (spaces, not tabs)
3. Quote strings with special characters
4. Verify closing `---` delimiter exists

### Custom Validation Fails

**Error:**
```
F005 <the rule's message>
  💡 Fix value of '<field>' field
  📝 Schema: <schema name> | Check: <check expression>
```

**Solutions:**
1. Check expression syntax in schema YAML (`check:`, reading the field as `value`)
2. Verify the rule's `field` matches the front matter key exactly (case-sensitive)
3. Ensure expression returns boolean (true/false)
4. Test expression with simple values first

### No Issues Detected But Expected

**Possible causes:**
1. Wrong schema selected (hugo vs jekyll vs mkdocs)
2. Front matter missing entirely (F001 should catch this)
3. Schema has no required fields (mkdocs, obsidian)
4. Rule ignored with `--ignore F003`

**Debug:**
```bash
# Check which F-rules exist
reveal help://rules | grep F00
```

---

## Performance

- **Zero impact** when `--validate-schema` not used
- **Millisecond validation** for F001-F005 rules
- **Schema caching** after first load
- **No additional dependencies** (uses core PyYAML)

---

## See Also

- **F-series rules:** `reveal help://rules/F001` through `reveal help://rules/F005`
- **Configuration:** `reveal help://configuration` for `.reveal.yaml` setup
- **Anti-patterns:** `reveal help://anti-patterns` for common mistakes

---

## Version History

- **v0.29.0** - Initial release (Jan 2026)
  - 5 built-in schemas (session, hugo, jekyll, mkdocs, obsidian)
  - F001-F005 validation rules
  - Custom schema support
  - CI/CD integration (exit codes, JSON output)

## CLI Flags

| Flag | Description |
|------|-------------|
| `--validate-schema SCHEMA` | Validate front matter against named or custom schema (e.g., `session`, `hugo`, `/path/schema.yaml`) |

```bash
reveal README.md --validate-schema session         # Validate against session schema
reveal README.md --validate-schema hugo         # Validate against hugo schema
find . -name README.md | reveal --stdin --validate-schema session   # Batch: one call, exits 1 if any file is invalid
reveal help://schema                           # Show available built-in schemas (no path)
```

## See Also

- [CONFIGURATION_GUIDE.md](CONFIGURATION_GUIDE.md) - Project-wide configuration options
- [MARKDOWN_GUIDE.md](../adapters/MARKDOWN_GUIDE.md) - Markdown analysis and front matter reference
