---
title: Adapter Consistency Guide
category: reference
help_topic: adapter-consistency
help_description: "Flag taxonomy and consistency rules for adapter authors"
help_category: dev_guides
---
# Adapter Consistency Guide

**Audience**: Users and adapter authors
**Last Updated**: 2026-03-03 (jeruya-0303 — flag taxonomy, adapter-specific flag architecture)
**See Also**: [ADAPTER_AUTHORING_GUIDE.md](ADAPTER_AUTHORING_GUIDE.md), [QUERY_SYNTAX_GUIDE.md](../guides/QUERY_SYNTAX_GUIDE.md)

---

## Overview

Reveal has 26 URI adapters that follow a **3-tier UX model** for consistency:

1. **Resource Identity** (URI) - What to inspect
2. **Operations** (Flags) - What to do with it
3. **Filters** (Query params or flags) - What to show

This guide explains the patterns and how to use them effectively.

---

## Tier 1: Resource Identity (URI)

URIs identify **what resource** you're inspecting.

### Patterns

**Host-based resources**:
```bash
ssl://example.com:443           # SSL certificate on specific port
domain://example.com            # Domain information
mysql://localhost:3306/db       # MySQL database
```

**Path-based resources**:
```bash
json://./config.json            # JSON document
git://./repo                    # Git repository
sqlite://./app.db               # SQLite database
```

**Element-based resources**:
```bash
env://PATH                      # Specific environment variable
help://ast                      # Help topic
```

**Hybrid (path + element)**:
```bash
domain://example.com/dns        # DNS records for domain
ssl://example.com/san           # Subject Alternative Names
json://config.json/database     # Specific JSON key
```

---

## Tier 2: Operations (CLI Flags)

Operations are **what you do** with the resource.

### Flag Taxonomy

Not all flags in `reveal --help` are universal. **Ground truth for scope is the
argument-group titles `reveal help://flags` already prints** — they come
straight from `cli/parser.py::create_argument_parser()`'s `add_argument_group()`
calls, so they can't drift from the CLI the way a hand-copied list can. This
table mirrors those groups; verified live against reveal-cli 0.129.0.

