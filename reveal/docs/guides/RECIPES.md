---
title: Reveal Recipes
category: reference
help_topic: tricks
help_description: Cool tricks and hidden features
help_category: best_practices
---
# Reveal Recipes

**Task-based patterns for getting work done**

Find your task, get the commands. This guide organizes reveal by workflow, not by feature.

---

## Table of Contents

- [Start Here: Distinctive Capabilities](#start-here-distinctive-capabilities)
- [Code Review](#code-review)
- [Onboarding & Exploration](#onboarding--exploration)
- [Debugging & Troubleshooting](#debugging--troubleshooting)
- [Large-Function Navigation](#large-function-navigation)
- [Refactoring & Quality](#refactoring--quality)
  - [Trace call relationships](#trace-call-relationships)
  - [Find testability pressure](#find-testability-pressure)
- [Documentation Maintenance](#documentation-maintenance)
  - [Search doc body text](#search-doc-body-text)
  - [Count values across a field](#count-values-across-a-field)
  - [Build a link graph](#build-a-link-graph)
  - [Pre-edit staleness check for one doc](#pre-edit-staleness-check-for-one-doc)
  - [Rank multi-doc body search](#rank-multi-doc-body-search)
  - [Frontmatter maintenance queue](#frontmatter-maintenance-queue)
- [Session Analysis](#session-analysis)
  - [Browse sessions](#browse-sessions)
  - [Search across sessions](#search-across-sessions)
  - [Track file history across sessions](#track-file-history-across-sessions)
  - [Inspect a session](#inspect-a-session)
  - [Inspect Claude install state](#inspect-claude-install-state)
- [JSON Navigation](#json-navigation)
- [Database Operations](#database-operations)
- [Spreadsheet and BI Inspection](#spreadsheet-and-bi-inspection)
- [Infrastructure](#infrastructure)
  - [SSL certificate inspection](#ssl-certificate-inspection)
  - [On-disk certificate inspection](#on-disk-certificate-inspection)
  - [SSL expiry monitoring](#ssl-expiry-monitoring)
  - [Nginx SSL audit](#nginx-ssl-audit)
  - [Nginx ACL, routing, and ACME audit](#nginx-acl-routing-and-acme-audit)
  - [cPanel user environment](#cpanel-user-environment)
  - [Batch SSL checking with @file](#batch-ssl-checking-with-file)
- [Pipeline Integration](#pipeline-integration)
- [AI Agent Patterns](#ai-agent-patterns)
- [Multi-Language Support](#multi-language-support)
- [Quick Reference](#quick-reference)

---

## Start Here: Distinctive Capabilities

If you only have two minutes, these are the commands that most quickly explain
what Reveal does that normal code utilities do not.

### Architectural gravity and impact radius

```bash
reveal calls src/ --sort=-callers --limit 20
reveal calls src/ --callers main --format dot   # Graphviz: | dot -Tsvg > callgraph.svg
```

**Why this matters:** `reveal calls` gives you coupling hotspots, impact radius,
and graph export from the CLI.

### Agent-ready PR context

```bash
reveal pack src/ --against main --budget 8000 --content
reveal check --changed main..HEAD
```

**Why this matters:** `pack` curates token-budgeted context, and `check --changed`
runs the quality rules on exactly the files the range touched.

### Testability pressure

```bash
reveal patches tests --view target --limit 20
reveal patches src --view pressure --test-paths tests
```

**Why this matters:** Patch pressure becomes useful when grouped by production
target and joined to functions that cross runtime boundaries.

### Adapter graph + documentation graph

```bash
reveal help://relationships
reveal markdown docs/ --view links
```

**Why this matters:** `help://relationships` shows the adapter ecosystem and
power pairs; `reveal markdown DIR --view links` turns docs into a bidirectional graph with
orphan detection.

### Session archaeology

```bash
reveal claude://
reveal claude://sessions/ --match auth
reveal claude://config
```

**Why this matters:** `claude://` treats AI work history and Claude Code install
state as queryable data.

### BI workbook reverse engineering

```bash
reveal xlsx /data/report.xlsx --powerpivot relationships
reveal xlsx /data/report.xlsx --powerquery list
reveal xlsx /data/report.xlsx --connections show
```

**Why this matters:** Reveal can inspect Power Pivot models, Power Query M code,
and workbook connection strings from the same interface.

---

## Code Review

### See what changed structurally

```bash
# Compare branches
reveal diff://git://main/.:git://feature/.

# Pre-commit check (what did I actually change?)
reveal diff://git://HEAD/src/:src/

# Compare specific files
reveal diff://app.py:backup/app.py

# See commit impact
reveal diff://git://HEAD~1/src/:git://HEAD/src/
```

**What you get:** Functions/classes added, removed, modified. Complexity changes. Import changes.

### Check quality before merge

```bash
# Run all checks
reveal check src/

# Security + bugs only (fast)
reveal check src/ --select B,S

# Specific file
reveal check src/auth.py --select B,S
```

### Review specific changes

```bash
# See what's in a file
reveal src/app.py

# Extract specific function
reveal src/app.py handle_request

# Check complexity of changed functions
reveal ast src/ --where 'complexity>10'
```

### PR Review Workflow

```bash
# Quality rules on the files the PR changed
reveal check --changed main..HEAD

# Security and bugs only (fast path)
reveal check --changed main..HEAD --select B,S

# JSON for CI/automated processing
reveal check --changed main..HEAD --format json

# CI gate: exit 0 clean, 1 findings, 2 invalid range, 3 incomplete
reveal check --changed main..HEAD || exit 1

# See exactly what changed structurally (lower level)
reveal diff://git://main/.:git://HEAD/.

# Which functions got more complex in this PR?
reveal diff://git://main/.:git://HEAD/. --format json | \
  jq '.diff.functions[] | select(.complexity_delta > 5)'
```

**What the two commands give you:** `check --changed` runs the quality rules on the changed files, and the `diff://` adapter reports the structural change (exit 0 whether or not anything changed; 2 on a bad ref or path; 3 when a file could not be read or parsed). Every changed function carries `complexity_before`, `complexity_after`, and `complexity_delta`.

---

## Onboarding & Exploration

### Map a new codebase

```bash
# 1. See high-level structure
reveal .

# 2. Explore main directories
reveal src/
reveal tests/

# 3. Find entry points
reveal src/main.py
reveal src/__init__.py

# 4. Drill into key functions
reveal src/main.py main
reveal src/app.py create_app
```

### Find patterns

```bash
# Find all authentication-related code
reveal ast ./src --where 'name=*auth*'

# Find complex functions (likely important or buggy)
reveal ast ./src --where 'complexity>10'

# Find long functions (refactor candidates)
reveal ast ./src --where 'lines>50'

# Combine filters (complex AND long)
reveal ast ./src --where 'complexity>10' --where 'lines>50'
```

### Understand architecture

```bash
# See all imports
reveal imports src/

# Find circular dependencies
reveal imports src --circular

# Check layer violations
reveal imports src --violations

# Get statistics
reveal metrics ./src
```

### Cross-codebase analysis

```bash
# Find all get_* methods across entire project
reveal ast . --where 'name=get_*' --format=json | \
  jq -r '.results[] | "\(.file):\(.line) \(.name)"'

# Count functions per file
reveal ast ./src --kind function --format=json | \
  jq -r '.results[].file' | sort | uniq -c | sort -rn

# Find largest classes (potential god objects)
reveal ast ./src --kind class --format=json | \
  jq -r '[.results[] | {name, file, lines: .line_count}] |
         sort_by(.lines) | reverse | .[0:10][] |
         "\(.file) - \(.name) (\(.lines) lines)"'
```

---

## Debugging & Troubleshooting

### Find the code behind the error

```bash
# Traceback says "file.py, line 166" — go straight to the enclosing function
reveal src/app.py :166              # element at line 166
reveal src/app.py 166               # bare integer works too

# grep -n gives you line numbers — use them directly
grep -n "raise ValueError" src/app.py
reveal src/app.py :73               # jump to that element

# Locate error handling by name
reveal ast src --where 'name=*error*'
reveal ast src --where 'name=*exception*'

# Find specific handler
reveal src/handlers.py error_handler

# Check environment configuration
reveal env
reveal env DATABASE_URL
```

### Self-referential diagnosis

```bash
# Use reveal to extract reveal's own implementation (plain file+element syntax,
# or from anywhere: reveal:// paths are relative to the installed package)
reveal reveal/rules/links/L001.py _extract_anchors_from_markdown

# Extract a class definition
reveal reveal/analyzers/markdown.py MarkdownAnalyzer

# Learn adapter patterns by extracting adapter code
reveal reveal/adapters/reveal/adapter.py get_element
```

### Cross-adapter orientation

```bash
# See how the adapters fit together
reveal help://relationships

# Find the best adapter family for the task
reveal help://adapters
```

**Why this matters:** Reveal is strongest when you combine adapters instead of
staying in one domain. `help://relationships` is the fastest map of the
high-value combinations.

---

## Large-Function Navigation

When a function is too large to read line by line, use the nav flags to inspect
control flow, context, and data flow first.

```bash
# Control-flow skeleton
reveal src/processor.py process_batch --view flow

# Exact context around a line from a stack trace
reveal src/processor.py :123 --around
reveal src/processor.py :123 --around 10

# Branching and exception skeletons
reveal src/processor.py process_batch --view flow --kind if
reveal src/processor.py process_batch --view flow --kind try

# Static exit sites and recorded gates
reveal src/processor.py process_batch --view exits

# Variable and dependency analysis for a sub-range
reveal src/processor.py process_batch --varflow result
reveal src/processor.py process_batch --inputs --range 20-80
reveal src/processor.py process_batch --outputs --range 20-80

# Scope lookup from a line number
reveal src/processor.py :123 --scope
```

**Why this matters:** these commands let you debug and refactor giant functions
the way experienced engineers actually do it: structure first, then the one
branch, variable, or range that matters.

---

## Refactoring & Quality

### Find technical debt

```bash
# Quality hotspots (worst files first)
reveal metrics ./src --view hotspots

# Complex functions across codebase
reveal ast ./src --where 'complexity>10'

# Long functions
reveal ast ./src --where 'lines>100'

# Code golf (complex but short - suspicious)
reveal ast ./src --where 'complexity>10' --where 'lines<50'
```

### Find testability pressure

```bash
# What do tests patch most often?
reveal patches tests --view target --limit 20

# Which tests need many patches?
reveal patches tests --view test --min 3

# Join patch pressure with production boundary fan-out
reveal patches src --view pressure --test-paths tests
reveal patches src --view pressure --test-paths tests --limit 20
reveal patches src --view pressure --test-paths tests --format json
```

Use this before refactoring patch-heavy test areas. The report is advisory:
mocking an external API, clock, filesystem, DNS, or certificate probe can be
correct. The strongest signal is repeated private/internal patching that
overlaps with production functions touching several runtime boundaries.

Follow up on a reported function:

```bash
reveal src/module.py function_name --view boundary
reveal src/module.py function_name --view effects
reveal calls src --callees function_name
```

### Complexity analysis

```bash
# Find complex functions (industry standard: >10 needs refactoring)
reveal ast ./src --where 'complexity>10'

# The danger zone - extremely complex functions
reveal ast ./src --where 'complexity>20'

# Find functions that are BOTH complex AND long (prime refactoring targets)
reveal ast ./src --where 'complexity>15' --where 'lines>100'

# Top 10 most complex functions in your codebase
reveal ast ./src --kind function --format=json | \
  jq -r '[.results[] | {name, file, complexity, lines: .line_count}] |
         sort_by(.complexity) | reverse | .[0:10][] |
         "\(.file) - \(.name) (complexity: \(.complexity), lines: \(.lines))"'

# Find god functions (both metrics high)
reveal ast ./src --where 'complexity>30' --where 'lines>150'

# Simple but long - candidate for splitting or inlining
reveal ast ./src --where 'complexity<5' --where 'lines>50'
```

### Combined AST filters

```bash
# Name glob + complexity — find complex handlers specifically
reveal ast src/ --where 'name=*handle*' --where 'complexity>10'

# Name glob + type — find all test functions
reveal ast tests/ --where 'name=test_*' --kind function

# Decorator + complexity — complex cached functions (may be hiding cost)
reveal ast src/ --where 'decorator=*cache*' --where 'complexity>5'

# Name + lines — large parse/render functions
reveal ast src/ --where 'name=*parse*' --where 'lines>50' --sort=-complexity
```

### Extract a raw line range

```bash
# Get exact source lines by range — useful after diff:// or grep finds a location
reveal src/auth.py :45-70

# For a whole method, name it instead of giving a range
reveal src/auth.py MyClass.validate
```

### Decorator intelligence

```bash
# Find all @property methods
reveal ast . --where decorator=property

# Find all cached functions (wildcards work!)
reveal ast . --where 'decorator=*cache*'

# Find abstract interface methods
reveal ast . --where decorator=abstractmethod

# Find complex properties (code smell - properties should be simple)
reveal ast . --where decorator=property --where 'lines>10'

# Find all @dataclass classes
reveal ast . --where decorator=dataclass --kind class

# Analyze decorator usage across your codebase
reveal src/ --decorator-stats
```

### Navigate inside a large function (v0.72.0+)

When a function is too large to read in full, use sub-function nav flags to
understand it without reading every line.

```bash
# Control-flow skeleton — what branches and loops exist?
reveal src/processor.py process_batch --view flow
# DEF process_batch  L1→L13
#   FOR  item in items  L3→L12
#     IF  item.active  L4→L12
#     ELIF  item.pending  L7→L12
#       TRY  L8→L12
#   RETURN  results  L13

# Ancestor scope for a line from a stack trace or grep result
reveal src/processor.py :5 --scope

# Trace a variable — where is it written and read?
reveal src/processor.py process_batch --varflow results

# What does a specific branch call?
reveal src/processor.py process_batch --callsites 7-12
```

Workflow for a complex function:
```bash
# 1. Skeleton — find the suspicious branch
reveal src/processor.py process_batch --view flow

# 2. Zoom in — what calls happen in lines 7-12?
reveal src/processor.py process_batch --callsites 7-12

# 3. Trace a variable through the whole function
reveal src/processor.py process_batch --varflow result

# 4. Read only the branch you care about
reveal src/processor.py process_batch --range 7-12

# Class.method syntax works everywhere
reveal src/processor.py MyClass.process_batch --view flow
```

### Semantic diff — what actually changed

```bash
# Structural diff between branches (functions added/removed/changed + complexity delta)
reveal diff://git://main/.:git://HEAD/.

# Per-file commit diff — see exactly which functions changed and how
reveal diff://git://HEAD~1/src/auth.py:src/auth.py

# CI gate: fail if any function's complexity increased by more than 5
reveal diff://git://main/.:git://HEAD/. --format json | \
  jq '.diff.functions[] | select(.complexity_delta > 5)'
```

### Before/after refactoring

```bash
# Before: Capture current state
reveal src/module.py function_name
reveal check src/module.py --select C
reveal src/module.py --outline

# After: Verify improvements
reveal diff://git://HEAD/src/module.py:src/module.py
reveal check src/module.py
reveal imports src --circular
```

### Find duplication

```bash
# Check for duplicate code
reveal check src/ --select D

# Specific duplication check
reveal check src/module.py --select D001,D002
```

### Trace call relationships

```bash
# Who calls this function across the whole project? (reverse/impact)
reveal calls src/ --callers validate_item

# Shorthand — colon syntax (equivalent to --callers)
reveal calls src/auth.py:validate_item

# What does this function call? (forward/dependency, builtins hidden)
reveal calls src/ --callees process_request

# Include Python builtins — useful to audit for eval/open/exec
reveal calls src/ --callees process_request --builtins

# Transitive: callers-of-callers (2 levels deep)
reveal calls src/ --callers validate_item --depth 2

# Most-called functions in the project (coupling hotspots)
reveal calls src/ --sort=-callers
reveal calls src/ --sort=-callers --limit 20

# Generate Graphviz call graph (pipe it to dot for SVG: | dot -Tsvg > callgraph.svg)
reveal calls src/ --callers main --format dot
```

**Before refactoring a function:** run `--callers fn` to see impact radius — everything that calls it.
**Before splitting a function:** run `--callees fn` to see its full dependency surface.
**Is it used?** If `--callers fn` returns 0 callers, check for dynamic use (`getattr`, framework hooks, entry points) before removing it. For a project-wide dead-code list use the language's own tool (vulture, knip, staticcheck/deadcode, rustc `dead_code`, Roslyn IDE0051, Periphery, Psalm); `calls --uncalled` is retired.

Functions imported under aliases are resolved — `from utils import helper as h` means a call to `h` is a caller of `helper`.

```bash
# What does process call, and what do those call? (forward walk)
reveal calls src/ --callees process --depth 2
# Each function's calls/called_by lists for one file (AST's calls, callee_of and show=calls
# filters are retired and exit 2 naming reveal calls)
reveal ast src/auth.py --kind function --format json
```

---

### Trace module-level dependencies (reverse import graph)

`reveal imports <path> --importers` answers "what imports *this*?".

```bash
# Who imports this module?
reveal imports src/utils.py --importers

# Who imports anything in models/?
reveal imports src/models --importers

# Most-imported (high-coupling) modules — change these carefully
reveal imports src --sort=-fan-in --limit 10

# Full reverse dependency graph (pipe to Graphviz)
reveal imports src --importers --format dot | dot -Tsvg > deps.svg
```

**Key use cases:**
- **Impact analysis before refactoring** — run `reveal imports src/utils.py --importers` to see every importer before touching a module
- **Safe deletion** — verify `count: 0` before removing a module
- **Coupling audit** — `--sort=-fan-in --limit N` ranks modules by fan-in; high fan-in = high blast radius if changed

| Command | Question | Direction |
|---------|----------|-----------|
| `reveal imports src` | What does this code import? | Forward |
| `reveal imports src/module.py --importers` | What imports this module? | Reverse |
| `reveal calls src/ --callers fn` | Who calls this function? | Reverse (function level) |

**Limitations:** Dynamic imports (`importlib.import_module`) and `TYPE_CHECKING`-only imports are not tracked.

---

## Documentation Maintenance

### Validate markdown frontmatter

One file per call: a second path on the command line is refused (exit 2), since it would be read as an element. Several paths go through `--stdin`, which validates each and exits 1 if any is invalid, 3 if any could not be validated.

```bash
# Session READMEs
for f in sessions/*/README.md; do reveal "$f" --validate-schema session; done

# Hugo blog posts
for f in content/posts/*.md; do reveal "$f" --validate-schema hugo; done

# Jekyll/GitHub Pages
for f in _posts/*.md; do reveal "$f" --validate-schema jekyll; done

# MkDocs (recursive)
find docs -name '*.md' -exec reveal {} --validate-schema mkdocs \;
```

### Find docs by metadata

```bash
# Find all docs on a topic
reveal markdown docs/ --where topics=authentication

# Find incomplete docs
reveal markdown docs/ --where status=draft

# Find docs with specific tag
reveal markdown --where tags=python

# Find docs missing metadata
reveal markdown --where '!topics'
```

### Search doc body text

```bash
# Find docs containing a keyword in the body (not just frontmatter)
reveal markdown docs/ --match deployment

# AND logic: both terms must appear
reveal markdown docs/ --match authentication --match oauth

# Combine with frontmatter filter: docs about auth that mention oauth
reveal markdown docs/ --where topics=authentication --match oauth
```

### Count values across a field

```bash
# See frequency of each value for a frontmatter field
reveal markdown docs/ --view aggregate --field type

# Count by topic tag (list fields are expanded per item)
reveal markdown docs/ --view aggregate --field beth_topics

# Count by status
reveal markdown docs/ --view aggregate --field status
```

**Output:** Sorted frequency table. Great for understanding your doc taxonomy.

### Build a link graph

```bash
# Which docs link to which? (forward edges + backlinks)
reveal markdown docs/ --view links

# Grep-friendly tab-separated edges for scripting
reveal markdown docs/ --view links --format=grep

# Pipe to see which docs have the most backlinks
reveal markdown docs/ --view links --format=grep | cut -f2 | sort | uniq -c | sort -rn
```

**Output:** Per-file: links-to list, linked-by count. Plus orphans (docs nothing links to) and isolated files (no links in or out).

### Pre-edit staleness check for one doc

About to rename or restructure a single doc? `--view links` builds the whole
tree's graph; `--backlinks DOC` returns just the one node you asked about (a doc not in the tree exits 2).

```bash
# Who references auth.md before I rename it?
reveal markdown docs/ --backlinks auth.md

# Bare filename resolves by basename if the path is ambiguous, it says so
reveal markdown docs/ --backlinks guides/auth.md
```

**Output:** `linked_by` (who points at this doc) and `links_to` (what this doc
points at). "Linked by (0)" means it's safe to rename/remove without breaking
inbound links.

### Rank multi-doc body search

`--match` results sort best-first by relevance instead of file order:

```bash
# Multi-term AND search, ranked best-first
reveal markdown docs/ --match auth --match token

# Same, with a per-term score breakdown (term_counts, heading_hits)
reveal markdown docs/ --match auth --match token --explain
```

**Output:** `relevance_score` (term frequency + heading-proximity boost) on
every result, best match first. An explicit `sort=` still overrides ranking
when you want plain alphabetical/recency order.

### Frontmatter maintenance queue

```bash
# Malformed YAML and files with no frontmatter at all
reveal markdown docs/ --view lint

# Same, also flagging files missing required fields
reveal markdown docs/ --view lint --lint-fields title,type
```

**Output:** One list of `no_frontmatter`/`empty_frontmatter`/`malformed_yaml`/`missing_fields`
issues across the tree, not one file at a time. A clean corpus reports zero
issues.

### Validate links

```bash
# Check all link rules
reveal check docs/ --select L

# Fast check (internal links + routing only)
reveal check docs/ --select L001,L003

# Extract all links
reveal README.md --links

# Filter by type
reveal README.md --links --link-type=external
reveal README.md --links --link-type=internal

# Find broken links
ls docs/*.md | reveal --stdin --links 2>/dev/null | grep BROKEN
```

### Extract content

```bash
# Frontmatter as parsed YAML (text mode shows only the heading outline)
reveal docs/page.md --frontmatter --format=json

# All code blocks
reveal README.md --code

# Only Python examples
reveal README.md --code --language=python
```

---

## JSON Navigation

The `json://` adapter turns reveal into a JSON explorer - no jq required for basic operations.

### Explore unknown JSON structure

```bash
# What's in this JSON file?
reveal json config.json --view schema

# Output:
# Schema:
# {
#   "database": {
#     "host": "string",
#     "port": "integer",
#     "credentials": {
#       "username": "string",
#       "password": "string"
#     }
#   },
#   "features": "array[string]"
# }
```

**Why this matters:** AI agents constantly work with `package.json`, `tsconfig.json`, API responses. Schema inference shows structure without reading the whole file.

### Navigate to specific keys

```bash
# Get nested value
reveal json://package.json/scripts
reveal json://config.json/database/host

# Array access
reveal json://data.json/users/0           # First user
reveal 'json://data.json/users[0:3]'        # First 3 users (slice)
```

### Search inside JSON (gron-style)

```bash
# Flatten to grep-able format
reveal json config.json --view flatten

# Output:
# json = {}
# json.database = {}
# json.database.host = "localhost"
# json.database.port = 5432
# json.database.credentials = {}
# json.database.credentials.username = "admin"

# Now search!
reveal json config.json --view flatten | grep -i password
reveal json large-config.json --view flatten | grep 'api.*key'
```

### Real-world patterns

```bash
# Explore package.json
reveal json package.json --view schema           # See structure
reveal json://package.json/dependencies     # List deps
reveal json://package.json/scripts          # See npm scripts

# Explore tsconfig.json
reveal json://tsconfig.json/compilerOptions
reveal json tsconfig.json --view flatten | grep strict

# Debug API response (saved to file)
reveal json api-response.json --view schema      # Understand structure
reveal json://api-response.json/data/0      # First result
```

---

## Database Operations

### SQLite inspection

```bash
# Database overview
reveal sqlite:///path/to/app.db

# Table structure
reveal sqlite:///path/to/app.db/users

# Get as JSON
reveal sqlite:///app.db --format=json
```

### MySQL inspection (requires [database] extra)

```bash
# Database health
reveal mysql://localhost

# Performance metrics
reveal mysql://localhost/performance

# Index analysis
reveal mysql://localhost/indexes

# Slow queries
reveal mysql://localhost/slow-queries

# InnoDB status
reveal mysql://localhost/innodb
```

### Schema drift detection

`diff://` compares code structure (functions, classes, imports, interfaces, structs, ...), so it cannot report schema drift:
`diff://sqlite://a.db:sqlite://b.db` declines with "not applicable" (exit 0) rather than
comparing, because neither side has functions, classes or imports. For SQLite, compare each
database's own output with the shell's `diff` (see `reveal help://sqlite`, "With diff (Schema
Comparison)"). `mysql://` needs a live MySQL connection, its default view is a server health
overview rather than a schema, and `diff://mysql://...` goes through the same compare step, so no
MySQL recipe is offered here.

---

## Spreadsheet and BI Inspection

### Explore an Excel workbook like a dataset

```bash
# Workbook overview
reveal xlsx:///data/report.xlsx

# Inspect a sheet or range
reveal xlsx /data/report.xlsx --sheet Summary
reveal xlsx /data/report.xlsx --sheet Sales --cells A1:C10

# Search across all sheets
reveal xlsx /data/report.xlsx --match revenue
```

### Reverse-engineer a Power BI / Power Pivot export

```bash
# Tables, columns, measures, DAX, and relationships
reveal xlsx /data/report.xlsx --powerpivot tables
reveal xlsx /data/report.xlsx --powerpivot schema
reveal xlsx /data/report.xlsx --powerpivot dax
reveal xlsx /data/report.xlsx --powerpivot relationships

# Power Query M code
reveal xlsx /data/report.xlsx --powerquery list
reveal xlsx /data/report.xlsx --powerquery show

# Named ranges and external connections
reveal xlsx /data/report.xlsx --names list
reveal xlsx /data/report.xlsx --connections show
```

**Why this matters:** this turns opaque finance and BI workbooks into something
you can inspect structurally: data model, ETL queries, and source systems.

---

## Infrastructure

### SSL certificate inspection

```bash
# Certificate overview
reveal ssl://example.com

# Non-standard port
reveal ssl://example.com:8443

# View all domains covered by certificate (SANs)
reveal ssl://example.com/san

# Certificate chain details
reveal ssl://example.com/chain

# Health check (expiry, chain verification, hostname match)
reveal ssl://example.com --check

# JSON output for CI/CD
reveal ssl://example.com --check --format=json
```

### On-disk certificate inspection

```bash
# Inspect a PEM/DER cert file directly (no network connection needed)
reveal ssl://file:///var/cpanel/ssl/apache_tls/example.com/combined
reveal ssl://file:///etc/letsencrypt/live/example.com/fullchain.pem

# Same output as live cert: health, expiry, SANs, chain count
# Combined PEM files (leaf + chain) are split automatically
```

### SSL expiry monitoring

```bash
# Check if certificate expires within 30 days
reveal ssl://example.com --check
# Exit code 0 = pass, 1 = warning (<30 days or unverified chain), 2 = failure (<7 days, expired,
# hostname mismatch, unreachable); the same codes for --stdin, nginx batch, --local-certs and file://

# Combine with nginx config analysis
reveal check /etc/nginx/nginx.conf  # N004 detects ACME path issues, N006 detects timeout mismatches

# Batch output shows failure reason and expiry dates inline:
# example.com    EXPIRED  3 days ago  (Jan 25, 2026)
# api.example.com    DNS FAILURE (NXDOMAIN)
# staging.example.com    WARNING  expires in 12 days  (Mar 11, 2026)
# www.example.com    OK  182 days  (Aug 27, 2026)
```

### Nginx SSL audit

```bash
# See nginx config with SSL status indicators
reveal /etc/nginx/nginx.conf

# Extract all SSL-enabled domains as ssl:// URIs
reveal /etc/nginx/nginx.conf --extract domains

# Check SSL certificates for all nginx domains (composable pipeline)
reveal /etc/nginx/nginx.conf --extract domains | reveal health --stdin

# Show only problems (failures and warnings)
reveal /etc/nginx/nginx.conf --extract domains | reveal health --stdin --only-failures

# Quick summary (counts only)
reveal /etc/nginx/nginx.conf --extract domains | reveal health --stdin --summary

# Find certs expiring within 30 days
reveal /etc/nginx/nginx.conf --extract domains | reveal health --stdin --expiring-within=30
```

### Nginx ACL, routing, and ACME audit

```bash
# Check nobody-user ACL access on all docroots (required for nginx ACME renewal)
reveal /etc/nginx/conf.d/users/USERNAME.conf --check-acl

# Find all ACME challenge root paths + ACL status in one table
reveal /etc/nginx/conf.d/users/USERNAME.conf --extract acme-roots

# Detect location block routing surprises (prefix overlap, regex shadowing prefix)
reveal /etc/nginx/conf.d/users/USERNAME.conf --check-conflicts

# Filter output to a single server block (essential for 1,500-line cPanel user configs)
reveal /etc/nginx/conf.d/users/USERNAME.conf --server-name example.com

# Full composed audit: ACME paths + ACL status + live SSL cert per domain
reveal /etc/nginx/conf.d/users/USERNAME.conf --validate-nginx-acme

# On large configs (500+ domains), show only failures
reveal /etc/nginx/conf.d/users/USERNAME.conf --validate-nginx-acme --only-failures

# Disk cert vs live cert comparison (detect "AutoSSL renewed but nginx not reloaded")
reveal /etc/nginx/conf.d/users/USERNAME.conf --cpanel-certs
# ⚠️ STALE (reload nginx) when serial numbers differ; exit 2 on stale or expired

# Scan nginx error log for ACME/SSL failure patterns (retroactive diagnosis)
reveal /etc/nginx/conf.d/users/USERNAME.conf --diagnose
# Groups by domain: permission_denied (exit 2), ssl_error (exit 2), not_found (info)
```

### cPanel user environment

```bash
# Overview: domain count, SSL summary, nginx config path
reveal cpanel://USERNAME

# All domains with docroots and type (addon/subdomain/main)
reveal cpanel://USERNAME/domains

# Disk cert health per domain
reveal cpanel://USERNAME/ssl

# DNS-verified: exclude NXDOMAIN (former-customer) domains from counts
# Useful when large accounts have inactive domains with expiring certs
reveal cpanel://USERNAME/ssl --dns-verified

# Live cert check: for each non-ok disk cert, also probe the live TLS handshake
# Shows ↳ live: Nd (date) lines — confirms whether cert on disk is actually in use
reveal cpanel://USERNAME/ssl --check-live

# Only failures, with live probe (fast triage for large accounts)
reveal cpanel://USERNAME/ssl --only-failures --check-live

# Nobody ACL check on every domain docroot
reveal cpanel://USERNAME/acl-check

# Full audit: SSL + ACL + nginx ACME in one pass (exit 2 on any failure)
reveal cpanel://USERNAME --audit

# JSON output for scripting
reveal cpanel://USERNAME/ssl --format=json
```

### Batch SSL checking with @file

```bash
# Create a domain list file (one per line, comments with #)
cat > domains.txt << 'EOF'
# Production domains
ssl://api.example.com
ssl://www.example.com
ssl://app.example.com

# Staging
ssl://staging.example.com
EOF

# Check all domains from file
reveal @domains.txt --check

# Show only failures
reveal @domains.txt --check --only-failures

# Filter to expiring soon
reveal @domains.txt --check --expiring-within=14
```

---

## Session Analysis

The `claude://` adapter reads Claude Code session files (`.jsonl` in `~/.claude/projects/`).

### Browse sessions

```bash
# List all sessions (newest first)
reveal claude://

# Filter by project
reveal claude:// --where 'session~=reveal'

# Sessions from today only
reveal claude:// --since today
```

### Search across sessions

```bash
# Find all sessions that mention a keyword
reveal claude:// --match migration

# Scope to recent sessions (recommended for large histories)
reveal claude:// --since today --match authentication
reveal claude:// --since 2026-03-01 --match deployment

# Path-style alias (same result)
reveal 'claude://search/migration'
```

**Why:** With 2,000+ sessions, scanning manually doesn't scale. `--match` keeps the sessions that mention the term; add `--since` to bound the scan on large histories.

### Track file history across sessions

```bash
# Which sessions touched this file?
reveal 'claude://files/src/auth.py'

# Partial paths work (matches absolute paths)
reveal 'claude://files/auth.py'

# Scope to recent sessions
reveal claude://files/operations.py --since today
```

**What you get:** Session name, project, date, and Read/Edit/Write counts per session. Answers "what sessions changed this?" at the AI-interaction level — `git log` doesn't capture this.

### Inspect a session

```bash
# Overview (badge, files touched, tools used)
reveal claude://my-session-name

# Message sequence
reveal claude://session/my-session-name/messages

# Files touched (Read/Write/Edit breakdown)
reveal claude://session/my-session-name/files

# Errors encountered
reveal claude://my-session-name --errors

# Workflow (tool call sequence, collapsed duplicates)
reveal claude://session/my-session-name/workflow
```

### Session tail / recovery

```bash
# Last assistant message (fast session recovery)
reveal claude://session/my-session-name/messages --limit 1 --sort=-message_index

# Latest 5 assistant turns, latest-first
reveal claude://session/my-session-name/messages --limit 5 --sort=-message_index
```

### Inspect Claude install state

```bash
# Where does Claude store everything?
reveal claude://info

# MCP registrations and install flags
reveal claude://config
reveal claude://config --key installMethod

# Prompt history across all projects
reveal claude://history
reveal claude://history --match deploy

# Saved plans, memory, agents, and hooks
reveal claude://plans
reveal claude://memory
reveal claude://agents
reveal claude://hooks
```

**Why this matters:** `claude://` is not only for replaying sessions. It also
gives you observability into your Claude Code install, memory footprint, and
automation surface.

---

## Pipeline Integration

### Unix pipelines

```bash
# Process changed files
git diff --name-only | reveal --stdin --outline

# Find complex functions in changed files
git diff --name-only origin/main | grep "\.py$" | reveal --stdin --format=json

# CI/CD quality gate
git diff --name-only origin/main | reveal check --stdin --format=grep
```

### JSON processing

```bash
# Extract function info
reveal src/app.py --format=json | jq '.structure.functions'

# Find large functions
reveal ast src --where 'lines>100' --kind function --format=json | jq '.results[] | {file, name, line_count}'

# Get complexity metrics
reveal metrics src/ --format=json | jq '.summary.avg_quality_score'
```

### Batch operations

```bash
# Check multiple files
find src/ -name "*.py" -print0 | xargs -0 -I {} reveal check {}

# Process all markdown
fd -e md | reveal --stdin --validate-schema hugo

# Get structure of all files
fd -e py | reveal --stdin --format=json > structure.json

# Search the changed files (--ext keeps the lines with these extensions)
git diff --name-only | reveal --stdin --ext py,ts --grep 'TODO'
```

Each path of the list answers as `reveal PATH OPTIONS` does, in text and in JSON: `--grep`, `--name`, `--sort` and `--type` apply to
each file, and an option a file does not read exits 2 for that file, with its reason, while the others answer. So a mixed list
piped to `reveal --stdin --links` prints the links of the Markdown files and exits 2 for the Python ones; keep one kind with
`--ext md`. The command exits with the most severe line.

### URI batch processing

```bash
# Check multiple SSL certificates
echo -e "ssl://example.com\nssl://api.example.com\nssl://staging.example.com" | reveal --stdin

# Mix file paths, URIs, and env vars in the same batch — all processed in one pass
echo -e "src/auth.py\nssl://prod.example.com\nenv://DATABASE_URL" | reveal --stdin

# Scan all domains from nginx config
grep -h "server_name" /etc/nginx/sites-enabled/* | awk '{print $2}' | \
  sed 's/;$//' | sed 's/^/ssl:\/\//' | reveal health --stdin

# Batch SSL health checks with JSON output
cat domains.txt | sed 's/^/ssl:\/\//' | reveal health --stdin --format json | \
  jq '.results[] | select(.verdict != "healthy")'
```

### Extract-then-batch pipeline

Combine `--extract` with `reveal health --stdin` to build composable check pipelines.

```bash
# Extract domains from nginx config, then batch-check their SSL certs
reveal /etc/nginx/conf.d/app.conf --extract domains | \
  reveal health --stdin

# Show only SSL failures from all configs in a directory
reveal /etc/nginx/sites-enabled/ --extract domains | \
  reveal health --stdin --only-failures

# Extract from cPanel domain list, batch-check SSL
reveal cpanel://USERNAME/domains --format=json | \
  jq -r '.domains[].domain' | sed 's/^/ssl:\/\//' | reveal health --stdin

# Use cpanel://USER/ssl --extract for already-structured data
reveal cpanel://USERNAME/ssl --format=json | \
  jq -r '.certs[] | select(.status != "ok") | .domain' | \
  sed 's/^/ssl:\/\//' | reveal --stdin --check-live

# Quality check with severity filter (only high+)
reveal check src/ --severity high

# Full pipeline: extract domains → batch SSL → JSON → filter failures
reveal nginx.conf --extract domains | \
  reveal health --stdin --format json | jq '.results[] | select(.verdict != "healthy")'
```

### Clipboard integration

```bash
# Copy function to clipboard
reveal src/app.py handle_request --copy

# Copy structure as JSON
reveal src/app.py --format=json --copy
```

### Format transformations

```bash
# Structure as JSON
reveal app.py --format=json

# Query with jq
reveal app.py --format=json | jq '.structure.functions | length'
reveal app.py --format=json | jq '.structure.imports[].content'

# Typed JSON (containment tree: classes -> methods, with per-node category and place in the tree, `depth`)
reveal app.py --typed --format=json

# Grep-compatible output
reveal app.py --format=grep
# Output: a File: header and section headings, then one file:line:name(signature) row per element
# Filter the rows with: reveal ... | grep -E '^[^ ]+:[0-9]+:' | cut -d: -f1-2
```

---

## AI Agent Patterns

### Progressive disclosure pattern

```bash
# Level 1: Structure (~100 tokens)
reveal app.py

# Level 2: Hierarchy (~150 tokens)
reveal app.py --outline

# Level 3: Specific extraction (~50 tokens)
reveal app.py process_data

# Compare: cat app.py (every line, every time)
# Measure it on your code: reveal help://benchmarks
```

### Token efficiency

```bash
# AST queries
reveal ast ./src            # All structure (~500 tokens)
reveal ast ./src --where 'complexity>10'  # Just complex ones (~100 tokens)
```

### Semantic slicing

```bash
# First 5 elements of each section (imports, functions, classes)
reveal large_module.py --head 5

# Last 3 elements of each section
reveal large_module.py --tail 3

# Specific range
reveal conversation.jsonl --range 48-52
```

### Query before reading

```bash
# Find relevant code without reading everything
reveal ast ./src --where 'name=*config*'

# Filter by complexity
reveal ast ./src --where 'complexity>5'

# Get structured output for parsing
reveal ast ./src --where 'name=*auth*' --format=json
```

---

## Multi-Language Support

### Built-in analyzers (full support)

```bash
# Python, JS, TS, Rust, Go, Dockerfile, YAML, JSON, TOML, Markdown
reveal app.py            # Python
reveal config.yaml       # YAML
reveal Dockerfile        # Dockerfile with quality checks
reveal package.json      # JSON structure
reveal main.go           # Go
reveal lib.rs            # Rust
```

### Tree-sitter support (see `reveal help://languages`)

```bash
# C, C++, Java, Ruby, PHP, Scala, Lua... (Haskell, OCaml and the other
# fallback languages get a best-effort outline only)
reveal Main.java         # Works!
reveal app.rb            # Works!
reveal script.lua        # Works!

# Check what's supported
reveal help://languages
```

### Nginx configuration

```bash
# See all server blocks
reveal nginx.conf

# Filter output to a single domain (essential for large cPanel user configs)
reveal /etc/nginx/conf.d/users/USERNAME.conf --server-name example.com

# Extract specific server block by name
reveal nginx.conf example.com   # a server block, named by its server_name

# Find all upstreams
reveal nginx.conf --format=json | jq '.structure.upstreams'

# Check for common issues
reveal check /etc/nginx/nginx.conf
# N001: Duplicate backends
# N002: SSL servers missing certificate directives
# N003: Proxy locations missing X-Real-IP, X-Forwarded-For
# N004: ACME challenge path inconsistency (cert renewal failures)
# N005: Timeout/buffer values outside safe ranges
# N006: send_timeout too short for client_max_body_size (HIGH — silent uploads)
# N007-N012: OCSP stapling, HSTS, server_tokens, X-XSS-Protection, http2, rate limiting (reveal help://rules lists all)

# Large generated configs collapse repeated rules by default
reveal check ea-nginx.conf          # N003 x2,685 shown as one summary line
reveal check ea-nginx.conf --group off  # expand all occurrences

# Check nobody-user ACL access (cPanel ACME requirement)
reveal /path/user.conf --check-acl

# Find ACME challenge root paths + ACL status
reveal /path/user.conf --extract acme-roots

# Detect location routing surprises (regex shadowing prefix, prefix overlap)
reveal /path/user.conf --check-conflicts

# Full audit: ACME paths + ACL + live SSL cert status per domain
reveal /path/user.conf --validate-nginx-acme
reveal /path/user.conf --validate-nginx-acme --only-failures  # filter to failures on large configs

# Disk cert vs live cert comparison
reveal /path/user.conf --cpanel-certs

# Scan nginx error log for ACME/SSL failures
reveal /path/user.conf --diagnose
```

### Jupyter notebooks

```bash
# See notebook structure
reveal analysis.ipynb

# All cells with outputs
reveal analysis.ipynb --format=json
```

---

## Advanced Multi-Adapter Patterns

### Pattern 1: The Complexity Drill-Down
**Combine**: `reveal metrics` → `reveal ast` → `diff://` → `reveal git`

```bash
# 1. Find hotspots
reveal metrics ./src --view hotspots

# 2. Identify complex functions in hotspot
reveal ast src/hotspot.py --where 'complexity>10'

# 3. Compare to previous version (did we make it worse?)
reveal diff://git://HEAD~10/src/hotspot.py:src/hotspot.py

# 4. Who wrote the complex function?
reveal git src/hotspot.py --view blame --element complex_function
```

### Pattern 2: The Import Archaeology
**Combine**: `reveal imports` → `reveal ast` → `reveal git`

```bash
# 1. Find circular dependencies
reveal imports src --circular

# 2. Identify functions involved in cycle
reveal ast src/module_a.py --kind function
reveal ast src/module_b.py --kind function

# 3. When was the cycle introduced?
reveal git src/module_a.py --view history
reveal git src/module_b.py --view history
```

### Pattern 3: The Config Drift Detector
**Combine**: `reveal json` → shell `diff` → `reveal env`

```bash
# 1. Understand config structure
reveal json config.json --view schema

# 2. Compare environments
diff <(reveal json config.dev.json --view flatten) <(reveal json config.prod.json --view flatten)

# 3. Check environment variables
reveal env
```

### Pattern 4: The Security Sweep
**Combine**: `reveal check` → `reveal git` → `reveal env`

```bash
# 1. Check for code-level security issues (B001-B006, S001, S701)
reveal check src/ --select B,S

# 2. Who wrote insecure code?
reveal git src/insecure.py --view blame --element bad_function

# 3. Check for secrets in env
reveal env --format=json | jq '[.categories[] | .[] | select(.sensitive==true)]'
```

### Pattern 5: The Documentation Validator
**Combine**: `reveal check` → `diff://`

```bash
# 1. Check for broken links across all docs
reveal check docs/ --select L

# 2. Check frontmatter completeness
reveal check docs/ --select F

# 3. Verify docs updated with code changes
reveal diff://git://HEAD~1/docs:docs
```

---

## Token-Efficient AI Review Strategies

### Strategy 1: Progressive Disclosure

```bash
# Layer 1: Structure (~100 tokens)
reveal src/

# Layer 2: Stats (~200 tokens)
reveal metrics ./src

# Layer 3: Hotspots (~500 tokens)
reveal metrics ./src --view hotspots

# Layer 4: Specific file outline (~150 tokens)
reveal src/hotspot.py --outline

# Layer 5: Specific function (~50 tokens)
reveal src/hotspot.py complex_function
```

Each layer costs hundreds of tokens instead of whole files (`reveal help://benchmarks` shows how to measure it).

### Strategy 2: Query-Driven Exploration

```bash
# "What are the most complex functions?"
reveal ast ./src --where 'complexity>15' --format=json

# "Are there circular dependencies?"
reveal imports src --circular

# "Who wrote this function?"
reveal git src/app.py --view blame --element process

# "What changed between these versions?"
reveal diff://v1.py:v2.py
```

### Strategy 3: Semantic Slicing

```bash
# First 10 elements of each section (entry points)
reveal app.py --head 10

# Last 5 elements of each section (utilities)
reveal app.py --tail 5
```

### Strategy 4: Format + Filter Pipeline

```bash
# Extract only function names
reveal app.py --format=json | jq -r '.structure.functions[].name'

# Functions over 50 lines
reveal app.py --format=json | \
  jq -r '.structure.functions[] | select(.line_count > 50) | .name'
```

### Strategy 5: Multi-Pass Budget

- **Pass 1** (~500 tokens): Stats + hotspots
- **Pass 2** (~1,000 tokens): AST queries + imports
- **Pass 3** (~2,000 tokens): Specific files + functions
- **Pass 4** (~500 tokens): Git blame + diffs

---

## Real-World Scenarios

### Scenario: Technical Due Diligence

```bash
reveal metrics ./src > due_diligence/stats.txt
reveal metrics ./src --view hotspots > due_diligence/hotspots.txt
reveal ast ./src --where 'complexity>20' > due_diligence/complex_functions.txt
reveal imports src --circular > due_diligence/circular_deps.txt
find src/ -name "*.py" | reveal check --stdin --select=B,S > due_diligence/security.txt
reveal mysql://prod > due_diligence/db_health.txt
reveal git://.
```

### Scenario: Performance Optimization

```bash
# Find complexity hotspots
reveal ast ./src --where 'complexity>20'

# Find long functions
reveal ast ./src --where 'lines>100'

# Track improvement
reveal metrics ./src --format=json > perf_before.json
# ... optimize ...
reveal metrics ./src --format=json > perf_after.json
```

### Scenario: Security Audit

```bash
find src/ -name "*.py" | reveal check --stdin --select=B,S
reveal env --format=json | jq '[.categories[] | .[] | select(.sensitive==true)]'
reveal imports src | grep -v "^from \."   # external deps
reveal git://.                                  # maintainer activity
```

**Red flags**: B001 (bare except), B005 (broken imports), hardcoded secrets, high average complexity (>10).

---

## Quick Reference

### Discovery commands

```bash
reveal .                                 # Map directory structure
reveal src/                              # Explore subdirectory
reveal ast ./src --where 'name=*pattern*'      # Find by name
reveal ast ./src --where 'complexity>10'       # Find by complexity
reveal imports src --circular          # Find circular imports
reveal metrics ./src --view hotspots         # Find technical debt
reveal calls src/ --callers fn          # Who calls fn? (cross-file reverse)
reveal calls src/file.py:fn          # Shorthand for --callers fn
reveal calls src/ --callees fn         # What does fn call? (cross-file forward)
reveal calls src/ --sort=-callers       # Most-called functions (coupling metrics)
reveal claude:// --match term           # Search session history for keyword
reveal 'claude://files/path/to/file.py'  # Sessions that touched this file
reveal markdown docs/ --view links     # Cross-file doc link graph
reveal markdown docs/ --view aggregate --field type # Frontmatter field frequency table
```

### Inspection commands

```bash
reveal file.py                           # File structure
reveal file.py --outline                 # Hierarchical view (file-level)
reveal file.py function_name             # Extract specific code
reveal file.py function_name --view flow   # Control-flow skeleton (function-level)
reveal file.py function_name --varflow x # Trace variable x reads/writes
reveal file.py :42 --scope              # Ancestor scope for line 42
reveal file.py function_name --callsites  # Calls (add START-END for part of it)
reveal file.py --format=json             # Structured output
```

### Validation commands

```bash
reveal check file.py                     # All rules
reveal check file.py --select B,S       # Specific categories
reveal help://rules                           # List all rules
reveal help://rules/B001                    # Explain specific rule
```

### Comparison commands

```bash
reveal diff://file1.py:file2.py          # Compare files
reveal diff://git://HEAD/.:src/          # Pre-commit check
reveal diff://git://main/.:git://feat/.  # Branch comparison
```

### Configuration commands

```bash
reveal reveal://config                   # Show active config
reveal env                               # Environment variables
```

### AST query operators

| Operator | Example | Description |
|----------|---------|-------------|
| `name=` | `name=test_*` | Wildcard matching |
| `complexity>` | `complexity>10` | Cyclomatic complexity |
| `lines>` | `lines>50` | Function line count |
| `kind=` | `kind=class` | Element kind (`type=` is its retired spelling: exit 2) |
| `nesting_depth>` | `nesting_depth>4` | How deep the code in a function nests (`depth>4` is its retired spelling: exit 2) |
| `decorator=` | `decorator=property` | Decorator filter |
| `&` | `complexity>10&lines>50` | AND logic |

### Rule categories

| Category | Description |
|----------|-------------|
| **B** | Bugs and anti-patterns |
| **S** | Security vulnerabilities |
| **C** | Complexity metrics |
| **D** | Duplicate code detection |
| **E** | Style (line length) |
| **F** | Frontmatter validation |
| **I** | Import analysis |
| **L** | Link validation |
| **M** | Maintainability issues |
| **N** | Nginx configuration |
| **R** | Refactoring signals (argument count) |
| **T** | Type annotations |
| **U** | URL hygiene |
| **V** | Adapter authoring (get_help, output contract) |

Run `reveal help://rules` for the live list.

### Performance tips

```bash
# Fast mode (skip line counting; helps on very large or cold trees)
reveal src/ --fast

# Per-directory limit (stops node_modules from dominating)
reveal project/ --dir-limit 20

# Global entry limit (hard cap on total output)
reveal huge_dir/ --max-entries 100

# Control tree depth
reveal . --depth 2
```

---

## Getting Help

```bash
# List all adapters
reveal help://

# Adapter-specific help
reveal help://ast
reveal help://env
reveal help://diff

# Agent documentation
reveal --agent-help
```

---

**See also:**
- [AGENT_HELP.md](../AGENT_HELP.md) - AI agent reference
- [CONFIGURATION_GUIDE.md](CONFIGURATION_GUIDE.md) - Configuration options
