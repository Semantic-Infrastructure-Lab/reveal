---
title: Reveal - AI Agent Reference
category: guide
help_topic: agent
help_description: Complete agent guide (task-based patterns, all adapters, troubleshooting)
help_category: ai_guides
---
# Reveal - AI Agent Reference
**Version:** 0.136.0
**Purpose:** Comprehensive guide for AI code assistants
**Token Cost:** estimated from rendered text by `help://` (characters / 4; not model tokenization)
**Audience:** AI agents (Claude Code, Copilot, Cursor, etc.)
**First screen:** `reveal --agent-help` (generated from the command registry: the model, the path reads, one line per command, how options work, exit codes). This is the full reference behind it.

---

## Agent Introspection (Complete Coverage)

**Auto-discover capabilities programmatically.** Three discovery surfaces:

```bash
# CLI discovery flags — what reveal can do
reveal help://adapters                # List every URI adapter (git://, claude://, json://, ...)
reveal help://languages               # List every supported language
reveal help://schemas/all                # Dump full adapter registry as JSON (schemas + params)
reveal 'help://capabilities/<file>'     # Which analyzer + fallback status; what can be extracted (--format json)
reveal 'help://languages/<lang>'  # Per-language capabilities, known gaps, Python-only features it lacks

# help:// adapter — read topic-by-topic (progressive disclosure)
reveal help://                   # List all help topics
reveal 'help://<topic>'            # First section of a topic (e.g. help://ast, help://tricks)
reveal 'help://<topic>/full'       # Complete guide (e.g. help://ast/full)
reveal 'help://schemas/<adapter>'  # Machine-readable adapter schema (preferred for agents)
reveal 'help://examples/<task>'    # Canonical query recipes per task category

# This guide — comprehensive reference
reveal --agent-help              # A short generated card for first contact; reveal help://agent/full for the whole guide

# Raw flag/subcommand listing (different surface — argparse-generated)
reveal --help                    # Global flags in full, specialized groups collapsed
reveal help://flags                # Every flag, every subcommand, with one-liners
```

**For machine-readable query construction:** use `reveal 'help://schemas/<adapter>' --format=json` for one adapter. `reveal help://schemas/all` provides the full registry when you need it. Generate query parameters from these schemas.

`help://schemas/<adapter>` returns the discovery tier: every query param and
operator, plus each output type's **name and description**. The full JSON-Schema
body for a type is one drill-down away — take it only when you actually need to
validate a payload's shape:

```bash
reveal help://schemas/claude                        # discovery tier
reveal help://schemas/claude/claude_workflow        # one output type's full schema
reveal help://schemas/claude/full                   # every schema body at once
```

```bash
# List all available adapter schemas
reveal help://schemas                               # listing: ast, ssl, git, ...

# List all available task recipe categories
reveal help://examples                             # listing: the task names below

# Discover adapter schemas (every adapter in help://schemas/index has one)
reveal 'help://schemas/<adapter>' --format=json

# File & Analysis Adapters
reveal help://schemas/ast --format=json        # Code structure analysis
reveal help://schemas/metrics --format=json      # Code statistics
reveal help://schemas/imports --format=json    # Import graph analysis
reveal help://schemas/calls --format=json      # Cross-file call graph
reveal help://schemas/diff --format=json       # Resource comparison

# Environment & Data Adapters
reveal help://schemas/env --format=json        # Environment variables
reveal help://schemas/json --format=json       # JSON file navigation
reveal help://schemas/markdown --format=json   # Markdown queries
reveal help://schemas/mysql --format=json      # MySQL databases
reveal help://schemas/sqlite --format=json     # SQLite databases
reveal help://schemas/xlsx --format=json       # Excel/spreadsheet files

# Infrastructure Adapters
reveal help://schemas/ssl --format=json        # SSL certificates
reveal help://schemas/domain --format=json     # Domain DNS/WHOIS
reveal help://schemas/git --format=json        # Git repositories
reveal help://schemas/claude --format=json     # Claude conversations
reveal help://schemas/autossl --format=json    # cPanel AutoSSL run logs
reveal help://schemas/nginx --format=json      # Nginx vhost inspection
reveal help://schemas/cpanel --format=json     # cPanel user environments
reveal help://schemas/letsencrypt --format=json # Let's Encrypt cert inventory

# Meta Adapters
reveal help://schemas/reveal --format=json     # Self-inspection

# Get canonical query recipes for common tasks (every task help://examples lists)
reveal help://examples/codebase --format=json        # Codebase exploration and understanding
reveal help://examples/data --format=json            # Database and structured data inspection — SQLite, MySQL, Excel, JSON
reveal help://examples/debugging --format=json       # Debugging and error investigation
reveal help://examples/documentation --format=json   # Documentation search and analysis — markdown, front matter
reveal help://examples/due-diligence --format=json   # Technical due-diligence workflow — orient, find risk, quantify coupling, blast-radius, duplication, test honesty (run in order)
reveal help://examples/history --format=json         # Prompt history and session discovery across all projects
reveal help://examples/infrastructure --format=json  # Server infrastructure inspection — nginx, SSL, domains, cPanel, AutoSSL, Let's Encrypt
reveal help://examples/quality --format=json         # Code quality and hotspot analysis
reveal help://examples/runtime --format=json         # Runtime environment — env vars, reveal install state
reveal help://examples/security --format=json        # Security review — auth code, complex query construction, certificate expiry, the external attack surface
reveal help://examples/sessions --format=json        # Claude Code and Codex CLI session analysis — tool usage, files, errors, prompt/answer pairs, search
```