**Global — accepted by every target** (`Output`, `Discovery`, `Navigation`,
`Display` groups; values and result-control flags then apply per target, see the note below):
```bash
--format {text,json,typed,grep}   # Output format (each target accepts its declared subset)
--copy                             # Copy to clipboard
--verbose                          # Detailed output
--breadcrumbs off                  # Scripting mode
--head N / --tail N / --range      # Semantic slicing
--sort FIELD / --desc / --asc      # Sort results
--limit N / --all                  # Cap results / lift caps (--limit caps the files of reveal check)
--since DATE / --until DATE        # Date filter
--depth / --max-entries / --dir-limit / --fast   # Tree layout & perf
--respect-gitignore on|off
--exclude PATTERN    # Exclude files/dirs matching pattern — works everywhere,
                      # including URI-adapter targets (confirmed live)
--ext EXTS / --files / --hotspots / --code-only
```
> `--format` and `--output json=PATH` are honored or rejected per target (BACK-1425):
> each adapter's declared `output_formats` (`help://schemas/<adapter>`) is
> enforced, and any other value exits 2 with the supported list. On a noun that
> declares its controls, `--sort` or `--limit` its selected answer does not read
> exits 2 naming the answers that read it ([Ignored inputs](OUTPUT_CONTRACT.md#ignored-inputs),
> BACK-2656). A file or directory read, `--show-ast`, `--decorator-stats` and `reveal://` refuse every
> option they do not read the same way, naming what reads it (BACK-3041, BACK-3191): the rows are
> `PATH_READERS` in `reveal/cli/routing/path_reads.py`, and an option with no row is refused. So do
> `reveal check` and `reveal health` (BACK-3243; `COMMAND_READERS` in `routing/command_reads.py`). Only
> `--max-items`, `--max-snippet-chars` and `--breadcrumbs` print a `Note: ... has no effect` on an
> answer with nothing for them to shape.

**`--check` is universal; its own options are file-target-scoped** (`Quality
checks` group):
```bash
--check / --lint              # URI health checks; removed on direct file/dir targets (use reveal check <path>)
--select / --ignore / --severity
                               # reveal check PATH (--config, --explain and --rules were removed)
```
`--max-items` and `--max-snippet-chars` are **not** part of this group:
`reveal check` declares its own (BACK-1181), with check's meaning. Don't assume
a flag that works with `--check` on one target works with `--check` everywhere;
see the next group.

**Adapter options** — shared by name across URI adapters (`ssl://`, `git://`,
`ast://`, ...), not bare file/subcommand targets. They are **not** universal:
each adapter reads the ones it supports; a noun and `reveal://` refuse the others (exit 2), and on
a hosting-operations adapter the flag ledger prints `Note: --X has no effect on <scheme>:// queries` (BACK-1606 —
the `--help-all` group was titled "work with any URI adapter", while most
adapters ignore `--advanced`, `--only-failures` and `--max-items`):
```bash
--advanced           # With --check: an adapter's deeper check tier, where it has one
--only-failures      # Hide passing health checks, on adapters that report them
--fields FIELDS      # Select specific output fields (token efficiency)
--max-items N        # Budget: stop after N results
--max-snippet-chars N # Budget: truncate long text snippets
```

**Adapter-specific flags** — only meaningful for a specific adapter or file
type, shown in their own `help://flags` groups (`SSL adapter`, `Nginx /
cPanel`, `Markdown`, `HTML`, `Schema validation`):
```bash
--dns-verified       # cpanel:// only — exclude NXDOMAIN from SSL counts
--expiring-within N  # ssl:// only — filter by cert expiry
--validate-nginx     # ssl:// only — cross-validate against nginx config
--diagnose           # nginx file only — scan error log for ACME failures
--validate-nginx-acme # nginx file only — full ACME pipeline audit
--cpanel-certs       # nginx file only — compare disk certs vs live
--check-acl          # nginx file only — nobody ACL on root directives
--check-conflicts    # nginx file only — location block conflict detection
--links / --frontmatter / --section  # markdown file only
--metadata / --semantic / --scripts  # HTML file only
--base-path DIR      # claude:// only — override session directory
```

> **Why this matters**: the flat `--help` output alone doesn't distinguish
> these tiers — use `--help-all` for the grouped listing, or this table.
> **Current state, stated honestly**: SSL/nginx adapter-specific flags applied
> to the wrong target are *currently* silently ignored
> (`cli/parser.py:805`) — this is the same anti-pattern BACK-1035 already
> fixed for `--format grep`/`check` (stderr error + exit 2 instead of silent
> wrong output) and BACK-1202 is fixing for `--depth`/`--ext`/`--type`/
> `--fast` on URI adapters (`--respect-gitignore on|off` applies on
> every walker since BACK-1386). **It is not a design goal.**
> A documented flag that doesn't apply to a target should error or warn, never
> silently succeed — treat any remaining silent-ignore as a bug to file, not
> expected behavior to route around. See
> [Adapter-Specific Flags vs Query Parameters](#adapter-specific-flags-vs-query-parameters)
> for the direction that removes the ambiguity entirely (each noun declares its
> options as flags; a URI names a resource and takes the same flags).

### Universal Operations — Examples

**SSL Certificate Health Check**:
```bash
reveal ssl://example.com --check
reveal ssl://example.com --check --advanced
reveal ssl://example.com --check --only-failures
```

**Domain Validation**:
```bash
reveal domain://example.com --check
reveal domain://example.com --check --advanced
```

**MySQL Database Health**:
```bash
reveal mysql://localhost/mydb --check
```

`git://`, `json://` and `claude://` have no `--check`: it never changed their answers, and it now prints a
note naming `reveal check <path>`, which checks files.

---

## Tier 3: Filters

Filters determine **what to show** from the results.

### Filter flags

`--where`, `--view` and the result controls choose **which rows or view** you see. Each is a flag on the noun's
subcommand; the old query-string spellings (`ast://src?complexity>10`) exit 2 naming the flag:

```bash
# Code complexity filtering
reveal ast src --where 'complexity>10' --where 'lines>50'

# JSON structure queries
reveal json config.json --view keys

# Markdown frontmatter filtering
reveal markdown docs/ --where 'status=active' --where 'tags=python'

# Metrics filtering
reveal metrics src --where 'lines=50..200' --view hotspots
```

### Display Flags (Output filtering)

Display flags filter **the view** of the same resource:

```bash
--only-failures      # Hide successful checks
--fields FIELDS      # Keep only these fields of the JSON result (e.g. --fields host,days_until_expiry)
--max-items N        # Stop after N results
--head N / --tail N  # Semantic slicing
```

> **Note**: `--limit N` and `--offset M` are the result controls of every noun that has rows
> (`reveal ast src --limit 10 --offset 20`); they constrain what the answer returns, like SQL `LIMIT`/`OFFSET`.
> `--max-items N` is a presentation cap on what is printed. On a path read, `--head`/`--tail`/`--range` slice the
> semantic units shown; where a noun has rows they note `--limit`/`--offset`.

---

## Query Operator Reference

**Updated**: 2026-02-07 (Phase 3: Unified Query Infrastructure)

All query filtering now uses a **unified comparison engine** (`compare_values()` in `reveal/utils/query.py`), ensuring consistent behavior across all adapters.

### Universal Comparison Operators

These operators work in **all 5 core adapters** (JSON, Markdown, Stats, AST, Git):

| Operator | Meaning | Example | Notes |
|----------|---------|---------|-------|
| `=` | Exact match | `author=John` | Ignores case, except on AST |
| `=` with `*` | Wildcard over the whole value | `name=test_*` | `*` is any run of characters |
| `!=` | Not equals | `status!=draft` | - |
| `>` | Greater than | `lines>50` | Numbers and dates |
| `<` | Less than | `complexity<10` | Numbers and dates |
| `>=` | Greater or equal | `priority>=5` | Numbers and dates |
| `<=` | Less or equal | `functions<=20` | Numbers and dates |
| `~=` | Regex match | `message~=bug.*fix` | Uses Python `re` module |
| `..` | Range (inclusive) | `lines=50..200` | Numbers, dates and text; either end may be left open |

**Single source of truth**: All operators use the same comparison logic, so behavior is consistent everywhere.

### Adapter-Specific Operators

**AST only** (code structure queries):
- `in`: List membership (`type in [function, class]`)

**Every noun with field filters**:
- `!field`: the field is missing or empty (null, `""`, `[]`, `{}`); a bare `field` is its negation

### Boolean Logic

| Spelling | Meaning | Example |
|----------|---------|---------|
| repeated `--where` | AND (all filters must match) | `--where 'lines>50' --where 'complexity>10'` |

**Note**: OR logic (`|`) and grouping (`()`) are adapter-specific. Check adapter help for details.

### Result Control

All adapters support result manipulation:

| Flag | Meaning | Example |
|------|---------|---------|
| `--sort FIELD` | Sort ascending | `--sort lines` |
| `--sort=-FIELD` | Sort descending | `--sort=-complexity` |
| `--limit N` | Limit to N results | `--limit 10` |
| `--offset M` | Skip first M results | `--offset 20` |

### Implementation Details

- **File**: `reveal/utils/query_eval.py` (`compare_values()` function) — `utils/query.py` is a re-export shim (BACK-184)
- **Code reduction**: 299 lines → 163 lines (-45.5%)
- **Test coverage**: 179/182 tests passing (98.4%)
- **Documentation**: See [QUERY_SYNTAX_GUIDE.md](../guides/QUERY_SYNTAX_GUIDE.md) for comprehensive details

### Adapter Support Matrix

| Operator | JSON | Markdown | Stats | AST | Git |
|----------|------|----------|-------|-----|-----|
| `=`, `!=`, `>`, `<`, `>=`, `<=`, `~=`, `..`, `*` | ✅ | ✅ | ✅ | ✅ | ✅ |
| `in` | ❌ | ❌ | ❌ | ✅ | ❌ |
| `!field` | ✅ | ✅ | ✅ | ✅ | ✅ |

---

## Batch Processing

Process multiple resources with stdin:

```bash
# SSL batch check
cat domains.txt | sed 's/^/ssl:\/\//' | reveal health --stdin

# Code analysis batch
find . -name "*.py" | reveal --stdin --format json   # one batch document: .results[].data

# Mixed adapters
cat uris.txt | reveal health --stdin
# uris.txt contains:
#   ssl://example.com
#   domain://example.com
#   mysql://localhost/db
```

A list of URIs to health-check is `reveal health --stdin`; any list of requests is `reveal --stdin --format json`, one `batch` document with each request's own answer.

---

## Field Selection (Token Efficiency)

Select specific fields to reduce output size:

```bash
# SSL - only show host and expiry
reveal ssl://example.com --fields host,valid_until,days_until_expiry --format json

# Stats - each file's name and quality score
reveal metrics src --fields file,quality.score --format json

# Git - one file's commits
reveal git://src/app.py --view history --fields hash,author,date,message --format json
```

One rule for every adapter: a name is a top-level key first, else a key of each item in
the result's lists; a name that matches nothing gets a note listing the fields that exist.
It applies to `--format json` (help://fields).

> **Note**: `--fields` selects output columns. `--select` is different — it selects quality rule *categories* (e.g. `--select B,S` runs only Bug and Security rules).

---

## Adapter Comparison

### Query-Heavy Nouns
**ast, json, markdown, metrics** - Rich filtering via `--where`, `--view` and the result controls

```bash
reveal ast src --where 'lines>50' --where 'complexity>10' --where 'decorator=property'
reveal json config.json --view schema
reveal markdown docs/ --where 'status=active' --where '!deprecated'
reveal metrics src --where 'lines=50..200' --view hotspots
```

### Progressive Disclosure Adapters
**ssl://, domain://, mysql://, git://** - Overview → detail → validation

```bash
ssl://example.com              # Overview
ssl://example.com/san          # Element detail
ssl://example.com --check      # Validation
```

### Element-Based Adapters
**help://** - Navigate via element names (env:// names its variable as its resource: `reveal env PATH`, `env://PATH`)

```bash
env://PATH                     # Specific variable (the resource)
help://ast                     # Help topic
```

---

## Best Practices

### 1. Start with Overview
```bash
# Get overview first
reveal ssl://example.com

# Then drill down
reveal ssl://example.com/san
```

### 2. Use --check for Validation
```bash
# Always check health when relevant
reveal ssl://example.com --check
reveal domain://example.com --check
reveal mysql://localhost/db --check
```

### 3. Use --format=json for Scripting
```bash
# JSON for composability
reveal ssl://example.com --format=json | jq '.expiry'
reveal metrics src --format=json | jq '.files[] | select(.quality.score < 70)'
```

### 4. Use --fields for Efficiency
```bash
# Reduce tokens when you know what you need
reveal ssl://example.com --fields host,days_until_expiry --format json
reveal metrics src --fields file,quality.score --format json
```

### 5. Batch Process with stdin
```bash
# Bulk operations
cat domains.txt | sed 's/^/ssl:\/\//' | reveal health --stdin
```

---

## Adapter-Specific Features

Some adapters have unique flags:

**ssl://**:
```bash
--expiring-within=30        # Show certs expiring within 30 days
--validate-nginx            # Cross-validate with nginx config
# URI query param forms (preferred for batch/pipeline):
ssl://host?expiring-within=30
ssl://nginx:///path/*.conf?summary
```

**mysql://**:
```bash
--fields connections,replication  # Specific health checks
```

**metrics://**:
```bash
--hotspots                  # Identify quality hotspots
--code-only                 # Exclude data/config files
```

**git://**:
```bash
git://repo@branch           # Specific branch/ref
git://repo --view history   # A view, as a flag
```

---

## Adapter-Specific Flags vs Query Parameters

### The architectural direction

One spelling (D20): options are flags. Each noun declares its options once (`PARAM_SPECS`, each a `ParamSpec`
with a `CliBinding`), and the same declaration binds its subcommand (`reveal ast src --where 'lines>50'`), a URI
naming a resource followed by flags (`reveal git://app.py@main --view history`), `reveal.api.query(...)` keywords
and MCP's `reveal_run([...])` argv. A URI only names a resource: a code noun's query-string options and the
analysis-only schemes (`ast://`, `calls://`, `imports://`, ...) exit 2 naming the flag form.

| Target type | Options |
|-------------|---------|
| **Code and docs noun** (`ast`, `calls`, `imports`, `json`, `git`, ...) | Declared flags on the subcommand; the URI form takes the same flags |
| **File target** (nginx config, `.md`, `.py`) | CLI flags |
| **Hosting-ops scheme** (`cpanel://`, `ssl://`, `domain://`, `letsencrypt://`, `autossl://`, `mysql://`) | Unchanged: these schemes are outside the vocabulary and move to the separate `reveal-ops` package; their query strings and flags keep working there |

**Why:** one name per option across every transport. A `--stdin` line is a command line
(`reveal --stdin` reads `imports src --unused` as `reveal imports src --unused`), so options travel with each
line without a query string.

```bash
reveal ast src --where 'complexity>10' --kind function --sort=-lines --limit 10
printf 'imports src --unused\ncalls src --callers main\n' | reveal --stdin
```

### Current state for the hosting-ops schemes

| Flag | CLI form | URI query param | Status |
|------|---------|-----------------|--------|
| `--dns-verified` | `cpanel://U/ssl --dns-verified` | `cpanel://U/ssl?dns-verified` | ✅ Both work |
| `--check-live` | `cpanel://U/ssl --check-live` | `cpanel://U/ssl?check-live` | ✅ Both work |
| `--expiring-within N` | `ssl://host --expiring-within 30` | `ssl://host?expiring-within=30` | ✅ Both work |
| `--summary` | `ssl://nginx://... --summary` | `ssl://nginx://...?summary` | ✅ Both work |
| `--validate-nginx` | `ssl://host --validate-nginx` | stay as flag | cross-tool op, not a filter |
| `--diagnose` | `reveal /etc/nginx/foo.conf --diagnose` | stay as flag | file target, correct |

### For adapter authors

Declare each option as a `ParamSpec` with a `CliBinding` in the adapter's `PARAM_SPECS` and the resource in
`RESOURCE_SPEC`; the shared binder builds the subcommand's parser, validates values and reports an option the
answer did not read (exit 2). Do not add query-string keys or parse `query_string` by hand. Document examples in
`get_help()` as subcommand command lines (`reveal NOUN PATH --flags`), as the core adapters do.

---

## Future Enhancements

Planned improvements:

1. **Argument groups in --help** - Surface the existing flag taxonomy visually in `--help` output
2. **Flag applicability warnings** - Warn when an adapter-specific flag is applied to a non-matching target
3. **Element discovery hints** - Show available elements in overview

---

## Getting Help

```bash
# List all adapters
reveal help://adapters

# Adapter-specific help
reveal help://ssl
reveal help://domain
reveal help://ast

# Query syntax help
reveal help://tricks
```

---

## Related Guides

- [ADAPTER_AUTHORING_GUIDE.md](ADAPTER_AUTHORING_GUIDE.md) - Create custom adapters
- [REVEAL_ADAPTER_GUIDE.md](../adapters/REVEAL_ADAPTER_GUIDE.md) - Reference implementation
- [RECIPES.md](../guides/RECIPES.md) - Task-based workflows
- [QUICK_START.md](../QUICK_START.md) - Getting started

---

**For Contributors**: See [ADAPTER_AUTHORING_GUIDE.md](ADAPTER_AUTHORING_GUIDE.md) for implementation details.
