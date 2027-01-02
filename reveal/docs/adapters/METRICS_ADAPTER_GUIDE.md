---
title: Metrics Adapter Guide
category: guide
---
# Metrics Adapter Guide

**Created**: 2025-02-14
**Command**: `reveal metrics PATH` (`--view provenance` tags every file with how it was classified, see [Provenance view](#provenance-view))
**Purpose**: Codebase metrics, quality analysis, file hotspot detection, and provenance

---

## Table of Contents

1. [Overview](#overview)
2. [Quick Start](#quick-start)
3. [Core Concepts](#core-concepts)
4. [Query Parameters Reference](#query-parameters-reference)
5. [Unified Query Syntax](#unified-query-syntax)
6. [Result Control](#result-control)
7. [Output Types](#output-types)
8. [Quality Scoring System](#quality-scoring-system)
9. [Hotspot Detection](#hotspot-detection)
10. [Workflows](#workflows)
11. [Integration Examples](#integration-examples)
12. [Performance & Best Practices](#performance--best-practices)
13. [Configuration](#configuration)
14. [Limitations](#limitations)
15. [Troubleshooting](#troubleshooting)
16. [Tips & Tricks](#tips--tricks)
17. [Related Documentation](#related-documentation)
18. [FAQ](#faq)
19. [Version History](#version-history)

---

## Overview

`reveal metrics` analyzes codebase metrics to help you:

- **Understand codebase size and structure** (lines, functions, classes, complexity)
- **Identify quality hotspots** (files needing refactoring attention)
- **Track technical debt** (long functions, high complexity, deep nesting)
- **Assess architecture health** (compare subsystem metrics)
- **Enforce quality gates** (CI/CD integration with thresholds)
- **Guide refactoring priorities** (data-driven improvement targeting)

### Key Features

- ✅ **Aggregate metrics** - Total lines, functions, classes, complexity across codebases
- ✅ **Quality scoring** - 0-100 score based on complexity, function length, nesting depth
- ✅ **Hotspot identification** - Top 10 worst files automatically ranked by severity
- ✅ **Advanced filtering** - Unified query syntax with operators (`>`, `<`, `!=`, `..`)
- ✅ **Result control** - Sort, limit, offset for pagination and ordering
- ✅ **Multi-language support** - Python, JavaScript, Go, Rust, Java, C++, C#, Ruby, PHP
- ✅ **Configurable thresholds** - Customize quality scoring via `.reveal/stats-quality.yaml`
- ✅ **CI/CD friendly** - JSON output for automated quality gates

### When to Use

**Use `reveal metrics` when you need to**:
- Find refactoring candidates (high complexity, long functions)
- Track codebase growth and technical debt over time
- Compare architecture subsystems (identify imbalanced modules)
- Enforce quality standards in CI/CD pipelines
- Guide code review priorities (focus on highest-risk files)
- Understand unfamiliar codebases quickly (top-level metrics)

**Don't use `reveal metrics` when**:
- You need code structure (use `reveal ast` instead)
- You need specific function implementations (use `reveal file.py func` instead)
- You need import analysis (use `reveal imports` instead)
- You need runtime performance data (use profiling tools instead)

---

## Quick Start

### Example 1: Directory Overview

Get aggregate metrics for a directory:

```bash
reveal metrics ./src
```

**Output**:
```
Codebase Statistics: ./src

Files:      42
Lines:      8,543 (6,234 code)
Functions:  187
Classes:    34
Complexity: 4.20 (avg)
Quality:    78.5/100

Issue count (local_check_issues): file-local rules only -- 37 rules, set b10cb2ea; cross-file rules run under reveal check
```

Text output is the aggregate only. Per-file detail (comments, empty lines, max/min complexity, the long and deeply nested function names) is in `--format=json` under `files[]`.

### Example 2: Identify Hotspots

Find top 10 files needing attention (the retired `reveal hotspots` subcommand answered this from the
same ranking):

```bash
reveal metrics ./src --view hotspots
reveal metrics ./src --view hotspots --fail-on findings   # exit 1 on a finding (see Findings gate)
```

**Output**:
```
Top Hotspots (2):

1. core.py
   Quality: 45.2/100 | Score: 23.5
   Issues: Quality: 45.2/100, 3 function(s) >100 lines, 2 function(s) depth >4

2. legacy/parser.py
   Quality: 52.1/100 | Score: 11.4
   Issues: Quality: 52.1/100, 1 function(s) >100 lines, Touched 51 times in scope
```

File paths are relative to the path you scanned (`./src`).

### Example 3: File-Level Statistics

Analyze a specific file:

```bash
reveal metrics ./src/app.py
```

**Output**:
```
Codebase Statistics: src/app.py

Files:      1
Lines:      342 (289 code)
Functions:  12
Classes:    3
Complexity: 5.20 (avg)
Quality:    82.5/100
```

A file target prints the same block with `Files: 1`. The comment/empty split, max/min complexity and long-function names are in `--format=json` under `files[0]`.

### Example 4: Filter by Complexity

Find files with high complexity:

```bash
reveal metrics ./src --where 'complexity>10'
```

### Example 5: Filter with Range

Find medium-sized files (50-200 lines):

```bash
reveal metrics ./src --where lines=50..200
```

### Example 6: Sort by Complexity

Get top 10 most complex files:

```bash
reveal metrics ./src --sort=-complexity --limit 10
```

### Example 7: Combine Filters

Find large, complex files:

```bash
reveal metrics ./src --where 'lines>100' --where 'complexity>10' --sort=-complexity --limit 5
```

### Example 8: CI/CD Integration

Export as JSON for quality gates:

```bash
reveal metrics ./src --format=json > stats.json
jq '.summary.avg_complexity' stats.json
```

---

## Core Concepts

### 1. Aggregate vs File Statistics

**Aggregate (Directory)**:
- Analyzes all supported files recursively
- Returns summary metrics (totals, averages)
- Includes optional hotspot analysis
- Best for: Codebase overview, architecture assessment

**File-Level**:
- Analyzes single file in detail
- Returns per-file metrics (lines, complexity, quality)
- Includes issue details (long functions, deep nesting)
- Best for: Detailed investigation, targeted improvements

### 2. Supported File Types

The metrics adapter analyzes:
- **Python** (.py)
- **JavaScript/TypeScript** (.js, .ts, .jsx, .tsx)
- **Go** (.go)
- **Rust** (.rs)
- **Java** (.java)
- **C/C++** (.c, .cpp, .h, .hpp)
- **C#** (.cs)
- **Ruby** (.rb)
- **PHP** (.php)

Uses AST parsing for accurate analysis (not regex-based line counting).

### 3. Quality Scoring

Quality score (0-100, higher is better) based on:
- **Cyclomatic complexity** - Decision point count (if/for/while/except/and/or)
- **Function length** - Long functions (>100 lines) are harder to understand
- **Deep nesting** - Functions with >4 nesting levels
- **Ratios** - Proportion of problematic functions in file
- **File-local check rule detections** - issues from the rules that read only the file, by severity; cross-file rules are left to `reveal check` ([what the issue count counts](#what-the-issue-count-counts))

Default penalties:
- High complexity (>10): -3 points per unit (max -30)
- Long functions (>50 avg): -0.5 points per line (max -20)
- Many long functions: -50 points per ratio (max -25)
- Deep nesting: -50 points per ratio (max -25)
- File-local check issues: CRITICAL=10 pts, HIGH=5 pts, MEDIUM=2 pts, LOW=0.5 pts (to -40, then slowing toward -60)

**Configurable** via `.reveal/stats-quality.yaml` (see [Configuration](#configuration)).

### 4. Metrics Explained

**Lines**:
- `total` - All lines including empty
- `code` - Lines with actual code (excluding comments/empty)
- `comments` - Lines starting with `#`, `//`, `/*`, `*`
- `empty` - Blank lines

**Elements**:
- `functions` - Function/method definitions
- `classes` - Class definitions
- `imports` - Import statements

**Complexity**:
- `average` - Mean cyclomatic complexity across all functions; one recovered from a parse error was not measured and is not counted
- `max` - Highest complexity function in file
- `min` - Lowest complexity function in file

**Quality**:
- `score` - Overall quality score (0-100)
- `long_functions_count` - Count of functions >100 lines
- `deep_nesting_count` - Count of functions that nest deeper than 4; `issues` lists them
- `avg_function_length` - Average lines per function

---

## Query Parameters Reference

### Parameters

| URI key (retired) | Flag | Type | Description | Example |
|-----------|------|------|-------------|---------|
| `view` | `--view` | `hotspots`, `provenance` | `hotspots`: the ranked hotspot files are the rows (no `files` list), capped by `limit` (default 10, `0` = all) and paged by `offset`, with the `--fail-on findings` verdict. `provenance`: every file's provenance tag (see [Provenance view](#provenance-view)). Omitted: per-file metrics | `reveal metrics src --view hotspots --limit 25` |
| `where` | `--where` (repeatable) | `FIELD OP VALUE` | Keep the files whose field matches; repeat to AND. The `metrics://` URI is retired and exits 2 naming `--where`. See [Unified Query Syntax](#unified-query-syntax) | `reveal metrics src --where 'avg_complexity>=5'` |
| `code-only` | `--code-only` | boolean | Leave data/config files out of the walk; `code_only` is its alias | `reveal metrics src --code-only` |
| `churn` | `--churn on\|off` | switch | Fold commit-touch counts into the hotspot score (default: on; outside a git repository it counts no churn, and a `churn_unavailable` warning says when the history could not be read) | `reveal metrics src --view hotspots --churn off` |
| `merges` | `--merges on\|off` | switch | Count merge commits in the churn tally (default on). A file's count is `git log --full-history -- FILE`'s, and with `off` `git log --no-merges -- FILE`'s | `reveal metrics src --view hotspots --merges off` |
| `since` | `--since DATE` | `today`, a period (`YYYY`, `YYYY-MM`, `YYYY-MM-DD`) or a time | Bound the churn walk to commits on/after this date, from its start (`2026` is 1 January; default: full history); any other value exits 2 | `reveal metrics src --view hotspots --since 2026-01-01` |
| `tests` | `--tests include\|exclude` | `include` (default), `exclude` | In the hotspot ranking: leave test/support files selected by conventional names plus the selected project's `test_layout.additional_paths` out of the ranking. Only the ranking is narrowed; totals still count them. A request that names it adds `test_scope` (`rule`, policy basis/anchor/source, current declaration when present, `tests`, `files_excluded`). The default (and the retired `reveal hotspots`) ranks test files. Ordinary overview does not request this ranking. | `reveal metrics src --view hotspots --tests exclude` |
| `detail` | `--detail` | `normal` (default), `summary` | `summary` omits the per-file `files` array: the aggregate summary only (the walk still runs). Use on large repos. There is no fuller level: `detail=full` exits 2 | `reveal metrics src --detail summary` |
| `sort`, `limit`, `offset` | `--sort=FIELD`, `--limit N`, `--offset N` | | Order and page the rows (`--sort=-lines` for descending); text prints 100 rows unless `limit` or `--all` is given, JSON every row; in `view=hotspots`, `limit`/`offset` page the ranking and `sort` exits 2 | `reveal metrics src --sort=-lines --limit 10` |
| `exclude`, `respect_gitignore` | `--exclude`, `--respect-gitignore off` | | The walk's scope | `reveal metrics src --exclude vendor` |

Each control is read by the answers it applies to, and any other answer exits 2 naming the controls it reads:
`top`, `churn`, `merges`, `since` and `tests` by the hotspot rankings (`view=hotspots`, legacy `hotspots=true`);
`sort` and `detail` by the per-file rows (the default view, and legacy `hotspots=true` beside its ranking);
`code-only` by a directory (a file is not walked); `limit` and `offset` by a directory and by
`view=hotspots`; `view=provenance` reads `limit` and the walk's controls. `exclude` is the walk control of every walking
noun: every answer's walk applies it (provenance's too), and a file target needs no pruning, so `--exclude` answers there with no note. Where the files have no git
history, a ranking leaves `since` and `merges` unread and says so in one `control_unread_by_data` warning, exit 0;
given with `churn off` (or `--no-churn`) they conflict with the request and exit 2 naming both.
`match`, `kind`, `depth` and `until` are not metrics controls: they exit 2 naming `where` and the supported
controls.

`reveal metrics PATH` is the one spelling: the retired `metrics://PATH` exits 2 naming the subcommand.

### Replaced spellings

Each exits 2 naming its replacement (since 1.0):

| Replaced | Use |
|----------|-----|
| `?hotspots=true` (`--hotspots`) | `--view hotspots`. The legacy request keeps its shape: per-file rows plus the ranking, `top` capping the ranking (default 10, `0` = all) and `limit`/`offset` paging the files |
| `?top=N` (`--top N`) | `--limit N` in `--view hotspots` |
| `?min_lines=N`, `?max_lines=N`, `?min_functions=N` | `--where 'lines>=N'`, `--where 'lines<=N'`, `--where 'functions>=N'` |
| `?min_complexity=N`, `?max_complexity=N` | `--where 'avg_complexity>=N'`, `--where 'avg_complexity<=N'` (the file average, not `max_complexity`, the most complex function) |
| `--no-churn` (`?no_churn`) | `--churn off` |
| `?no_merges` (`--no-merges`) | `--merges off` |
| `?summary_only=true` (`--summary-only`) | `--detail summary` |

Giving a replaced spelling and its replacement with different values exits 2 (`--view hotspots --top 2 --limit 3`,
`--merges on --no-merges`, `--detail normal --summary-only`, `?hotspots=false --hotspots`); equal values
are accepted once.

Exit codes: 0 when every file was counted, 1 with `--view hotspots --fail-on findings` when
`summary.has_findings` is true (see [Findings gate](#findings-gate)), 2 for a rejected request (an unknown
`view`, a negative `limit`, an invalid `since`, a missing path, `--fail-on findings` without the hotspot
ranking), 3 when files were lost or not analyzed (an `analysis_failed`, `parse_recovered`,
`check_rules_failed` or unreadable-directory warning in `meta.warnings`). A file the parser read only
through error recovery is `parse_recovered`, as on every noun; one its analyzer could not read at all
(a notebook that is not JSON) is `analysis_failed` with the analyzer's cause.

A `.py` file Python's parser rejects carries `parse_error` on its row (`invalid syntax (line 4)`): the
check rules that read it with Python skipped it, so its `local_check_issues` is a lower bound. The same
text is the `reason` of its `parse_recovered` entry in `failures`. A file tree-sitter still reads
(`a := 1`) carries only the row field and does not change the exit code.

### Unified Query Syntax (Recommended)

See [Unified Query Syntax](#unified-query-syntax) section for full details.

---

## Unified Query Syntax

The metrics adapter supports **unified query operators** for flexible filtering. They are `where`'s
terms: `reveal metrics ./src --where 'lines>100' --where 'avg_complexity>10'` keeps the files that pass both. The
retired `metrics://` URI (`metrics://./src?where=lines>100`) exits 2 naming that flag form.

### Operators

| Operator | Meaning | Example | Description |
|----------|---------|---------|-------------|
| `>` | Greater than | `lines>100` | Files with more than 100 lines |
| `<` | Less than | `complexity<5` | Files with complexity below 5 |
| `>=` | Greater or equal | `functions>=10` | Files with 10+ functions |
| `<=` | Less or equal | `complexity<=15` | Files with complexity ≤15 |
| `==` | Equals | `classes==0` | Files with no classes |
| `!=` | Not equals | `functions!=0` | Files with at least one function |
| `~=` | Regex match | `file~=test` | Files matching "test" pattern |
| `..` | Range | `lines=50..200` | Files with 50-200 lines |

### Filterable Fields

| Field | Maps To | Example |
|-------|---------|---------|
| `lines` | `lines.total` | `lines>100` |
| `code_lines` | `lines.code` | `code_lines>80` |
| `comment_lines` | `lines.comments` | `comment_lines>20` |
| `avg_complexity` | `complexity.average` (the file average) | `avg_complexity>10` |
| `complexity` | alias of `avg_complexity` | `complexity>10` |
| `max_complexity` | `complexity.max` | `max_complexity>20` |
| `functions` | `elements.functions` | `functions>=5` |
| `classes` | `elements.classes` | `classes!=0` |
| `quality` | `quality.score` | `quality<70` |

A dotted path into a file's record (`lines.total`, `quality.avg_function_length`) filters too. A filter
on a field that is not in this list or under one of those record sections (`--where 'complxity>5'`,
`--where 'complxity=5..15'`) is an invalid request: exit 2, naming the supported controls and
fields. Earlier versions answered with an `unknown_filter_field` warning and exit 0.

A single file is filtered the same way: `reveal metrics src/app.py --where 'lines>99999'` answers 0 files (the
file does not pass), and `reveal metrics src/app.py --where 'complxity>5'` exits 2. Earlier versions returned the
file whatever the filters said.

### Combining Filters

Use `&` to combine multiple filters:

```bash
# Large files with high complexity
reveal metrics ./src --where 'lines>100' --where 'complexity>10'

# Medium-sized files with good quality
reveal metrics ./src --where lines=50..200 --where 'quality>=80'

# Files with functions but no classes
reveal metrics ./src --where 'functions!=0' --where classes==0

# Complex files, sorted by complexity
reveal metrics ./src --where 'complexity>10' --sort=-complexity --limit 10
```

### Examples

**Find refactoring targets**:
```bash
reveal metrics ./src --where 'complexity>15' --where 'quality<60'
```

**Exclude small files**:
```bash
reveal metrics ./src --where 'lines>50'
```

**Find test files with complexity**:
```bash
reveal metrics ./src --where 'file~=test' --where 'complexity>5'
```

**Files in specific range**:
```bash
reveal metrics ./src --where lines=100..500 --where complexity=5..15
```

---

## Result Control

Control result ordering, limiting, and pagination:

### Parameters

| Parameter | Description | Example |
|-----------|-------------|---------|
| `sort` | Sort by field (ascending) | `sort=complexity` |
| `sort=-field` | Sort descending (prefix `-`) | `sort=-lines` |
| `limit` | Limit number of results | `limit=10` |
| `offset` | Skip first N results | `offset=5` |

A file with no value for the sort field sorts last in either direction, in scan order; it is
not sorted as a zero. A field whose values do not compare (`sort=elements` reads an object per
file) leaves the files in scan order and says so: a `sort_failed` entry in `meta.warnings`, and
in text output `⚠ Not sorted by 'elements': ...` after the summary. Sort on a number inside it
instead (`sort=functions`, `sort=elements.imports`).

### Sortable Fields

Same as filterable fields:
- `lines`, `code_lines`, `comment_lines`
- `complexity`, `max_complexity`
- `functions`, `classes`
- `quality`

### Examples

**Top 10 largest files**:
```bash
reveal metrics ./src --sort=-lines --limit 10
```

**Top 10 most complex files**:
```bash
reveal metrics ./src --sort=-complexity --limit 10
```

**Pagination (results 11-20)**:
```bash
reveal metrics ./src --sort=-lines --limit 10 --offset 10
```

**Lowest quality files**:
```bash
reveal metrics ./src --sort quality --limit 10
```

**Complex files, paginated**:
```bash
# Page 1 (results 1-10)
reveal metrics ./src --where 'complexity>10' --sort=-complexity --limit 10

# Page 2 (results 11-20)
reveal metrics ./src --where 'complexity>10' --sort=-complexity --limit 10 --offset 10
```

### Truncation Metadata

When results are limited, output includes (text output ends with the same message,
`⚠ Truncated files: showing 10 of 42 — ...`):
```json
{
  "meta": {
    "warnings": [{
      "type": "truncated",
      "field": "files",
      "shown": 10,
      "total": 42,
      "cause": "limit",
      "message": "files: showing 10 of 42 — raise --limit N or page with --offset N"
    }]
  },
  "displayed_results": 10,
  "total_matches": 42
}
```

The summary aggregates all successfully analyzed files kept by the filters, before
`limit` or `offset`. `detail=summary` omits rows without changing those aggregates.
The directory result's `population` names `filtered_analyzed_files` as the summary basis
and distinguishes `analyzed_files`, `filtered_files` and `displayed_files`; `displayed_files`
is the rows shown, after `--max-items` or `--head/--tail/--range` too. The failure
and exclusion warnings say which files the scan could not analyze.

---

## Output Types

### 1. metrics_summary (Directory Analysis)

**When**: Analyzing a directory (most common use case)

**Structure**:
```json
{
  "contract_version": "1.1",
  "type": "metrics_summary",
  "source": "./src",
  "source_type": "directory",
  "summary": {
    "total_files": 42,
    "total_lines": 8543,
    "total_code_lines": 6234,
    "total_functions": 187,
    "total_classes": 34,
    "avg_complexity": 4.2,  // null when no function was analyzed
    "avg_quality_score": 78.5,  // null when no file was analyzed (text: n/a)
    "excluded": 0,
    "excluded_by_extension": {},
    "has_findings": false,  // Only with the hotspot ranking (view=hotspots): see Findings gate
    "findings_rule": "a file below quality 70 or a function above complexity 20, over every analysed file before filters and cuts"
  },
  "files": [
    {
      "file": "app.py",
      "lines": { "total": 342, "code": 289, "comments": 28, "empty": 25 },
      "elements": { "functions": 12, "classes": 3, "imports": 8 },
      "complexity": { "average": 5.2, "max": 12, "min": 1 },
      "quality": {
        "score": 82.5,
        "long_functions_count": 1,
        "deep_nesting_count": 1,
        "avg_function_length": 24.1,
        "local_check_issues": 11
      },
      "issues": {
        "long_functions": [
          { "name": "process_data", "lines": 120, "line_start": 45 }
        ],
        "deep_nesting": [
          { "name": "parse_rows", "nesting_depth": 5, "line_start": 210 }
        ]
      }
    }
  ],
  "hotspots": [  // Only with the hotspot ranking (view=hotspots, which then has no files list)
    {
      "file": "core.py",
      "hotspot_score": 8.4,
      "quality_score": 85.0,
      "long_functions_count": 1,
      "deep_nesting_count": 0,
      "details": {
        "lines": 713,
        "functions": 23,
        "complexity": 4.87,
        "commit_count": 52
      },
      "provenance": "first_party"  // path-only tag under the scan root: "test", "vendor", "minified" or "first_party"
    }
  ],
  "meta": {
    "warnings": [],
    "issue_count": { "rule": "file-local rules only", "field": "local_check_issues", "rule_count": 36, "rule_set_id": "..." }
  }
}
```

`file` paths are relative to the path you passed (`./src`), so the row for `./src/app.py` is `app.py`. `displayed_results` and `total_matches` appear when a limit or offset cut the list; the truncation warning then carries `"exact": true` when the total is known.

### 2. metrics_file (Single File Analysis)

**When**: Analyzing a specific file (path points to a file)

**Structure**: Same envelope as `metrics_summary`: `summary` for the one file and a one-element `files` array. The file's numbers are under `files[0]` (for example `.files[0].quality.score`), not at the top level.

**Example**:
```bash
reveal metrics ./src/app.py --format=json
```

---

## Quality Scoring System

### How Quality Score is Calculated

Starting score: **100 points**

**Penalty 1: High Complexity**
- If `avg_complexity > 10` (configurable):
  - Penalty: `(avg_complexity - 10) × 3` (max -30 points)
  - Example: Complexity 15 → `(15-10)×3 = -15 points`

**Penalty 2: Long Functions**
- If `avg_function_length > 50` lines (configurable):
  - Penalty: `(avg_function_length - 50) / 2` (max -20 points)
  - Example: Avg 70 lines → `(70-50)/2 = -10 points`

**Penalty 3: Many Long Functions**
- If file has functions >100 lines:
  - Ratio: `long_function_count / total_functions`
  - Penalty: `ratio × 50` (max -25 points)
  - Example: 3/10 functions are long → `0.3×50 = -15 points`

**Penalty 4: Deep Nesting**
- If file has functions with depth >4:
  - Ratio: `deep_nesting_count / total_functions`
  - Penalty: `ratio × 50` (max -25 points)
  - Example: 2/10 functions deeply nested → `0.2×50 = -10 points`

**Penalty 5: File-Local Check Rule Detections**
- Runs the file-local `reveal check` rules against the file (reusing already-parsed structure — no re-parsing cost); see [What the issue count counts](#what-the-issue-count-counts)
- Penalty per issue: CRITICAL=10 pts, HIGH=5 pts, MEDIUM=2 pts, LOW=0.5 pts
- Counted in full up to 40 points; past that it rises ever more slowly, toward 60, so files with many findings still rank apart
- Example: 2 HIGH + 5 MEDIUM issues → `2×5 + 5×2 = 20 points`
- Issue count exposed as `quality.local_check_issues` in file output (formerly `quality.check_issues`)
- Configurable via the `local_check_issues` section in `.reveal/stats-quality.yaml` (the old `check_issues` section is still read and reported as a `deprecated_config_key` warning)

**Final score**: `max(0, 100 - total_penalties)`

### What the issue count counts

`quality.local_check_issues` is the number of findings from the **file-local** check rules
only: rules that declare `RuleScope.FILE` because they answer from the file's own content
(bare `except`, complexity, line length, unused imports, security patterns, ...). Rules that
read other files, a project-wide index or the network (import cycles `I002`, duplicate
literals `D005`, orphan modules `M102`, `TypedDict` index `T006`, dependency reconciliation
`I007`, link and nginx include checks, ...) run under `reveal check`, not here. One definition
serves `reveal metrics` and `--view hotspots`, so both use the same file count and score.

The result says so. `meta.issue_count` holds the counting rule (`file-local rules only`), the
field, the rule count, a stable `rule_set_id` (the first 8 hex digits of a SHA-256 over the
sorted codes) and the codes. They are the file-local rules the config of the path runs: one that `rules.disable` or a
`rules.select` leaves out is not listed, and one off by default is once the config turns it on, so two counts with the
same id compare. For a directory, an override or a nested config that changes the rules of some files is not shown there.
`undeclared` lists any plugin rule that declares no scope (it is
not counted; set `scope = RuleScope.FILE` on it, see the
[rule authoring guide](../development/RULE_AUTHORING_GUIDE.md)). Text output ends with
`Issue count (local_check_issues): file-local rules only -- N rules, set <id>; ...`.

Why: a cross-file rule answers differently when a scan cap trips, a sibling file changes or
the project root is mis-detected, so counting it gave one file two scores. Its scan-cap and
discovery-loss notes (`analysis_incomplete` with a `rule`) therefore do not mark the scores, and they do
not fail `metrics` with exit 3 — `check` still discloses them for the rules it
runs. A rule that crashes is unchanged: `check_rules_failed` marks the file's count as a
lower bound and `metrics` exits 3. Directory enumeration loss
(`analysis_incomplete`, `unit: directories`) is unchanged too.

**Historical score measurement.** Where no cross-file rule detected,
the celery package's Stats scores were unchanged apart from the renamed field and
new `meta.issue_count`; Go `pkg/kubelet` was unchanged. Scores only rise. Rust `crates` (659
files): 160 files change score (142 `.rs`, 17 `Cargo.toml`, 1 `.md`), the files under 70
fall from 171 to 144 (27 cross up, none cross down), the average rises from 80.9 to 82.6,
mostly because `I002` reported the module tree as import cycles. TypeScript
`src/vs/platform`: 18 files change, 5 Markdown files cross 70 upward. The old
`quality.check_issues` is gone; a filter or `--sort` on it exits 2 and names the new field, as one on
`quality.long_functions` or `quality.deep_nesting` does (now `..._count`).

A file-local rule that cannot run differs from a cap: it stays in `check_rules_failed`. Score
formulas and measurements remain available either way. File, directory and element text views
display the warning footer once; JSON keeps every diagnostic.

### Quality Score Interpretation

| Score | Interpretation | Typical Issues |
|-------|----------------|----------------|
| 90-100 | Excellent | Well-structured, simple, maintainable |
| 80-89 | Good | Minor complexity, generally clean |
| 70-79 | Fair | Some technical debt, could improve |
| 60-69 | Poor | Refactoring recommended |
| 50-59 | Bad | Significant issues, high priority |
| 0-49 | Critical | Urgent refactoring needed |

### Example Calculation

**File**: `src/legacy.py`
- Avg complexity: 15
- Avg function length: 80 lines
- Long functions: 4 out of 10 (40%)
- Deep nesting: 2 out of 10 (20%)

**Calculation**:
```
Start: 100
- Complexity penalty: (15-10)×3 = -15
- Length penalty: (80-50)/2 = -15
- Long function penalty: 0.4×50 = -20
- Deep nesting penalty: 0.2×50 = -10
- File-local check issues penalty: 0 check issues assumed → 0
────────────────────────────────────
Final score: 100-15-15-20-10-0 = 40
```

**Result**: Quality score = **40/100** (Critical - urgent refactoring needed)

---

## Hotspot Detection

### What are Hotspots?

**Hotspots** are files with quality issues that need attention. The adapter automatically ranks files by severity using a **hotspot score**.

### Hotspot Score Calculation

Starting hotspot score: **0**

**Factor 1: Low Quality Score**
- If `quality_score < 70`:
  - Add: `(70 - quality_score) / 10`
  - Example: Quality 45 → `(70-45)/10 = 2.5 points`

**Factor 2: High Complexity**
- If `avg_complexity > 10`:
  - Add: `avg_complexity - 10`
  - Example: Complexity 15 → `15-10 = 5 points`

**Factor 3: Long Functions**
- For each long function (>100 lines):
  - Add: `5 points per function`
  - Example: 3 long functions → `3×5 = 15 points`

**Factor 4: Deep Nesting**
- For each deeply nested function (depth >4):
  - Add: `3 points per function`
  - Example: 2 deeply nested → `2×3 = 6 points`

**Factor 5: Churn (commit touches in scope)** — only when in a git repo and `churn=false` isn't set
- If `commit_count > 20`:
  - Multiply the sum of factors 1 to 4 by: `1 + log2(commit_count / 20) × 0.5`, at most 2.5×, from 160 commits on
  - Example: touched 47 times → `1 + log2(47/20) × 0.5 = 1.62`, so 10 points become 16.2
- Churn alone ranks nothing: a file with no points from factors 1 to 4 stays out.
- A complex file that's also under constant churn ranks higher than an equally complex file nobody touches — see [Query Parameters Reference](#query-parameters-reference) for `churn`/`since`/`merges`.
- Silently omitted (no `commit_count` in `details`, no churn factor in the score) when the target isn't inside a git repo, `pygit2` isn't installed, or `churn=false` is passed — falls back to complexity-only scoring, never a hard error.

**Total hotspot score**: Factors 1 to 4 added, times factor 5

### Hotspot Ranking

Hotspots are sorted by **hotspot score** (descending) and limited to **10** (`limit=N` for more, `0` for all). Each entry carries
`provenance`, the path-only tag of its file under the scan root: `"test"`, `"vendor"`, `"minified"` or
`"first_party"` (text output appends `[test]`, `[vendor]` or `[minified]`). It is the tag
retired `reveal hotspots` put on its file entries; `view=provenance` answers for every file and adds banner and
locale heuristics. The tag reads only the path under the target,
so `tests/proj`, `./tests/proj`, `.` from inside it and the absolute path give the same tags.

### Findings gate

`view=hotspots` adds `summary.has_findings`: true when an analysed file has a quality score below 70
or a function with complexity above 20 (`complexity.max > 20`; exactly 20 is not a finding). The
thresholds are fixed. `summary.findings_rule` states that rule as one sentence; the text answer prints
`Findings:   yes` or `none` and names the field in its `Rules:` line. The verdict is taken over every analysed file, before `where` (an
`avg_complexity` filter is an average), `tests=` and the `limit` and `offset` cuts, so a cut or a
filter never hides a finding from the gate. `--fail-on findings` exits 1 on it; the default
`--fail-on none` reports it with exit 0. The default and `view=provenance` answers have no findings
verdict, so `--fail-on findings` there is refused with exit 2 naming `--view hotspots` (it exited 0,
so a CI run that forgot the ranking passed).

```bash
reveal metrics ./src --view hotspots --fail-on findings          # CI gate: exit 1 on a finding
```

This is the gate that replaces retired `reveal hotspots --fail-on findings`. The functions themselves are ranked by
`reveal ast ./src --where 'complexity>=10' --sort=-complexity --limit 10 --format json`.

### Example

**Request**:
```bash
reveal metrics ./src --view hotspots
```

**Result**:
```
Top Hotspots (2):

1. core.py
   Quality: 45.2/100 | Score: 23.5
   Issues: Quality: 45.2/100, 3 function(s) >100 lines, 2 function(s) depth >4

2. legacy/parser.py
   Quality: 52.1/100 | Score: 11.4
   Issues: Quality: 52.1/100, 1 function(s) >100 lines, Touched 51 times in scope
```

### Using Hotspots

**Workflow**:
1. **Identify** hotspots: `reveal metrics ./src --view hotspots`
2. **Inspect** top file: `reveal metrics ./src/core.py` (detailed stats)
3. **Analyze** structure: `reveal ast ./src/core.py --kind function` (see functions)
4. **Review** code: `reveal ./src/core.py` (read implementation)
5. **Refactor** prioritizing highest hotspot scores

---

## Workflows

### Workflow 1: Find Refactoring Targets

**Scenario**: You need to identify code that needs cleanup.

**Steps**:

1. **Get hotspot overview**:
   ```bash
   reveal metrics ./src --view hotspots
   ```

2. **Filter high complexity files**:
   ```bash
   reveal metrics ./src --where 'complexity>15' --sort=-complexity --limit 10
   ```

3. **Analyze specific hotspot**:
   ```bash
   reveal metrics ./src/core.py
   ```

4. **Inspect code structure**:
   ```bash
   reveal ast ./src/core.py --kind function
   ```

5. **Review implementation**:
   ```bash
   reveal ./src/core.py
   ```

**Result**: Data-driven refactoring priority list.

### Workflow 2: CI/CD Quality Gate

**Scenario**: Fail build if code quality degrades.

**Steps**:

1. **Baseline measurement** (before changes):
   ```bash
   reveal metrics ./src --format=json > before.json
   ```

2. **Make code changes**:
   ```bash
   # ... edit files ...
   ```

3. **Post-change measurement**:
   ```bash
   reveal metrics ./src --format=json > after.json
   ```

4. **Compare metrics**:
   ```bash
   # Extract avg complexity
   BEFORE=$(jq '.summary.avg_complexity' before.json)
   AFTER=$(jq '.summary.avg_complexity' after.json)

   # Fail if complexity increased
   if (( $(echo "$AFTER > $BEFORE" | bc -l) )); then
     echo "❌ Complexity increased: $BEFORE → $AFTER"
     exit 1
   fi
   ```

5. **Compare quality scores**:
   ```bash
   # Extract quality scores
   BEFORE_Q=$(jq '.summary.avg_quality_score' before.json)
   AFTER_Q=$(jq '.summary.avg_quality_score' after.json)

   # Fail if quality decreased by >5 points
   DIFF=$(echo "$BEFORE_Q - $AFTER_Q" | bc)
   if (( $(echo "$DIFF > 5" | bc -l) )); then
     echo "❌ Quality decreased: $BEFORE_Q → $AFTER_Q"
     exit 1
   fi
   ```

**Result**: Automated quality enforcement in CI/CD pipeline.

### Workflow 3: Architecture Assessment

**Scenario**: Understand codebase structure and identify imbalanced modules.

**Steps**:

1. **Overall metrics**:
   ```bash
   reveal metrics ./src
   ```

2. **Core subsystem**:
   ```bash
   reveal metrics ./src/core
   ```

3. **Plugins subsystem**:
   ```bash
   reveal metrics ./src/plugins
   ```

4. **API subsystem**:
   ```bash
   reveal metrics ./src/api
   ```

5. **Compare metrics**:
   ```bash
   # Export all subsystem stats
   reveal metrics ./src/core --format=json > core.json
   reveal metrics ./src/plugins --format=json > plugins.json
   reveal metrics ./src/api --format=json > api.json

   # Compare complexity
   jq '.summary.avg_complexity' core.json plugins.json api.json
   ```

**Analysis**:
- If one subsystem has 3× higher complexity → architectural imbalance
- If one subsystem has 10× more lines → possible over-concentration
- If quality scores vary widely → inconsistent code standards

**Result**: Identify architectural hot zones needing rebalancing.

### Workflow 4: Technical Debt Tracking

**Scenario**: Track technical debt over time.

**Steps**:

1. **Weekly snapshot**:
   ```bash
   DATE=$(date +%Y-%m-%d)
   reveal metrics ./src --format=json > "stats-$DATE.json"
   ```

2. **Track metrics over time** (monthly script):
   ```bash
   #!/bin/bash
   # Create CSV report
   echo "Date,Files,Lines,Functions,AvgComplexity,AvgQuality" > debt-report.csv

   for file in stats-*.json; do
     DATE=$(echo $file | grep -oP '\d{4}-\d{2}-\d{2}')
     FILES=$(jq '.summary.total_files' $file)
     LINES=$(jq '.summary.total_lines' $file)
     FUNCS=$(jq '.summary.total_functions' $file)
     COMPLEX=$(jq '.summary.avg_complexity' $file)
     QUALITY=$(jq '.summary.avg_quality_score' $file)

     echo "$DATE,$FILES,$LINES,$FUNCS,$COMPLEX,$QUALITY" >> debt-report.csv
   done

   # Graph with gnuplot or import to Excel
   ```

3. **Analyze trends**:
   - Is complexity increasing? → Accumulating technical debt
   - Is quality decreasing? → Code health degrading
   - Are files growing faster than functions? → Long file anti-pattern

**Result**: Data-driven technical debt tracking and trend analysis.

### Workflow 5: Code Review Prioritization

**Scenario**: Focus code review on highest-risk files.

**Steps**:

1. **Get changed files** (from git):
   ```bash
   git diff --name-only main...feature-branch > changed-files.txt
   ```

2. **Filter by changed files**:
   ```bash
   # For each changed file, get stats
   while read file; do
     reveal metrics "$file" --format=json
   done < changed-files.txt > changed-stats.json
   ```

3. **Identify high-risk changes**:
   ```bash
   # Extract quality scores
   jq -r '.files[0].quality.score' changed-stats.json | sort -n | head -5
   ```

4. **Prioritize review**:
   - Quality score <60: Deep review required
   - Quality score 60-79: Standard review
   - Quality score 80+: Light review

**Result**: Risk-based code review prioritization.

### Workflow 6: Cleanup Campaign

**Scenario**: Run a codebase cleanup campaign.

**Steps**:

1. **Get baseline hotspots**:
   ```bash
   reveal metrics ./src --view hotspots --format=json > hotspots-baseline.json
   ```

2. **Target top 5 files**:
   ```bash
   jq -r '.hotspots[0:5] | .[] | .file' hotspots-baseline.json
   ```

3. **Refactor one file**:
   ```bash
   # Pick worst file
   FILE="./src/$(jq -r '.hotspots[0].file' hotspots-baseline.json)"   # hotspot paths are relative to the scanned path

   # Get detailed stats
   reveal metrics "$FILE"

   # Review code
   reveal "$FILE"

   # Refactor (split long functions, reduce nesting, etc.)
   # ... edit file ...
   ```

4. **Verify improvement**:
   ```bash
   # Before/after comparison
   BEFORE=$(jq --arg f "$FILE" '.files[] | select(.file==$f) | .quality.score' hotspots-baseline.json)
   AFTER=$(reveal metrics "$FILE" --format=json | jq '.files[0].quality.score')

   echo "Quality improved: $BEFORE → $AFTER"
   ```

5. **Repeat for remaining hotspots**:
   ```bash
   # Track progress
   reveal metrics ./src --view hotspots
   ```

**Result**: Systematic codebase quality improvement campaign.

---

## Integration Examples

### 1. jq - JSON Processing

**Extract specific metrics**:
```bash
# Get average complexity
reveal metrics ./src --format=json | jq '.summary.avg_complexity'

# Get total lines of code
reveal metrics ./src --format=json | jq '.summary.total_code_lines'

# List files with quality <60
reveal metrics ./src --format=json | \
  jq -r '.files[] | select(.quality.score < 60) | .file'

# Count hotspots
reveal metrics ./src --view hotspots --format=json | \
  jq '.hotspots | length'

# Get worst file
reveal metrics ./src --view hotspots --format=json | \
  jq -r '.hotspots[0].file'
```

### 2. Python - Analysis Scripts

**Example 1: Complexity report**:
```python
import json
import subprocess

# Get stats
result = subprocess.run(
    ['reveal', 'metrics', './src', '--format=json'],
    capture_output=True, text=True
)
data = json.loads(result.stdout)

# Analyze complexity distribution
files = data['files']
complexities = [f['complexity']['average'] for f in files]

print(f"Mean complexity: {sum(complexities) / len(complexities):.2f}")
print(f"Max complexity: {max(complexities):.2f}")
print(f"Files with complexity >10: {len([c for c in complexities if c > 10])}")
```

**Example 2: Quality dashboard**:
```python
import json
import subprocess
from statistics import mean, stdev

# Get stats
result = subprocess.run(
    ['reveal', 'metrics', './src', '--format=json'],
    capture_output=True, text=True
)
data = json.loads(result.stdout)

# Calculate metrics
files = data['files']
quality_scores = [f['quality']['score'] for f in files]

print("Code Quality Dashboard")
print("=" * 50)
print(f"Total Files: {len(files)}")
print(f"Avg Quality: {mean(quality_scores):.1f}/100")
print(f"Std Dev: {stdev(quality_scores):.1f}")
print(f"Min Quality: {min(quality_scores):.1f}")
print(f"Max Quality: {max(quality_scores):.1f}")
print()

# Distribution
excellent = len([q for q in quality_scores if q >= 90])
good = len([q for q in quality_scores if 80 <= q < 90])
fair = len([q for q in quality_scores if 70 <= q < 80])
poor = len([q for q in quality_scores if q < 70])

print("Distribution:")
print(f"  Excellent (90+): {excellent} ({excellent/len(files)*100:.1f}%)")
print(f"  Good (80-89): {good} ({good/len(files)*100:.1f}%)")
print(f"  Fair (70-79): {fair} ({fair/len(files)*100:.1f}%)")
print(f"  Poor (<70): {poor} ({poor/len(files)*100:.1f}%)")
```

### 3. GitHub Actions - CI/CD Integration

**Example: Quality gate workflow**:

```yaml
name: Code Quality Gate

on: [pull_request]

jobs:
  quality-check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v3

      - name: Install reveal
        run: pip install reveal-cli

      - name: Checkout base branch
        run: |
          git fetch origin ${{ github.base_ref }}
          git checkout origin/${{ github.base_ref }}
          reveal metrics ./src --format=json > before.json

      - name: Checkout PR branch
        run: |
          git checkout ${{ github.sha }}
          reveal metrics ./src --format=json > after.json

      - name: Compare metrics
        run: |
          BEFORE_COMPLEX=$(jq '.summary.avg_complexity' before.json)
          AFTER_COMPLEX=$(jq '.summary.avg_complexity' after.json)

          BEFORE_QUALITY=$(jq '.summary.avg_quality_score' before.json)
          AFTER_QUALITY=$(jq '.summary.avg_quality_score' after.json)

          echo "Complexity: $BEFORE_COMPLEX → $AFTER_COMPLEX"
          echo "Quality: $BEFORE_QUALITY → $AFTER_QUALITY"

          # Fail if complexity increased >10%
          THRESHOLD=$(echo "$BEFORE_COMPLEX * 1.1" | bc)
          if (( $(echo "$AFTER_COMPLEX > $THRESHOLD" | bc -l) )); then
            echo "❌ Complexity increased by >10%"
            exit 1
          fi

          # Fail if quality decreased >5 points
          DIFF=$(echo "$BEFORE_QUALITY - $AFTER_QUALITY" | bc)
          if (( $(echo "$DIFF > 5" | bc -l) )); then
            echo "❌ Quality decreased by >5 points"
            exit 1
          fi

          echo "✅ Quality checks passed"
```

### 4. Grafana - Quality Dashboards

**Example: Time-series quality metrics**:

1. **Collect metrics** (cron job):
   ```bash
   #!/bin/bash
   # Run daily at midnight
   # Cron: 0 0 * * * /path/to/collect-stats.sh

   TIMESTAMP=$(date +%s)
   DATE=$(date +%Y-%m-%d)

   # Get stats
   STATS=$(reveal metrics ./src --format=json)

   # Extract metrics
   FILES=$(echo $STATS | jq '.summary.total_files')
   LINES=$(echo $STATS | jq '.summary.total_code_lines')
   COMPLEXITY=$(echo $STATS | jq '.summary.avg_complexity')
   QUALITY=$(echo $STATS | jq '.summary.avg_quality_score')

   # Write to InfluxDB
   curl -XPOST "http://localhost:8086/write?db=codebase" \
     --data-binary "quality,project=myapp files=$FILES,lines=$LINES,complexity=$COMPLEXITY,quality=$QUALITY $TIMESTAMP"
   ```

2. **Grafana queries**:
   ```sql
   -- Average complexity over time
   SELECT mean("complexity") FROM "quality" WHERE time > now() - 30d GROUP BY time(1d)

   -- Quality score trend
   SELECT mean("quality") FROM "quality" WHERE time > now() - 30d GROUP BY time(1d)

   -- Lines of code growth
   SELECT mean("lines") FROM "quality" WHERE time > now() - 90d GROUP BY time(1w)
   ```

### 5. Pre-commit Hook - Quality Enforcement

**Example: Prevent committing low-quality code**:

```bash
#!/bin/bash
# .git/hooks/pre-commit

echo "Checking code quality..."

# Get list of changed Python files
FILES=$(git diff --cached --name-only --diff-filter=ACM | grep '\.py$')

if [ -z "$FILES" ]; then
  echo "No Python files to check"
  exit 0
fi

# Check each file
FAILED=0
for file in $FILES; do
  # Get file stats
  STATS=$(reveal metrics "$file" --format=json 2>/dev/null)

  if [ $? -ne 0 ]; then
    echo "⚠️  Cannot analyze $file (skipping)"
    continue
  fi

  # Extract quality score
  QUALITY=$(echo $STATS | jq '.files[0].quality.score')

  # Fail if quality <60
  if (( $(echo "$QUALITY < 60" | bc -l) )); then
    echo "❌ $file has low quality score: $QUALITY/100"
    FAILED=1
  else
    echo "✅ $file quality: $QUALITY/100"
  fi
done

if [ $FAILED -eq 1 ]; then
  echo ""
  echo "Commit blocked: Fix quality issues or use 'git commit --no-verify' to bypass"
  exit 1
fi

echo "✅ Quality checks passed"
exit 0
```

### 6. Excel/CSV - Reporting

**Generate CSV report**:
```bash
#!/bin/bash
# Generate CSV report of all files

echo "File,Lines,Code,Functions,Classes,Complexity,Quality" > stats-report.csv

reveal metrics ./src --format=json | \
  jq -r '.files[] | [.file, .lines.total, .lines.code, .elements.functions, .elements.classes, .complexity.average, .quality.score] | @csv' \
  >> stats-report.csv

echo "Report generated: stats-report.csv"
```

**Import to Excel**:
1. Open Excel
2. Data → From Text/CSV
3. Load `stats-report.csv`
4. Create pivot tables, charts, conditional formatting

---

## Performance & Best Practices

### Performance Tips

**1. Filter early**:
```bash
# ❌ Bad: Analyze everything then filter in jq
reveal metrics ./src --format=json | jq '.files[] | select(.lines.total > 100)'

# ✅ Good: Filter at adapter level
reveal metrics ./src --where 'lines>100' --format=json
```

**2. Use result control**:
```bash
# ❌ Bad: Get all results then head
reveal metrics ./src --format=json | jq '.files[0:10]'

# ✅ Good: Limit at adapter level
reveal metrics ./src --limit 10 --format=json
```

**3. Exclude irrelevant files**:
```bash
# ❌ Bad: Analyze data/config files
reveal metrics ./src

# ✅ Good: Code files only
reveal metrics ./src --code-only
```

**4. Use specific paths**:
```bash
# ❌ Bad: Analyze entire repo
reveal metrics ./

# ✅ Good: Target specific directory
reveal metrics ./src/core
```

### Best Practices

**1. Track metrics over time**:
- Snapshot weekly/monthly for trend analysis
- Store snapshots in version control (e.g., `stats-reports/`)
- Graph trends to visualize technical debt accumulation

**2. Set quality thresholds**:
- Define acceptable ranges per project (e.g., complexity <10, quality >70)
- Enforce in CI/CD pipelines
- Document thresholds in project README

**3. Use hotspots for prioritization**:
- Don't try to fix everything at once
- Target top 5-10 hotspots in cleanup campaigns
- Measure improvement after refactoring

**4. Combine with other adapters**:
- `reveal metrics` for metrics → identify problem files
- `reveal ast` for structure → understand code organization
- `reveal` for content → review implementation
- `git://` for history → find recent changes to hotspots

**5. Customize quality config**:
- Different projects have different standards
- Create `.reveal/stats-quality.yaml` for project-specific thresholds
- Document customizations in project docs

### Anti-Patterns

**❌ Don't**:
- Ignore hotspot warnings (they indicate real issues)
- Compare metrics across different language ecosystems (Python vs C++ complexity)
- Use metrics as the only code review tool (it's one input, not the complete picture)
- Set unrealistic thresholds (complexity <5 may be too strict)
- Analyze generated code (node_modules, vendor, build outputs)

**✅ Do**:
- Use metrics as a guide, not gospel (context matters)
- Combine with manual code review
- Track trends, not just absolute values
- Focus on relative improvement over time
- Exclude non-source files with `code-only=true`

---

## Configuration

### Quality Config File

The metrics adapter supports **custom quality thresholds** via `.reveal/stats-quality.yaml`:

**Location**: `.reveal/stats-quality.yaml` in the scanned directory (for a file, its directory), else in each parent up to the project root, else `~/.config/reveal/stats-quality.yaml`. The nearest file wins and files are not merged, so `reveal metrics ./src` and `reveal metrics .` read the same project-root config unless `./src/.reveal/` has its own.

**Default config** (if file doesn't exist):
```yaml
thresholds:
  complexity_target: 10          # Target avg complexity
  function_length_target: 50     # Target avg function length

penalties:
  complexity:
    multiplier: 3                # Penalty per complexity unit above target
    max: 30                      # Maximum complexity penalty

  length:
    divisor: 2                   # Length penalty divisor
    max: 20                      # Maximum length penalty

  ratios:
    multiplier: 50               # Penalty multiplier for ratios
    max: 25                      # Maximum ratio penalty

  local_check_issues:            # per file-local check finding (was check_issues)
    critical: 10
    high: 5
    medium: 2
    low: 0.5
    max: 40                      # Full weight up to here; slows toward 1.5x
```

### Customizing Thresholds

**Example: Stricter standards**:
```yaml
# .reveal/stats-quality.yaml
thresholds:
  complexity_target: 5           # Lower complexity target (stricter)
  function_length_target: 30     # Shorter function target (stricter)

penalties:
  complexity:
    multiplier: 5                # Higher penalty (stricter)
    max: 40

  length:
    divisor: 1                   # Higher penalty (stricter)
    max: 30

  ratios:
    multiplier: 75               # Higher penalty (stricter)
    max: 35
```

**Example: Relaxed standards** (legacy codebase):
```yaml
# .reveal/stats-quality.yaml
thresholds:
  complexity_target: 15          # Higher complexity tolerance
  function_length_target: 100    # Longer function tolerance

penalties:
  complexity:
    multiplier: 2                # Lower penalty (relaxed)
    max: 20

  length:
    divisor: 3                   # Lower penalty (relaxed)
    max: 15

  ratios:
    multiplier: 30               # Lower penalty (relaxed)
    max: 15
```

### Using Config

Config is **automatically loaded** from the nearest `.reveal/stats-quality.yaml` (scanned directory, then up to the project root) if present:

```bash
# Uses custom config if exists, otherwise defaults
reveal metrics ./src
```

No CLI flag needed - config is detected automatically.

---

## Limitations

### 1. Language Support

**Supported** (AST parsing):
- Python, JavaScript, TypeScript, Go, Rust, Java, C/C++, C#, Ruby, PHP

**Not supported**:
- Assembly, shell scripts, SQL, HTML/CSS (skipped during analysis)

Every file with a registered analyzer is counted, including Markdown, YAML/TOML and notebooks; they add lines and a quality score but no functions. `code-only=true` drops data/config files (YAML, JSON, TOML), not Markdown. `.ipynb` is counted as raw text with 0 functions.

### 2. Complexity Estimation

**Cyclomatic complexity** comes from the tree-sitter AST: 1 plus one per decision node (`if`/`elif`, loops, `except`/`catch` arms, `case`/match arms, `and`/`or`, ternaries). `else` and `try` add nothing. Languages without a tree-sitter complexity fall back to a text heuristic.
- May differ slightly from tools like `mccabe` or `radon`

**Limitation**: Cannot detect all complexity forms (e.g., nested comprehensions, lambda complexity).

### 3. Generated Code

The metrics adapter **does not distinguish** generated code from hand-written code:
- May inflate metrics if analyzing generated files
- Use `code-only=true` to reduce noise
- Manually exclude directories like `node_modules/`, `vendor/`, `dist/`

### 4. Large Codebases

Performance considerations:
- Analyzing 1,000+ files takes 5-10 seconds
- Analyzing 10,000+ files takes 30-60 seconds
- For very large repos, use specific paths (e.g., `reveal metrics ./src/core`)

### 5. Quality Score Context

Quality scores are **relative**, not absolute:
- Score 80 in Python may differ from score 80 in C++
- Different language idioms affect metrics
- Use scores to track trends, not compare across languages

### 6. No Runtime Analysis

The metrics adapter analyzes **static code** only:
- Cannot detect runtime performance issues
- Cannot detect memory leaks or threading issues
- Use profiling tools for runtime analysis

---

## Troubleshooting

### Issue 1: No results returned

**Symptom**:
```bash
reveal metrics ./src
# Returns empty summary (0 files)
```

**Cause**: No supported file types in directory

**Solution**:
```bash
# Check what files exist
ls -la ./src

# Verify file extensions are supported (.py, .js, .go, etc.)

# Try broader path
reveal metrics ./
```

### Issue 2: Unexpected quality scores

**Symptom**: File has quality score 40 but looks clean

**Cause**: Hidden complexity (long functions, deep nesting)

**Solution**:
```bash
# Get detailed file stats
reveal metrics ./src/file.py

# Check issues section
reveal metrics ./src/file.py --format=json | jq '.files[0].issues'

# Review specific functions
reveal ast ./src/file.py --kind function
```

### Issue 3: Analysis too slow

**Symptom**: Stats query takes >30 seconds

**Cause**: Analyzing too many files

**Solution**:
```bash
# ❌ Don't analyze entire repo
reveal metrics ./

# ✅ Target specific directories
reveal metrics ./src/core

# ✅ Exclude non-code files
reveal metrics ./src --code-only

# ✅ Use filters to reduce results
reveal metrics ./src --where 'lines>100' --limit 20
```

### Issue 4: Filter not working

**Symptom**:
```bash
reveal metrics ./src --where 'lines>100'
# Still shows files with <100 lines
```

**Cause**: Shell interprets `>` as redirect

**Solution**:
```bash
# ❌ Bad: without quotes the shell treats > as a redirect (it writes a file named 100)

# ✅ Good: quote the URI (single or double quotes)
reveal metrics ./src --where 'lines>100'

# ❌ A backslash does not help: 'lines\>100' matches 0 files, silently
```

### Issue 5: Hotspots missing

**Symptom**:
```bash
reveal metrics ./src --view hotspots
# No hotspots section in output
```

**Cause**: No file scores above 0 on any hotspot factor (quality < 70, average complexity > 10, a long or deeply nested function); the section is then omitted

**Solution**:
```bash
# Check if any files have quality <70
reveal metrics ./src --format=json | jq '.files[] | select(.quality.score < 70)'

# If none, your codebase is high quality! ✅

# The hotspot thresholds (quality 70, complexity 10, 5 per long function,
# 3 per deeply nested one, churn above 20 commits) are fixed.
# stats-quality.yaml only moves the quality score that feeds the first factor.
```

### Issue 6: Config not loaded

**Symptom**: Custom quality config ignored

**Cause**: Config file in wrong location or invalid YAML

**Solution**:
```bash
# Verify config location
ls -la .reveal/stats-quality.yaml

# Check YAML syntax
python -c "import yaml; yaml.safe_load(open('.reveal/stats-quality.yaml'))"

# Verify config structure
cat .reveal/stats-quality.yaml

# Must have structure:
# thresholds:
#   complexity_target: N
#   function_length_target: N
# penalties:
#   ...
```

---

## Tips & Tricks

### Tip 1: Track Specific Metrics

**Track complexity trend**:
```bash
# Weekly snapshot
reveal metrics ./src --format=json | \
  jq -r '["Date", "Complexity", "Quality"] | @csv' > weekly-trend.csv
echo "$(date +%Y-%m-%d),$(jq '.summary.avg_complexity' stats.json),$(jq '.summary.avg_quality_score' stats.json)" >> weekly-trend.csv
```

### Tip 2: Compare Branches

**Before/after comparison**:
```bash
# On main branch
git checkout main
reveal metrics ./src --format=json > main-stats.json

# On feature branch
git checkout feature-branch
reveal metrics ./src --format=json > feature-stats.json

# Compare
jq -s '.[0].summary.avg_complexity as $main | .[1].summary.avg_complexity as $feat | {main: $main, feature: $feat, diff: ($feat - $main)}' main-stats.json feature-stats.json
```

### Tip 3: Find Outliers

**Files with extreme complexity**:
```bash
# 3× the mean
reveal metrics ./src --format=json | \
  jq '.files | map(.complexity.average) | add / length as $mean | map(select(. > $mean * 3))'
```

### Tip 4: Generate Heatmap

**Complexity heatmap** (for visualization):
```bash
# Generate CSV for heatmap tools
reveal metrics ./src --format=json | \
  jq -r '.files[] | [.file, .complexity.average, .quality.score] | @csv' > heatmap.csv

# Import to heatmap.js, seaborn, or Excel conditional formatting
```

### Tip 5: Progressive Analysis

**Drill down progressively**:
```bash
# 1. Top-level overview
reveal metrics ./src

# 2. Identify worst subsystem
reveal metrics ./src/core
reveal metrics ./src/plugins
reveal metrics ./src/api

# 3. Get hotspots in worst subsystem
reveal metrics ./src/core --view hotspots

# 4. Analyze specific hotspot
reveal metrics ./src/core/worst-file.py

# 5. Review code
reveal ./src/core/worst-file.py
```

### Tip 6: Custom Reports

**Generate HTML report**:
```bash
#!/bin/bash
# generate-report.sh

STATS=$(reveal metrics ./src --view hotspots --format=json)

cat > report.html <<EOF
<!DOCTYPE html>
<html>
<head>
  <title>Code Quality Report</title>
  <style>
    body { font-family: Arial, sans-serif; margin: 40px; }
    .metric { display: inline-block; margin: 20px; }
    .hotspot { background: #fee; padding: 10px; margin: 10px 0; }
  </style>
</head>
<body>
  <h1>Code Quality Report</h1>
  <div class="metric">
    <h2>$(echo $STATS | jq '.summary.total_files')</h2>
    <p>Total Files</p>
  </div>
  <div class="metric">
    <h2>$(echo $STATS | jq '.summary.avg_complexity')</h2>
    <p>Avg Complexity</p>
  </div>
  <div class="metric">
    <h2>$(echo $STATS | jq '.summary.avg_quality_score')</h2>
    <p>Avg Quality</p>
  </div>
  <h2>Quality Hotspots</h2>
  $(echo $STATS | jq -r '.hotspots[] | "<div class=\"hotspot\"><b>\(.file)</b> - Quality: \(.quality_score)/100<br>\(.long_functions_count) long, \(.deep_nesting_count) deeply nested function(s)</div>"')
</body>
</html>
EOF

echo "Report generated: report.html"
```

### Tip 7: Integration with IDEs

**VS Code task** (`.vscode/tasks.json`):
```json
{
  "version": "2.0.0",
  "tasks": [
    {
      "label": "Check Quality",
      "type": "shell",
      "command": "reveal",
      "args": [
        "metrics", "${file}",
        "--format=json"
      ],
      "presentation": {
        "reveal": "always",
        "panel": "new"
      }
    }
  ]
}
```

### Tip 8: Combine with Git

**Find recently changed hotspots**:
```bash
# Get files changed in last month
CHANGED=$(git log --since="1 month ago" --name-only --pretty=format: | sort -u | grep '\.py$')

# Analyze each file
for file in $CHANGED; do
  QUALITY=$(reveal metrics "$file" --format=json 2>/dev/null | jq '.files[0].quality.score')
  if [ "$QUALITY" != "null" ] && (( $(echo "$QUALITY < 70" | bc -l) )); then
    echo "⚠️  $file - Quality: $QUALITY"
  fi
done
```

---

## Provenance view

`--view provenance` tags every analyzable file under a directory with its provenance
(`first_party`, `test`, `vendor`, `minified`): one row per file, over the **full, unranked**
population. It is what the retired `classify://` answered (removed at the cut). It
is the full-population counterpart to the `provenance` field of `view=hotspots` entries and `pack`, which only tag the ranked or capped subset each of them selects.

A library copied into the tree under its own name, with no vendor-style directory and no version banner (WordPress's `wp-includes/ID3`, `SimplePie`, `sodium_compat`), is tagged `first_party`; exclude it with `--exclude` when it should not count.

```bash
reveal metrics src --view provenance
reveal metrics src --view provenance --format json
```

No file is analyzed and no rule runs: classification reads paths, plus at most the first few
lines of a file its path did not classify. It walks the same files as the default view
(respecting `REVEAL_IGNORE`, `config.yaml`'s `ignore:`, the well-known skip directories, and
what git ignores; `--respect-gitignore off` includes gitignored files).
`--limit N` caps the files listed; text lists 100 unless told otherwise, and `summary` counts every file.
The other parameters of the default view (`where`, `sort`, `offset`) do not apply here, and
the CLI says so. A file path lists its whole parent directory, not just that file.

`files` is one entry per analyzable file: `{"file": <relative path>, "provenance": <tag>}`.
`summary.by_provenance` is a count per tag, so `summary.by_provenance.first_party /
summary.total` answers "what fraction of this codebase is first-party". `summary.total`
counts files with a registered analyzer; unsupported extensions are counted separately under
`summary.excluded` and `summary.excluded_by_extension`, where a file skipped for a stated reason
is counted under that reason rather than its extension (a Helm chart's `templates/` files:
`"Helm chart template"`). If directory enumeration fails, text
and JSON disclose the directory and cause; the observed fractions then do not describe the
complete target.

Classification uses directory-name and filename conventions plus two bounded content
signals for in-tree vendoring: a minifier-preserved license banner with a version token in
the first lines (`/*! moment.js v2.29.4 */`), and locale-file fan-out (five or more
same-extension siblings named after language codes, except under a project's own i18n
directory such as `config/locales/`). It is not general generated-code detection.

## Retired spellings

| Retired | Use instead |
|---------|-------------|
| `reveal 'stats://src?view=hotspots'` | `reveal metrics src --view hotspots` |
| `reveal 'classify://src'` | `reveal metrics src --view provenance` |

Both retired spellings were removed at the cut: each exits 2 naming its replacement.

## Related Documentation

### Reveal Adapters
- **[AST Adapter Guide](AST_ADAPTER_GUIDE.md)** - Code structure analysis (functions, classes)
- **[Git Adapter Guide](GIT_ADAPTER_GUIDE.md)** - Repository history and blame
- **[Imports Adapter Guide](IMPORTS_ADAPTER_GUIDE.md)** - Import graph and unused imports
- **[MySQL Adapter Guide](MYSQL_ADAPTER_GUIDE.md)** - Database metrics and health
- **[SQLite Adapter Guide](SQLITE_ADAPTER_GUIDE.md)** - Database inspection

### Reveal Core
- **[Quick Start](../QUICK_START.md)** - Getting started with reveal
- **[Query Syntax Guide](../guides/QUERY_SYNTAX_GUIDE.md)** - Universal query operators
- **[Query Parameter Reference](../guides/QUERY_PARAMETER_REFERENCE.md)** - All query params
- **[Output Contract](../development/OUTPUT_CONTRACT.md)** - Result structure standards
- **[Field Selection Guide](../guides/FIELD_SELECTION_GUIDE.md)** - Filtering results

### Integration
- **[Recipes](../guides/RECIPES.md)** - Common reveal patterns
- **[Agent Help](../AGENT_HELP.md)** - AI agent integration guide
- **[Adapter Consistency](../development/ADAPTER_CONSISTENCY.md)** - Adapter design patterns

---

## FAQ

### Q1: How accurate is the complexity calculation?

**A**: It is cyclomatic complexity, computed from the tree-sitter AST like `mccabe` or `radon` do for Python: 1 plus one per decision node (`if`/`elif`, loops, `except`/`catch` arms, `case`/match arms, `and`/`or`, ternaries); `else` and `try` add nothing. Languages without a tree-sitter complexity fall back to a text heuristic, which may differ slightly. Use it for **comparative analysis** (finding the highest complexity, tracking trends).

### Q2: What quality score should I target?

**A**: Depends on project context:
- **New projects**: Target 80+ for all files
- **Legacy projects**: Track trend, not absolute (aim for steady improvement)
- **Critical code**: Target 90+ (auth, payment, security)
- **Utilities/tools**: 70+ acceptable

**General guideline**: <60 is technical debt needing attention.

### Q3: Why do hotspots differ from lowest quality scores?

**A**: **Hotspot score** weighs multiple factors:
- Low quality score (severity)
- High complexity (impact)
- Long functions (maintainability risk)
- Deep nesting (cognitive load)
- Commit churn in scope (git repositories): more than 20 commits touching the file multiply the rest, by at most 2.5×

A file with quality 65 but 5 long functions may rank higher as a hotspot than a file with quality 55 but no long functions.

### Q4: Can I exclude specific files or directories?

**A**: Yes: `--exclude PATTERN` (repeatable; `--exclude a,b` takes comma-separated globs). Other options:
1. **Target specific paths**: `reveal metrics ./src/core` (skip other dirs)
2. **Use code-only**: `reveal metrics ./src --code-only` (skip data/config)
3. **Filter in post-processing**: `jq '.files[] | select(.file | contains("test") | not)'`

For permanent exclusions, consider using reveal's config system (check reveal docs).

### Q5: How do I compare stats across multiple projects?

**A**: Export as JSON and compare:
```bash
# Project A
reveal metrics ./project-a/src --format=json > project-a.json

# Project B
reveal metrics ./project-b/src --format=json > project-b.json

# Compare
jq -s '.[0].summary as $a | .[1].summary as $b | {
  project_a_complexity: $a.avg_complexity,
  project_b_complexity: $b.avg_complexity,
  project_a_quality: $a.avg_quality_score,
  project_b_quality: $b.avg_quality_score
}' project-a.json project-b.json
```

**Note**: Cross-language comparisons are less meaningful (Python vs C++ complexity differs).

### Q6: Does `reveal metrics` count blank lines?

**A**: Yes, `lines.total` includes blank lines. Use `lines.code` for code-only count.

**Example**:
```json
"lines": {
  "total": 342,      // All lines (including blank)
  "code": 289,       // Code lines only
  "comments": 28,    // Comment lines
  "empty": 25        // Blank lines
}
```

### Q7: Why is analysis slow on large repos?

**A**: The metrics adapter parses **every supported file** recursively. For large repos:
1. **Use specific paths**: `reveal metrics ./src/core` instead of `reveal metrics ./`
2. **Use code-only**: Skip data/config files
3. **Use filters**: `lines>50` to skip tiny files
4. **Run in background**: Long analyses can run async

**Performance**: ~100-200 files/second on modern hardware.

### Q8: Can I use metrics in CI/CD pipelines?

**A**: Yes! The metrics adapter is designed for CI/CD:
- **JSON output**: `--format=json` for machine parsing
- **Exit codes**: 0 when every file was counted, 1 with `--view hotspots --fail-on findings` when an analysed file has quality below 70 or a function with complexity above 20 ([Findings gate](#findings-gate)), 2 for a rejected request (unknown view, bad `limit`, invalid `since`, missing path, `--fail-on findings` without the hotspot ranking), 3 when files were lost or not analyzed. Without `--fail-on findings` a low score never fails the run.
- **Deterministic**: Same code → same stats
- **Fast**: 1000 files analyzed in ~5 seconds

See [Workflow 2: CI/CD Quality Gate](#workflow-2-cicd-quality-gate) for examples.

### Q9: How do I customize quality thresholds?

**A**: Create `.reveal/stats-quality.yaml` at the project root (a nearer `./src/.reveal/` overrides it for scans of `./src`):
```yaml
thresholds:
  complexity_target: 15    # Custom target
  function_length_target: 80

penalties:
  complexity:
    multiplier: 2
    max: 25
```

See [Configuration](#configuration) for full details.

### Q10: What's the difference between quality_score and hotspot_score?

**A**:
- **quality_score**: File quality (0-100, higher is better) - how clean the code is
- **hotspot_score**: Refactoring priority for code files (higher is worse) — combines quality, complexity, long functions, and deep nesting, amplified by bounded multiplicative git churn (up to 2.5× at 160+ commits). Non-code docs/configs and clean files with churn alone are excluded.

A file can have quality 55 (bad) but hotspot 30 (moderate urgency) if issues are minor. Another file with quality 60 (slightly better) but hotspot 80 (high urgency) may have critical issues like 5 long functions.

**Use quality_score** to assess code health.
**Use hotspot_score** to prioritize refactoring.

### Q11: Can metrics detect code duplication?

**A**: No, the metrics adapter only measures:
- Size (lines, functions, classes)
- Complexity (cyclomatic complexity)
- Quality (based on complexity/length/nesting)

For **duplication detection**, use specialized tools like:
- `jscpd` (JavaScript Copy/Paste Detector)
- `pylint --duplicate-code`
- SonarQube

### Q12: Why doesn't stats show specific function complexity?

**A**: The metrics adapter shows **aggregate metrics** (file-level, directory-level). For **function-level details**, use:
```bash
# Function-level structure
reveal ast ./src/file.py --kind function

# Then manually inspect specific functions
reveal ./src/file.py
```

Stats focuses on **macro analysis**, AST adapter provides **micro analysis**.

### Q13: Can I track stats in version control?

**A**: Yes, recommended pattern:
```bash
# Create stats-reports directory
mkdir -p stats-reports

# Weekly snapshot
DATE=$(date +%Y-%m-%d)
reveal metrics ./src --format=json > stats-reports/stats-$DATE.json

# Commit snapshots
git add stats-reports/
git commit -m "chore: weekly stats snapshot"
```

**Benefits**: Historical tracking, trend analysis, data-driven decisions.

### Q14: How do I interpret avg_complexity=4.2?

**A**: Cyclomatic complexity interpretation:
- **1-5**: Simple, easy to test (excellent)
- **6-10**: Moderate complexity (good)
- **11-20**: High complexity (needs attention)
- **21+**: Very high complexity (refactor recommended)

**Avg complexity 4.2** means most functions are simple (good!).

### Q15: Can metrics analyze Jupyter notebooks (.ipynb)?

**A**: Not directly. A notebook is counted as raw text with 0 functions. Options:
1. **Export to .py**: `jupyter nbconvert --to script notebook.ipynb`
2. **Analyze exported .py**: `reveal metrics notebook.py`

Alternatively, use Jupyter-specific tools like `nbqa`.

---

## Version History

### Version 1.0.0 (2025-02-14)
- ✅ Comprehensive metrics adapter documentation
- ✅ Quality scoring system explained
- ✅ Hotspot detection algorithm detailed
- ✅ Unified query syntax documented
- ✅ Result control (sort, limit, offset)
- ✅ 6 detailed workflows
- ✅ 8 integration examples
- ✅ Configuration guide (.reveal/stats-quality.yaml)
- ✅ 15 FAQ entries
- ✅ Performance tips and troubleshooting

### Related Documentation
- Based on `adapters/stats/adapter.py` (2025-02-13)
- Based on `adapters/help_data/stats.yaml` (2025-02-13)
- Consolidates 109 references across 12 documentation files

---

**End of Metrics Adapter Guide**