**What you get:**
- **Query parameters**: All available filters with types and operators
- **Output schemas**: JSON Schema definitions of adapter outputs
- **Example queries**: Canonical examples for each adapter (an analysis noun's are its subcommand, `reveal ast ./src ...`)
- **CLI flags**: Available command-line flags
- **Elements**: Available element-based queries
- **Notes**: Adapter-specific gotchas, behavior details, and usage patterns

**Use case:** Generate valid queries from schema without hardcoding adapter syntax.

**Example schema output:**
```json
{
  "adapter": "ast",
  "uri_syntax": "reveal ast <path> [--where EXPR]... [--kind KIND] [--view VIEW] [--reveal-type NAME] [--sort FIELD] [--limit N]",
  "filter_fields": {
    "lines": {
      "type": "integer",
      "operators": [">", "<", ">=", "<=", "=="],
      "examples": ["lines>50", "lines<20"]
    },
    "complexity": {
      "type": "integer",
      "operators": [">", "<", ">=", "<=", "=="],
      "examples": ["complexity>10"]
    }
  },
  "example_queries": [
    {
      "uri": "reveal ast ./src --where 'complexity>10'",
      "description": "Find complex functions",
      "output_type": "ast_query"
    }
  ],
  "notes": [
    "Quote --where expressions with > or < operators: --where 'lines>50' (shell interprets > as redirect)",
    "Operators: = (equals), != (not equals), > < (numeric), ~= (regex), .. (range)",
    "Result control: --sort FIELD, --sort=-FIELD (descending), --limit N, --offset M"
  ]
}
```

---

## Core Rule: Structure Before Content

**Always use reveal instead of cat/grep/find for code files.**

❌ DON'T: `cat file.py` (every line, whether you need it or not)
✅ DO: `reveal file.py` (its structure), then `reveal file.py func` (the part you need)

**Right-sized context:** `cat` costs every line whether you need one function or all of them; reveal returns the shape, then the one whole unit you name ([BENCHMARKS.md](BENCHMARKS.md) shows how to measure it on your code).

**The progressive disclosure pattern:**
1. **Broad** - `reveal src/` (directory structure)
2. **Medium** - `reveal src/main.py` (file structure)
3. **Focused** - `reveal src/main.py load_config` (specific function)
4. **Deep** - Read tool on extracted function only (last resort)

**Why this isn't just about tokens:**
Reading structure before content isn't a savings hack — it's how you avoid a confident conclusion built on a fragment. A function read in isolation looks safe to change; the same function read after `reveal calls` shows it's three call sites deep in a hot path. Skipping straight to content gets you an answer, but not one you can trust: it looks the same whether it's right or wrong, because you never saw the shape it sits in. Orient (what's here) → navigate (what's relevant) → focus (show me this) is the order that makes an agent's conclusions checkable — by you, and by the agent itself before it acts.

---

## Subcommands Reference

Reveal has both a **path-based interface** (`reveal <path>` + flags) and a set of **task-oriented subcommands**. Use subcommands when you know what kind of task you're doing — they pre-compose the right flags and produce focused output.

| Subcommand | One-liner | Discover details |
|------------|-----------|------------------|
| `reveal ast [path] [--where EXPR] [--kind KIND]` | Find code elements by properties; repeated --where expressions are ANDed | `reveal ast --help` |
| `reveal git [path[@REF]] [--view VIEW] [--where EXPR]` | Inspect repository history and historical files | `reveal git --help` |
| `reveal json FILE[/KEY] [--where EXPR] [--view VIEW]` | Navigate JSON data, filter array elements or inspect schema, keys and types | `reveal json --help` |
| `reveal sqlite DB[/TABLE] [--view health]` | Inspect a SQLite database: tables, views, rows, schema and integrity | `reveal sqlite --help` |
| `reveal xlsx FILE [--sheet NAME] [--match TEXT] [--powerpivot MODE] ...` | Inspect an Excel workbook: sheets, cells, search, Power Pivot, Power Query, names, connections | `reveal xlsx --help` |
| `reveal env [NAME]` | Inspect environment variables, or one variable, with sensitive values redacted | `reveal env --help` |
| `reveal markdown [path] [--where EXPR] [--match TEXT]` | Find documents by frontmatter/body; inspect links and aggregate fields | `reveal markdown --help` |
| `reveal claude [RESOURCE] [--view VIEW] [--match TEXT]` | Search and read past Claude Code sessions, plans, memory and settings | `reveal claude --help` |
| `reveal codex [RESOURCE] [--since DATE] [--limit N]` | Search and read past Codex CLI sessions and settings | `reveal codex --help` |
| `reveal overview [path]` | Compact project map: scope, components, import relationships | `reveal overview --help` |
| `reveal imports [path]` | Import graph: who imports what (--importers), fan-in, cycles, unused imports, layer violations | `reveal imports --help` |
| `reveal metrics [path]` | Per-file lines, complexity and quality; --view hotspots ranks files; --view provenance tags every file | `reveal metrics --help` |
| `reveal contracts [path]` | Architectural seams: ABCs, Protocols/interfaces, TypedDicts, dataclasses *(11 languages: Python, TypeScript, Java, C#, PHP, Swift, Kotlin, Ruby, Go, Rust, C++)* | `reveal contracts --help` |
| `reveal surface [path]` | External surfaces: CLI commands, HTTP routes, env vars, network calls, FS writes, subprocess calls *(11 languages: Python, TypeScript, Java, C#, PHP, Swift, Kotlin, Ruby, Go, Rust, C++)* | `reveal surface --help` |
| `reveal patches [path]` | Mock/patch pressure in tests, grouped by target; --view pressure joins it with production boundary fan-out *(Python and TS/JS test suites)* | `reveal patches --help` |
| `reveal calls --callers FUNC` | Call graph: callers, callees (--depth N, --detail full), --sort=-callers | `reveal calls --help` |
| `reveal diff LEFT RIGHT[/ELEMENT]` | Compare the structure of two files, directories or git versions, or one element across them | `reveal diff --help` |
| `reveal check <path>` | Run quality rules on a file or directory (--changed RANGE: only the files a git range changed) | `reveal check --help` |
| `reveal health [URI...]` | Health of live resources: SSL, DNS, databases, nginx | `reveal health --help` |
| `reveal pack <path>` | Token-budgeted file list for LLM context; --architecture ranks by import fan-in, --focus TOPIC by relevance (plain pack: file name and recency) (use `--budget`, `--against`) | `reveal pack --help` |
| `reveal help [TOPIC] [--match TEXT] [--limit N]` | Reveal's own help: a guide, an adapter or a topic (help://TOPIC), or a full-text search with --match | `reveal help --help` |
| `reveal dev <command>` | Scaffold adapters/analyzers/rules; inspect effective `.reveal.yaml` config | `reveal dev --help` |
| `reveal offline` | Pre-download tree-sitter grammars for offline/air-gapped use | `reveal offline --help` |

**Rule of thumb:**
- Exploring an unfamiliar codebase → `reveal overview` first, then its targeted imports, metrics or check drill-downs.
- Pre-merge review → `reveal check --changed main..HEAD` (rules on the changed files), plus the `diff://` adapter for structure.
- Building LLM context with a token budget → `reveal pack`.
- Tracing what a function actually does (calls + side-effects) → `reveal calls <path> --callees <func> --depth 2 --detail full`.
- Mapping the system's external boundaries → `reveal surface`.
- Finding testability pressure → `reveal patches src --view pressure --test-paths tests`.
- Building your own adapter, analyzer, or rule → `reveal dev new-adapter|new-analyzer|new-rule`.

---

## Common Tasks → Reveal Patterns

### Task: "Understand unfamiliar code"

**Pattern:**
```bash
# 1. See directory structure
reveal src/

# 2. Pick interesting file, see its structure
reveal src/main.py

# 3. Extract specific function you need
reveal src/main.py load_config
```

**Why this works:** Progressive disclosure. Don't read entire files - see structure first, then extract what you need.

**Example output:**
```
File: main.py (11.4KB, 342 lines)

Imports (5):
  :1      import os
  :2      import sys
  :3      from pathlib import Path

Functions (8):
  :45     load_config(path) [12 lines, depth:1]
  :58     parse_args(argv) [8 lines, depth:1]
  :67     initialize_app(config) [24 lines, depth:2]
  ...

Next: reveal src/main.py load_config       # Extract this function by name
```

**Advanced variations:**
```bash
# Hierarchical view — file-level (classes with methods)
reveal src/main.py --outline

# Control-flow skeleton — function-level (branches, loops, returns)
reveal src/main.py process_request --view flow

# Just function names (fast scan)
reveal src/main.py --format=json | jq '.structure.functions[]?.name'

# Find complex functions first
reveal src/main.py --format=json | jq '.structure.functions[]? | select(.complexity > 10)'
```

**File and element views have distinct domains:**
- `reveal file.py --outline` — file-level class/method hierarchy (structural tree)
- `reveal file.py myfunc --view flow` — function-level control-flow skeleton (if/while/for/return branches)

These answer different questions. The element-level mode is the entry point to all nav flags. See the "Navigate inside a function" task below.

**Token impact:** depends on the target and selected output. See [BENCHMARKS.md](BENCHMARKS.md) for measured comparisons and their methodology.

---

### Task: "Find where X is implemented"

**Pattern:**
```bash
# Find functions by name pattern
reveal ast ./src --where 'name=*authenticate*'

# Find complex code (likely buggy)
reveal ast ./src --where 'complexity>10'

# Find long functions (refactor candidates)
reveal ast ./src --where 'lines>50'

# Combine filters
reveal ast ./src --where 'complexity>10' --where 'lines>50'
```

**Why this works:** AST queries search across entire codebase without reading files. A metadata query returns names, locations and metrics without printing function bodies, so it uses few tokens.

**Available filters:**
- `name=pattern` - Wildcard matching (test_*, *helper*, *_internal, etc.); with a dot, a member's address (`Box.save`, `Box.*`)
- `complexity>N` - Cyclomatic complexity threshold
- `complexity<N` - Low complexity (simple functions)
- `lines>N` - Function line count
- `lines<N` - Short functions
- `kind=X` (or `--kind X`) - Element kind: function, method, class, struct, enum, ...; an async function is a `function`
- `nesting_depth>N` - Nesting depth (complexity indicator)
- `nesting_depth<N` - Shallow nesting
- `decorator=X` - Has a decorator, annotation or attribute named X: `property`, `Override`, C# `HttpGet` (`[HttpGet("{id}"), Authorize]`), PHP `Route` (`#[Route("/x")]`), Rust `derive` (`#[derive(Debug)]`); `System.Obsolete` or `Obsolete` for a qualified name; `*Debug*` globs the source text; `decorator!=X` excludes
- `param_type=X` - Filter by parameter annotation (glob supported: `List*`)
- `return_type=X` - Filter by return annotation (glob supported: `Optional*`)
- `has_annotations=true/false` - `false` = fully unannotated; `true` = at least one annotation
- `callers>N` - Inbound caller count above N (combine with `complexity>10` for prime refactor targets)

**Options beside the filters:**
- `--reveal-type VAR` - Show type evidence for a variable without editing source
- `--view dict-heatmap` - Rank untyped dicts (params, loop vars, locals) by keys read; suggests TypedDict names
- `--view dict-schemas` - Cluster those into shapes shared across files; flags existing TypedDicts readers bypass or that have drifted

`--reveal-type`, `--view dict-heatmap` and `--view dict-schemas` are **Python only**. On a mixed tree they analyze the `.py` files and add a `W-CAP-1` warning naming what was skipped (`analyzes Python only; 12 file(s) in other languages were not analyzed: …`, also in JSON `meta.warnings`). `reveal 'help://languages/<lang>'` lists the Python-only features a language lacks.

**Filter combinations:**
```bash
# Complex AND long (refactor targets)
reveal ast ./src --where 'complexity>10' --where 'lines>50'

# Short AND simple (good examples)
reveal ast ./src --where 'complexity<3' --where 'lines<20'

# All async functions: no kind of their own, so search the text (each hit names its function)
reveal ./src --grep 'async def'

# All properties
reveal ast ./src --where decorator=property

# Test functions (by name pattern)
reveal ast ./tests --where 'name=test_*'
```

**Pattern matching rules:**
- `*` matches any characters: `*auth*` matches "authenticate", "authorization"
- `test_*` matches functions starting with "test_"
- `*_helper` matches functions ending with "_helper"
- Case-sensitive by default

**Example output:**
```
AST Query: src
Filter: complexity>10
Files scanned: 41
Results: 3

File: src/auth/handler.py
  :  45  authenticate_user [67 lines, complexity: 12]
  : 112  validate_token [89 lines, complexity: 14]

File: src/processor/main.py
  : 234  process_request [103 lines, complexity: 15]
```

---

### Task: "Search within a single file"

**Ergonomic convenience flags for within-file operations:**

```bash
# Find functions by name pattern (simple)
reveal file.py --name connection
# Same as: reveal ast file.py --where 'name~=connection'

# Filter by element type
reveal file.py --type function
# Same as: reveal ast file.py --kind function

# Sort results
reveal file.py --sort complexity          # Ascending
reveal file.py --sort=-complexity         # Descending (note the = sign)

# Combine flags
reveal file.py --name test --type function --sort=-complexity
# Same as: reveal ast file.py --where 'name~=test' --kind function --sort=-complexity
```

**Why use convenience flags?**
- **Ergonomic**: Simpler syntax for common operations (80% use case)
- **Familiar**: Similar to grep/find command patterns
- **Progressive**: Use convenience flags for simple queries, `reveal ast` flags for complex ones

**Convenience flags vs `reveal ast` flags:**

| Task | Convenience Flags | `reveal ast PATH` |
|------|------------------|------------|
| Find by name | `--name pattern` | `--where 'name~=pattern'` |
| Filter type | `--type function` | `--kind function` |
| Sort results | `--sort field` | `--sort field` |
| Complex query | ❌ (use `reveal ast`) | `--where 'complexity>10' --where 'lines>50' --sort=-complexity` |

**Example: Replace grep workflow**
```bash
# Old workflow (grep)
grep -n "get_repository" file.py

# New workflow (reveal)
reveal file.py --name get_repository
# Output shows line numbers, complexity, signatures

# With sorting
reveal file.py --name get_repository --sort=-line_count
```

**Matching syntax:** `--name auth` uses a regular expression, like `reveal ast PATH --where 'name~=auth'`; `--where 'name=*auth*'` uses a glob. Quote patterns containing shell operators.

**Scope of `--name`:** matches named code elements only — functions, classes, structs, imports. It does **not** search text content. For text search, use `--grep`. (`--search` was removed; it exits 2 naming `--name`.)

```bash
reveal file.py --name LIVE_SIGNALS        # ← finds nothing (LIVE_SIGNALS is a variable)
reveal ast file.py --reveal-type LIVE_SIGNALS  # ← correct path for variables/constants
reveal file.py --grep LIVE_SIGNALS        # ← finds every line containing the text
```

**`--grep`: text search with structural context**

```bash
# Find text in a file — each hit's line, grouped by enclosing element
reveal doc.md --grep 'EX-12h'       # hits grouped by heading (table cells, body text, anywhere)
reveal file.py --grep 'escape'       # hits grouped by the innermost definition
reveal file.txt --grep 'error'       # hits only (no structure to group by)

# Case-insensitive
reveal doc.md --grep 'config' -i

# Regex
reveal file.py --grep 'def .*_handler'

# Across a directory
reveal src/ --grep 'TODO'            # grouped by file, then by element
reveal docs/ --grep 'TODO' --ext md  # only the files `reveal docs/ --ext md` lists
reveal src/ --name parse --ext ts,tsx  # definitions in those files only (also beside --type function)
reveal src/ --type typescript          # lists a language's files (.ts, .tsx, .mts, .cts); --ext beside it exits 2
reveal src/ --type service            # an element kind wins over an extension of the same name (--ext service lists the files)
```

Each hit is printed as `LINE: text` (the line stripped, cut to 120 characters around
the match) under the innermost definition or the heading it falls in (`Owner.name()`,
`Config (struct)`, `## Title`), so the matched text needs no second call. Each definition is
its own group, two of one name too; a line in none is under `(top level)`. The text view shows the first 100 hits and ends with
`⚠ Truncated hits: showing 100 of N`; `--all` shows every hit, `--max-items N` sets the
cap, and `--head/--tail/--range` pick hits. `--format json` gives every group's `hits`
(`[{line, text}]`) with the definition's `name` and `kind` (`function`, `struct`, `section`; both
null for the lines in none), and is not capped unless you pass `--max-items`. `--format grep`
prints `PATH:LINE:TEXT`, a file's hits in line order.

**`--name` vs `--grep`:**

| Flag | Finds | Output |
|------|-------|--------|
| `--name pattern` | Named elements whose **name** matches (functions, headings, classes) | Element list with line/complexity |
| `--grep pattern` | Every **line** matching the text, grouped by enclosing element | Each hit's line text, by section/function |

**When to use `reveal ast` instead:**
- Multiple conditions: `--where 'complexity>10' --where 'lines>50'`
- Range queries: `--where 'lines=10..50'`
- Boolean logic: `--kind 'class|method'`
- Advanced operators: `!=`, `~=`, `..`

---

### Task: "Review code quality"

**Pattern (use the subcommand form):**
```bash
# Subcommand form (preferred — own --help, clean namespace)
reveal check src/                      # Check directory recursively
reveal check file.py                   # Check single file
reveal check src/ --select B,S         # Bugs & security only
reveal check src/ --format json        # JSON for CI/CD gating

# Named profiles
reveal check docs/ --profile maintenance  # L001, F001, M101: broken links, missing front matter (low: add --severity low), large files
reveal check src/ --profile security      # S, N: hardcoded secrets, Docker images, nginx config
reveal check src/ --profile ci-strict     # B, C, I, M, S, T: bugs, complexity, imports, maintainability, security, types
reveal check src/ --profile recommended   # I001, I002, I005, C901, C902, C905, D001, M501, S001, E501, U501, M101: checked beyond Python
reveal help://profiles                          # list all profiles with rule sets

# Specific file types
reveal check nginx.conf                # Nginx validation (N001-N012)
reveal check Dockerfile                # Docker best practices (S701)
```

**Available rule categories:**
- **B** (bugs) - Common code bugs and anti-patterns (B001-B006)
- **C** (complexity) - Code complexity metrics (C901, C902, C905)
- **D** (duplicates) - Duplicate code detection (D001 exact functions; D005 cross-file literal clusters; D002 similar functions exists but is disabled by default — enable with `--select D002`)
- **E** (errors) - Line length and formatting (E501)
- **F** (frontmatter) - Markdown front matter validation (F001-F005)
- **I** (imports) - Import analysis and dependencies (I001-I008)
- **L** (links) - Link validation and documentation (L001-L005)
- **M** (maintainability) - Code maintainability checks (M101-M105, M501)
- **N** (nginx) - Nginx configuration validation (N001-N012)
- **R** (refactoring) - Refactoring opportunities (R913)
- **S** (security) - Security vulnerabilities (S001, S701)
- **T** (types) - Type annotation issues (T004-T006)
- **U** (urls) - URL consistency and security (U501, U502)
- **V** (validation) - Internal validation rules (V001-V042)

**List all rules (including opt-in):** `reveal help://rules`
**Explain specific rule:** `reveal help://rules/B001`

**Rules that can't run are disclosed, not silently passed.** When a selected rule doesn't apply to a file's language, `check` (single-file and recursive) prints a disclosure before the verdict, and JSON carries it in `summary.scan_disclosures` (`[]` when every selected rule applied):
```
sample.java: ⚠️  W-CAP-1: T006 analyzes Python only; 1 file(s) in other languages were not checked by it: java (1).
sample.java: ⚠️  W-CAP-2: I001 has no unused-import detection for these languages; 1 file(s) were not checked by it: .java (1).
sample.java: ✅ No issues found
```
`check` also prints which rules did not run clean, from the `coverage` block that JSON always carries (per rule: `files.run`, `files.skipped` = not applicable, `files.unavailable`, `reason`). Text shows a rule that was **unavailable** (a prerequisite missing: its "no findings" is not a pass) always, and the rules **not applicable** to some files only when you pass `--select`. An unavailable rule makes the check incomplete (exit 3); one that is not applicable changes nothing:
```
Checks: 1 run, 0 skipped, 0 failed, 1 unavailable
  L001 ran on 1 file, not applicable to 2: target does not match
  N007 unavailable on 1 file: certificate certs/site.pem is not a parsable PEM certificate
```
A file that didn't parse cleanly reports `⚠️  file did not parse cleanly — results may be incomplete or incorrect` and `check` exits 3 (exit codes: 0 no high-severity issue, 1 a high-severity issue, or one of the `--fail-on` level, 2 usage error, 3 incomplete; `--exit-zero` for CI — see the per-command table under Troubleshooting).

**Example output:**
```
src/auth.py: Found 2 issues

src/auth.py:2:1 ❌ B004 @property 'headers' has no return (will return None)
  💡 Add return statement or convert to a method
  📝 @property
def headers(self): ...

src/auth.py:6:9 ⚠️  B006 Broad exception handler with no visible failure signal can hide bugs
  💡 Consider:
  1. Use specific exception types (ValueError, KeyError, etc.)
  2. Add visible logging: logger.warning(f'Ignoring error: {e}') —
     logger.debug() alone is invisible by default and does not count
  3. Add comment explaining why silence is intentional
  4. Re-raise if you can't handle: raise
  📝 except Exception:
            pass
```

**Batches:** normal file/directory checks use `reveal check <path>`; a list of file paths is `reveal check --stdin`. It prints each file's result in text and grep; with `--format json` it prints one document and exits with the aggregate status; `--limit N` and `--max-items N` cap the list as they cap a directory. A list of URIs is checked for health with `reveal health --stdin`. Any other list (paths, URIs, command lines such as `calls src --callers main`) is `reveal --stdin --format json`: one `batch` document, each line's own answer under `results[].data` with the exit that request has alone in `results[].exit_code`, per-exit counts in `summary.by_exit`, and `overall_exit`, the exit of the command (`--only-failures` keeps the entries that exited non-zero, `--summary` drops the entries). A path of either list that is gone, is a directory or is no file reveal reads is passed over: it has no entry, the exit does not change, and `meta.warnings` names it with the code `input_skipped`; a list that reads none of the paths it names exits 2 (an empty list exits 0); a file that is there and cannot be read is `analysis_failed`, exit 3. The direct file flags `--check`/`--lint` and `reveal --stdin --check` were removed: they exit 2 naming the replacement.

**One JSON shape for a file, a directory and a list:** `files[]` holds `file`, `total`, `detections` and `severity_counts` for each file, `summary` the run's totals and `exit_code`, and `coverage` what each rule did. A finding has `line`, `column`, `rule_code`, `message`, `severity`, `suggestion` and `context`. A file that was not fully checked also has `status` (`warning` or `error`) with `detail`, or with `rule_errors` when a rule crashed. A file you name is listed, clean or not; one named alone that cannot be read is `error` with no `files` (exit 3), and in a list an entry with `status` `error`. A directory lists the files with findings or a loss, and has `scope`:
```bash
reveal check src/ --format json | jq '.files[] | select(.total > 0) | {file, total}'
```

**Pipeline usage:**
```bash
# Check all Python files in directory
find src/ -name "*.py" | reveal check --stdin

# Check only changed files in PR
git diff --name-only | grep "\.py$" | reveal check --stdin

# Focus on security issues only
git diff --name-only | reveal check --stdin --select S
```

**Suppressing false positives with `.reveal.yaml`:**

Some rules fire on valid patterns in certain codebases. Use `.reveal.yaml` to suppress selectively rather than disabling globally:

```yaml
# Disable a rule for specific directories (preferred — narrow scope)
overrides:
  - files: "workers/**"
    rules:
      disable: [M102]        # M102: task workers look like dead code but are loaded dynamically
  - files: "plugins/**"
    rules:
      disable: [M102]        # Same: plugin registry loads these at runtime
  - files: "blueprints/**"
    rules:
      disable: [M102]

# Disable a rule globally (use sparingly)
rules:
  disable: [M102]
```

**Common false positive rules and their causes:**

| Rule | False positive trigger | Root cause |
|------|------------------------|------------|
| **M102** | Workers, plugins, blueprints, rule discovery modules | Module loaded dynamically via registry/factory — M102 sees no call sites at analysis time |
| **B005** | `try/except ImportError: …` optional deps | B005 skips imports inside `try/except ImportError` blocks |
| **I001** | `__init__.py` re-exports | I001 skips `__all__`-listed names |

**M102 heuristic detail:** M102 (unused module members) scans call sites within the same file and across the project. It cannot follow `getattr(module, name)()` dispatch, `importlib.import_module` loading, or registration patterns like `RULES = {k: v for k, v in globals().items() if isinstance(v, BaseRule)}`. When you see M102 on a file full of small classes with no direct callers, check whether a registry or factory loads them.

---

### Task: "Find testability pressure"

**Pattern:**
```bash
# Raw patch pressure in tests
reveal patches tests
reveal patches tests --view target --limit 20
reveal patches tests --view test --min 3

# Combined report: test patches + production boundary fan-out
reveal patches src --view pressure --test-paths tests
reveal patches src --view pressure --test-paths tests --limit 20
reveal patches src --view pressure --test-paths tests --format json
```

**Why this works:** Patch-heavy tests often point at production code that mixes runtime boundaries with decision logic. `reveal patches <tests>` shows what tests patch. `reveal patches <src> --view pressure` joins that pressure with production functions that touch network clients, persistence, filesystem state, logging, sleeps, environment/config, process exit, or mutation -- each function's own calls, classified exactly as `--view effects` classifies them, so the two never disagree. *(Supports Python (`unittest.mock`/`pytest`) and TypeScript/JavaScript (Jest/Vitest: `jest.mock`, `vi.mock`, `jest.spyOn`, `vi.spyOn`, `jest.fn`, `vi.fn`, `jest.replaceProperty`). Boundary fan-out half works for all languages. A tree whose only tests are in another language (Go, Java, Rust, ...) is declined as not applicable, exit 0, naming the language, never answered as 0 uses; a mixed tree scans the Python and JS/TS and, once the unread test files outnumber the read ones, discloses them in `test_scope.unscanned` and a `language_not_scanned` warning.)*

**How to interpret it:** This is advisory. Mocking an external API, clock, certificate probe, or filesystem boundary can be correct. High signal comes from repeated private/internal patches or patch pressure that overlaps with high boundary fan-out.

**Follow-up commands:**
```bash
reveal src/module.py function_name --view boundary
reveal src/module.py function_name --view effects
reveal calls src --callees function_name
reveal surface src
```

---

### Task: "Extract specific code element"

**Extraction syntaxes:**
```bash
# By name
reveal app.py process_request          # Extract function by name
reveal app.py DatabaseHandler          # Extract class by name

# Hierarchical (nested elements)
reveal app.py DatabaseHandler.connect  # Extract method within class
reveal app.py Outer.Inner.method       # Multiple nesting levels
reveal lib.rs Foo.bar                  # Rust: method in any `impl Foo` / `impl Trait for Foo`
reveal io.cpp FileAccess.get_bytes     # C++: out-of-line `FileAccess::get_bytes` (bare name works too)

# By line number (from grep, error messages, stack traces)
reveal app.py 73                       # Element at line 73 (or ±10 context window)
reveal app.py :73                      # Same — bare integer and :N are equivalent
reveal app.py :42-80                   # Exact line range

# By position (ordinal)
reveal app.py @1                       # First element (usually function)
reveal app.py @3                       # Third element

# By type + position
reveal app.py function:2               # Second function
reveal app.py class:1                  # First class

# Config, data and docs: any name the outline lists
reveal setup.cfg metadata              # INI/systemd section, header to last key
reveal pyproject.toml tool.poetry      # TOML table (dotted names as listed)
reveal main.tf aws_instance.web        # HCL block, through its closing brace
reveal api.proto User                  # Protobuf message/service/enum
reveal pom.xml dependencies            # XML: every element with that tag (first 10)
reveal nb.ipynb "Code [3]: df = load()"  # Notebook cell as its code
reveal log.jsonl user                  # JSONL records whose "type" is user
reveal README.md "Install"             # Markdown section
```

**Ambiguous names:** a name defined more than once (same-named methods in two
classes, Java overloads, one trait method per `impl`, a markdown heading that
repeats) returns the first definition, with a stderr note listing every
definition (the first 10 of them) and an address that
picks it: the qualified name when that is unique, else its exact `:START-END`
span, which works for nav flags as well. JSON output carries the same list as
`candidates` (an element view's JSON, `--view boundary` and the others, as one
`ambiguous_element` entry of `meta.warnings`, with no stderr note), and MCP
`reveal_element` appends the note.
```
Note: 'pop' matches 2 definitions; showing A.pop (line 2). To pick one:
  reveal a.py A.pop   # line 2
  reveal a.py B.pop   # line 4
```

**When to use each:**
- **Name** - You know what you're looking for
- **Hierarchical** - You see `Class.method` in outline or structure
- **Line number** - Error message says "line 73" or grep found `:73:` — bare integer works too
- **Ordinal** - You ran `reveal file.py` and want "the 3rd one"
- **Type+position** - You want "2nd function" specifically

**Head/tail for exploration:**
```bash
reveal app.py --head 5                 # First 5 functions
reveal app.py --tail 5                 # Last 5 functions (where bugs cluster!)
```

**Why tail is useful:** Inspect the final functions or headings when that is where your target context lies. Position alone does not establish code quality.

**Advanced extraction:**
```bash
# Extract multiple functions (with --format=json)
reveal app.py --format=json | jq '.structure.functions[]? | select(.name | test("^handle_"))'

# Extract a decorated function: by name, by Class.method or by line, the
# extract starts at the first decorator, where the outline's line number does
reveal app.py cached_lookup
```

**Hierarchical view (--outline):**
```bash
reveal models.py --outline

# Output:
# class User:
#   __init__ [5 lines] (line 10)
#   authenticate [12 lines] (line 16)
#   update_profile [8 lines] (line 29)
# class Admin(User):
#   delete_user [6 lines] (line 40)
```

---

### Task: "Navigate inside a function — outline, scope, variable flow, calls, and more"

Progressive disclosure flags for navigating inside functions and flat procedural files. Use when a function (or a large flat file like a PHP controller) is too large to read in full.

**`--view flow` → recognized control-structure skeleton**
```bash
reveal app.py process_batch --view flow

# Output:
# Navigation depth 3
# DEF process_batch  L1→L15
#   FOR  item in items  L3→L12
#     IF  item.active  L4→L12
#     ELIF  item.pending  L7→L12
#       TRY  L8→L12
#       EXCEPT  Exception as e  L11→L12
#   IF  not results  L13→L14
#   RETURN  results  L15
# Rules: --format json (meta.structure_scope.rule, meta.structure_scope.exit_sites)
```
Shows recognized structural nodes. Exit forms may be omitted; inspect `--view exits` separately. Bare `--view flow` includes the recognized skeleton; `--kind` (`if`, `loop`, `try`; repeat it to combine: `--view flow --kind if --kind loop`) selects a source-ordered union without duplicates. `if` includes switch/case and `try` includes handlers/finally. Default depth 3; use positive `--nesting-depth N` to go deeper. Text/JSON disclose depth cuts and recognition scope. File/Markdown outlines remain `--outline`.

**`--scope :LINE` → ancestor context for a line**
```bash
reveal app.py :5 --scope

# Output:
# DEF     L1→L15          DEF  process_batch(items)
#   FOR     L3→L12          FOR  item in items
#     IF      L4→L12          IF  item.active
#
#       ▶ L5: value = transform(item)
```
Useful when a stack trace or grep result gives you a line number and you need to know what scope it's inside. `--format=json` adds a `condition` field per ancestor (the extracted `IF`/`ELIF`/`WHILE` condition text, `null` for `DEF`/`FOR`/`TRY`/`WITH`/etc.) — the same "what gates this line" question, machine-parseable. A function or class entry spans the same unit `reveal FILE NAME` prints, from its doc comment or decorator, so a line on that comment is inside it. On markdown the scopes are the enclosing sections (`H2  L9→L18  Upgrade`), JSON adds each one's `heading_path` and `address`, and text ends with the command that reads the innermost one (`Read the section: reveal doc.md Upgrade::Notes`).

**`--varflow VAR` → read/write trace for a variable**
```bash
reveal app.py process_batch --varflow results   # inside a named function
reveal flat_file.php :1-2000 --varflow '$errormsg'  # flat procedural file (PHP names keep their $)

# Output:
# WRITE     L2:  results = []
# READ      L6:  results.append(value)
# READ/COND L10:  if not results:
# READ      L13:  return results
```
Shows every place the variable is assigned (WRITE), read (READ), or tested in a condition (READ/COND). Works on both named functions and flat/procedural files without a function wrapper.

**`--varflow VAR --cross-calls` → follow variable across function boundaries**
```bash
reveal app.py process_batch --varflow results --cross-calls

# Output (the callee's frame is indented under the call that passes the variable):
# ─── process_batch  var: results ───
#   WRITE     L10:  results = []
#   READ      L14:  results.append(item)
#   READ      L15:  validate(results)
#   READ      L16:  return results
#
#   ↳ validate(results)  [from caller above]
#     READ      L4:  def validate(results):
#     READ      L5:  for item in results:
```
When the tracked variable appears as an argument in a call, recursion enters the callee and tracks the corresponding parameter. DFS with cycle guard. Reveals end-to-end data flow across module boundaries.

**`--narrow VAR` → type-narrowing path for a variable**
```bash
reveal app.py process_request --narrow response

# Output (for `def process_request(response: "Optional[Response]")` guarded by `if response is not None:`):
# response  →  {"Optional[Response]"}
#
# L19    if    if response is not None:                                    → {"Optional[Response]"}
#      ↓  {}
```
Parses `Optional[X]`, `Union[X,Y,None]`, `X|Y` annotations and classifies `isinstance`, `not isinstance`, `is None`, `is not None` guards. Shows the type at each branch. Useful before editing code that handles nullable types.

> **PHP support**: All nav flags including `--varflow`, `--inputs`, `--outputs`, `--view effects`, `--view exits`, and `--view boundary` work on PHP files. Note: PHP `foreach` loop variables (`$k`, `$v` in `foreach($arr as $k => $v)`) are tracked but show as READ instead of WRITE — a minor limitation with no current workaround. `--view boundary` additionally detects PHP superglobals (`$_GET`, `$_POST`, `$_SESSION`, etc.) and surfaces them in a separate ENVIRONMENT section.

**`--callsites` → call sites in a line range**
```bash
reveal app.py process_batch --callsites 7-12          # scoped to lines 7-12
reveal flat_file.php :477-531 --callsites             # flat file, whole element range
reveal app.py process_batch --callsites               # all calls in the function

# Output:
# L9:  retry(item)
# L10:  results.append(value)
# L12:  log_error(e)
```
> **Disambiguation**: `--callsites` (this flag) lists call sites *within a line range* — it's a sub-element analysis tool. `reveal calls` (the noun) is a project-level call graph — use `reveal calls src/ --callers myfunc` to find which functions *across the project* call `myfunc`. Different scope, different question.

**`--around N` → verbatim context centered on a line**
```bash
reveal app.py :123 --around      # ±20 lines (default)
reveal app.py :123 --around 10  # ±10 lines

# Output:
#   118  def helper(x):
#   119      ...
# ▶ 123      critical_call(x)
#   124      ...
```
Eliminates the mental arithmetic of picking a line range when you just know a line number. The `▶` marker points to the target line.

**`--view flow --kind if` → branching skeleton (IF/ELIF/ELSE)**
```bash
reveal flat_file.php :878-2130 --view flow --kind if
reveal app.py process_batch --view flow --kind if

# Output:
# Navigation depth 3
# DEF process_batch  L1→L15
#     IF  item.active  L4→L12
#     ELIF  item.pending  L7→L12
#   IF  not results  L13→L14
# Rules: --format json (meta.structure_scope.rule, meta.structure_scope.exit_sites)
```
Filtered view of `--view flow` showing only conditional branches. Useful before committing to reading a large if/elif/else chain.

**`--view flow --kind try` → exception skeleton (TRY/CATCH/FINALLY)**
```bash
reveal flat_file.php :470-525 --view flow --kind try
reveal app.py process_batch --view flow --kind try

# Output:
# Navigation depth 3
# DEF process_batch  L1→L15
#       TRY  L8→L12
#       EXCEPT  Exception as e  L11→L12
# Rules: --format json (meta.structure_scope.rule, meta.structure_scope.exit_sites)
```

**`--inputs` → candidate inputs to a range**

Undefined reads are candidate inputs, not a complete extraction contract. Recognized binders include closure parameters, with/except/catch targets, comprehension targets, and range-loop variables. A closure, comprehension or catch body keeps its own bindings, so they do not hide a read of the same name outside it. Defaults remain outer reads. Other variable tracking remains name-based; same-named loop or flat-file bindings may merge. Python builtins from the registered vocabulary remain visible as `BUILTIN` (JSON `kind: builtin`); explicit lexical shadows remain candidate inputs. Other languages use only their registered builtin vocabulary. Review source for dynamic names, aliases, and unsupported binding shapes.
```bash
reveal flat_file.php :1136-1463 --inputs
reveal app.py process_batch --inputs --range 20-80

# Output:
# INPUT  size_bytes                    first read L1136  (never written in range)
# INPUT  file_handle                   first read L1148  (never written in range)
```
Shows which variables the range depends on — what would become function parameters if you extracted this block.

**`--outputs` → variables written in range and read after**
```bash
reveal flat_file.php :1136-1463 --outputs
reveal app.py process_batch --outputs --range 20-80

# Output:
# RETURN chunk_upload_success          written L1455, next read L1466
# RETURN is_rate_limit_error           written L1386, next read L1466
```
Suggests variables the caller may need back — what would become return values if you extracted this block. Together with `--inputs`, this supplies candidates to review before extraction; it is not a complete refactoring contract.

> `--outputs` reports values written in the selected range and read afterwards. Selecting a whole function can correctly return no hazards; this is not an inventory of every write. The empty-result message includes a `--varflow` hint.

The current modes are `--view effects`, `--view effects --in-loops`, and
`--view effects --state`. Retired `--sideeffects`, `--fanout`, and `--statewrites`
still run and report replacements. Select one mode; transitive expansion applies
only to ordinary effects (`--depth` 1–5 call hops, default 2). Loop depth is positive structural
nesting, `--nesting-depth` (default 3). Ordinary nontransitive and state modes reject an explicit depth.
Existing JSON mode names and finding shapes remain unchanged.

**`--view effects` → classified side-effect calls (db/http/cache/log/file/sleep/hard_stop)**
```bash
reveal flat_file.php :477-531 --view effects
reveal app.py myfunc --view effects

# Output (flat, in line order):
# L3       db         mysql_query("SELECT * FROM orders...")
# L5       log        error_log("DB failed")
# L6       hard_stop  die("fatal error")
# L9       http       curl_exec($ch)
# L11      sleep      sleep(1)
# L12      file       file_put_contents("/tmp/...")
# L14      env        process.env.API_KEY          <- property read, no ()
```
Shows what external systems a range touches. Useful for assessing blast radius, spotting unexpected I/O, or understanding retry safety. Works on every language in reveal's conformance matrix: Python, PHP, JavaScript, TypeScript, Go, Rust, Java, Kotlin, C#, C, C++, Swift, Ruby.

Two channels feed this. Most effects are **calls**, classified by callee name. But a language's env-read idiom is often a bare **property/subscript access** with no call node anywhere in it — `process.env.FOO` / `process.env['FOO']` (JS/TS), `ENV['FOO']` (Ruby), `os.environ['FOO']` (Python) — which no callee-name taxonomy can ever see. Those are detected by a separate property channel and render without a `()` suffix, since they are not calls; `--format=json` tags each finding `"via": "call"` or `"via": "property"`.

The property channel is deliberately narrow: it matches an explicit allowlist of env bases, case-sensitively, rather than treating member access as an effect by shape. So Ruby's `ENV['X']` (process environment) is reported while `env['X']` (Rack's request hash) is not, and `config.process.env.X` is not mistaken for Node's `process.env`. A bare `process.env` passed as an argument is not itself a key read and is not reported. Call-form env reads (`os.environ.get('X')`, `getenv('X')`, `System.getenv()`) are the call channel's job and are reported once, not twice.

**`--transitive` → follow calls into project-local helpers**
```bash
reveal app.py handle_request --view effects --transitive
reveal app.py handle_request --view boundary --transitive --depth 3
```
Modifier for `--view effects` or `--view boundary`: instead of only the entry function's own body, walks calls into project-local helper functions and reports their effects too — a real interprocedural blast-radius/agentic-exposure read, not just what's written inline. `--depth` controls how many call hops to follow (default 2, max 5). Stdlib/third-party calls are not followed (no source to walk); only project-local functions resolvable in the same codebase.

`--view boundary --transitive` follows classified call effects into callees, while assignment writes are collected only in the entry function. JSON `meta.warnings` carries this assignment coverage limit; text points at it with one `Rules: --format json (meta.warnings)` line. Inputs, builtins, and environment reads also remain entry-function scoped.

In JSX/TSX a component the function only renders (`return <Child/>`) is followed too, because rendering a child runs it. That hop is labelled: text prints `[hop 1] via App → <Child/> (JSX render)`, and `--format=json` carries `<Child/>` as the last `chain` entry instead of a bare name.

**`--view flow --kind loop` → loop skeleton (FOR/WHILE/LOOP/DO) with nesting depth**
```bash
reveal file.py process_batch --view flow --kind loop
reveal file.php :100-500 --view flow --kind loop

# Output:
# Navigation depth 3
# DEF process_batch  L1→L15
#   FOR  item in items  L3→L12
# Rules: --format json (meta.structure_scope.rule, meta.structure_scope.exit_sites)
```
Filtered view of `--view flow` showing only loop nodes, indented by nesting depth. Answers "which loops exist and what do they iterate" without wading through the full control-flow skeleton. Works on every language with supported structural navigation.

**`--view effects --in-loops` → each loop paired with its classified side effects**
```bash
reveal file.py process_batch --view effects --in-loops
reveal file.php :100-500 --view effects --in-loops --format=json

# Output:
# Navigation depth 3
#   FOR  item in items  L11→L14
#     L12      db        cursor.execute(item)
#     L13      http      requests.get(item)
# Rules: --format json (meta.structure_scope.rule, meta.structure_scope.exit_sites)
```
Composes `--view flow --kind loop` + `--view effects`: for each loop, runs the same classified-call scan `--view effects` uses, scoped to just that loop's line range. Purpose-built for N+1 query checks, per-item HTTP fan-out, and retry-safety review — the busywork it removes is manually matching call line numbers back to loop ranges when loops are nested. A loop with no classified effects renders `(no classified side effects)`, not silence, so absence of a finding is visible as a finding.

**`--view effects --state` → persistent/shared-state mutation surface (global/nonlocal/field/env/session/cache/db/file)**
```bash
reveal file.py process_order --view effects --state
reveal file.php :1-800 --view effects --state

# Output:
# L190     field    self.path
# L193     field    self.ref
# L196     field    self.subpath
```
`--outputs` is local-variable/refactor oriented (read-after-write hazards) and `--view effects` is call oriented (plus an env property channel) — neither sees an assignment like `self.x = value`, `$obj->x = value`, or `this.x = value`. `--view effects --state` classifies assignment targets that touch shared state: `field` (any member-access assignment target, any receiver), `env`/`session` (subscript writes to known superglobal bases — `os.environ[...]`, `process.env.X`, `$_SESSION[...]`, `$_COOKIE[...]`), plus `cache`/`db`/`file`/`env`/`session` writes already known to `--view effects`'s call taxonomy, merged in by kind. `db` inherits `--view effects`'s existing imprecision (query calls are included alongside true writes, since CRUD-verb detection isn't attempted) rather than a new classifier. Module-bound container writes such as `STATE[k] = v` and explicit Python/PHP `global` assignments are classified as `global`; explicit Python `nonlocal` mutations and rebindings are `nonlocal`. Python/JS module bindings use lexical declarations, including JS function-hoisted `var` and block-local `let`/`const`; ordinary local containers and parameters stay local. PHP requires an explicit `global` declaration or `$GLOBALS`. Implicit enclosing-container captures without `nonlocal`, PHP reference captures, aliases, imported-object resolution, and dynamic names remain outside this analysis. DB column/table extraction is not provided; an empty result does not establish the absence of shared-state writes. Works on PHP, Python, and JS/TS.

**`--keys VAR` → dynamic key/property access surface**
```bash
reveal file.py normalize --keys config
reveal file.php :1-500 --keys '$row'
reveal file.ts handler --keys payload

# Output:
# enabled  COND L2
# x        READ L3
# y        WRITE L4
```
`--varflow` traces a variable's own reads/writes but collapses everything the variable's keys/properties are used for into generic READ lines on the enclosing statement — `rules.get('enabled', ...)` never shows that the key is `enabled`. `--keys` fills that gap: for the given base variable, it finds subscript access (`config['x']`, `$row['id']`, `payload["id"]`), member/attribute access (`payload.id`, `$obj->x`, optional chaining `payload?.id`), and the dict-get idiom (`config.get('x', default)`, key = first argument, not the method name), then classifies each occurrence as `READ`, `WRITE` (assignment target), or `COND` (used directly in an `if`/`while` condition, including PHP's `isset()`/`empty()` wrapping a subscript). Output groups by key in first-seen order. Works on Python, PHP, and JS/TS.

**`--view exits` → static candidate sites with recorded gates**
```bash
reveal app.py process_order --view exits
reveal flat_file.php :120-340 --view exits

# Output:
# Exit scope: selected callable execution regions
# Exit sites (static)
# RETURN: 3
# RETURN    L21:  return False
#           gate: not token (L20)
#
# RETURN    L24:  return token
#           gate: token.valid (L22)
#           gate: api_ok (L23)
#
# RETURN    L25:  return True
# Rules: --format json (meta.exit_scope.rule, meta.exit_scope.implicit_tail_rule)
```
For exit points (return/raise/throw/die), reports enclosing syntactic conditions. This is static inspection, not a proof of reachability: enclosing branch/handler conditions do not describe every preceding exit, loop iteration or runtime exception. Empty gates remain `gates: []` in JSON without an unconditional-execution label. Empty selections say “No exits recorded in this selection.” Implicit tails are inferred only for the resolved scope, not nested callable scopes; literal source inventories can therefore differ from named-callable selections. Compare with `--view flow --kind if`/`--view flow --kind try` and source before drawing a path conclusion. Navigation capability and grammar coverage vary by language; the selected result reports its scope and limits.

**`--view boundary` → boundary contract: INPUTS / BUILTINS / ENVIRONMENT / EFFECTS**
```bash
reveal app.py process_order --view boundary
reveal flat_file.php handleRequest --view boundary

# Output (PHP example):
# INPUTS (undefined reads):
#   $config                           first read L2
#
# ENVIRONMENT (superglobal reads):
#   $_SESSION                         first read L3
#   $_GET                             first read L4
#
# EFFECTS:
#   db   L5       mysql_query("SELECT * FROM items WHERE user=" . $...)
#   log  L6       error_log("Fetched page " . $page)
```
Composes `--inputs`, `--view effects`, and assignment writes from `--view effects --state` into a single boundary-contract report: what the code receives (INPUTS), what environment state it reads (ENVIRONMENT — PHP superglobals `$_GET`, `$_POST`, `$_SESSION`, etc.), and what it does to the world (EFFECTS). Unshadowed registered builtins appear separately in BUILTINS, omitted when empty; JSON uses findings with `kind: builtin`. Assignment effects include `via: assignment` and render their target without call parentheses. The ENVIRONMENT section is omitted when empty (Python files rarely have superglobals). The highest-value single-flag summary for understanding an unfamiliar code range.

**Most flags work on flat/procedural files:**
```bash
# Flat PHP file — no named function required
reveal legacy_controller.php :878-2130 --view flow --kind if
reveal legacy_controller.php :657-2200 --view exits
reveal legacy_controller.php :1136-1463 --inputs
reveal legacy_controller.php :477-531 --view effects
reveal legacy_controller.php :120-340 --view exits
reveal legacy_controller.php :477-531 --view boundary
```
All flags accept `:LINE-RANGE` or no element (whole-file fallback). Exception: `--scope` and `--around` require a single `:LINE` (a range exits 2). All variable-tracking flags (`--varflow`, `--inputs`, `--outputs`) now work on PHP as well as Python.

**Combining with `--range` to narrow scope:**
```bash
reveal app.py process_batch --view flow --range 7-12   # outline of just lines 7-12
reveal app.py process_batch --varflow value --range 7-12  # trace 'value' in lines 7-12
reveal app.py process_batch --inputs --range 7-12      # deps of a sub-range
```

**Class.method syntax works with all nav flags:**
```bash
reveal app.py MyClass.process --view flow
reveal app.py MyClass.process --varflow result
reveal app.py MyClass.process --view exits
```

**Workflow — large function investigation:**
```bash
# 1. Get the skeleton
reveal app.py process_batch --view flow

# 2. Identify the suspicious branch (say lines 7-12)
reveal app.py process_batch --callsites 7-12      # what does it call?
reveal app.py process_batch --varflow value   # how does 'value' flow through?
reveal app.py :9 --around                    # see ±20 lines around line 9

# 3. Read only what you need
reveal app.py process_batch --range 7-12      # full source of that branch only
```

**Workflow — refactoring pre-flight (extract function):**
```bash
# Planning to extract lines 1136-1463 into a function?
reveal flat_file.php :1136-1463 --inputs        # → candidate parameters; check bindings
reveal flat_file.php :1136-1463 --outputs   # → candidate return values
reveal flat_file.php :1136-1463 --view exits       # → check for unexpected early exits
```

---

### Task: "Navigate JSON/JSONL files"

**Pattern:**
```bash
# Access nested keys
reveal json://config.json/database/host

# Array access
reveal json://data.json/users/0
reveal 'json://data.json/users[-1]'      # Last item

# Array slicing
reveal 'json://data.json/users[0:5]'     # First 5 items
reveal 'json://data.json/users[-3:]'     # Last 3 items

# Get structure overview
reveal json config.json --view schema

# Make grep-able (gron-style)
reveal json config.json --view flatten

# JSONL: Get specific records
reveal conversation.jsonl --head 10    # First 10 records
reveal conversation.jsonl --tail 5     # Last 5 records
reveal conversation.jsonl --range 48-52 # Records 48-52
reveal conversation.jsonl 42           # Record 42 (as --range 42-42 does)
```

**JSONL is different:** Each line is a separate JSON object (common for logs, LLM conversations, datasets). `--head`, `--tail`, `--range` pick the records shown; the whole file is parsed either way. With none, the view shows the first 10 and says so.

**`reveal json` prints the file's values as they are, passwords and tokens included** (only `env` and the config views of the agent adapters mask). Do not point it at a secret you do not want in your transcript.

**`reveal json` views (`--view`):**
- `--view schema` - Show JSON structure (types, keys)
- `--view flatten` - Gron-style output (greppable)
- `--view keys` - List all keys at current path

**Example outputs:**
```bash
# reveal json config.json/database
{
  "host": "localhost",
  "port": 5432,
  "name": "mydb",
  "credentials": {
    "user": "admin",
    "password": "hunter2"
  }
}

# reveal json config.json --view flatten
json.database.host = "localhost"
json.database.port = 5432
json.database.name = "mydb"
json.database.credentials.user = "admin"
```

---

### Task: "Review pull request / git changes"

**Pattern (`reveal review` was removed: `check --changed` plus `reveal diff`):**
```bash
# Rules on the files a range changed
reveal check --changed main..feature
reveal check --changed HEAD~3..HEAD      # Last 3 commits
reveal check --changed HEAD              # Uncommitted changes
reveal check ./src                       # A directory, whole tree

# Structure of the same range
reveal diff git://main/. git://feature/.

# Manual approach (more control)
git diff --name-only | reveal --stdin --outline   # Structure of changed files
git diff --name-only | grep "\.py$" | reveal check --stdin  # Quality check
reveal check src/changed_file.py
reveal src/changed_file.py changed_function
```

**`reveal check --changed RANGE` output:** the same report as `reveal check <dir>`, over the files the range changed under PATH (default `.`). `scope.changed` in JSON, and a `Scope:` line in text, name the range and how many files git listed, so a clean result cannot be read as a whole-tree pass. Hotspots and complexity: `reveal metrics <path> --view hotspots` and `reveal ast <path> --where 'complexity>10' --sort=-complexity`.

**`reveal check --changed` is a CI gate.** Exit codes are `check`'s: `0` no high-severity finding, `1` one or more (`--fail-on low` counts them all), `2` an unusable range (unknown revision such as `main..nosuchbranch`, not inside a git repository), `3` git could not list the changed files (no merge base in a shallow clone, git not installed), or a file could not be checked, so an empty result is not proof of a clean change. `--fail-on none` reports findings without failing.
```bash
reveal check --changed main..feature --format json | jq -e '.summary.total_issues == 0'
```

**Advanced workflows:**
```bash
# Compare with main branch
git diff main --name-only | reveal --stdin --outline

# Check only modified (not new) files
git diff --name-only --diff-filter=M | reveal check --stdin

# JSON output for CI/CD gating (exit 0 clean / 1 findings / 2 invalid range / 3 incomplete)
reveal check --changed main..feature --format json
reveal check --changed main..feature --format json | jq -e '.summary.total_issues == 0'

# Check security on new files only
git diff --name-only --diff-filter=A | reveal check --stdin --select S
```

---

### Task: "Investigate git history, blame, and commit diffs (git://)"

**git:// adapter — structured git archaeology without leaving reveal-land.**

```bash
# See what a commit actually changed (diff view — most common investigation entry)
reveal git://src/auth.py@abc1234 --view diff
reveal git://src/auth.py@abc1234 --view diff --context 5           # more context lines
reveal git://src/auth.py@abc1234 --view diff --element login       # only hunks touching login()

# See file structure at a historical ref (not raw dump — analyzer runs on blob)
reveal git://src/auth.py@abc1234                                  # structure at that commit
reveal git://src/auth.py@abc1234 --detail raw                         # previous raw behavior

# File history — commits that touched a file
reveal git src/auth.py --view history --limit 20
reveal git src/auth.py --view history --where author=Alice --limit 10
reveal git src/auth.py --view history --merges off             # exclude merge commits

# Pickaxe search — history where a string appears in the diff
reveal git src/auth.py --view history --where 'content~=AuditLog'       # commits that added/removed AuditLog
reveal git src/auth.py --view history --where 'content~=CURLOPT_TIMEOUT' --merges off

# Element-scoped history — commits that actually changed a specific function
# Runs analyzer per commit — use --limit N to keep it fast
reveal git src/auth.py --view history --element process_payment
reveal git src/auth.py --view history --limit 10 --element process_payment

# Date filtering
reveal git src/auth.py --view history --where 'date>2026-04-01'
reveal git src/auth.py --view history --where author=Priya --since 2026-01-01

# Blame — who owns which lines
reveal git src/auth.py --view blame                            # summary by contributor
reveal git src/auth.py --view blame --element process_payment   # blame scoped to function
reveal git src/auth.py --view blame --element L128-L162         # blame for explicit line range

# Noise-commit suppression — strip mass-formatting commits from blame
# Auto-ignored by default: .git-blame-ignore-revs + noise heuristic (>50% hunks, noise message)
reveal git src/auth.py --view blame --auto-ignore off           # disable auto-ignore, see raw blame
reveal git src/auth.py --view blame --ignore-commits 69b0093    # explicit suppress (stacks with auto)
reveal git src/auth.py --view blame --ignore-commits 69b0093,f5fcac0    # multiple explicit
reveal git src/auth.py --view blame --ignore-commits 69b0093 --auto-ignore off  # explicit only

# The motivating combined pattern: who really changed this function, ignoring formatting?
reveal git src/auth.py --view blame --element process_payment --auto-ignore off

# Ownership — commit-share over a file, directory, or whole repo
reveal git src/auth.py --view ownership                        # primary author, contributor count, last touch
reveal git src/ --view ownership                              # aggregate ownership of a directory
reveal git . --view ownership                                # whole-repo ownership
reveal git src/auth.py --view ownership --merges on             # include merge commits (excluded by default)
reveal git . --view ownership --scan-limit 500                      # cap the history walk on huge repos
```

**When to use each mode:**
- `--view diff` — "what exactly did this commit change?" (replaces `git show`)
- `--view history --element func` — "when was this function changed and by whom?" (replaces file history + manual grep)
- `--view history --where 'content~=X'` — "which commits introduced or removed this string?" (pickaxe search)
- `--view blame` — "who really owns these *lines*?" (surviving-line attribution; noise commits auto-suppressed; use `--auto-ignore off` for raw)
- `--view ownership` — "who owns this file/dir/repo by *commit-share*?" (primary author, contributor count, last touch — the input to a bus-factor / key-person read)
- `--view blame --element L128-L162` — blame for a procedural file or specific line range (no named element needed)

**Blame vs. ownership:** `--view blame` is line-level (who wrote the *surviving lines* of one file). `--view ownership` is commit-level and aggregates across a directory or repo (who has *committed* most). For a bus-factor map, compose `--view ownership` per critical module — the fan-in ranking and key-person verdict are the consumer's call, reveal just surfaces the shares.

**Shallow clone warning:** On a `--depth 1` clone (common for CI and security-review scans), `--view blame` and `--view ownership` print `⚠ Shallow clone detected — attribution is limited to the fetched history`. Run `git fetch --unshallow` first to get accurate key-person / bus-factor data.

**Performance note:** `--view history --element func` runs the analyzer once per commit per file. Use `--limit 10` or `--limit 20` for large file histories.

---

### Task: "Understand file relationships"

Use each view for its question:

```bash
# Forward import graph: what modules does this tree import?
reveal imports src/

# Reverse imports: what depends on this module?
reveal imports src/ --importers validators.py

# Declared contracts and their implementations (for supported contract kinds)
reveal contracts src/

# Rank modules by incoming import edges (fan-in)
reveal imports src/ --sort=-fan-in

# Named functions in the tree
reveal ast src/ --kind function

# Module edges: each module under src/ with the files that import it (calls --modules is its retired spelling)
reveal imports src/ --scope path --importers
```

For a class hierarchy within one file, use `reveal app.py --outline`.
`contracts` lists implementers of detected contracts; it is not a general subclass search.
Import and call graphs are static approximations with different scope and resolution rules;
inspect their warnings and confirm important edges in source.

---

### Task: "Trace function call graph"

**Pattern:**
```bash
# Cross-file: who calls a function across the entire project? (reverse)
reveal calls src/ --callers validate_item

# Cross-file: what does a function call? (forward, builtins hidden by default)
reveal calls src/ --callees validate_item

# ... and what those call, level by level, with params and effects (not measured: W-CALLS-9)
reveal calls src/ --callees validate_item --depth 2 --detail full

# Include Python builtins — useful to audit for eval/open/exec
reveal calls src/ --callees validate_item --builtins

# Transitive: callers-of-callers (2 levels)
reveal calls src/ --callers validate_item --depth 2

# Graphviz dot output (pipe it to dot for SVG: | dot -Tsvg > callgraph.svg)
reveal calls src/ --callers main --format dot

# Coupling metrics: rank all functions by how many unique callers they have
reveal calls src/ --sort=-callers             # Top 10 most-called functions
reveal calls src/ --sort=-callers --limit 20      # Top 20
reveal calls src/ --sort=-callers --builtins  # Also rank builtins and library methods (dict.get)

# The same queries as a subcommand: one flag per query key, equal JSON
reveal calls src/ --callers validate_item --depth 2
reveal calls src/ --sort=-callers --limit 20
```

One mode per request (`--callers`, `--callees`, `--sort`, or the retired `--modules`): two exit 2 and name
both, and a malformed value (`--depth abc`, `--limit -1`, `--callers a.py:f`, `--detail full` without `--callees`)
exits 2 naming the parameter. The retired `--target` and `--root` exit 2 naming
`--callers` and `--callees NAME --depth N`. A name that names nothing (callees: no definition;
callers: no definition and no call site) exits 2 with the empty answer. Exit 3 means a file or
directory could not be read, or a file has syntax tree-sitter could only recover from (`parse_recovered`, as in
`reveal ast`); the answer still prints with its warning naming the files, and such a tree never claims a name is
absent. A callee walk beyond depth 1
and `detail` are not measured in any language (W-CALLS-9; the JSON `walk_rule` and the text `Rules:` pointer disclose
so), a scanned call-source language with no recall snapshot (Elixir, Objective-C) withholds the confidence (W-CALLS-10), and so does a scope with no source file counted (W-CALLS-12).

**Two commands — different scopes:**

| Command | Scope | Use For |
|---------|-------|---------|
| `reveal calls src/ --callers fn` | Cross-file, whole project | "Who calls fn anywhere?" (reverse) |
| `reveal calls src/ --callees fn` | Cross-file, whole project | "What does fn call?" (forward, builtins hidden; add `--builtins` to include) |
| `reveal calls src/ --sort=-callers` | Cross-file, whole project | "Which functions are called most?" (coupling metrics) |
| `reveal ast src/ --kind function` | Per file | Each function's `calls`/`called_by` lists (JSON) |

AST's call filters `calls=`, `callee_of=` and `show=calls` are retired: each exits 2
naming `reveal calls --callers`/`--callees` (or `--grep` for a `calls=*pattern*`).

**JSON output — call fields per function:**
```bash
reveal ast src/auth.py --kind function --format=json | \
  jq '.results[] | {name, calls, called_by}'
```

Fields:
- `calls` — outgoing calls from this function
- `called_by` — within-file callers
- where each call lands across files: `reveal calls <path> --callees FILE:NAME --depth 2` (`resolved_calls` is retired)

**See also:** `CALLS_ADAPTER_GUIDE.md` for full `reveal calls` documentation.

**Execution narrative — the callee walk with `--detail full`:**

```bash
# Level-by-level: what main calls, what those call, with params and classified side effects
reveal calls src/ --callees main --depth 2 --detail full
reveal calls src/ --callees src/app.py:main --depth 2      # FILE:NAME picks one file's definitions
```

Each node shows its `file:line` (or an `[external]` / `[ambiguous: …]` marker), and with
`--detail full` its `params:` and `effects:` (hard_stop, db, http, cache, file, env, log, sleep). Each
definition is expanded once, at the shallowest level it is reached; a later edge to it says
`(expanded above/below)`. A callee name with several definitions resolves to the one in the
caller's file, then the one the caller imports; otherwise it is ambiguous and not expanded. Walks
beyond depth 1 and `--detail full` are not measured (W-CALLS-9).

`reveal trace --from FUNC` and `trace://<path>?from=FUNC` are retired and removed: both exit 2 naming
`reveal calls --callees FUNC --depth N --detail full`.

---

### Task: "Add a custom analyzer for a new file type" (plugin auto-discovery)

Create a file named `*_analyzer.py` in `.reveal/analyzers/` (project-local, loaded only for a trusted project: `REVEAL_TRUST_PROJECT_PLUGINS=/path/to/project`) or `~/.reveal/plugins/` (user-global):

```python
# .reveal/analyzers/myformat_analyzer.py
from reveal.base import FileAnalyzer
from reveal.registry import register

@register('.myfmt', name='MyFormat', icon='📄')
class MyFormatAnalyzer(FileAnalyzer):
    def get_structure(self, **kwargs):
        content = self.path.read_text()
        return {'type': 'myformat', 'lines': len(self.lines)}
```

On the next `reveal` run, `.myfmt` files are handled by `MyFormatAnalyzer` automatically — no source edits, no registration step. A plugin file that fails to import is skipped without crashing, and the answer says so: a `plugin_warning` entry in `meta.warnings` with `--format json`, one `warning:` line on stderr otherwise.

---

### Task: "Is this function used? (dead code)"

**Pattern:**
```bash
reveal calls src/ --callers validate_item          # every caller the index sees, with file and line
reveal calls src/ --callers validate_item --depth 2  # and their callers
```

For a whole-project dead-code list use the language's own tool: vulture (Python), knip (JS/TS), staticcheck or deadcode (Go), rustc `dead_code` (Rust), Roslyn IDE0051 (C#), Periphery (Swift), Psalm (PHP). `calls --uncalled` was removed (exit 2): bare-name matching measured too imprecise to list candidates.

**Interpreting absence of evidence:** "No callers found" means no *static* callers were detected in the scanned path. It does not mean the function is dead: runtime dispatch (callbacks, plugin loaders, framework hooks, `getattr`-based dispatch) may call it without leaving a static trace. A function referenced without being called (a callback, `&Class::method`, `X::m`, `+= OnEvent`, a JSX component, a Ruby `before_action :x` symbol) counts as used. When `.gitignore` hid the whole scanned tree, the empty answer carries `⚠ No files left to analyze: N entries hidden by .gitignore (use --respect-gitignore off to show)` (a `scope_hidden` warning in JSON `meta.warnings`); `reveal imports`, `reveal surface` and the retired `depends://` say the same.

---

### Task: "Find what depends on a module (reverse import graph)"

**Pattern:**
```bash
# Codebase-wide fan-in ranking — which files are most central?
reveal imports src --sort=-fan-in
reveal imports src --sort=-fan-in --limit 10

# Who imports this specific file? (each importer with its import line)
reveal imports src/utils.py --importers

# Who imports anything in models/?
reveal imports src/models --importers

# Full module graph in GraphViz DOT format
reveal imports src --importers --format dot | dot -Tsvg > deps.svg
```

**Key use cases:**
- **Architectural orientation** — three complementary views from the import graph:
  - `reveal imports src --sort=-fan-in` — ranks every file by importer count. High fan-in = core abstractions (change carefully); zero = entry points or dead code.
  - `reveal imports src --entrypoints` — lists only the fan-in=0 files, sorted by fan-out. High fan-out = real CLI/runner; zero = likely dead code.
  - `reveal imports src --components` — scores each directory as a component: cohesion (how self-contained), coupling (incoming/outgoing), top bridge file. Low cohesion = not a real component. Cohesion is `null`/`n/a` (with `cohesion_reason` and one `cohesion_rule`) for a directory mostly in Go, Java, Kotlin, C#, Scala or Swift: same-package files need no import, so the number would be a structural 0.
- **Impact analysis before refactoring** — before changing `utils.py`, run `reveal imports src/utils.py --importers` to see every direct importer
- **Safe deletion** — verify `count: 0` (via `--importers`) before removing a module

**How the tools relate:**

| Tool | Question | Granularity |
|------|----------|-------------|
| `reveal imports src --sort=-fan-in` | Which files are most central? | Codebase ranking |
| `reveal imports src --entrypoints` | Where does execution start? | Fan-in=0 subset |
| `reveal imports src --components` | Which directories are real components? | Per-directory |
| `reveal imports src/module.py --importers` | What exactly imports this file? | Per-file reverse |
| `reveal imports src` | What does each file import? | Forward, all files |
| `reveal calls src/ --callers fn` | Who calls this function? | Function level |

Use the three `reveal imports` views for orientation; `--importers` for targeted impact analysis before a specific change. `depends://` was the retired spelling of `--importers`; it was removed and exits 2 naming it.

**Which edges count:** every view counts function-level (lazy) imports except `--circular` (and `meta.has_cycles`), where a lazy back-edge is not an import-time cycle. `--lazy exclude` gives the load-time (architecture) view, `--lazy include` makes `--circular` count lazy edges, `--lazy only` shows only them. Each answer prints its rule: a `Rule:` line in text, `edge_rule` in JSON. Python, PHP, JavaScript, TypeScript, TSX and Rust record import scope (a Rust `use` in a closure outside every `fn` stays unclassified). Ruby qualifies a bounded [literal-loader subset](adapters/IMPORTS_ADAPTER_GUIDE.md#which-edges-count-lazy); unsupported and convention edges remain unclassified and disclosed, retained by `exclude` and omitted by `only`.

**Enforce architectural layers (`--violations`):**
```bash
reveal imports src --violations
```
Flags any import that crosses a layer boundary in the wrong direction (e.g. domain importing infrastructure). Requires `architecture.layers` in `.reveal.yaml`; the prefixes are relative to the path asked about:
```yaml
architecture:
  layers:
    - {name: presentation, paths: [api, views], allow_imports: [services]}
    - {name: application, paths: [services], allow_imports: [models]}
    - {name: domain, paths: [models], allow_imports: []}   # imports nothing outside itself
    - {name: infrastructure, paths: [db, cache], deny_imports: [api, views]}
```
Output: one `importer -> imported  [layer] reason` line per violation. Clean output = ✅ no violations.

**Scan root tip**: scan from the project root (not a subdirectory) when imports use absolute package paths (e.g. `from myapp.utils import x`). Scanning too deep causes the resolver to miss edges, producing false fan-in=0 entries.

**Limitations:** Dynamic imports (`importlib.import_module`) and `TYPE_CHECKING`-only imports are not tracked (same as `reveal imports`); function-level `import` statements are counted. Static resolution can miss edges or infer false edges, especially through name-based fallbacks. Confirm consequential relationships in source.

**Interpreting absence of evidence:** An empty `--importers` answer means no *static* importer was found in the scanned path. Dynamic imports (plugin loaders, `importlib.import_module`, `__import__`) are not tracked and will not appear here; an `import` statement inside a function is tracked. Confirm a module is truly unused before deleting it if the codebase uses runtime import patterns.

---

### Task: "Find complexity hotspots"

**Pattern:**
```bash
reveal metrics . --view hotspots                         # Worst 10 files by hotspot score
reveal metrics ./src --view hotspots --limit 20            # Top 20 files
reveal metrics . --view hotspots --fail-on findings      # CI gate: exit 1 on quality <70 or complexity >20
reveal ast . --where 'complexity>=10' --sort=-complexity --limit 10 --format json   # Most complex functions
reveal ast . --where 'complexity>=15' --sort=-complexity --limit 10 --format json   # Raise the threshold
```

**Output:** `metrics --view hotspots` ranks files by hotspot score (low quality, high average complexity,
long or deeply nested functions, churn), each with its quality score, issues and a path-only
`provenance` tag (`test`, `vendor`, `minified` or `first_party`). `summary.has_findings` is true when
any analysed file has quality below 70 or a function with complexity above 20, taken over every analysed
file before filters and cuts; `--fail-on findings` exits 1 on it, the default `--fail-on none` reports it.
The `reveal ast` query ranks functions by cyclomatic complexity across the tree (text keeps that global order
and names the file on each row, as JSON does).

`reveal hotspots` (and `hotspots://`) was removed and exits 2 naming these two commands; `--files-only` is
`metrics --view hotspots`, `--functions-only` the `reveal ast` query (`--min-complexity N` is `complexity>=N`,
`--top N` is `limit=N`). Its `has_test_hint` field has no replacement: it was an unmeasured test-name
heuristic, not coverage; use the language's coverage tool.
See the [metrics guide](adapters/METRICS_ADAPTER_GUIDE.md#findings-gate).

**Use case:** Identify the 10 worst files in a codebase — start technical debt work here. Output is the data behind the Hotspots section of the removed `reveal review`.

---

### Task: "Orient in a codebase"

```bash
reveal overview .                  # Compact map: scope, components, imports
reveal overview ./src              # Scope to a subdirectory
reveal overview . --limit 10       # Expand graph rows and nested cycle details
reveal overview . --limit 0        # Every graph row, uncapped
reveal overview . --imports off    # Explicit scope-only map
reveal overview . --format json    # The same bounded map for tools
```

The map shows recognized code-file/language counts, components ranked by covered
files, positive fan-in relationships, active static entrypoint candidates and
cycle evidence. Counting rules, hidden-entry units, unsupported inputs, losses
and cuts explain its coverage. Use targeted commands for full import views,
metrics, function complexity, checks or history. It does not run those assessments.

For due diligence, orient first, gather the relevant deeper evidence, then make
a judgment. A bounded static map does not establish runtime behavior or safety.
Compare the live working tree with a ref using `reveal overview . --against HEAD`.
This selects `overview_diff` and required snapshot analysis; invalid refs exit 2,
incomplete comparisons exit 3. See the [overview guide](adapters/OVERVIEW_ADAPTER_GUIDE.md).

---

### Task: "Compare architecture with a Git ref"

```bash
reveal overview src/ --against HEAD
reveal overview src/ --against v1.2.0 --format json
reveal overview src --against HEAD --limit 5 --format json
```

The tracked base is materialized read-only; the live working tree is the head,
including uncommitted changes. The canonical answer is `overview_diff`, with
fan-in/out, cycle, coupling, active-entrypoint and complexity-centroid deltas.
`analysis` names what was compared and whether each side's imports and complexity were complete.
Missing required evidence, including capped import discovery, makes deltas
unavailable and exits 3; invalid resources or refs exit 2.

Comparison `--limit` controls the centroid population: four times the limit,
twenty at the default five, and the whole population at `--limit 0`. Identical-tree
proof has null unmeasured centroid base/head values and proved zero change. Omit
ordinary-only imports/all/verbose controls, even explicitly false values. URI refs percent-decode once and preserve
plus; encode literal percent as `%25`. See the
[overview guide](adapters/OVERVIEW_ADAPTER_GUIDE.md) for controls and limits.

`architecture` and `architecture://` were retired aliases of `overview`; both were removed
and exit 2 naming it. The old risks and next-commands brief is removed too. Use the compact map above for pre-edit orientation,
then gather targeted import, metrics, AST, check and history evidence.

---

### Task: "Build a token-budgeted context snapshot with architecture awareness"

**Pattern:**
```bash
reveal pack ./src --architecture            # Boost core abstractions; prepend architecture brief
reveal pack ./src --architecture --budget 6000
reveal pack ./src --architecture --content  # Architecture hint + structure content per file
reveal pack ./src --against main --architecture --budget 8000  # PR context + arch hint
```

**`--architecture` does two things:**
1. Queries the `reveal imports` fan-in data and boosts widely-imported files in the priority score (fan-in ≥1: +1pt, ≥5: +3pt, ≥15: +5pt); fan-in counts all static import edges except `TYPE_CHECKING` ones, function-level imports and test importers included, and the output states that rule (`edge_rule` in JSON, named by the text's `Rules:` line)
2. Prepends an **Architecture Hint** before the tier list:
```
── Architecture Hint ──
Entry points:      main.py
Core abstractions: utils/__init__.py(39)  base.py(27)  registry.py(14)
```

**Use case:** When starting work on an unfamiliar codebase — `--architecture` ensures the token budget is spent on structurally important files (widely depended-on abstractions), not just recently modified ones. Combine with `--content` for a single self-contained agent context.

---

### Task: "Check dependency health"

**Pattern:**
```bash
reveal imports . --external                     # Third-party and stdlib packages by use
reveal imports ./src --circular                 # Circular dependency groups (load-time edges)
reveal imports . --unused                       # Unused imports with file:line
reveal imports . --circular --fail-on findings  # CI gate: exit 1 on a cycle
```

**Output:** `--external` is the package table (`external_packages` in JSON: uses per package and the languages importing it) · `--circular` the cycle groups, with the rule they count (`Rule:` line, `edge_rule` in JSON) · `--unused` each unused import with file:line. `reveal deps` and `deps://` were the retired one-page dashboard of all three; they were removed and exit 2 naming `reveal imports`.

**Exit codes:** 0 (completed, default `--fail-on none`) · 1 (`--fail-on findings` and the `--circular`, `--unused` or `--violations` answer has a row) · 2 (invalid request) · 3 (required analysis/output incomplete or failed, before any gate). Gates use full counts before text or JSON projection.

**Use case:** Before a release or major refactor — confirm no accidental circular imports crept in, surface unused imports to clean up, see dependency surface area at a glance.

---

### Task: "Map every external surface of the system"

**Pattern:**
```bash
reveal surface .                        # CLI commands, HTTP routes, env vars, network calls, FS writes
reveal surface src/ --kind http         # Filter to HTTP routes only
reveal surface src/ --kind env          # Filter to env-var reads only
reveal surface . --format json          # Machine-readable, for diffing across versions
reveal surface . --tests exclude        # Production surface only — excludes test files/dirs
reveal surface src/ --tests exclude --kind sdk  # SDK egress, production code only (security review)
reveal surface . --view dir --dir-depth 2  # Which layers touch which boundary kinds (per-directory counts)
reveal surface src/ --kind subprocess   # Shell/process execution only (subprocess, exec, system, popen, ...)
reveal surface . --limit 20             # At most 20 rows per category (JSON too; total stays uncut)
```

**What it finds:** CLI entry points, HTTP routes, environment variable reads, network egress, filesystem writes, subprocess calls — per language: Python (Click/argparse, Flask/FastAPI/Django, requests/urllib/sockets), TypeScript (Express/NestJS routes, fetch/axios), Java (Spring routes, `System.getenv`), C# (ASP.NET routes, `Environment.GetEnvironmentVariable`), PHP (Laravel/Symfony/WordPress routes — `register_rest_route` paths evaluated through `$this->namespace`/`sprintf`, unresolvable parts kept as `{$expr}`; `getenv`/`$_ENV`), Swift (Vapor routes, `@main`/CLI entry), Kotlin (Ktor/Spring routes, `fun main`), Ruby (Sinatra routes; a Rails `routes.draw` block interpreted as the DSL — `resources`, `namespace`/`scope`, `member`/`collection`, engine mounts across files, env-gated routes tagged with their `condition`; `ENV[...]`/`ENV.fetch`, gem-taxonomy requires), Go (Gin/Echo/Chi/net-http routes, `os.Getenv`/`os.LookupEnv`, `func main`, module-taxonomy imports), Rust (Actix/Rocket `#[get]` + Axum `.route` + Actix `web::resource`/`web::scope` routes, `env::var`, `fs::write`, `fn main`, use-crate taxonomy), C++ (cpp-httplib/Crow routes, `getenv`, `ofstream`/`fopen`, `int main`, `#include` taxonomy; `.h`-declared decls not reached — warns honestly). *(Supported: Python, TypeScript, Java, C#, PHP, Swift, Kotlin, Ruby, Go, Rust, C++. On other languages it returns an explicit "not supported" note rather than a silent zero.)* Stdlib socket clients count as `network` rows too (client side only: Go `net.Dial`, Rust `TcpStream::connect`, Ruby `TCPSocket`, C# `TcpClient`, Swift `URLSession`).

**Per-category coverage.** Not every category is implemented for every supported language. When the scan includes a language/category pair with no detector, the report says so instead of showing a clean zero:
```
Not implemented for scanned languages (a 0 here is not a clean result):
  cli: PHP, Ruby
  mcp: C++, C#, Go, Java, Kotlin, PHP, Ruby, Rust, Swift
```
Asking for one such category where no scanned language has its detector (`reveal surface main.go --kind mcp`) declines (`applicable: false`, exit 0) and names the languages that do detect it, instead of answering a count of 0.
Files that could not be parsed are named, not counted as clean: `N file(s) could not be parsed and contribute no entries: …` (JSON `unparsed_files`, warning `W-SURFACE-2`).
Files tree-sitter parsed only by guessing across an ERROR region are named too (`recovered_files`, warning `W-SURFACE-3`); each entry inside such a region carries `in_error_region` (text: `[parse-recovered]`) -- treat it as possibly fabricated.

**`--tests exclude`:** Prunes test directories (`tests/`, `test/`, `spec/`, `__tests__/`, any dir starting with `test` or `spec`) and test files (`test_*.py`, `*_test.py`, `conftest.py`, `*.test.ts`, `*.spec.ts`, etc.) before scanning. Useful for security/architecture reviews where test scaffolding adds noise. `meta.known_limits` in JSON output records the exclusion.

Both surface spellings emit `type: surface_scan` and support human-primary
`--output json=PATH`. Direct requests follow the
[declared execution policy](development/OUTPUT_CONTRACT.md#declared-execution-policy);
`--fail-on none` does not suppress unparsed/recovered input. See the
[surface guide](adapters/SURFACE_ADAPTER_GUIDE.md#execution-and-compatibility) for migration details.

**Use case:** Pre-deploy boundary audit, security review, or "what does this service expose / depend on?" When a config value, env var, or external endpoint changes, `reveal surface` tells you which code paths participate.

**Interpreting absence of evidence:** Detection is taxonomy-based — only libraries in the built-in taxonomy (requests, boto3, flask, etc.) are recognised. Project-specific HTTP clients, custom I/O wrappers, or in-house SDK abstractions are not detected and will not appear. A zero count means "nothing in the known taxonomy found" — not "no external effects" — and a zero for a category listed under "Not implemented for scanned languages" means nothing was looked for at all.

---

### Task: "Run a unified health check across infrastructure"

**Pattern:**
```bash
reveal health ssl://example.com domain://example.com   # Certificates + DNS in one report
reveal check .                     # Code quality is check's (health on a code path prints a retirement note)
```

**Use case:** A single command that aggregates `ssl://` (cert health), `mysql://`/`sqlite://` (DB health), and `domain://` (DNS) into one operator-friendly report. Use it for production readiness checks or scheduled monitoring jobs — not for routine code-quality runs (use `reveal check` for those).

---

### Task: "Extend reveal — scaffold a new adapter, analyzer, or rule"

**Pattern:**
```bash
reveal dev new-adapter payments --uri pay      # New URI adapter (creates pay:// scheme)
reveal dev new-analyzer kotlin --ext .kt       # New language analyzer
reveal dev new-rule C001 deep-nesting          # New quality rule (category C, ID 001)
reveal dev inspect-config                      # Show effective .reveal.yaml resolution
```

**Plugin discovery:** Custom adapters/analyzers placed in `<cwd>/.reveal/adapters/` or `~/.reveal/adapters/` are discovered on first use (a project's `.reveal/` only when you trust it: `REVEAL_TRUST_PROJECT_PLUGINS=/path/to/project`, since it runs the project's code). No registration needed beyond the `register_*` decorator.

**Use case:** Reveal is intentionally extensible — when an agent needs to navigate a domain reveal doesn't yet understand (a custom DSL, a proprietary file format, an internal service), scaffold an adapter rather than hand-rolling parsing logic. The scaffolds include test stubs and follow the contract enforced by reveal's own quality rules.

---

### Task: "Inspect environment variables (env)"

**Pattern:**
```bash
reveal env                                 # All env vars, auto-categorized (System / Python / Node / Application / Custom)
reveal env PATH                            # Get a specific variable (env://PATH names the same resource)
reveal env --format=json                   # Machine-readable, for scripts
reveal env --format=grep                   # Pipeable: one env://NAME:value line per variable
```

**What's auto-categorized:** System (PATH, HOME, SHELL, USER), Python (PYTHON*, VIRTUAL*, PYTHONPATH), Node (NODE*, NPM*, NVM*), Application (APP_*, DATABASE_*, REDIS_*, API_*), Custom (everything else). Sensitive values (passwords, tokens, API keys) are redacted as `***` on every output (text, JSON, the Python API, MCP); no option discloses them. A variable that is not set exits 2 naming it.

**Discovery:** `reveal env --help`; `reveal help://schemas/env --format=json` for the output types (env takes no options).

**Use case:** Check which env vars an agent or shell sees without dumping a 200-line `env` and grepping. Combine with `reveal surface` to map *reads* in code against what's *set* in the environment.

---

### Task: "Surface architectural seams (ABCs, Protocols, TypedDicts, dataclasses)"

**Pattern:**
```bash
reveal contracts .                         # All architectural seams in a tree
reveal contracts src/ --format=json        # Machine-readable, for diffing across versions
reveal contracts src/services/             # Scope to a subsystem
reveal contracts src/ --implementations-limit 0          # Display every implementer; JSON is always complete
```

**What it finds:** Abstract base classes (ABC, ABCMeta), `typing.Protocol` definitions, `TypedDict` schemas, `@dataclass` declarations, NamedTuple classes — the structural contracts a codebase exposes between modules. In TypeScript/Java/C#/PHP/Swift/Kotlin it classifies interfaces (Swift protocols, Kotlin interfaces) as the contract, `abstract`-modifier classes as abstract contracts, and implementing classes as the types satisfying each; in Ruby, every `module` is a contract and any class with a direct `include`/`extend` (or a superclass) is an implementation; in Go, every `interface` is a contract and implementers are computed by structural method-set match (Go has no `implements` keyword — satisfaction is by method set, embedded interfaces resolved transitively); in Rust, every `trait` is a contract and implementers come from explicit `impl Trait for Type` blocks; in C++, every abstract class (≥1 pure virtual method) is a contract and subclasses (via inheritance) are its implementers (`.h`-header-declared classes not reached — warns honestly). *(Supported: Python, TypeScript, Java, C#, PHP, Swift, Kotlin, Ruby, Go, Rust, C++. On other languages it returns an explicit "not supported" note rather than a silent zero.)*

**Use case:** Before refactoring or extending a module, see the *interfaces* it ships rather than the implementation. Pairs well with `reveal overview` (scope and import map) and `reveal surface` (external boundaries): **overview** → **contracts** → **surface**.

`contracts://` was removed in 1.0 and exits 2 naming `reveal contracts`.
`--implementations off` maps to `implementations=off`; `--implementations-limit N` is a text cap
(default 5, zero all) and preserves full JSON arrays and `implementations_limit`. Whole decimal
`3.0` means 3; booleans, fractions, negative values and scientific notation are
invalid limits. Boolean query values are validated strictly. Complete work exits
0, invalid requests 2, required failed/incomplete analysis or output 3. Only
`--fail-on none` is supported, and a required failure still exits 3 with it. An empty
inventory, or one in a language contracts does not read, is a complete answer (exit 0). `--output json=PATH` writes a JSON file alongside either
text or JSON stdout; a failed requested write exits 3. See
[the adapter guide](adapters/CONTRACTS_ADAPTER_GUIDE.md) for resource encoding and legacy batch boundaries.

---

### Task: "Inspect a MySQL or SQLite database"

**Pattern:**
```bash
# MySQL — a server: connection from env, ~/.my.cnf or DSN
reveal mysql://localhost                   # Server health: connections, InnoDB, replication, storage
reveal mysql://localhost/databases         # The path names a section (databases, tables, indexes,
reveal mysql://localhost/slow-queries      #   slow-queries, ...), not a database
reveal mysql://localhost --check           # Pass/warn/fail health thresholds (connections, buffer pool, ...)

# SQLite — file-based, schema only
reveal sqlite:///path/to/app.db            # Schema overview: tables, row counts, indexes
reveal sqlite:///path/to/app.db/trades     # One table: columns, indexes, foreign keys, row count
reveal sqlite /path/to/app.db --view health  # Integrity check and foreign-key violations (exit 1 on a violation)
```

Neither adapter returns row data; for rows, query the database directly (`sqlite3`, `mysql`).

**Discovery:** `reveal help://schemas/mysql --format=json` and `reveal help://schemas/sqlite --format=json` enumerate query params, table-detail modes, and check rules.

**Use case:** Inspect schema, surface row-count outliers, and run health checks on databases without writing SQL or installing a DB client. Both adapters integrate with `reveal health`; MySQL also takes `--check --only-failures`, and SQLite's integrity check is `--view health` (its `--check` spelling was removed) for CI gates.

---

### Task: "Diff two resources structurally"

**Pattern:**
```bash
reveal 'diff://file_a.py:file_b.py'            # Structural diff: functions added/removed/modified
reveal 'diff://app.py:git://app.py@HEAD~1'     # Working copy vs. a git revision
reveal 'diff://config.yaml:config_new.yaml'    # Works on any analyzer-supported type
```

**Discovery:** `reveal help://schemas/diff --format=json` for the full param list. Note: for git-history diffs prefer `reveal git://file@sha --view diff`, which is git-aware; `diff://` is for arbitrary on-disk pairs.

**Use case:** Compare two checked-out versions of a file (e.g. `cp file.py file.py.bak`, edit, then diff) without `git stash`/branch acrobatics; or diff configs across environments where neither side is in git.

---

### Task: "Find duplicate code"

**Pattern:**
```bash
# Within-file: exact function duplicates (all languages)
reveal check file.py --select D001

# Cross-file: hardcoded literal clusters shared across 3+ files (Python)
reveal check src/ --select D005

# D001: Exact duplicates (hash-based, reliable) ✅
# D005: Cross-file literal clusters (≥5 items, ≥3 files) ✅
# D002: Similar code (experimental, high false positives) ⚠️ — disabled by default
```

**Scope:**
- **D001** — single file, all languages (exact function body match)
- **D005** — cross-file, Python only; scoped to project root (pyproject.toml/setup.cfg/etc.); 5000-file ceiling (env: `REVEAL_D005_MAX_FILES`)

**Example output (D001):**
```
src/handler.py:7:1 ⚠️  D001 Duplicate function detected: 'handle' identical to 'process' (line 1)
  💡 Refactor to share implementation with process
```

**Example output (D005):**
```
a.py:1:1 ⚠️  D005 'KINDS' duplicated across 3 files — extract to a shared constant
  💡 Move to a shared constants module and import from there
  📝 Also in: b.py, c.py
```

**See also:** `reveal help://duplicates` for full workflows, scope limits, and D001/D002 status.

---

### Task: "Validate configuration files"

**Pattern:**
```bash
# Nginx configuration
reveal check nginx.conf                # N001-N012 rules
# - N001: Duplicate backends (upstreams with same server:port)
# - N002: Missing SSL certificates
# - N003: Missing proxy headers
# - N004: ACME challenge path inconsistency (cert renewal failures)
# - N005: Timeout/buffer values outside safe operational ranges
# - N006: send_timeout too short relative to client_max_body_size (HIGH)
# - N007: ssl_stapling on but no OCSP URL in cert (stapling silently ineffective)
# - N008: HTTPS server block missing Strict-Transport-Security (HIGH)
# - N009: server_tokens not disabled (nginx version exposed)
# - N010: Deprecated X-XSS-Protection header present
# - N011: SSL listener missing http2 (certbot strips it on renewal)
# - N012: No rate limiting applied to server block

# Focus on one rule (e.g. ACME paths only) — essential for large cPanel configs
reveal check ea-nginx.conf --select N004     # ACME paths only
reveal check ea-nginx.conf --ignore N011,E501  # suppress certbot/line-length noise

# Tip: large generated configs (e.g. cPanel) collapse repeated rules by default
reveal check ea-nginx.conf             # 2,685 N003s shown as one summary line
reveal check ea-nginx.conf --group off  # expand all occurrences
# Add '# reveal: generated' to skip a file in recursive sweeps

# A directory check skips vendored (vendor/, third_party/, node_modules/, deps/, ...), minified and
# generated files, and says how many. Name the file or its folder to check it
reveal check vendor/lib

# Dockerfile
reveal check Dockerfile              # S701 rule
# - S701: Security best practices (USER directive, etc.)

# YAML/TOML
reveal config.yaml                     # Structure view
reveal pyproject.toml                  # Structure view
```

**Nginx-specific checks:**
```
N001: Duplicate upstream servers
  upstream backend {
    server localhost:8000;
    server localhost:8000;  # ❌ Duplicate
  }

N002: SSL server missing certificate directives
  server { listen 443 ssl; }  # ❌ no ssl_certificate / ssl_certificate_key here or at http{} level

N003: Missing proxy headers
  location / {
    proxy_pass http://backend;
    # ❌ Missing: proxy_set_header Host $host;
  }

N004: ACME challenge path inconsistency
  server { server_name a.com; location /.well-known/acme-challenge/ { root /var/www/a; } }
  server { server_name b.com; location /.well-known/acme-challenge/ { root /var/www/b; } }
  # ❌ Inconsistent paths cause cert renewal failures (Let's Encrypt)
```

**Nginx ACL and routing checks:**
```bash
# N1: Check that nobody user can read every docroot (cPanel nginx requirement)
reveal /etc/nginx/conf.d/users/USERNAME.conf --check-acl
# Exit 2 on any path component that blocks nobody (ACME renewal will fail)

# N4: Find ACME root paths + ACL status in one table
reveal /etc/nginx/conf.d/users/USERNAME.conf --extract acme-roots
# domain → acme root path → ACL status

# N2: Detect location block routing surprises
reveal /etc/nginx/conf.d/users/USERNAME.conf --check-conflicts
# prefix_overlap: one non-regex location is a strict prefix of another
# regex_shadows_prefix: regex pattern can match a prefix location's path
# Exit 2 on regex conflicts; prefix overlap is info-only

# N3: Filter output to a specific server block (essential for 1,500-line cPanel configs)
reveal /etc/nginx/conf.d/users/USERNAME.conf --server-name example.com
```

**cPanel nginx audit commands:**
```bash
# One command for the most common AutoSSL renewal failure (ACME root unreadable by nobody):
reveal /etc/nginx/conf.d/users/USERNAME.conf --validate-nginx-acme
# Per-domain table: ACME root path | nobody ACL status | live SSL cert status
# Exit 2 on any ACL failure or SSL expiry
# On large configs (500+ domains), filter to problems only:
reveal /etc/nginx/conf.d/users/USERNAME.conf --validate-nginx-acme --only-failures

# Machine-readable JSON output (for agents / scripting)
reveal /etc/nginx/conf.d/users/USERNAME.conf --validate-nginx-acme --format=json
# Shape: {type: "nginx_acme_audit", has_failures: bool, only_failures: bool, domains: [...]}
# Each domain: {domain, acme_path, acl_status, ssl_status, ssl_days, has_failure}
# Exit 2 still fires on failures even in JSON mode
# Combine with --only-failures: only domains with has_failure=true in output
reveal /etc/nginx/conf.d/users/USERNAME.conf --validate-nginx-acme --format=json --only-failures
reveal /etc/nginx/conf.d/users/USERNAME.conf --validate-nginx-acme --format=json | jq '.domains[] | select(.has_failure)'

# Check nginx error log for ACME/SSL failures (retroactive diagnosis)
reveal /etc/nginx/conf.d/users/USERNAME.conf --diagnose
# Scans last 5,000 lines of nginx error log for:
# - permission_denied: open() on /.well-known/ returned EACCES (exit 2)
# - ssl_error: SSL_CTX_use_certificate / handshake failures (exit 2)
# - not_found: ENOENT on /.well-known/ (info-only, exit 0)
# Groups by (domain, pattern): count + last seen + sample line
# Override log path: reveal ... --diagnose --log-path /var/log/nginx/error.log

# Check cPanel disk certs vs live certs (detect stale-after-AutoSSL-renewal)
reveal /etc/nginx/conf.d/users/USERNAME.conf --cpanel-certs
# Per-domain table: disk cert expiry | live cert expiry | match status
# ⚠️ STALE (reload nginx) when serial numbers differ
# Exit 2 on stale or expired certs
```

**Fleet consistency matrix (`nginx:// --audit`):**
```bash
reveal nginx:// --audit                    # Cross-site matrix: where does the fleet diverge?
reveal nginx:// --audit --only-failures    # Directives with gaps only
reveal nginx:// --audit --format json      # Machine-readable
```
Reads all enabled site configs + `nginx.conf`, compares each directive against the fleet majority pattern. Surfaces: missing HSTS headers, server_tokens on, deprecated X-XSS-Protection, http2 gaps, rate limiting gaps, snippet inconsistencies. Flags directives present in ≥50% of server blocks but absent from the global `http{}` block as consolidation opportunities.

---

**Docker security checks (S701):**
```
S701: Running as root
  FROM python:3.11
  COPY . /app
  # ❌ No USER directive - running as root
  CMD ["python", "app.py"]

  # ✅ Should include:
  USER appuser
```

---

### Task: "Check SSL certificates"

**Pattern:**
```bash
# Certificate overview
reveal ssl://example.com

# Health check with exit codes (0=pass, 1=warning, 2=critical)
reveal ssl://example.com --check

# Subject Alternative Names (all domains covered)
reveal ssl://example.com/san

# Certificate chain
reveal ssl://example.com/chain

# Non-standard port
reveal ssl://example.com:8443

# Batch check from file (one domain per line, supports comments with #)
reveal @domains.txt --check

# Batch check via stdin
echo -e "ssl://a.com\nssl://b.com" | reveal health --stdin
```

**Batch output includes inline failure detail and expiry dates:**
```
# Failures show reason inline:
example.com         EXPIRED  3 days ago  (Jan 25, 2026)
api.example.com     DNS FAILURE (NXDOMAIN)
db.example.com      CONNECTION REFUSED
cdn.example.com     TIMEOUT

# Warnings show expiry date:
staging.example.com  WARNING  expires in 12 days  (Mar 11, 2026)

# Healthy domains show expiry:
www.example.com      OK       182 days  (Aug 27, 2026)
```

**On-disk certificate inspection (cPanel / file-based certs):**
```bash
# Inspect a PEM cert on disk without a live connection
reveal ssl://file:///var/cpanel/ssl/apache_tls/example.com/combined
# Same health/expiry/SAN display as live cert
# PEM combined files (leaf + chain) are split; chain count surfaced
# Next step suggested: reveal ssl://example.com --check for disk-vs-live

# Any PEM or DER file
reveal ssl://file:///etc/letsencrypt/live/example.com/fullchain.pem
```

**Local cert validation (no network required):**
```bash
# Validate certs referenced in a nginx config directly on disk
reveal ssl://nginx:///etc/nginx/nginx.conf --check --local-certs
# Reports expiry status per cert file — no live connection needed
# Useful for servers without outbound HTTPS or for pre-deployment checks
```

**Nginx SSL audit (composable pipeline):**
```bash
# See nginx config with SSL status indicators
reveal /etc/nginx/nginx.conf

# Extract SSL domains as ssl:// URIs
reveal /etc/nginx/nginx.conf --extract domains

# Full SSL audit pipeline: extract → check
reveal /etc/nginx/nginx.conf --extract domains | reveal health --stdin

# Show only failures and warnings
reveal /etc/nginx/nginx.conf --extract domains | reveal health --stdin --only-failures

# Quick summary (counts only)
reveal /etc/nginx/nginx.conf --extract domains | reveal health --stdin --summary

# Filter to expiring soon
reveal /etc/nginx/nginx.conf --extract domains | reveal health --stdin --expiring-within=30
```

**SSL elements:**
- `/san` - Subject Alternative Names (all domains covered by cert)
- `/chain` - Certificate chain information
- `/issuer` - Certificate issuer details
- `/subject` - Certificate subject details
- `/dates` - Validity dates
- `/full` - Full certificate as JSON

**Batch filter flags:**
- `--only-failures` - Hide healthy certs, show only warnings/failures
- `--summary` - Show aggregated counts instead of per-domain details
- `--expiring-within=N` - Warn on certs expiring within N days (runs the health check; implies `--check`)

**Health check thresholds:**
- Warning: <30 days until expiry (exit code 1)
- Critical: <7 days until expiry (exit code 2)
- Also checks: chain validity, hostname match

**Live TLS + redirect checks:**
```bash
# TLS version + cipher suite (in --advanced)
reveal ssl://example.com --check --advanced
# → tls_version: Using TLSv1.3 / TLS_AES_256_GCM_SHA384 (256-bit) (recommended)

# HTTP→HTTPS redirect verification (standalone)
reveal ssl://example.com --probe-http
# → follows chain from http://, reports hop count, final URL, HSTS/CSP headers

# Full TLS + redirect audit in one pass
reveal ssl://example.com --check --probe-http
# → cert health + redirect check; failing redirect elevates exit code to 2
```

**Workflow: Nginx + SSL integration**
```bash
# 1. Check nginx config for issues (N004 detects ACME path problems)
reveal check /etc/nginx/nginx.conf --select N

# 2. Check all SSL certificates from nginx
reveal /etc/nginx/nginx.conf --extract domains | reveal health --stdin --only-failures

# 3. Find certs expiring within 14 days
reveal /etc/nginx/nginx.conf --extract domains | reveal health --stdin --expiring-within=14
```

---

### Task: "Inspect nginx vhost configuration"

The `nginx://` adapter provides domain-centric nginx vhost inspection — structured view of ports, upstreams, auth, and location blocks. No nginx binary required; reads config files directly.

**Pattern:**
```bash
# Overview: all enabled vhosts on this server
reveal nginx://

# Full vhost summary: ports, upstreams, auth, locations
reveal nginx://example.com

# Specific sub-view
reveal nginx://example.com/ports      # Listening ports (80/443, SSL, redirect)
reveal nginx://example.com/upstream   # proxy_pass targets + TCP reachability
reveal nginx://example.com/auth       # auth_basic / auth_request directives
reveal nginx://example.com/locations  # Location blocks with routing targets
reveal nginx://example.com/config     # Full raw server block(s)

# JSON for programmatic use
reveal nginx://example.com --format=json
```

**nginx:// views:**
- `nginx://` — overview: all enabled sites with config file paths
- `nginx://domain` — full vhost summary for a specific domain
- `nginx://domain/ports` — port listeners (HTTP, HTTPS, redirect rules)
- `nginx://domain/upstream` — backend servers with TCP connectivity check
- `nginx://domain/auth` — auth_basic realm, auth_request paths
- `nginx://domain/locations` — location blocks with proxy/static/return routing
- `nginx://domain/config` — raw server block text from the config file

**When to use which view:**

| Scenario | Command |
|----------|---------|
| "Is this domain configured?" | `reveal nginx://example.com` |
| "What port does it listen on?" | `.../ports` |
| "Where does it proxy to?" | `.../upstream` |
| "Is it password-protected?" | `.../auth` |
| "What's the raw config?" | `.../config` |
| "Show all sites on this server" | `reveal nginx://` |

**Combine with other adapters:**
```bash
# After nginx upstream check, verify the backend service
reveal nginx://example.com/upstream  # shows proxy_pass target
reveal domain://api.example.com      # inspect the upstream domain

# domain:// also supports WHOIS lookup
reveal domain://example.com/whois    # registrar, creation/expiry dates, nameservers
reveal domain://example.com/registrar  # registrar + WHOIS fields (requires: pip install "reveal-cli[whois]")

# Validate nginx config + SSL in one workflow
reveal nginx://example.com           # check vhost config
reveal ssl://example.com --check     # verify cert health
```

---

### Task: "Inspect domain health — DNS, registration, HTTP"

The `domain://` adapter provides structured domain health checks: DNS records, HTTP response chain, SSL expiry, and WHOIS registration. Combines multiple checks into a single pass.

**Pattern:**
```bash
# Overview: DNS summary, SSL status, nameservers
reveal domain://example.com

# Deep health check: DNS resolution, propagation, SSL expiry, HTTP status
reveal domain://example.com --check

# Show only problems
reveal domain://example.com --check --only-failures

# Specific sub-views
reveal domain://example.com/dns          # All DNS records (A, AAAA, MX, TXT, NS, CNAME, SOA) (requires: pip install "reveal-cli[dns]")
reveal domain://example.com/ssl          # SSL certificate status (delegates to ssl://)
reveal domain://example.com/registrar    # Registrar name and key dates from WHOIS
reveal domain://example.com/whois        # WHOIS data (requires: pip install "reveal-cli[whois]")

# JSON for scripting
reveal domain://example.com --check --format=json
```

**Optional extras:** DNS views (`/dns`, `/mail`, `/ns-audit`) need `pip install "reveal-cli[dns]"` (dnspython); WHOIS views (`/whois`, `/registrar`) need `pip install "reveal-cli[whois]"`. Without them `domain://` degrades gracefully and prints the install hint.

**Exit codes (`--check`):** `0` pass, `1` warning, `2` failure — computed from all checks, even when `--only-failures` trims the display.

**When to use which view:**

| Scenario | Command |
|----------|---------|
| "Is this domain healthy?" | `reveal domain://example.com --check` |
| "What are the DNS records?" | `.../dns` |
| "When does this domain expire?" | `.../registrar` |
| "Is SSL valid?" | `.../ssl` or `reveal ssl://example.com --check` |
| "Is DNS propagated?" | `reveal domain://example.com --check` (includes propagation check) |

**Batch domain checks:**
```bash
# Check multiple domains, show only failures
echo -e "domain://example.com\ndomain://api.example.com" | reveal health --stdin --only-failures
```

**domain:// vs ssl://:**
- `domain://` — overview + DNS + HTTP + registrar; use for broad health checks
- `ssl://` — deep SSL inspection (cert chain, SANs, cipher suites); use when SSL is the specific concern

---

### Task: "Audit a cPanel user environment"

The `cpanel://` adapter provides a first-class view of a cPanel user's web environment.
All operations are filesystem-based — no WHM API or credentials required.

**Fastest path for agents — one command does everything:**
```bash
# ssl + acl-check + nginx ACME in one pass; exits 2 if any component has failures
reveal cpanel://USERNAME/full-audit

# Machine-readable composite audit
reveal cpanel://USERNAME/full-audit --format=json
# Output shape: {type, username, has_failures, ssl: {...}, acl: {...}, nginx: {...}|null}

# Filter to failures only across all three components
reveal cpanel://USERNAME/full-audit --only-failures
```

**Individual components (when you need targeted output):**
```bash
# Overview: domain count + SSL summary + nginx config path
reveal cpanel://USERNAME

# List all domains with docroots and type (addon/subdomain/main_domain/parked)
reveal cpanel://USERNAME/domains

# Disk cert health for every domain — sorted failures first
reveal cpanel://USERNAME/ssl

# Show only failing certs
reveal cpanel://USERNAME/ssl --only-failures

# Filter to main domain only (URI query param)
reveal 'cpanel://USERNAME/ssl?domain_type=main_domain'
# domain_type values: main_domain, addon, subdomain, parked

# DNS-verified: exclude NXDOMAIN and elsewhere-pointing domains from counts
# Use when large accounts have inactive/migrated domains with expiring certs
reveal cpanel://USERNAME/ssl --dns-verified
# Summary: "1 critical  (2 nxdomain-excluded: 2 critical)  (1 elsewhere-excluded: 1 critical)"
# Table annotations: [nxdomain] = NXDOMAIN; [→ elsewhere] = resolves but to a different server
# Combine: --dns-verified --only-failures shows only failures on domains served by THIS server

# JSON output for jq pipelines
reveal cpanel://USERNAME/ssl --format=json
reveal cpanel://USERNAME/ssl --dns-verified --format=json | jq '.certs[] | select(.dns_points_here == false)'
reveal cpanel://USERNAME/ssl --format=json | jq '.certs[] | select(.status != "ok")'

# Nobody ACL check on every domain docroot — required for ACME renewal
reveal cpanel://USERNAME/acl-check
reveal cpanel://USERNAME/acl-check --only-failures  # show only denied docroots
```

**Full per-user audit workflow (when NOT using full-audit):**
```bash
# 1. Overview
reveal cpanel://USERNAME

# 2. Check nobody ACL on all docroots (required for nginx ACME renewal)
reveal cpanel://USERNAME/acl-check --only-failures

# 3. Check on-disk cert health for every SSL domain
reveal cpanel://USERNAME/ssl --only-failures

# 4. Composed audit: ACME paths + ACL + live SSL in one nginx table
reveal /etc/nginx/conf.d/users/USERNAME.conf --validate-nginx-acme --only-failures

# 5. Disk cert vs live cert comparison (detect AutoSSL renewed but nginx not reloaded)
reveal /etc/nginx/conf.d/users/USERNAME.conf --cpanel-certs

# 6. nginx ACME audit as JSON (for agents that want structured output)
reveal /etc/nginx/conf.d/users/USERNAME.conf --validate-nginx-acme --format=json
# Shape: {type: "nginx_acme_audit", has_failures, only_failures, domains: [...]}

# 7. Retroactive error log diagnosis (what has already failed)
reveal /etc/nginx/conf.d/users/USERNAME.conf --diagnose
```

**cpanel:// views:**
- `cpanel://USERNAME/full-audit` — **recommended start**: ssl + acl-check + nginx ACME; exits 2 on failure
- `cpanel://USERNAME` — overview: domain count, SSL summary, nginx config path
- `cpanel://USERNAME/domains` — all domains with docroots and type (main_domain/addon/subdomain/parked)
- `cpanel://USERNAME/ssl` — disk cert health per domain; supports `--only-failures`, `--dns-verified`, `?domain_type=`
- `cpanel://USERNAME/acl-check` — nobody ACL status on every domain docroot; supports `--only-failures`

**When to use which command:**
| Scenario | Command |
|----------|---------|
| Full health check (preferred) | `reveal cpanel://USERNAME/full-audit` |
| Full health check, machine-readable | `reveal cpanel://USERNAME/full-audit --format=json` |
| "Why is ACME renewal failing?" | `reveal /etc/nginx/conf.d/users/USERNAME.conf --validate-nginx-acme` then `--diagnose` |
| "Did AutoSSL run but nginx not reload?" | `reveal /etc/nginx/conf.d/users/USERNAME.conf --cpanel-certs` |
| "Which docroots block nobody?" | `reveal cpanel://USERNAME/acl-check --only-failures` |
| "What domains does this user have?" | `reveal cpanel://USERNAME/domains` |
| Show only cert problems | `reveal cpanel://USERNAME/ssl --only-failures` |
| "Former-customer domains inflating critical count" | `reveal cpanel://USERNAME/ssl --dns-verified` |
| "Which domains point to a different server?" | `reveal cpanel://USERNAME/ssl --dns-verified --format=json \| jq '.certs[] \| select(.dns_points_here == false)'` |
| Scope to main domain only | `reveal 'cpanel://USERNAME/ssl?domain_type=main_domain'` |

**DNS verification details (--dns-verified):**
- `dns_resolves: false` → domain is NXDOMAIN (DNS gone); shown with `[nxdomain]` tag, excluded from summary
- `dns_points_here: false` → domain resolves but IPs don't match any local interface; shown with `[→ elsewhere]` tag, excluded from summary
- `dns_points_here: null` → domain resolves but local IPs couldn't be determined
- Both NXDOMAIN and elsewhere-pointing domains are excluded from counts — summary reflects only domains this server actually serves

**ACL check methods:**
- `reveal cpanel://USERNAME/acl-check` — filesystem walk (authoritative); finds denied docroots directly
- `reveal /etc/nginx/.../USERNAME.conf --validate-nginx-acme` — parses nginx config + checks ACME paths + live SSL; also verifies routing
- `reveal cpanel://USERNAME/full-audit` — runs both plus ssl in one pass

---

### Task: "Audit Let's Encrypt certificate inventory"

The `letsencrypt://` adapter walks `/etc/letsencrypt/live/` and reports all certbot-managed certs with expiry, SANs, and coverage gaps.

```bash
# Full cert inventory — all certs with expiry and SANs
reveal letsencrypt://

# Find certs not referenced by any nginx ssl_certificate directive (orphans)
reveal letsencrypt:// --check-orphans

# Find certs sharing identical SANs (duplicates — usually from re-issued certs)
reveal letsencrypt:// --check-duplicates

# Machine-readable output
reveal letsencrypt:// --format=json
```

**letsencrypt:// output includes:**
- Common name, SANs, expiry date, `days_until_expiry` (int) — sorted expiry-first
- `--check-orphans`: certs not referenced in nginx `sites-enabled`/`conf.d`
- `--check-duplicates`: certs with identical SAN sets (clean state shows only `✅ No duplicate-SAN certs found`)

**JSON field names** (for `--format=json | jq`): `name`, `cert_path`, `common_name`, `san` (array), `days_until_expiry` (int), `not_after` (ISO string), `is_expired` (bool), `issuer`.

**`--check-orphans` on cPanel servers:** nginx `ssl_certificate` directives point to `/var/cpanel/ssl/apache_tls/`, not `/etc/letsencrypt/`. All LE certs will appear orphaned even when active. Use `reveal cpanel://USER/ssl` instead.

**When to use vs ssl://:**
- `letsencrypt://` — inventory of managed certs on disk (no network, server-side only)
- `ssl://domain` — live TLS handshake from a client perspective (works remotely)
- `ssl://file:///etc/letsencrypt/live/.../cert.pem` — details on a specific cert file

---

### Task: "Inspect cPanel AutoSSL run logs"

The `autossl://` adapter reads `/var/cpanel/logs/autossl/` NDJSON logs — per-domain TLS renewal outcomes without WHM API access.

```bash
# List available AutoSSL run timestamps
reveal autossl://

# Parse most recent run — per-user/domain TLS summary
reveal autossl://latest

# Parse a specific run by timestamp
reveal autossl://2026-03-03T23:26:01Z

# Extract all defective domains as JSON
reveal autossl://latest --format=json | jq '[.users[].domains[] | select(.tls_status=="defective")]'

# Domain history — is this domain always failing?
reveal autossl://app.example.com          # 20 most recent runs; shows ✅ 0 ok + Failing since: date
reveal autossl://app.example.com --all    # full history (300+ runs)
```

**TLS outcome codes:**
- `ok` — cert issued/renewed successfully
- `incomplete` — DCV not completed
- `defective` — renewal failed; defect codes: `SELF_SIGNED_CERT`, `CERT_HAS_EXPIRED`, `TOTAL_DCV_FAILURE`, `NO_UNSECURED_DOMAIN_PASSED_DCV`

**Domain history output:** summary always shows `✅ N ok` even when zero (key signal for chronic failures). When ok==0, prints "Failing since: YYYY-MM-DD" at top. Default cap: 20 most recent rows; use `--all` to see full history.

**JSON field names** (for `--format=json | jq`): per-domain objects have `domain`, `tls_status` (`ok`/`incomplete`/`defective`), `cert_expiry_days` (float, negative=expired, **null for `incomplete` domains** — AutoSSL didn't process the cert), `defect_codes` (array), `impediments` (array). Top-level: `users[].domains[]`.

**Combined workflow (AutoSSL failure investigation):**
```bash
# 1. Check most recent run for failures
reveal autossl://latest | grep -i defect

# 2. Check if a problem domain is a chronic failure or new
reveal autossl://app.example.com

# 3. Confirm nginx ACME paths are routable for affected user
reveal cpanel://USERNAME/acl-check --only-failures

# 4. Validate ACME challenge routing in nginx config
reveal /etc/nginx/conf.d/users/USERNAME.conf --validate-nginx-acme
```

---

### Task: "Work with Markdown documentation"

**Pattern:**
```bash
# View document structure (headings)
reveal doc.md

# Extract a specific section by heading name (case-insensitive, substring OK)
reveal doc.md "Installation"
reveal doc.md "install"          # substring match → "## Installation"
reveal doc.md --section "Installation"   # flag form (same behavior, useful in scripts)
reveal doc.md "Installation" --outline   # the headings inside a big section, before reading it
reveal doc.md "Installation" --head 40   # its first 40 lines; a note says how many were cut

# OR-alternation: extract multiple named sections in one call
reveal doc.md "Open Issues|Action Items"
reveal doc.md "Bug 11\|social_repost_log\|Action Items"   # grep-style \| also works
reveal doc.md "Breaking Changes|Migration Guide|Upgrade"  # 3-way OR

# Extract all links
reveal doc.md --links

# Only external links
reveal doc.md --links --link-type external

# Only internal links (broken link detection)
reveal doc.md --links --link-type internal

# Only show broken links (✗ entries — skip the passing ones)
reveal doc.md --broken-only

# Extract code blocks
reveal doc.md --code

# Only Python code blocks
reveal doc.md --code --language python

# Include inline code spans (backtick snippets in text, not just fenced blocks)
reveal doc.md --code --inline

# Get YAML frontmatter
reveal doc.md --frontmatter --format json

# Text search in a single file — hits grouped by heading (finds table cells, body text, anywhere)
reveal doc.md --grep 'search-term'
reveal doc.md --grep 'EX-12h' -i      # case-insensitive; works for hyphenated IDs, version strings, etc.

# Search across a directory of markdown files — hits with body content (not just frontmatter)
reveal markdown docs/ --match nginx

# Combine body search with frontmatter filter and sort
reveal markdown docs/ --where type=guide --match nginx --sort=-modified

# Multiple body-contains terms are AND'd (all must appear)
reveal markdown docs/ --match auth --match token

# Navigate related documents (from front matter)
reveal doc.md --related

# Follow related links recursively (depth 3)
reveal doc.md --related --related-depth 3

# Follow ALL related links (unlimited depth)
reveal doc.md --related-all

# Get flat list of paths for piping
reveal doc.md --related-all --related-flat | xargs reveal

# Limit traversal to 50 files
reveal doc.md --related-all --related-limit 50
```

**Section matching rules** (single term or each OR term):
1. Exact match (case-insensitive) — returns that section only; a repeated heading returns its first copy and lists on stderr an address for each copy: its shortest unique heading path (`'Release 1.0::Fixed'`), else `:N-M`
2. Heading path — `Parent::Child` (`reveal doc.md 'Upgrade::Notes'`) picks the section whose path ends with those headings, tried after an exact full heading so a heading containing `::` stays reachable. Every section read names its path: `doc.md:11-13 | Guide::Upgrade::Notes`, JSON `heading_path`
3. Substring match — returns all headings containing the term in document order, each with its own line numbers; a section inside another match is not repeated
4. OR (`|`) — resolves each term independently; deduplicates; returns all in document order
5. Compared on visible text: formatting, `[link](url)` syntax, entities, `{#id}` and a leading `## ` in the query are ignored; `## 2026` / `## Phase:1` headings are found by name (`:N` is always a line)
6. No match → exit 2 with "Did you mean" from the file's headings
7. A section of 150+ lines that has subsections (typically an H1 = the whole doc) returns the text under its own heading, then a `Subsections` outline with line numbers; a heading with no text of its own shows the outline alone. The `⚠ Truncated source` note gives the `:N-M` line range that returns everything; `--head`/`--tail`/`--range` and a `:N-M` request skip the collapse

**OR-pattern tips for agents:**
- Use `|` to fetch multiple unrelated sections in one round-trip
- Each term follows the same exact → substring priority as single-term queries
- `\|` (grep-style escape) is normalised to `|` automatically
- Spaces around `|` are trimmed: `"A | B"` == `"A|B"`
- If a term matches nothing it is silently skipped; result is `None` only when *all* terms fail

**Link types:**
- `internal` - Relative links (./file.md, ../other.md, #heading)
- `external` - HTTP/HTTPS links and `//host/path`
- `email` - mailto: links
- `other` - Any other scheme (tel:, ftp:, javascript:); never broken
- `all` - All link types (default)

**Markdown analysis workflows:**
```bash
# Find all broken internal links in docs
find docs/ -name "*.md" | while read f; do
  reveal "$f" --links --link-type internal | grep -v "✓"
done

# Extract all code examples for testing
find docs/ -name "*.md" | reveal --stdin --code --language bash > examples.sh

# Get frontmatter from all docs
find docs/ -name "*.md" | while read f; do
  echo "=== $f ==="
  reveal "$f" --frontmatter
done
```

**Link validation:**
```bash
# Check internal links exist
reveal doc.md --links --link-type internal
# A broken link is marked X and [BROKEN]:
#     Line 2    [setup](./setup.md)
#   X Line 2    [API](./api/reference.md) [BROKEN]
#     Line 2    [install](#installation)
#   X Line 2    [missing](#nonexistent-heading) [BROKEN]
```

---

### Task: "Analyze Claude Code sessions (claude://)"

The `claude://` adapter provides session-level analysis of Claude Code conversations AND introspection of your Claude Code install (agents, hooks, memory, config, plans). Designed for post-session review, debugging, token optimization, and auditing your Claude setup.

**Session analysis:**
```bash
# List recent sessions (most recent first)
reveal claude://
reveal claude://sessions          # alias

# Session overview: messages, tools, duration
reveal claude://session/my-session-0302

# Chronological tool sequence
reveal claude://session/my-session-0302/workflow

# Files read/written/edited
reveal claude://session/my-session-0302/files

# Tool usage with success rates
reveal claude://session/my-session-0302/tools

# Errors with full context
reveal claude://session/my-session-0302 --errors

# Thinking blocks with token estimates
reveal claude://session/my-session-0302/thinking

# Filter to specific tool
reveal claude://session/my-session-0302 --tools Bash

# Human-typed prompts only (excludes tool-result wrapper turns)
reveal claude://session/my-session-0302/prompts

# Assistant narrative turns (text only, no tool calls)
reveal claude://session/my-session-0302/messages

# Bulk/forensic: every raw user or assistant record unfiltered
reveal claude://session/my-session-0302/prompts --detail raw
reveal claude://session/my-session-0302/messages --detail raw

# Composed readable view: overview + prompts + narrative in one call
reveal claude://session/my-session-0302/digest

# Each prompt paired with the assistant's final text answer to it
reveal claude://session/my-session-0302/exchanges

# Fast session recovery — last assistant turn
reveal claude://session/my-session-0302/messages --limit 1 --sort=-message_index

# Cross-session content search
reveal claude://sessions/ --match validate_token

# Prompt history across all projects
reveal claude://history
reveal claude://history --match validate_token
```

**Claude install introspection:**
```bash
# Diagnostic: all data paths and env overrides
reveal claude://info

# Settings (~/.claude/settings.json)
reveal claude://settings
reveal claude://settings --key model

# Per-install config (~/.claude.json): MCP servers, flags
reveal claude://config
reveal claude://config --key installMethod

# Saved plans (~/.claude/plans/)
reveal claude://plans
reveal claude://plans --match token
reveal claude://plans/my-plan-name

# Memory files across all projects
reveal claude://memory
reveal claude://memory --match feedback
reveal claude://memory/my-project

# Agent definitions (~/.claude/agents/)
reveal claude://agents
reveal claude://agents/reveal-codereview

# Hooks (~/.claude/hooks/)
reveal claude://hooks
reveal claude://hooks/PostToolUse
```

**claude:// session views:**
- `claude://` / `claude://sessions` — listing of all sessions (sorted by recency)
- `claude://session/<name>` — overview: message counts, tools used, duration, title
- `claude://session/<name>/workflow` — numbered chronological tool sequence with descriptions
- `claude://session/<name>/files` — Read/Write/Edit operations grouped by type, with repeat counts
- `claude://session/<name>/tools` — all tools with call counts and success rates
- `claude://session/<name>/thinking` — thinking blocks with character counts and token estimates
- `claude://session/<name>/errors` — tool errors with full input/output context
- `claude://session/<name>/context` — directory and branch changes during session
- `claude://session/<name>/prompts` — human-typed prompts only; add `--detail raw` for every raw user record unfiltered
- `claude://session/<name>/messages` — assistant narrative turns (text only); add `--detail raw` for every raw assistant record unfiltered
- `claude://session/<name>/message/<n>` — single message by zero-based JSONL index (negative indexes from the end)
- `claude://session/<name>/digest` — composed view: overview + prompts + narrative in one call
- `claude://session/<name>/exchanges` — each prompt paired with the assistant's final text answer to it
- `claude://session/<name>/agents` — session-scoped agent definitions/launches
- `claude://session/<name>/chain` — session continuation chain (continuing_from: links)

**claude:// install views:**
- `claude://info` — diagnostic path dump (all resolved dirs, env vars)
- `claude://settings` — `~/.claude/settings.json` with `--key` extraction
- `claude://config` — `~/.claude.json` (MCP servers, feature flags) with `--key` extraction
- `claude://history` — prompt history; `--match`, `--project`, `--since` filters
- `claude://plans[/<name>]` — list or read `~/.claude/plans/`; `--match`
- `claude://memory[/<project>]` — memory files from `~/.claude/projects/*/memory/`; `--match`
- `claude://agents[/<name>]` — list or read `~/.claude/agents/`
- `claude://hooks[/<event>]` — list hook events or read a specific script

**When to use which view:**

| Scenario | Command |
|----------|---------|
| "What did this session do?" | `reveal 'claude://session/<name>'` |
| "What order did things happen?" | `.../workflow` |
| "Which files were changed?" | `.../files` |
| "Why did a tool keep failing?" | `--errors` |
| "How many tokens did thinking use?" | `.../thinking` |
| "What was the original prompt?" | `.../prompts` |
| "What did Claude output?" | `.../messages` (or `.../exchanges` for prompt → answer pairs) |
| "Where did the session stop?" | `--view messages --sort=-message_index --limit 1` |
| "Find sessions about X" | `claude://sessions/ --match X` |
| "What MCP servers are configured?" | `claude://config` |
| "What memory does this project have?" | `claude://memory/<project>` |

**Progressive analysis workflow:**
```bash
# 1. Start with overview (cheapest)
reveal claude://session/my-session-0302

# 2. Check for errors if something went wrong
reveal claude://session/my-session-0302 --errors

# 3. See the workflow if the sequence matters
reveal claude://session/my-session-0302/workflow

# 4. Drill into files if you need to know what was touched
reveal claude://session/my-session-0302/files
```

**Inspecting sessions from a remote machine or another user:**
```bash
# 1. Sync the remote .claude dir locally
rsync -a devops:/home/dev/.claude/ /tmp/devops-claude/

# 2. Point reveal at it — REVEAL_CLAUDE_HOME is the cleanest form
REVEAL_CLAUDE_HOME=/tmp/devops-claude reveal 'claude://sessions/' --all

# 3. Drill into a session by UUID (full UUID or the 8-char prefix from the listing)
REVEAL_CLAUDE_HOME=/tmp/devops-claude reveal 'claude://session/<UUID>'
REVEAL_CLAUDE_HOME=/tmp/devops-claude reveal 'claude://session/<UUID>/workflow'

# --base-path also accepts the .claude home dir directly (auto-detects projects/ subdir)
reveal 'claude://session/<UUID>/workflow' --base-path /tmp/devops-claude
```

---

### Task: "Analyze Codex CLI sessions (codex://)"

The `codex://` adapter navigates and analyzes [OpenAI Codex CLI](https://github.com/openai/codex) sessions. Codex uses a SQLite session index (`~/.codex/state_5.sqlite`) and per-session JSONL event files — a different storage model from Claude Code, so this is a dedicated adapter rather than a fork of `claude://`.

**Session discovery and search:**
```bash
# List all sessions (newest first, SQLite — fast)
reveal 'codex://'

# Filter by title or first message (SQLite metadata, fast)
reveal codex://sessions/ --where 'session~=auth-refactor'

# Full-text search across all session JSONL content
reveal codex://sessions/ --match authentication

# Full-text search scoped to a date range
reveal codex://sessions/ --match authentication --since 2026-07-01
```

**Session analysis:**
```bash
# Session overview: turns, tool calls, tokens, duration, git state
reveal 'codex://019e5cc5'

# Fast session recovery — last agent message only
reveal codex://019e5cc5 --view last

# Per-turn token breakdown (input/cached/output/reasoning)
reveal codex://019e5cc5 --view tokens

# Thread goal from goals_1.sqlite (objective + token budget)
reveal codex://019e5cc5 --view goal

# User + agent conversation turns
reveal 'codex://019e5cc5/messages'

# Composed readable view: overview + prompts + agent narrative in one call
reveal 'codex://019e5cc5/digest'

# Each user prompt paired with the agent's final reply before the next prompt
reveal 'codex://019e5cc5/exchanges'

# Single raw JSONL record by index (negative indexing supported)
reveal 'codex://019e5cc5/message/-1'

# Paired function_call + function_call_output events
reveal 'codex://019e5cc5/tools'

# Shell commands with exit codes and output
reveal 'codex://019e5cc5/shell'

# Errors and warnings
reveal 'codex://019e5cc5/errors'

# Tools + shell interleaved chronologically
reveal 'codex://019e5cc5/workflow'

# Full event stream (all JSONL event types in order)
reveal 'codex://019e5cc5/timeline'
```

**Codex install introspection:**
```bash
# Resolved paths + DB stats
reveal 'codex://info'

# ~/.codex/history.jsonl prompt history
reveal 'codex://history'

# ~/.codex/config.toml (secrets masked)
reveal 'codex://config'

# A single config value by dot-path (applied AFTER secret masking)
reveal codex://config --key model

# ~/.codex/memories/ (MEMORY.md + session summaries)
reveal 'codex://memories'

# Stage1/Stage2 memory consolidation pipeline status
reveal 'codex://memories/pipeline'

# ~/.codex/rules/*.rules (Starlark permission rules)
reveal 'codex://rules'

# ~/.codex/skills/**/SKILL.md (installed skill definitions)
reveal 'codex://skills'
reveal 'codex://skills/openai-docs'

# Installed plugin manifests
reveal 'codex://plugins'
```

**UUID prefix**: Use the first 7+ hex chars of a UUID — `reveal 'codex://019e5cc5'` resolves to the matching session. No need to type the full UUID.

**codex:// session views:**
- `codex://` — list all user sessions (subagent sessions filtered out)
- `codex://<UUID>` — overview: turns, tool calls, tokens, duration, git branch
- `codex://<UUID> --view last` — last agent message — fastest recovery
- `codex://<UUID> --view tokens` — per-turn table: INPUT / CACHED / OUTPUT / REASON / TOTAL
- `codex://<UUID> --view goal` — thread goal from `goals_1.sqlite` (objective, status, token budget)
- `codex://<UUID>/messages` — user + agent conversation turns with memory citations
- `codex://<UUID>/digest` — composed readable view: overview + prompts + agent narrative in one call
- `codex://<UUID>/exchanges` — each user prompt paired with the agent's final reply before the next prompt
- `codex://<UUID>/message/<n>` — single raw JSONL record by 0-based index (negative indexing, e.g. `-1` = last)
- `codex://<UUID>/tools` — function_call/output pairs with success rates
- `codex://<UUID>/shell` — exec_command_end events: command, exit code, output
- `codex://<UUID>/errors` — error/warning/guardian_warning events
- `codex://<UUID>/workflow` — tool calls + shell commands interleaved chronologically
- `codex://<UUID>/timeline` — every JSONL event with brief summary (session_meta, turn_context, messages, tool calls, token counts, etc.)

**codex:// install views:**
- `codex://info` — diagnostic path dump (resolved dirs, DB stats)
- `codex://history` — prompt history from `~/.codex/history.jsonl`
- `codex://config` — `~/.codex/config.toml` with recognized secrets masked (`--key <dotpath>` for a single value, applied after masking)
- `codex://memories` — `~/.codex/memories/` tree with file content
- `codex://memories/pipeline` — Stage1/Stage2 consolidation status from `stage1_outputs`
- `codex://rules` — Starlark permission rules from `~/.codex/rules/*.rules`
- `codex://skills` — installed skill definitions from `~/.codex/skills/**/SKILL.md` (`/skills/<name>` for one)
- `codex://plugins` — installed plugin manifests (`/plugins/<name>` for one)

**When to use which view:**

| Scenario | Command |
|----------|---------|
| "What did this session do?" | `reveal 'codex://<UUID>'` (or `.../digest` for a composed narrative) |
| "What did I ask, what did it finally say?" | `.../exchanges` |
| "What order did things happen?" | `.../workflow` |
| "What was every event?" | `.../timeline` |
| "How many tokens did it use?" | `... --view tokens` |
| "What shell commands ran?" | `.../shell` |
| "Which tools were called?" | `.../tools` |
| "Why did something fail?" | `.../errors` |
| "Where did the session stop?" | `... --view last` |
| "What was the goal?" | `... --view goal` |
| "Find sessions titled/about X" | `codex://sessions/ --where 'session~=X'` |
| "Has X been discussed?" | `reveal codex://sessions/ --match X` |
| "What's in memory?" | `codex://memories` |
| "Is memory pipeline running?" | `codex://memories/pipeline` |
| "What skills/plugins are installed?" | `codex://skills` / `codex://plugins` |

**Progressive analysis workflow:**
```bash
# 1. Start with overview (cheapest)
reveal 'codex://019e5cc5'

# 2. See what happened in order
reveal 'codex://019e5cc5/workflow'

# 3. Check token cost
reveal codex://019e5cc5 --view tokens

# 4. Drill into errors if something went wrong
reveal 'codex://019e5cc5/errors'

# 5. Full forensics if needed
reveal 'codex://019e5cc5/timeline'
```

**Key differences from claude://:**
- Session IDs are UUIDs (not slug names) — use 7+ hex prefix for convenience
- SQLite-first: session listing and search never touch JSONL files
- Reasoning blocks are encrypted — only count is shown, not content
- Native shell execution via `exec_command_end` events (older/sandbox sessions) OR `exec_command` function_call tool (recent sessions)
- Thread goals: `goals_1.sqlite` stores per-session objective + token budget
- Memory pipeline: `stage1_outputs` table tracks consolidation state

Full guide: `reveal help://codex`

---

## Output Formats

**This section covers `--format` itself.** For the other three ways to get
extra context out of a call — the `meta.warnings/errors/confidence` trust
envelope (always on), `--provenance` (reproducibility manifest), and
`--perf` (invocation timing/RSS log) — see `reveal help://output-diagnostics`.

**Choose format based on use case:**

```bash
# Human-readable (default)
reveal file.py

# JSON for scripting
reveal file.py --format=json

# Grep-friendly (name:line format)
reveal file.py --format=grep

# Typed JSON (with containment relationships)
reveal file.py --typed --format=json

# Copy to clipboard (also prints normally) — works on subcommands too
reveal file.py --copy
reveal file.py process_request --copy
reveal metrics . --view hotspots --copy

# Suppress breadcrumb hints (clean output for scripts / agents)
reveal file.py -q                    # -q / --breadcrumbs off

# Default format for every call in this shell / agent session
export REVEAL_FORMAT=json
reveal file.py                       # JSON now
reveal file.py --format text         # an explicit --format always wins
```

`REVEAL_FORMAT` sets the default `--format` for every entry point — files, `uri://` adapters and subcommands (`reveal metrics`, `reveal check`, …). An explicit `--format` on the command line overrides it. A word that is not `text`, `json` or `grep` exits 2 naming the variable.

**Where each format works.** `text` and `json` work everywhere except `--show-ast`, `--decorator-stats`, `--agent-help` and the nginx file reports other than `--validate-nginx-acme` and `--global-audit`, which print text. `grep` works for a single file (structure and element), `--grep` on a file or directory (one `path:line:text` row per hit), `reveal ast`, `reveal env`, `reveal markdown` and `reveal check`. On a file each line of stdout is a `path:line:text` row, and a notice goes to stderr; `env` prints `env://NAME:value` and `markdown` a file, or a file and a value with a tab between. `--typed` lists the elements of a single file (with `--format json`, their tree; element views such as `--view boundary` render text and JSON only; `--format typed` was removed). Anywhere else an explicit `--format grep` exits 2 with the supported list, instead of printing text (a `REVEAL_FORMAT` default falls back to text with a note).

`--output FORMAT=PATH` writes a file with supported URI requests, `reveal check`, and adapter-backed commands. It repeats for several destinations; FORMAT alone selects stdout. A requested JSON file is written even with JSON stdout. The removed `--also-json PATH` exits 2 naming `--output json=PATH`. Unsupported formats and two stdout destinations exit 2 before analysis; a failed file write exits 3 while the primary answer and other successful files survive. Ordinary file/directory views reject file sinks rather than silently ignoring them.

`reveal check DIR` and `reveal check FILE` write text, grep and JSON files from the same analysis (`FILE --check` was removed: it exits 2 naming `reveal check`). `--limit N` caps the files with issues in each of them; `--max-items` caps the findings of text and JSON, not grep's. `reveal check --stdin` prints each file's result in input order: text/grep files contain that stream, while each JSON file contains one aggregate document with `files[]` and `summary`. An empty stdin run writes an empty text/grep file or a JSON aggregate with zero files. File-sink stdin requests require native file paths; URI inputs exit 2 before analysis. `reveal --stdin` rejects file sinks.

**Token budget flags (URI adapters — limits list fields like items/results/checks/commits):**
```bash
# Stop after N results (text and JSON both respect this)
reveal ast ./src --where 'complexity>5' --max-items 20

# Truncate long string values to N chars (useful for `reveal calls` call lists, git messages, etc.)
reveal calls ./src --sort=-callers --max-snippet-chars 80

# Combine: first 50 items, strings max 80 chars
reveal calls ./src --sort=-callers --max-items 50 --max-snippet-chars 80
```
Any cut list is disclosed the same way, whatever cut it (`--max-items`, `--head`, `--limit`, an adapter's default cap): text output ends with `⚠ Truncated <field>: showing N of M — <how to see more>`, and JSON carries it as a `meta.warnings` entry `{"type": "truncated", "field", "shown", "total", "cause", "message"}`. When a URI result has one list, `--max-items` also adds `meta.budget` with a cursor for pagination. A result with several lists (`reveal://`) and a file's lists are each cut on their own, like `--head`, so they carry only the per-list entries. A truncated result exits 0.

A file's text view shows at most 500 items per category (50 for a minified file) and says so; `--format json` and `--typed` return every item, because they are data. Pass `--max-items N` to cap the JSON too: the cut is reported in `meta.warnings` like any other.

### JSON Format Details

**Standard JSON output:**
```json
{
  "file": "src/main.py",
  "type": "file_structure",
  "analyzer": {
    "type": "explicit",
    "language": "python"
  },
  "meta": {
    "extractable": {
      "types": ["function", "class"],
      "elements": {
        "function": ["load_config", "process_data", "main"],
        "class": ["Config", "DataProcessor"]
      },
      "examples": ["reveal src/main.py load_config"]
    }
  },
  "structure": {
    "imports": [{"line": 1, "name": "os"}, {"line": 2, "name": "sys"}],
    "functions": [
      {
        "name": "load_config",
        "line": 45,
        "line_end": 56,
        "line_count": 12,
        "nesting_depth": 1,
        "complexity": 3
      }
    ],
    "classes": []
  }
}
```

**Key fields for agents:**
- `type` - `file_structure` for every file; the language is `analyzer.language` (the word `help://languages/WORD` takes, or a format name such as `csv`)
- `meta.warnings`, `meta.confidence`, `meta.parse_mode` - What the analyzer could not read, when it says so
- `meta.extractable.types` - What element types can be extracted (function, class, section, etc.)
- `meta.extractable.elements` - Map of type → list of extractable names
- `meta.extractable.examples` - Ready-to-use extraction commands

**Using meta.extractable:**
```bash
# Discover what's extractable
reveal app.py --format=json | jq '.meta.extractable'

# Get list of functions
reveal app.py --format=json | jq '.meta.extractable.elements.function'

# Get example command
reveal app.py --format=json | jq -r '.meta.extractable.examples[0]'
```

**Typed JSON output** (--typed --format=json) — a containment tree: classes carry their methods in `children`, and `stats` counts elements by category (element fields trimmed here). A node's `depth`, and `stats.max_depth`, are its place in this tree (0 at the top, 1 for a method), not how deep its code nests:
```json
{
  "type": "typed_structure",
  "file": "src/models.py",
  "stats": {"total": 10, "roots": 7, "max_depth": 1, "import": 2, "function": 6, "class": 2},
  "tree": [
    {
      "name": "Batch",
      "category": "class",
      "line": 28,
      "line_end": 40,
      "children": [
        {"name": "__init__", "category": "function", "line": 33, "line_end": 34},
        {"name": "run", "category": "function", "line": 36, "line_end": 40}
      ]
    }
  ]
}
```
An XML file's tree holds every element below the root: its tag as `name`, its lines, and what is inside it in `children`.
`reveal ast FILE.xml` lists the same elements as rows. The plain outline shows two levels.
`meta` and `error` are the plain outline's: `meta.parse_recovered` is true for a file read through a syntax error.

### JSON + jq Filtering Patterns

```bash
# Find complex functions
reveal app.py --format=json | jq '.structure.functions[]? | select(.complexity > 10)'

# Find functions > 50 lines
reveal app.py --format=json | jq '.structure.functions[]? | select(.line_count > 50)'

# List all classes
reveal app.py --format=json | jq '.structure.classes[]?.name'

# Count functions per file
find src/ -name "*.py" | reveal --stdin --format=json | \
  jq '.results[].data | {file: .source, count: (.structure.functions | length)}'

# Find files with no docstrings (empty imports)
find src/ -name "*.py" | reveal --stdin --format=json | \
  jq '.results[].data | select(.structure.imports | length == 0)'
```

---

## Advanced: Pipeline Workflows

**reveal works in Unix pipelines:**

```bash
# Check all Python files
find src/ -name "*.py" | reveal check --stdin

# Get outline of modified files
git diff --name-only | reveal --stdin --outline

# Find complex functions across codebase
find . -name "*.py" | reveal --stdin --format=json | \
  jq '.results[].data.structure.functions[]? | select(.complexity > 10)'

# Quality check on recent commits
git diff HEAD~5 --name-only | reveal check --stdin
```

### Pattern 0: Extract-then-Batch Pipeline

**Goal:** Use structured extraction to feed a batch check — no grep/awk needed

```bash
# Extract domains from nginx config, then SSL-check all of them
reveal /etc/nginx/conf.d/app.conf --extract domains | \
  reveal health --stdin

# Show only failures (fast triage for large configs)
reveal /etc/nginx/sites-enabled/ --extract domains | \
  reveal health --stdin --only-failures

# cPanel: check disk SSL for one user, live-probe each non-ok cert
reveal cpanel://USERNAME/ssl --only-failures --check-live

# Pattern detection with minimum severity filter
reveal check src/ --severity high
```

### Pattern 1: Finding All High-Complexity Functions

**Goal:** Identify refactoring targets across entire codebase

```bash
# Method 1: AST query (fastest)
reveal ast ./src --where 'complexity>10'

# Method 2: Pipeline with jq (more control)
find src/ -name "*.py" | reveal --stdin --format=json | \
  jq -r '.results[].data.structure.functions[]? |
         select(.complexity > 10) |
         "\(.file):\(.line) - \(.name) (complexity: \(.complexity))"' | \
  sort -t: -k3 -nr

# Output:
# src/processor.py:234 - process_request (complexity: 15)
# src/auth.py:67 - authenticate (complexity: 12)
```

### Pattern 2: Security Audit Across Entire Project

**Goal:** Find all security issues in one scan

```bash
# Quick scan (B, S rules only)
find . -name "*.py" | reveal check --stdin --select B,S > security_audit.txt

# Print only the files that fail (exit 1: a high-severity finding)
find . -name "*.py" | while read f; do
  report=$(reveal check "$f" --select S 2>&1) || printf '%s\n' "$report"
done

# JSON output for automation
find . -name "*.py" | reveal check --stdin --select S --format=json | \
  jq '.files[] | select(.total > 0) | {file, total, detections}'
```

### Pattern 3: Tracking Code Quality Over Time

**Goal:** Monitor quality metrics across commits

```bash
# Create quality baseline
find src/ -name "*.py" | reveal check --stdin > baseline.txt

# After changes, compare
find src/ -name "*.py" | reveal check --stdin > current.txt
diff baseline.txt current.txt

# Track complexity over time
git log --oneline | head -10 | while read commit _; do
  git checkout $commit 2>/dev/null
  complexity=$(find src/ -name "*.py" | reveal --stdin --format=json | \
    jq '[.results[].data.structure.functions[]?.complexity | numbers] | add / length')
  echo "$commit: avg complexity $complexity"
done
```

### Pattern 4: Pre-commit Hook Integration

**Goal:** Block commits with quality issues

```bash
# .git/hooks/pre-commit
#!/bin/bash

# Get staged Python files
staged_files=$(git diff --cached --name-only --diff-filter=ACM | grep "\.py$")

if [ -z "$staged_files" ]; then
  exit 0
fi

# Check quality. The exit status is the verdict: 1 is a high-severity finding,
# 3 a check that could not finish. Never grep the report for it.
if ! echo "$staged_files" | reveal check --stdin --select B,S; then
  echo ""
  echo "Fix issues or use 'git commit --no-verify' to skip"
  exit 1
fi

echo "✅ Quality checks passed"
exit 0
```

---

## When reveal Won't Help

**Don't use reveal for:**
- Binary files (use file-specific tools like `objdump`, `hexdump`)
- Very large files >10MB (performance degrades, use `head`/`tail`)
- Real-time log tailing (use `tail -f`)
- Text search across hundreds of files at scale (use `ripgrep`/`grep` — faster; use `reveal --grep` when you want structural context)
- Compiled binaries (use language-specific tools)
- Media files (images, videos, audio)

**Use reveal for:**
- Understanding code structure
- Extracting specific functions/classes
- Quality checks and code analysis
- Progressive file exploration
- Python environment debugging
- Config file validation
- JSON/JSONL navigation
- Markdown documentation analysis

---

## File Type Support

**reveal auto-detects and provides structure for:**

### Programming Languages (every language `reveal help://languages` lists — run it for the live breakdown)
Python, JavaScript, TypeScript, Rust, Go, Java, C, C++, C#, Scala, Swift, Kotlin, Dart, Elixir, Zig, GDScript, Bash, PowerShell, SQL, PHP, Ruby, Lua, and more — plus 7 tree-sitter fallback languages (elm, erlang, haskell, objc, ocaml, r, verilog) that get a raw file view and a best-effort outline (may be empty)

**Structure provided (explicit analyzers):** Functions, classes, methods, imports, decorators, complexity

**Bash/Shell scripts (`.sh`, `.bash`):** Also extracts top-level variable assignments (config vars, paths, defaults). Only top-level vars — assignments inside functions, loops, and `if` blocks are excluded. Example:
```
File: platform-loop.sh (134 lines)

Variables (7):
  :22     PHP = /usr/local/bin/php
  :25     SERVICE = platform-worker
  :28     FB_LOCK_SHARDS = ${FB_LOCK_SHARDS:-5}
```

### Configuration & Data Formats
Nginx, Dockerfile, TOML, YAML, JSON, JSONL, CSV, XML, INI, HCL (Terraform), GraphQL, Protocol Buffers, Batch scripts

**Validation:** Format-specific rules (N-series for Nginx, S701 for Docker)

### Document Formats
Markdown, Jupyter notebooks (.ipynb)

**Features:** Link extraction, code block extraction, frontmatter parsing

### Office Documents
Excel (.xlsx), Word (.docx), PowerPoint (.pptx)

**Features:** Structure view, metadata, content extraction, cross-sheet search

A heading, a sheet or a slide is read by the name the outline gives it (`reveal report.docx "Budget"`). A table, a picture and the
`overview` row are listed with their sizes and have no text to read: naming one exits 2.

**xlsx:// cross-sheet search:**
```bash
# Search all sheets in a workbook (case-insensitive)
reveal xlsx file.xlsx --match pattern

# Cap results
reveal xlsx file.xlsx --match error --limit 20

# JSON output for scripting
reveal xlsx file.xlsx --match pattern --format=json
```

**Check supported types:** `reveal help://languages`

**File type detection:**
```bash
# See how reveal interprets a file
reveal file.unknown --meta

# Which analyzer reveal picks (or none), and its fallback status
# (--language only filters markdown code blocks; it does not force an analyzer)
reveal 'help://capabilities/<file>'
```

---

## Real-World Examples

### Example 1: "User reports auth bug"

**Scenario:** User can't log in, investigate authentication system

```bash
# 1. Find auth-related code
reveal ast ./src --where 'name=*auth*'

# Output (abridged):
# Results: 8
#
# File: src/auth/handler.py
#   :  45  authenticate_user [38 lines, complexity: 6]

# 2. Check structure of main auth file
reveal src/auth/handler.py

# 3. Extract suspect function
reveal src/auth/handler.py authenticate_user

# 4. Quality check (look for bugs)
reveal check src/auth/handler.py --select B,S

# Output (one finding of several):
# src/auth/handler.py:52:1 ⚠️  B003 @property 'options' is 18 lines (max 8)
```

**Result:** Found overly complex @property causing hard-to-trace side effects.

### Example 2: "Need to refactor complex code"

**Scenario:** Code review identified complex functions, prioritize refactoring

```bash
# 1. Find complex functions across codebase
reveal ast ./src --where 'complexity>10' --where 'lines>50'

# Output (abridged):
# Results: 5
#
# File: src/processor.py
#   : 234  process_request [87 lines, complexity: 15]

# 2. See structure of worst offender
reveal src/processor.py --outline

# 3. Extract function to understand it
reveal src/processor.py process_request

# 4. Check for other issues
reveal check src/processor.py

# Output:
# C901: High cyclomatic complexity (complexity: 15)
# B001: Bare except clause catches all exceptions
# C902: Function too long (78 lines)
```

**Result:** Complex function has multiple issues, good refactoring candidate.

### Example 3: "Review PR changes"

**Scenario:** Reviewing 15-file pull request

```bash
# 1. See what changed
git diff --name-only main

# Output:
# src/auth.py
# src/models.py
# tests/test_auth.py
# ... (12 more files)

# 2. Get structure overview
git diff --name-only main | reveal --stdin --outline

# 3. Quality check Python files
git diff --name-only main | grep "\.py$" | reveal check --stdin

# Output shows 3 files with issues

# 4. Deep dive on specific file
reveal check src/auth.py

# Output (the findings, abridged):
# src/auth.py:12:1 ⚠️  B003 @property 'options' is 18 lines (max 8)
# src/auth.py:40:5 ❌ B001 Bare except clause catches all exceptions including SystemExit

# 5. Extract problematic function
reveal src/auth.py authenticate_user

# 6. One-shot gate for CI: exit 0 clean, 1 findings, 2 bad range, 3 incomplete
reveal check --changed main..HEAD --format json | jq -e '.summary.total_issues == 0'
```

**Result:** Found security issue and complexity problem before merge.

### Example 4: "Documentation link cleanup"

**Scenario:** Refactored docs, need to find broken links

```bash
# 1. Find all broken internal links
find docs/ -name "*.md" | while read f; do
  broken=$(reveal "$f" --links --link-type internal | grep -c BROKEN)
  if [ "$broken" -gt 0 ]; then
    echo "=== $f ($broken broken) ==="
    reveal "$f" --links --link-type internal | grep BROKEN
  fi
done

# Output:
# === docs/setup.md (2 broken) ===
#     X Line 4    [old API](./old_api.md) [BROKEN]
#     X Line 9    [config](#configuration) [BROKEN]

# 2. Fix links and verify
reveal docs/setup.md --links --link-type internal

# Output: no line says [BROKEN]
```

**Result:** Found and fixed 12 broken links across documentation.

---

## Troubleshooting

### Issue: "--hotspots on a path exits 2"

**Problem:** the hotspot ranking is the `metrics` noun's view (`--view hotspots`), not a path option:
`reveal src/ --hotspots` exits 2 and names the command. The legacy `reveal metrics . --hotspots` exits 2 too, naming `--view hotspots`.

**Correct — the metrics subcommand:**
```bash
reveal metrics . --view hotspots                  # Hotspots in current directory
reveal metrics ./src --view hotspots --limit 20     # Show top 20 instead of default 10
reveal metrics . --view hotspots --format json    # JSON output for CI/scripting
```

**`reveal metrics --help`** — full options. The removed `reveal hotspots` exits 2 and names its replacements
naming `metrics --view hotspots` (files) and the `reveal ast` complexity sort (functions).

---

### Issue: "No structure found"

**Symptoms:**
```
File: script.sh (134 lines)
No structure available (134 lines)
```

The message now includes line count — use it to decide whether `Read` is worth the tokens.

**Automatic fallbacks (no action needed):**
- **≤50 lines with no structure** — reveal renders the full file inline with line numbers. No `Read` needed.
- **Bash/shell scripts** — top-level variable assignments are extracted even if there are no functions. Flat worker scripts show their config vars automatically.

**Causes & Solutions for genuine "no structure":**

1. **Syntax errors or grammar gaps in the file** — reveal tells you; you don't need a separate check.
   - The outline (bare and `--outline`) prints `⚠️  Parse recovered from syntax tree-sitter could not read: this outline may be incomplete or wrong (a grammar gap or a real syntax error).` and JSON carries `meta.parse_recovered: true`. Treat that outline as a lower bound.
   - Reading one element or element view of such a file prints the same kind of warning on stderr, with `meta.parse_recovered` in JSON, and exits `0`.
   - A file whose own parser fails outright (malformed XML, a notebook that isn't JSON) prints `Error (<file>): <the parser's message>` on stderr and exits `1`; JSON carries it as the top-level `error`.
   - `reveal check` reports `⚠️  file did not parse cleanly — results may be incomplete or incorrect` and exits `3` (scan incomplete), including for malformed JSON/YAML/TOML/XML/notebooks/JSONL.
   - A file whose substance is top-level code (no enclosing function) gets `⚠️  Partial outline: N of M code lines (P%) are top-level code outside any listed function/class (first at line X).` plus a ready `reveal "<file>" :X-<end>` command; JSON carries `meta.coverage`.
   ```bash
   reveal script.py --format json | jq '.meta.parse_recovered, .meta.coverage'
   reveal check script.py            # exit 3 if it did not parse cleanly
   python -m py_compile script.py    # the language's own parser, for the exact error
   ```
   (`reveal check <path> --select E` only runs E501 line length — it does not report syntax errors.)

2. **Unsupported language/extension**
   ```bash
   # Check file type detection
   reveal file.unknown --meta

   # Which analyzer reveal picks (or none), and its fallback status
   reveal 'help://capabilities/<file>'
   ```

3. **TreeSitter parser missing**
   ```bash
   # Try without TreeSitter (uses fallback)
   reveal script.py --fallback off

   # Check which parsers are available
   reveal reveal://adapters
   ```

4. **File is binary/compiled**
   ```bash
   # Check file type
   file script.py

   # Don't use reveal on binary files
   ```

---

### Issue: "Element not found"

**Symptoms:**
```bash
reveal app.py missing_function
# Error: Element 'missing_function' not found in app.py
# Available: validate_token, refresh_token, create_session, ... (and 3 more)
```

The error message itself lists available names — use one directly and skip the full-file roundtrip.

**Causes & Solutions:**

1. **Typo in element name** — check the `Available:` line in the error, or:
   ```bash
   # See all available elements
   reveal app.py

   # Use grep-friendly format
   reveal app.py --format=grep | grep -i "function"
   ```

2. **Element is nested (method in class)**
   ```bash
   # Wrong: reveal app.py method_name
   # Right: reveal app.py ClassName.method_name

   # See class hierarchy
   reveal app.py --outline
   ```

3. **Element in different file**
   ```bash
   # Search across codebase
   reveal ast ./src --where 'name=*missing_function*'
   ```

4. **Element is private/internal**
   ```bash
   # Private functions (starting with _) are included
   reveal app.py _private_function  # Works

   # Check if it exists
   reveal app.py --format=json | jq '.structure.functions[]?.name'
   ```

---

### Issue: "Output too large"

**Symptoms:**
```bash
reveal huge_file.py
# Output: 15,000 lines (too much)
```

**Solutions:**

1. **Use progressive disclosure**
   ```bash
   # See structure only (not content)
   reveal huge_file.py --outline

   # First 10 functions
   reveal huge_file.py --head 10

   # Last 5 functions
   reveal huge_file.py --tail 5

   # Items 2-4 of each list (outline items, not lines; lines are reveal huge_file.py :100-150)
   reveal huge_file.py --range 2-4
   ```

2. **Extract specific element**
   ```bash
   # Don't dump entire file
   reveal huge_file.py target_function

   # A long element: its first 40 lines (--tail/--range work too, counted in lines)
   reveal huge_file.py target_function --head 40
   ```

3. **Use JSON + jq filtering**
   ```bash
   # Find what you need
   reveal huge_file.py --format=json | jq '.structure.functions[]? | select(.name | contains("target"))'
   ```

4. **Limit output**
   ```bash
   # Show only complex functions
   reveal huge_file.py --format=json | jq '.structure.functions[]? | select(.complexity > 10)'
   ```

---

### Issue: "Performance slow"

**Symptoms:**
```bash
reveal deep_dir/
# Takes 30+ seconds
```

**Solutions:**

1. **Use --fast mode**
   ```bash
   # Skip line counting (major speedup)
   reveal large_dir/ --fast
   ```

2. **Limit tree depth**
   ```bash
   # Only show 2 levels deep
   reveal deep_dir/ --depth 2
   ```

3. **Limit entries shown**
   ```bash
   # Global limit: stop after 100 total entries
   reveal huge_dir/ --max-entries 100

   # Per-directory limit: 50 per dir, then snip (default)
   reveal project/ --dir-limit 50

   # Unlimited per-directory (but global limit still applies)
   reveal project/ --dir-limit 0
   ```

   **When to use which:**
   - `--max-entries` - Hard cap on total output (token budget)
   - `--dir-limit` - Control per-directory verbosity (stops node_modules from consuming budget)

4. **Use AST queries instead**
   ```bash
   # Don't traverse directory
   # Instead, query directly
   reveal ast ./deep_dir --where 'name=target*'
   ```

5. **Exclude large subdirectories**
   ```bash
   # Skip node_modules, .git, etc.
   reveal project/ --exclude node_modules,venv,.git
   ```
   What git ignores is already skipped by every directory walk (git's own answer, so
   tracked files are never dropped); `--respect-gitignore off` includes it.

---

### Issue: "Exit code 2 is breaking my pipeline / parallel tool calls"

**Exit codes are per command** — a non-zero exit is a machine-readable summary of the result, almost never a crash. The output (text or JSON) is still produced and valid.

| Command | `0` | `1` | `2` | `3` |
|---------|-----|-----|-----|-----|
| `reveal check` (also `--changed RANGE`, `--stdin`) | no high-severity issue (medium and low ones are listed) | a high-severity issue, or one of the `--fail-on` level | request rejected before scanning (bad arguments, missing path, URI given as a path, unknown `--profile`, unusable `--changed` range, an option the answer does not read, such as `--exclude` on one file) | scan incomplete — a file could not be parsed or checked, git could not list the files of `--changed` (git not installed, no merge base), or a requested `--output json=PATH` artifact could not be written (the report is still printed; beats findings and `--exit-zero`) |
| `reveal health` | all targets pass | findings (warnings or failing checks, severe ones included) | usage error (no target) | a check failed, could not reach its target (a missing local path included) or was incomplete (a skipped oversized directory, a degraded parse) |
| `ssl://… --check`, `domain://… --check` | pass | warning (e.g. cert expiring <30 days) | critical/failure (expired, <7 days, DNS/HTTP failure) | — |
| nginx `--validate-nginx-acme` / `--check-acl` / `--cpanel-certs`, `cpanel://USER/full-audit`, `nginx:// --audit` | pass | — | failure / gaps found | — |
| `reveal nginx.conf --global-audit` | every directive present | a directive is missing | the file is not an nginx config | the braces do not balance |
| Direct `imports` / `metrics` (subcommand or URI) | complete without an enabled gate matching | explicit `--fail-on findings` matches (imports: the `--circular`, `--unused` or `--violations` answer has a row; metrics: the `--view hotspots` answer has `summary.has_findings`) | invalid request, including `--fail-on findings` on a view with no findings verdict (imports without `--circular`/`--unused`/`--violations`, metrics without `--view hotspots` or with `--view provenance`) | incomplete analysis/output failure |
| Direct `surface` / `contracts` / `overview` / `pack` / `patches` (subcommand or URI) | completed requested analysis | — | invalid resource/parameter or unsupported gate | required analysis/output incomplete or failed |
| Other commands given a path that doesn't exist (`reveal markdown`, `json://`, `git://` outside every repository, ...) | — | — | `Error: … Path not found` (a directory that exists outside a repository is `git://`'s not-applicable answer, exit `0`); inside a repository, `git://` on a file not in the tree at the ref (`File not found at <ref>`) or an unknown ref (`Cannot resolve ref`); `reveal markdown DIR --backlinks DOC` for a doc no document in DIR is (`backlinks target … is not a document under DIR`) | — |
| `diff://`, given a path that doesn't exist | — | `Error: … not found` | — | — |
| `reveal FILE`, `reveal FILE NAME` with its element flags, `reveal FILE --grep`, `--stdin` | answered | — | missing path or element, a file no analyzer reads, an invalid `--grep` pattern, an option the answer does not read (`reveal a.py --select B001`, which is `reveal check a.py --select B001`; `--related` on a file that is not Markdown), two options that each choose the answer (`--files --grep X`); with `--stdin` or `@FILE`, a listed file that does not read a flag, while the others answer, or a list that reads none of the paths it names | the file exists but could not be read, or an element flag could not follow code nested too deeply (`--stdin`: a listed file could not be read; the others are still answered, and a listed path that no longer exists is skipped with a warning and does not decide the exit) |
| An argument the run would ignore: a path given to a mode that reads none (`reveal a.py --rules`, `--adapters`, `--languages`, `--list-schemas`, `--explain`, `--stdin`, ...), a second path given to a flag that reads no element (`reveal a.py b.py --meta`, `reveal a.html b.html --metadata`, `--links`, `--typed`), an element beside `--section` (`reveal a.md b.md --section X`), a name beside a line (`reveal a.py:7 NAME`), an element no view reads (`reveal DIR NAME`, `reveal FILE NAME` beside `--grep`/`--name`/`--type`/`--sort`, `reveal sqlite://x.db TABLE` on an adapter with no element view: name it in the URI), `--stdin` beside `--section`, or `--stdin` beside `--decorator-stats`/`--explain-file`/`--capabilities`/`--show-ast` (those read one path; loop over the paths instead) | — | — | usage error: stderr names the flag and the ignored argument, nothing runs | — |

**`reveal check --exit-zero`** always exits 0 once the scan completed — findings and unparseable files move into the output only (a genuine usage error still exits 2, and so does a line of `check --stdin` that is a URI or a command). Use it to drop `check` into a `set -e` / CI pipeline.

**For every other command, use `|| true` at the call site:**
```bash
# In a shell pipeline — don't stop on findings
reveal ssl://example.com --check || true

# In a script that should continue regardless
reveal /etc/nginx/conf.d/users/myuser.conf --validate-nginx-acme --only-failures || true

# In a Makefile
check-ssl:
    reveal ssl://example.com --check || true
```

**For AI agents running parallel tool calls:**
If your agent framework treats any non-zero exit as a tool failure, use `reveal check --exit-zero` for `check` and `|| true` for everything else. The output (text or JSON) is produced regardless of exit code — the exit code is purely a machine-readable summary of the result.

```bash
# These all produce output — exit code just summarizes the result
reveal ssl://example.com --check           # exits 2 if expired
reveal ssl://example.com --check || true   # always exits 0; output identical
reveal check src/ --exit-zero              # always exits 0 once the scan completed
```

---

## Complete Rules Reference

### Bug Detection (B)

**B001: Bare except clause catches all exceptions**
```python
# ❌ Bad
try:
    risky_operation()
except:  # Catches everything, even KeyboardInterrupt and SystemExit
    pass

# ✅ Good
try:
    risky_operation()
except ValueError:
    pass
```
- A handler whose last statement rethrows (`raise`, C++/C# `throw;`) is not flagged

**B002: @staticmethod should not have 'self' parameter**
```python
# ❌ Bad - 'self' is meaningless on a staticmethod
class MyClass:
    @staticmethod
    def helper(self, value):
        return value * 2

# ✅ Good
class MyClass:
    @staticmethod
    def helper(value):
        return value * 2
```

**B003: @property with complex body**
Properties should be simple getters. Threshold: 8 lines (`rules: {B003: {max_lines: 15}}` in `.reveal.yaml`).
```python
# ❌ Bad - 20-line property with logic
@property
def headers(self):
    result = {}
    if self._override:
        result = self._override.copy()
    for k, v in self._base.items():
        if k not in result:
            result[k] = v
    # ... more logic ...
    return result

# ✅ Good - simple getter
@property
def headers(self) -> dict:
    return self._headers  # trivial accessor

# ✅ Also good - logic moved to a regular method
def get_headers(self) -> dict:
    # complex logic lives here instead
    ...
```

**B004: @property has no return statement**
```python
# ❌ Bad - property that never returns a value
class MyClass:
    @property
    def value(self):
        self._compute()  # forgot to return!

# ✅ Good
class MyClass:
    @property
    def value(self):
        return self._value
```

**B005: Import references non-existent or unresolvable module**
```python
# ❌ Bad
from nonexistent_module import SomeClass  # B005 - module not found
import typo_in_name                       # B005 - module not found

# ✅ Good
from actual_module import SomeClass
```
- JS/TS: flags only a path the source tree should hold. A bundle's own `require`, a `?url` suffix on a file that exists, a workspace package's `exports` target and React Router's `./+types` are not flagged

**B006: Broad exception handler with silent pass**
```python
# ❌ Bad - swallows all errors silently
try:
    process_data()
except Exception:
    pass  # B006 - bugs hide here

# ✅ Good - at minimum, log it
try:
    process_data()
except Exception as e:
    logger.warning("process_data failed: %s", e)
```

**B007: Adapter exception handler logs the failure but never records it in the answer**
For code that writes reveal adapters: a handler that only logs lets the answer read as
complete. Record the failure with `record_composed_error()` as well. `reveal help://rules/B007`
gives the full rule.

---

### Security Issues (S)

**S001: Hardcoded secrets**
```python
# ❌ Bad - secret committed to source
OPENAI_API_KEY = "sk-proj-abc123..."
password = "hunter2"

# ✅ Good
import os
OPENAI_API_KEY = os.environ["OPENAI_API_KEY"]
```
- Detects `sk-proj-`, `ghp_`, `AKIA*` key prefixes and secret-named assignments
- Applies to `.py`, `.env`, `.yaml`, `.toml`
- Skips values that are no credential: `${{ .. }}` expressions, Maven coordinates, public keys, and plain words or sentences unless the name is a password

---

**S701: Docker security best practices**
```dockerfile
# ❌ Bad - Running as root
FROM python:3.11
COPY . /app
CMD ["python", "app.py"]

# ✅ Good
FROM python:3.11
RUN useradd -m appuser
COPY --chown=appuser:appuser . /app
USER appuser
CMD ["python", "app.py"]
```

---

### Complexity (C)

**C901: High cyclomatic complexity**
- Complexity > 10 suggests function is too complex
- Consider breaking into smaller functions
- Default threshold 10 (override in `.reveal.yaml`: `rules: {C901: {threshold: 15}}`); `reveal help://rules/C901` shows the settings
- One shared score: C901, `reveal ast --where complexity` and `reveal metrics` (its `--view hotspots` ranking included) report the same number for every language — `if`/loops/`catch`, `&&`/`||`/`??`/`?:`, and match/switch arms count (a catch-all `default`/`else`/`_` arm does not); Rust `?` and Zig `try` count as early exits

**C902: Function too long**
- Function exceeds maximum line count
- Consider breaking into smaller, focused functions

**C905: Nesting depth too high**
```python
# ❌ Bad - Depth 5
def process():
    if x:
        if y:
            if z:
                if a:
                    if b:
                        return result

# ✅ Good - Early returns
def process():
    if not x:
        return
    if not y:
        return
    # ...
```

> **Note**: Too-many-arguments is rule **R913**, not a C rule.

---

### Error Handling (E)

**E501: Line too long**
- Line exceeds maximum length (default: 100 characters; URLs are ignored by default)
- Applies to all file types (`*`)
- Configure in `.reveal.yaml`: `rules: {E501: {max_length: 120, ignore_urls: true}}` (`reveal help://rules/E501` shows the settings)

---

### Duplicates (D)

**D001: Exact duplicate code (hash-based)**
- Identical code blocks (hash match)
- High confidence - should be deduplicated

**D002: Similar code (structural similarity)**
- Similar but not identical code
- **Disabled by default** (high false positive rate) — run it with `--select D002`, or set `rules: {D002: {enabled: true}}` in `.reveal.yaml`
- Use D001 for reliable duplicate detection

**D005: Cross-file literal cluster**
- Hardcoded literal set (≥5 items) appearing in ≥3 distinct Python files
- Scoped to project root (pyproject.toml / setup.cfg / etc.); ceiling: 5000 files (`REVEAL_D005_MAX_FILES`)
- Runs in every `reveal check` of a Python file; `--ignore D005` leaves it out

---

### Imports (I)

**I001: Unused import**
- Import is never referenced in the file
- Applies to Python, JS/TS, Rust, Go (multi-language)
- Rust: a capitalized name from outside `std` is not judged, because it may be a trait used only through its methods
- Other languages with an import extractor (Java, C#, Kotlin, PHP, ...) are not checked: `reveal imports --unused` says "Unused imports not checked", `check` (single-file and recursive) adds a W-CAP-2 note

**I002: Circular dependency**
- Module A imports B which imports A (directly or transitively)
- Can cause `ImportError` or subtle initialization bugs
- Reads the same graph and default edge rule as `reveal imports <path> --circular` (load-time imports; `TYPE_CHECKING` and function-level imports are no cycle edge), so the files it flags are the members of `--circular`'s cycle groups
- One finding per file per cycle group, naming "group k of N (S files)" and a shortest cycle through the file
- Checks only languages where a load-time cycle breaks the program (Python, JavaScript/TypeScript, PHP, Lua, Ruby); elsewhere (Rust, Zig, Java, Kotlin, C#, ...) a cycle is legal, `check` adds a W-CAP-3 note and `reveal imports <path> --circular` still lists the cycles

**I003: Architectural layer violation**
- Import crosses a forbidden layer boundary (e.g., data layer importing presentation)
- Requires layer configuration (`architecture.layers` in `.reveal.yaml`, `pyproject.toml` `[tool.reveal]` or the `REVEAL_CONFIG` file); `reveal imports PATH --violations` enforces the same layers

**I004: Local file shadows standard library module**
```python
# ❌ Bad - local json.py shadows stdlib json
import json  # Which one? stdlib or local json.py?
```

**I005: Duplicate import statement**
```python
# ❌ Bad
from module import Class  # first import
from other import Thing
from module import Class  # I005 - duplicate
```
- Flags a later import of the same binding (case-sensitive) that is already visible in its scope; a repeat in a second function or a nested module is not a duplicate

**I006: Import inside function body** *(Python only)*
```python
# ❌ Bad - import belongs at module top
def process():
    import json  # I006
    return json.dumps({})

# OK - intentional lazy load (name contains 'lazy' or 'import')
def _lazy_import_heavy():
    from .heavy_module import Widget  # skipped
    return Widget()
```
- Suppressed by `# noqa: I006` or `# noqa` on the import line
- Suppressed when function name contains `lazy` or `import`
- Suppressed for `TYPE_CHECKING` guards

**I007: Declared dependency never imported anywhere in the project** *(Python, Rust)*
- A dependency listed in `pyproject.toml`, `requirements.txt` or `Cargo.toml` is never imported by any file in the project (Rust: nor used by path, as `log::debug!`)
- Severity: LOW — candidate for removal from the manifest

**I008: Import not declared in the project manifest** *(Python, Rust)*
- An import that resolves as external (not stdlib, not project-local) is absent from the project's declared dependencies
- Severity: LOW — works locally only because the package happens to be installed

---

### Links (L)

*Applies to `.md` / `.markdown` files only.*

**L001: Broken internal link**
- A `[text](path)` link points to a file or anchor that doesn't exist on disk
- Absolute paths checked relative to repo root; relative paths resolved from the source file
- Suppressed on lines matching `<!-- noqa -->` or inside fenced code blocks
- An anchor is verified only against a markdown target's headings. `[x](code.ts#L42)` checks that the file exists; the anchor is reported once per target as a skipped outcome ("only the file's existence was checked"), never as clean or broken

**L002: Broken external link** *(opt-in — disabled by default)*
- An `http://` or `https://` URL returns a non-2xx response
- **Disabled by default** — network I/O is slow and flaky in CI. Run it with `--select L002`, or turn it on beside the other rules in `.reveal.yaml`
  (a prefix such as `L` in `rules.select` does not):
  ```yaml
  rules:
    L002:
      enabled: true
  ```
- Timeout: 5 seconds per request

**L003: Framework routing mismatch**
- A Markdown link uses a path that exists on disk but doesn't match the web framework's routing rules (e.g., a Next.js `pages/` route vs. a `/app/` link)
- Requires framework configuration in `.reveal.yaml` to be meaningful

**L004: Documentation directory missing index**
- A `docs/` subdirectory has no `index.md` or `README.md`
- Severity: LOW — useful for large doc trees

**L005: Low cross-reference density**
- A Markdown file has fewer than 2 outgoing links to other docs
- Signals isolated documentation that hasn't been linked into the broader knowledge graph
- Threshold: `rules: {L005: {min_cross_refs: 1}}` in `.reveal.yaml`

---

### Maintainability (M)

**M101: File is too large**
- MEDIUM: >500 lines (getting large)
- HIGH: >1000 lines (should be split)
- Applies to all file types
- Suggestion includes estimated LLM token cost to load the file

**M102: Orphaned module** *(Python only)*
- A `.py` file is never imported anywhere in the package
- Skips entry points (`main.py`, `__init__.py`, `cli.py`), test files, and scripts

**M103: Version mismatch** *(Python projects)*
- `pyproject.toml` version doesn't match `__version__` in the package's `__init__.py`
- Catches the common mistake of bumping one but not the other during release prep

**M104: Hardcoded list** *(Python only)*
- A module-level list assignment contains 5+ string/number literals
- Flags lists that are likely to become stale (e.g., `SUPPORTED_FORMATS = ["png", "jpg", ...]`)
- Suggestion: derive from a registry, config file, or enum

**M105: CLI handler not wired** *(Python only)*
- A `handle_*` function exists in a handler module but isn't referenced in `main.py`
- Catches handler functions that were written but never connected to the CLI dispatcher

**M501: Unresolved comment marker**
- Detects `# TODO`, `# FIXME`, `# HACK`, `# XXX` in any file type (case-insensitive)
- Severity: LOW — one detection per matching line
- Skips `reveal/templates/` and `reveal/adapters/demo.py` (intentional scaffolds)
- Suppression via `.reveal.yaml`:
  ```yaml
  rules:
    M501:
      ignore_patterns: ["remove in v", "intentional"]
  ```
- `ignore_patterns` must be a list of texts; any other value exits 2 naming the file and key

---

### Frontmatter (F)

*Applies to `.md` / `.markdown` files only. `reveal check` runs F001, a low finding (shown with `--severity low`). F002 to F005 run only with `--validate-schema NAME` (`reveal FILE.md --validate-schema hugo`).*

**F001: Missing front matter**
- File has no YAML front matter block (`---` … `---`)

**F002: Empty front matter**
- File has a front matter block (`---\n---`) with no fields inside

**F003: Required field missing**
- A field in the schema's `required_fields` is absent from the document's front matter

**F004: Field type mismatch**
- A front matter field is present but has the wrong type (e.g., `date:` is a string instead of a date)

**F005: Custom validation failed**
- One of the schema's validation rules rejected the field value

---

### Type Annotations (T)

*Python only.*

**T004: Implicit Optional (PEP 484 violation)**
```python
# ❌ Bad — parameter has a None default but no Optional[] in the type hint
def process(data: str = None): ...

# ✅ Good — explicit Optional makes the intent clear
from typing import Optional
def process(data: Optional[str] = None): ...
```
- PEP 484 requires `Optional[X]` when a parameter can be `None`
- Modern alternative: `str | None` (Python 3.10+)

**T005: Function has incomplete type annotations**
```python
# ❌ Bad — some parameters annotated, others not (and no return type)
def process(data: str, count, flag: bool):
    ...

# ✅ Good — fully annotated signature
def process(data: str, count: int, flag: bool) -> None:
    ...
```

**T006: Function uses bare dict but a matching TypedDict is available**
```python
# ❌ Bad — a UserRecord TypedDict already exists (in this module or anywhere
# in the project), but this signature uses an untyped dict instead
def save_user(data: dict) -> None: ...

# ✅ Good — reuse the existing TypedDict for a checkable shape
def save_user(data: UserRecord) -> None: ...
```
Fires on params annotated `dict`/`Dict[...]`/`Mapping`/`Any`/a dict alias whose key reads
(`d['k']`, `d.get('k')`, `'k' in d`) a TypedDict covers: 3+ shared keys for one in the same
module, 4+ for one elsewhere. Loop variables and locals don't fire — see
`reveal ast <path> --view dict-schemas` for those. The project scan is capped by
`REVEAL_T006_MAX_FILES` (default 5000); past it, only same-module TypedDicts match and the
skip is reported in `summary.scan_disclosures`.

---

### Nginx Configuration (N)

**N001: Duplicate upstream servers**
```nginx
# ❌ Bad
upstream backend {
    server localhost:8000;
    server localhost:8000;  # Duplicate
}
```

**N002: Missing SSL certificate**
```nginx
# ❌ Bad - no ssl_certificate / ssl_certificate_key in the server, its includes or at http{} level
server {
    listen 443 ssl;
    server_name example.com;
}
```
A certificate inside another `server{}` (in `nginx.conf` or the same file) does not count; one set directly in `http{}` or at the top of a file included there does. N002 does not check that the files exist.

**N003: Missing proxy headers**
```nginx
# ❌ Bad
location / {
    proxy_pass http://backend;
    # Missing important headers
}

# ✅ Good
location / {
    proxy_pass http://backend;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
}
```

**N004: ACME challenge path inconsistency**
```nginx
# ❌ Bad - inconsistent paths cause Let's Encrypt renewal failures
server {
    server_name a.com;
    location /.well-known/acme-challenge/ { root /var/www/a; }
}
server {
    server_name b.com;
    location /.well-known/acme-challenge/ { root /var/www/b; }  # Different path!
}

# ✅ Good - consistent paths across all servers
server {
    server_name a.com;
    location /.well-known/acme-challenge/ { root /var/www/letsencrypt; }
}
server {
    server_name b.com;
    location /.well-known/acme-challenge/ { root /var/www/letsencrypt; }
}
```

**N005: Timeout/buffer values outside safe operational ranges**
```nginx
# ❌ Bad - values that cause silent failures or resource exhaustion
http {
    send_timeout 3s;           # N005 – below minimum of 10s
    proxy_read_timeout 600s;   # N005 – above maximum of 300s
    client_body_buffer_size 512m;  # N005 – above maximum of 64m
}

# ✅ Good
http {
    send_timeout 30s;
    proxy_read_timeout 60s;
    client_body_buffer_size 16m;
}
```

**N006: send_timeout too short for client_max_body_size** *(HIGH severity)*
```nginx
# ❌ Bad - large uploads will be silently killed mid-transfer
http {
    send_timeout 30s;          # N006 – too short for 200m body size
    client_max_body_size 200m;
}
# Real-world failure mode: media uploads silently dropped due to timeout mismatch

# ✅ Good
http {
    send_timeout 300s;
    client_max_body_size 200m;
}
```
*Fires when any of `send_timeout`, `proxy_read_timeout`, `proxy_send_timeout` is < 60s
and `client_max_body_size` exceeds 10m.*

**N007: ssl_stapling enabled but no OCSP responder URL** *(INFO)*
```nginx
# ❌ Ineffective - self-signed/internal CA cert has no OCSP URL
ssl_stapling on;
ssl_certificate /etc/nginx/ssl/internal.crt;  # no AIA OCSP entry
# nginx silently skips stapling — no error logged
```
*Typically affects self-signed or internal CA certs. Let's Encrypt certs are unaffected.*

**N008: HTTPS site missing Strict-Transport-Security header** *(HIGH severity)*
```nginx
# ❌ Bad - HTTPS server block with no HSTS header
server {
    listen 443 ssl;
    server_name example.com;
    # no add_header Strict-Transport-Security ...
}

# ✅ Good
server {
    listen 443 ssl;
    server_name example.com;
    add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;
}
```

**N009: server_tokens not disabled — nginx version exposed in headers**
```nginx
# ❌ Bad - version banner leaks in the Server response header
http {
    # server_tokens off; missing
}

# ✅ Good
http {
    server_tokens off;
}
```

**N010: Deprecated X-XSS-Protection header present** *(INFO)*
```nginx
# ❌ Deprecated - modern browsers ignore this header; can introduce XSS in older ones
add_header X-XSS-Protection "1; mode=block";

# ✅ Good - rely on Content-Security-Policy instead
add_header Content-Security-Policy "default-src 'self'";
```

**N011: SSL listener missing http2** *(INFO)*
```nginx
# ❌ Bad - SSL listener without http2
listen 443 ssl;

# ✅ Good
listen 443 ssl http2;
```

**N012: No rate limiting applied to server block** *(INFO)*
```nginx
# ❌ Bad - server block has no limit_req/limit_conn anywhere
server {
    listen 443 ssl;
    server_name example.com;
}

# ✅ Good
http {
    limit_req_zone $binary_remote_addr zone=one:10m rate=10r/s;
}
server {
    listen 443 ssl;
    server_name example.com;
    limit_req zone=one burst=20 nodelay;
}
```

---

### Validation (V)

**V001-V042 (mostly internal; there is no V010):** Validation rules for reveal's own codebase and plugin adapters
- Most are internal self-checks used by `reveal reveal://` — ensure adapter completeness, doc/count accuracy, output-contract compliance. Hidden by default; `reveal help://rules --where internal=true` lists them.
- Two are public and apply to your own plugin adapters: **V016** (adapter missing `get_help()` documentation) and **V023** (adapter output doesn't comply with the Output Contract).
- [V026](rules/V026.md) (path-handling convention/portability) has a dedicated deep-dive doc, as do [V036](rules/V036.md) (fork-dependent pool tests) and [V037](rules/V037.md) (POSIX-only calls in tests without a Windows guard) and [V038](rules/V038.md) (raw subprocess bytes asserted on newlines without normalising `\r\n`), and [V039](rules/V039.md) (POSIX path literals and slash-splits in tests), which scan reveal's own `tests/`; [V041](rules/V041.md) (text I/O without `encoding=`, ratcheted against `scripts/text_encoding_baseline.json`) scans `reveal/`, `tests/` and `scripts/`; [V042](rules/V042.md) (a test reading `env://HOME`/`USER`/`SHELL`/`TERM`/`LOGNAME`, which Windows lacks) scans `tests/`.

---

### Refactoring Opportunities (R)

**R913: Too many arguments**
- Function has too many parameters — consider a config object or dataclass
- Threshold: more than 5 (`rules: {R913: {max_args: 7}}` in `.reveal.yaml`)

---

### URL Issues (U)

**U501: GitHub URL uses insecure http:// protocol**
- Use `https://` for all GitHub URLs

**U502: URL doesn't match canonical project URL**
- A GitHub URL names this project's repository under another owner; links to other projects are not flagged

---

## Measuring Performance

Measure the command on your own target; runtime and output size depend on the repository, languages, query and cache state. Published comparisons and methodology are in [BENCHMARKS.md](BENCHMARKS.md).

**Diagnosing a slow run:**
- `reveal <any-command> --perf` appends one JSON line (`elapsed_s`,
  `peak_rss_kb`, `argv`, `exit_code`, `pid`, `ts`) to a perf log —
  `~/.reveal/perf.jsonl` by default, override the path with
  `REVEAL_PERF_LOG_PATH`, or set `REVEAL_PERF_LOG=1` to log every invocation
  without adding the flag each time. Never fails the underlying command even
  if the log write itself fails (permission/disk-full). Use this to see
  which *command* in a multi-command pipeline is slow.
- `reveal check <path> --profile-rules` gives a per-rule wall-time
  breakdown for `check` specifically — which rule(s) dominate its cost on
  this tree, timed in one real pass (not a diff of two runs). Use this once
  `--perf` has told you `check` is the slow step and you need to know why.
- Neither currently breaks down time *inside* a composite command like
  `overview` (which calls
  several sub-adapters internally) — `--perf` gives you the total for the
  whole call, not a per-sub-adapter split. If you need that level of detail
  today, bisect manually with `--select`/scoped sub-calls.

---

## Integration with Other Tools

### With Claude Code workflow
```bash
# 1. Structure first (what you should do!)
reveal unknown_file.py            # What's in here?

# 2. Then use Read tool on specific functions only
# Don't use Read on entire large files
```

### With grep/ripgrep
```bash
# Find files with keyword
rg -l "authenticate" src/

# Check structure of matches
rg -l "authenticate" src/ | reveal --stdin --outline

# Extract matching functions
rg -l "authenticate" src/ | while read f; do
  reveal "$f" --format=json | jq '.structure.functions[]? | select(.name | contains("authenticate"))'
done
```

### With git
```bash
# See structure of changed files
git diff --name-only | reveal --stdin --outline

# Quality check changes
git diff --name-only | grep "\.py$" | reveal check --stdin

# Track complexity over time
git log --oneline | head -10 | while read commit _; do
  git checkout $commit
  reveal ast ./src --where 'complexity>10' | wc -l
done
```

### With jq (JSON processing)
```bash
# Complex queries
reveal app.py --format=json | jq '.structure.functions[]? | select(.nesting_depth > 3 and .line_count > 50)'

# Aggregation
find src/ -name "*.py" | reveal --stdin --format=json | \
  jq '[.results[].data.structure.functions | length] | add'

# Custom reports
reveal app.py --format=json | jq -r '.structure.functions[]? | "\(.name) (\(.line_count) lines)"'
```

---

## Key Principles for AI Agents

1. **Structure before content** - Always `reveal` before `Read`
   - See what exists before reading
   - Extract only what you need, whole

2. **Progressive disclosure** - Start broad, drill down as needed
   - Directory → File → Function
   - Don't jump to deep reads
   - Use --head/--tail for large files

3. **Use AST queries** - Don't grep when you can query
   - `reveal ast ./src --where 'name=*auth*'` vs `grep -r "def.*auth"`
   - Semantic search vs text search
   - Structural matching reduces text-only noise; parser recovery and heuristics can still produce false matches

4. **Quality checks built-in** - Use `reveal check <path>` proactively
   - Find bugs before they reach production
   - Security scanning in PR reviews
   - Complexity analysis for refactoring

5. **Pipeline friendly** - Combine with git, find, grep via `--stdin`
   - Unix philosophy
   - Composable workflows
   - Automation-ready

6. **Format for context** - JSON for machines, default for humans
   - Use --format=json for scripting
   - Use jq for complex filtering
   - Use --copy for quick extraction

7. **Know the limits** - When reveal won't help
   - Binary files → use specialized tools
   - Text search → use ripgrep
   - Large files → use progressive disclosure

---

## Quick Reference Card

| Task | Command |
|------|---------|
| See directory structure | `reveal src/` |
| See file structure | `reveal file.py` |
| Hierarchical view | `reveal file.py --outline` |
| Function skeleton | `reveal file.py func_name --view flow` |
| Scope at a line | `reveal file.py :123 --scope` |
| Lines around a line | `reveal file.py :123 --around` |
| Trace a variable | `reveal file.py func_name --varflow result` |
| Trace var in flat file | `reveal file.php :1-2000 --varflow '$errormsg'` |
| Trace var across calls | `reveal file.py func_name --varflow result --cross-calls` |
| Type-narrowing path | `reveal file.py func_name --narrow response` |
| Calls in a range | `reveal file.py func_name --callsites 89-120` |
| Calls in flat file range | `reveal file.php :477-531 --callsites` |
| Branching skeleton | `reveal file.py func_name --view flow --kind if` |
| Exception skeleton | `reveal file.py func_name --view flow --kind try` |
| Static exit sites and gates | `reveal file.php :2928-3663 --view exits` |
| Refactor deps | `reveal file.php :1136-1463 --inputs` |
| Refactor mutations | `reveal file.php :1136-1463 --outputs` |
| Extract by name | `reveal file.py func_name` |
| Extract class method | `reveal file.py Class.method` |
| Extract at line | `reveal file.py 73` or `reveal file.py :73` |
| Extract Nth element | `reveal file.py @3` |
| Extract 2nd function | `reveal file.py function:2` |
| Quality check | `reveal check file.py` |
| Security check only | `reveal check file.py --select S` |
| Find hotspots | `reveal metrics . --view hotspots` |
| Find by name | `reveal ast ./src --where 'name=*pattern*'` |
| Find complex code | `reveal ast ./src --where 'complexity>10'` |
| Find long functions | `reveal ast ./src --where 'lines>50'` |
| Unannotated functions | `reveal ast ./src --where has_annotations=false` |
| Heavily-called functions | `reveal ast ./src --where 'callers>5'` |
| Type evidence for var | `reveal ast file.py --reveal-type result` |
| Navigate JSON | `reveal json://file.json/path/to/key` |
| JSONL records | `reveal file.jsonl --head 10` |
| Check changes | `git diff --name-only \| reveal check --stdin` |
| Check SSL cert | `reveal ssl://example.com` |
| SSL health check | `reveal ssl://example.com --check` |
| Batch SSL from file | `reveal @domains.txt --check` |
| On-disk cert inspection | `reveal ssl://file:///path/to/cert.pem` |
| Nginx SSL domains | `reveal nginx.conf --extract domains` |
| Nginx SSL check | `... --extract domains \| reveal health --stdin` |
| SSL failures only | `--check --only-failures` |
| SSL expiring soon | `--check --expiring-within=30` |
| Nginx config check | `reveal check nginx.conf --select N` |
| Nginx nobody ACL check | `reveal /path/user.conf --check-acl` |
| Nginx ACME roots table | `reveal /path/user.conf --extract acme-roots` |
| Nginx location conflicts | `reveal /path/user.conf --check-conflicts` |
| Filter to one server block | `reveal /path/user.conf --server-name example.com` |
| Full ACME+ACL+SSL audit | `reveal /path/user.conf --validate-nginx-acme` |
| ACME audit, failures only | `reveal /path/user.conf --validate-nginx-acme --only-failures` |
| Disk vs live cert compare | `reveal /path/user.conf --cpanel-certs` |
| Error log ACME diagnosis | `reveal /path/user.conf --diagnose` |
| cPanel user overview | `reveal cpanel://USERNAME` |
| cPanel SSL health | `reveal cpanel://USERNAME/ssl` |
| cPanel ACL check | `reveal cpanel://USERNAME/acl-check` |
| Get JSON output | `reveal file.py --format=json` |
| Copy to clipboard | `reveal file.py --copy` |
| Extract links | `reveal doc.md --links` |
| Broken links only | `reveal doc.md --broken-only` |
| Extract code blocks | `reveal doc.md --code` |
| Include inline snippets | `reveal doc.md --code --inline` |
| First/last N functions | `reveal file.py --head 5` / `--tail 5` |
| List all rules | `reveal help://rules` |
| Explain rule | `reveal help://rules/B001` |
| Check file type | `reveal file.py --meta` |
| Suppress breadcrumbs | `reveal file.py -q` |
| Budget: first N items | `reveal uri:// --max-items 50` |

---

## Help System Overview

**For AI agents (you):**
- **Orientation** (`reveal --agent-help`) - A short generated card for first contact
- **Complete guide** (`reveal help://agent/full`) - This file in full (size estimated by help://)
- **Progressive help** (`reveal 'help://<topic>'`) - Low-token per-topic exploration

**For humans:**
- **CLI reference** (`reveal --help`) - All flags and options
- **Progressive help** (`reveal help://`) - Explorable documentation
  - `reveal help://ast` - AST adapter details
  - `reveal help://tricks` - Cool tricks and hidden features

Start with `reveal --agent-help`, route through `reveal help://quick`, then load the relevant `help://<topic>`. Keep this full guide as a reference.

---

**Source:** https://github.com/Semantic-Infrastructure-Lab/reveal
**PyPI:** https://pypi.org/project/reveal-cli/

---

## When to Use grep/find (Rare Cases)

**Use `reveal --grep` when:**
- Searching text content in a file (logs, docs, source) and want to know *which section/function* each hit lives in
- Looking for a string that isn't a named element (table cells, comments, variable values)
- You want to stay in reveal without context-switching to the shell

```bash
reveal service.log --grep 'ERROR'        # hits grouped by any structural context
reveal doc.md --grep 'EX-12h'           # table cell hit → shows enclosing heading
reveal src/ --grep 'deprecated' -i      # directory scan with element context
```

**Use shell grep/ripgrep when:**
- Searching across hundreds of files (ripgrep is much faster at scale)
- Searching binary or non-text files
- Piping to non-reveal tools (`xargs`, `awk`, etc.)

**Use find when:**
- Finding files by modification time
- Complex file permission searches
- Piping to non-reveal tools (xargs, etc.)

**Use cat when:**
- You genuinely need the entire file (rare!)
- Binary file inspection (with `cat -v`)
- Concatenating multiple files

---

## Decision Tree

Run `reveal help://quick` for "which tool for which question". It is the routing table
(intent, tool, example); this guide does not keep a second copy.

---

## Common Mistakes

### Mistake 1: Reading files too early
```bash
❌ cat file.py                 # reads the entire file
✅ reveal file.py              # shows structure
✅ reveal file.py "func"       # extracts the selected element
```

### Mistake 2: Using grep for structured data
```bash
❌ grep -n "class" *.py        # Text matching, false positives
✅ reveal ast . --kind class # Semantic search, accurate
```

### Mistake 3: Not using wildcards
```bash
❌ grep -r "test_login\|test_logout\|test_signup"
✅ reveal ast tests/ --where 'name=test_*'
```

### Mistake 4: Ignoring breadcrumbs
After running `reveal file.py`, reveal shows: "Next: reveal file.py <function_name>"
Use that guidance - it tells you exactly what to do next!

### Mistake 5: Shelling out to grep for cross-file text search
```bash
❌ grep -rn "API_TIMEOUT" src/       # flat lines, no code context, often several scoped calls
✅ reveal src/ --grep 'API_TIMEOUT'  # each hit's line, grouped by enclosing function/section
```
Use `--grep` for any text or identifier that isn't a named element `reveal ast` can filter on
(constants, string literals, config keys). For a *definition* by name, use `reveal ast . --where name=X`
(e.g. `reveal ast src/ --where name=load_config`) — both beat `grep -rn`.

### Mistake 6: Using sed/grep line-windows instead of resolving the semantic unit
```bash
❌ sed -n '120,180p' file.py           # arbitrary window, may cut mid-function
❌ grep -A 20 'pattern' file.py        # fixed line count, not a semantic unit
✅ reveal file.py :150 --scope         # resolve line 150 to its enclosing function/class
✅ reveal file.py <that_function>      # then extract the real semantic unit — right-sized, not padded
```
A line number from a stack trace, test failure, or diagnostic is not a reason to shell out.
Note `:LINE --around` is *not* the fix here — it's a fixed ±N line window (default 20),
mechanically the same padding trick as `grep -A/-B/-C`, just centered. Use `--scope` to find
the real enclosing unit first; reach for `--around`/`:START-END` only when you deliberately
want an arbitrary range (e.g. spanning multiple functions).

---

## See Also

- [RECIPES.md](guides/RECIPES.md) - Task-based workflows, review workflows and patterns
- [CONFIGURATION_GUIDE.md](guides/CONFIGURATION_GUIDE.md) - Configuration options
- [README.md](README.md) - Documentation hub
