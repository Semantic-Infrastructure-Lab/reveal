---
title: Query Syntax Guide
description: Complete reference for unified query operators and result control
help_topic: query
help_description: "Unified query syntax reference (operators, result control)"
help_category: feature_guides
---

# Query Syntax Guide

Complete reference for the filter expressions (`--where 'FIELD OP VALUE'`) and result controls (`--sort`, `--limit`, `--offset`) that work the same way on every noun that filters rows. All operators use the same underlying comparison logic (`compare_values()` in `reveal/utils/query_eval.py`), ensuring consistent behavior across nouns.

Options are flags: `reveal NOUN TARGET --where ... --sort ...`, and a resource URI takes the same flags (`reveal git://app.py@main --view history --limit 5`). The older query-string spelling (`reveal 'ast://src?complexity>10&sort=-lines'`) exits 2 naming its flag form since 1.0; the operators below are the same as flags.

---

## Quick Start

```bash
# Filter by field value
reveal json data.json --where 'age>25'

# Multiple filters (AND)
reveal markdown docs/ --where status=draft --where priority=high

# Sort and limit results
reveal git . --view history --where author=John --sort=-date --limit 10

# Range queries
reveal metrics src/ --where lines=100..500 --sort=-complexity

# Regex matching
reveal git . --where 'message~=bug.*fix'
```

---

## File Flags vs the `ast` Noun

**For simple within-file queries, use the file read's own flags; for filters, use `reveal ast`.**

### Ergonomic Flags for Common Operations

```bash
# Search by name pattern
reveal file.py --name connection
# Equivalent to: reveal ast file.py --where 'name~=connection'

# Filter by element type
reveal file.py --type function
# Equivalent to: reveal ast file.py --kind function

# Sort results
reveal file.py --sort complexity    # Ascending
reveal file.py --sort=-complexity   # Descending
# Equivalent to: reveal ast file.py --sort complexity (or --sort=-complexity)

# Combine flags
reveal file.py --name test --type function --sort=-line_count
# Equivalent to: reveal ast file.py --where 'name~=test' --kind function --sort=-line_count
```

### When to Use File Flags

**Use the file read's flags for** (80% of queries):
- ✅ Searching within a single file
- ✅ Simple name pattern matching
- ✅ Basic type filtering
- ✅ Sorting results
- ✅ Quick grep-like workflows
- ✅ File target options (`--links` on markdown, `--diagnose` on nginx files)

**Use a noun (`reveal ast`, `reveal git`, ...) with `--where` for** (20% of queries):
- ✅ Multiple conditions: `--where 'complexity>10' --where 'lines>50'`
- ✅ Range queries: `--where lines=10..50`
- ✅ Either of two kinds: `--kind 'function|method'`
- ✅ Directory-wide queries: `reveal ast ./src --where 'name=*test*'`
- ✅ A noun's own controls: `reveal git . --where author=John --since 2024-01-01`
- ✅ Batch/pipeline workflows: each `--stdin` line is a whole request, flags included (`ast src --where 'complexity>10'`)

> **Architectural note**: options are flags on every noun: `reveal NOUN TARGET --option value`. A URI names a resource (`git://app.py@main`, `claude://session/NAME`, `json://data.json/users`) and takes the same flags, with the same answer and exit code. A query string (`?option=value`) is a retired spelling: it exits 2 naming the flag form. The hosting-ops adapters (`cpanel://`, `ssl://`, `domain://`, ...) are outside this rule: they are moving to a separate package and keep their query options.

### Comparison Table

| Task | File flag | `ast` noun |
|------|-----------|------------|
| Find by name | `reveal file.py --name pattern` | `reveal ast file.py --where 'name~=pattern'` |
| Filter type | `reveal file.py --type function` | `reveal ast file.py --kind function` |
| Sort | `reveal file.py --sort complexity` | `reveal ast file.py --sort complexity` |
| Complex filter | ❌ (not supported) | `reveal ast src/ --where 'complexity>10' --where 'lines>50' --kind function --sort=-complexity` |

### Progressive Escalation

Start simple (file flags), escalate to the `ast` noun when needed:

```bash
# Step 1: Simple search
reveal file.py --name authenticate

# Step 2: Add type filter
reveal file.py --name authenticate --type function

# Step 3: Add sorting
reveal file.py --name authenticate --type function --sort=-complexity

# Step 4: Need complex conditions? Use the ast noun
# Note: --name PATTERN becomes --where 'name~=PATTERN' (a filter on the name field)
reveal ast file.py --where 'name~=authenticate' --where 'complexity>10' --where 'lines>50' --kind function --sort=-complexity
```

---

## Nouns with Field Filters

These 5 nouns take the filter expressions and result controls below:

| Noun | Filter fields | Example |
|------|---------------|---------|
| **json** | Any JSON field | `reveal json data.json --where 'age>25' --where role=admin` |
| **markdown** | Frontmatter fields | `reveal markdown docs/ --where status=draft --where 'tags~=python'` |
| **metrics** | File metrics | `reveal metrics src/ --where 'complexity>10' --where 'lines<100'` |
| **ast** | Code elements | `reveal ast src/ --kind function --where 'lines>50'` |
| **git** | Commit metadata | `reveal git . --where author=John --where 'message~=fix'` |

---

## Universal Operators

All 5 nouns support these operators in `--where` through the unified `compare_values()` function:

### Comparison Operators

| Operator | Description | Example | Matches |
|----------|-------------|---------|---------|
| `=` or `==` | Exact match (ignores case; case-sensitive on ast) | `status=active` | "active", "Active", "ACTIVE" (json) |
| `=` with `*` | Wildcard: the whole value, `*` standing for any run of characters | `name=test_*` | "test_a", not "my_test_a" |
| `!=` | Not equal | `status!=draft` | Anything except "draft" |
| `>` | Greater than | `lines>50` | 51, 100, 200... |
| `<` | Less than | `complexity<10` | 1, 5, 9... |
| `>=` | Greater or equal | `priority>=5` | 5, 6, 10... |
| `<=` | Less or equal | `functions<=20` | 1, 10, 20 |
| `~=` | Regex match (ignores case; case-sensitive on ast) | `message~=bug.*fix` | "Bug fix", "fixed bug fix" |
| `!~` | Regex does not match | `email!~@company.com` | any email not at company.com |
| `..` | Range (inclusive; either end may be left open) | `lines=50..200` | 50, 100, 200 |
| `FIELD` alone | The field is present and not empty | `owner` | any value, `0` and `false` included |
| `!FIELD` | The field is missing or empty | `!owner` | no such field, null, `""`, `[]`, `{}` |

`~=` and `!~` ignore case on json, markdown, git and metrics, and are case-sensitive on
ast (code is case-sensitive; start the pattern with `(?i)` there to ignore case). The negated regex is `!~`; `!~=` is
no operator and exits 2 naming it.

`FIELD` and `!FIELD` split the rows between them on every noun.

### Type Coercion

A value is the text you typed; the field's own value decides how it is read.

**Numeric comparison**:
- On a number field, `n=5` and `n=5.0` both match 5
- `>`, `<` and a range read text that is a number as one: `"50"` meets `s>25`
- Whole numbers compare exactly at any size, so an id such as `9007199254740993` matches only itself
- A bound that is neither a number nor a date (`age>m`, `age>nan`) exits 2: nothing could meet it

**String comparison**:
- Text is equal to the text you typed and to nothing else: `zip=123` does not match `"00123"`, nor `version=1.1` the
  text `"1.10"`
- `=` ignores case, except on ast
- git: `author=John` matches "john", "John", "JOHN" (the whole author name)

**Dates**: see [Dates](#dates).

**Booleans** (a field whose value is `true` or `false`):
- `true`, `yes` and `1` match true; `false`, `no` and `0` match false, in any case
- ast declares five true/false fields: `has_annotations`, `method`, `is_abstract`, `is_test_callback` and `trait_impl`. They take
  these words and `null`; any other value under `=` or `!=`, a range included, exits 2 (`has_annotations!=maybe`)
- On a text field the same words are ordinary text: `answer=yes` matches "yes", not "true"

---

## Result Control

Control how results are sorted and paginated:

| Flag | Description | Example |
|------|-------------|---------|
| `--sort FIELD` | Sort ascending | `--sort lines` |
| `--sort=-FIELD` | Sort descending | `--sort=-complexity` |
| `--limit N` | Limit to N results (`0` = no cap) | `--limit 20` |
| `--offset M` | Skip first M results | `--offset 10` (pagination) |

`null` and missing values sort last in both directions on `json`, `ast`, `markdown`,
`metrics` and `git`, in their source order, so `--sort=-age` lists the largest ages first and
the people with no age at the end. A missing value is not sorted as a zero.

On `json` and `markdown` a field may hold numbers in some rows and text in others. The numbers sort
first and the text after them, in both directions, and a `sort_mixed` warning says that the field
mixes kinds. Text that is a number (`"9"`) counts as one beside numbers. A field that holds only
objects has no order: the rows stay as they are, and the warning is `sort_failed`.

### Examples

```bash
# Top 10 most complex functions
reveal ast src/ --kind function --sort=-complexity --limit 10

# Files 50-100 lines, by complexity
reveal metrics src/ --where lines=50..100 --sort=-complexity

# Recent commits by John, newest first
reveal git . --where author=John --sort=-date --limit 20

# Paginated results (page 2, 10 items per page)
reveal json data.json --where status=active --sort name --limit 10 --offset 10
```

---

## Adapter-by-Adapter Examples

### json - JSON Data Filtering

**Numeric filters**:
```bash
reveal json data.json --where 'age>25'       # Age over 25
reveal json data.json --where 'count>=100'   # Count 100+
reveal json data.json --where score=80..95   # Score range
```

**String filters**:
```bash
reveal json data.json --where status=active     # Exact match
reveal json data.json --where 'status!=draft'   # Not draft
reveal json data.json --where 'name~=john'      # Name contains "john" (any case)
```

**Combined filters**:
```bash
reveal json data.json --where role=admin --where 'age>30' --where status=active
```

**Sorting**:
```bash
reveal json data.json --where status=active --sort name
reveal json data.json --where role=admin --sort=-age --limit 10
```

---

### markdown - Frontmatter Queries

**Status filtering**:
```bash
reveal markdown docs/ --where status=draft         # Draft documents
reveal markdown docs/ --where 'status!=archived'   # Not archived
```

**Tag filtering**:
```bash
reveal markdown docs/ --where 'tags~=python'                        # Tagged "python" (any case)
reveal markdown docs/ --where 'tags~=api' --where status=complete   # Tagged "api" and complete
```

**Date filtering**:
```bash
reveal markdown docs/ --where created=2026-01-01..2026-12-31   # Created in 2026
reveal markdown docs/ --where updated=2026-01-01..2026-02-28   # January-February 2026
```

A front matter date, quoted or not, compares by period as a commit date does: `created=2026-02` is any day in February,
and `created>2026-02` starts in March. See [Dates](#dates).

**Priority and sorting**:
```bash
reveal markdown docs/ --where 'priority>=5' --sort=-priority --limit 10   # Highest first
```

markdown filters and sorts on any frontmatter key, shown in the results or not, and sorts on the fields of a result
too (`path`, `modified`, `mtime`, ...). A field that no listed file has leaves them unsorted with a warning.

**Body text search** (markdown-specific):
```bash
reveal markdown docs/ --match nginx                                # Body mentions "nginx"
reveal markdown docs/ --match nginx --match ssl                    # Body mentions both (AND)
reveal markdown docs/ --where type=guide --match nginx --limit 5   # Combine with frontmatter + limit
```

**Field existence**:
```bash
reveal markdown docs/ --where '!published'                # No published date, or an empty one
reveal markdown docs/ --where published                   # Has one
```

---

### metrics - File Metrics Filtering

**Complexity filtering**:
```bash
reveal metrics src/ --where 'complexity>10'    # Complex files
reveal metrics src/ --where complexity=5..15   # Medium complexity
```

A metrics range (`--where field=a..b`) is inclusive and returns the same files as
`--where 'field>=a' --where 'field<=b'`.

**Size filtering**:
```bash
reveal metrics src/ --where 'lines>500'      # Large files
reveal metrics src/ --where 'lines<50'       # Small files
reveal metrics src/ --where lines=100..500   # Medium files
```

**Quality filtering**:
```bash
reveal metrics src/ --where 'quality<50'     # Low quality
reveal metrics src/ --where 'functions>20'   # Many functions
```

**Hotspot analysis**:
```bash
# 20 most complex files
reveal metrics src/ --sort=-complexity --limit 20

# Large, complex files (refactoring candidates)
reveal metrics src/ --where 'lines>200' --where 'complexity>10' --sort=-complexity

# Small but complex (needs splitting)
reveal metrics src/ --where 'lines<100' --where 'complexity>15'
```

---

### ast - Code Element Filtering

**Type filtering** (AST-specific `in` operator):
```bash
reveal ast src/ --kind function   # Functions only
reveal ast src/ --kind class      # Classes only
```

**Complexity filtering**:
```bash
reveal ast src/ --where 'complexity>10'   # Complex elements
reveal ast src/ --where 'complexity<=5'   # Simple elements
```

**Size filtering**:
```bash
reveal ast src/ --where 'lines>50'     # Long functions
reveal ast src/ --where lines=20..50   # Medium functions
```

**Name filtering**:
```bash
reveal ast src/ --where 'name=test_*'   # Test functions (wildcard)
reveal ast src/ --where 'name~=^get_'   # Getters (regex)
```

**Presence** (`FIELD`, `!FIELD`):
```bash
reveal ast src/ --kind function --where '!return_type'   # No return annotation
reveal ast src/ --where decorator                        # Decorated elements
```

**Quality queries**:
```bash
# Top 10 most complex functions
reveal ast src/ --kind function --sort=-complexity --limit 10

# Long but simple functions (candidates for refactoring)
reveal ast src/ --where 'lines>100' --where 'complexity<5'

# Small, complex functions (needs simplification)
reveal ast src/ --where 'lines<30' --where 'complexity>10'
```

---

### git - Commit Filtering

**Author filtering**:
```bash
reveal git . --where author=John             # Exact full-name match (use author~= for part of a name)
reveal git . --where 'author~=john'          # Contains "john" (any case)
reveal git . --where 'email~=@example.com'   # Company emails
```

**Message filtering**:
```bash
reveal git . --where 'message~=bug'         # Bug fixes
reveal git . --where 'message~=^feat:'      # Features (conventional commits)
reveal git . --where 'message~=(fix|bug)'   # Fixes or bugs
```

**Combined filters**:
```bash
# John's bug fixes
reveal git . --where author=John --where 'message~=bug'

# Recent work by email domain
reveal git . --where 'email~=@company.com' --sort=-date --limit 20

# Features by specific author
reveal git . --where 'author~=jane' --where 'message~=^feat:' --sort=-date
```

**Hash filtering**:
```bash
reveal git . --where hash=a1b2c3                        # Commit by prefix
```

**Date filtering**:
```bash
reveal git . --where 'date>2026-02-01'               # After 1 Feb (1 Feb itself excluded)
reveal git . --where 'date>=2026-02-01'              # From 1 Feb on (1 Feb included)
reveal git . --since 2026-01-01 --until 2026-01-31   # All of January
reveal git . --where date=2026-02-06                 # Any commit on 6 Feb
reveal git . --where 'date>2026-10-27T22:00:00Z'     # After 22:00 UTC (zone converted)
```

A year, month or day bound names the whole period: `date=P` is any time in P, `date!=P` any time
outside it, `date>P` is after the end of P, `date<P` before its start, and `date>=P`, `date<=P`
and a range `date=P1..P2` include all of P, so `date>2026-01` starts in February,
`until=2026-01` includes January and `date<=2025` includes all of 2025. A full timestamp bound
(`date>2026-02-01 12:00:00`, or `2026-02-01T12:00:00`) compares the timestamp. Commit dates are
written in the local time of the machine running reveal with its UTC offset (`2026-02-01 04:00:00 -0800`),
and a bound compares the clock part; a bound with a zone
(`Z`, `+02:00`) is converted to that local time first, and `+` is written as itself.

A filter on a field no commit has (`reveal git . --where 'authr~=Scott'`) is an invalid request: exit 2,
naming the supported controls and the commit fields (`hash`, `author`, `email`, `date`, `timestamp`, `message` and
`content`), as on metrics. Git and Metrics have a fixed field list. On json, markdown and ast the fields come from
the data, so the answer carries an `unknown_filter_field` warning instead (exit 0), under every operator: `zzz!=1`, `zzz!~x`,
`!zzz` and `zzz=null` list every row, and the warning is what tells a misspelled field from a missing one. It is given when
nothing that was scanned has the field; a key that holds null is a field.

On ast a misspelled `kind` is named the same way (`unknown_type_value`, exit 0, every operator): `kind=functoin` lists nothing
and `kind!=functoin` lists everything. The kinds differ by language, so the warning lists the ones the scan found.
Its singular and its plural name the same kind (`kind=enum`, `kind=enums`).

**File history**:
```bash
reveal git app.py --view history --where author=John --sort=-date --limit 10
```

---

## Operator Behavior Details

### Equality (`=` or `==`)

**String comparison**:
- Ignores case, except on ast
- Exact match: `author=John` matches "John", "john", "JOHN"

**Numeric comparison**:
- `priority=5` matches the number `5` and the text `"5"`, not the text `"5.0"`

**Wildcard** (`*`):
- `*` is any run of characters, none and line ends included. Every other character is itself: `?` and `[` are not wildcards
- The pattern is the whole value: `name=an*` starts with "an", `name=*an` ends with it, `name=*an*` contains it
- `!=` negates it: `name!=test_*` lists every row whose name does not start with "test_"
- A number, a bool or a date is read as its text: `lines=1*`, `date=2026-0*`

**List fields**:
- Matches if ANY element equals value
- `tags=python` matches `["python", "code"]`

---

### Inequality (`!=`)

**String comparison**:
- `status!=draft` matches anything except "draft"
- Ignores case, except on ast

**Numeric comparison**:
- `age!=25` matches 24, 26, but not 25 or "25"

**List fields**:
- Matches if NO element equals the value: `tags!=python` leaves out `["python", "code"]` and keeps `[]`
- `!~` works the same way: no element matches the pattern

**Null and missing fields** (every noun):
- `!=` and `!~` are the exact negation of `=` and `~=`, so they also list the rows whose field is null or absent:
  `status!=archived` lists a document that has no `status`, or no front matter at all
- `F=null` lists the rows whose `F` is null or absent, a number or date field included; `F!=null` lists the others. A
  commit has every field, so `date=null` lists none and `date!=null` all. `null` has no order: `date>null` and `date=null..2026`
  exit 2
- On ast this reaches elements that lack the field: `complexity!=1` also lists imports and classes, which have no
  complexity; add `--kind function` for functions only

**Alternatives** (ast only): `kind=class|function` and `name=main,init` match any of the values, and `!=` leaves out all of
them. On every other noun `|` and `,` are ordinary characters of the value. Every ast field takes alternatives, separated by
`|`, or by `,` where the value has no `|`. A separator inside closed brackets belongs to the value, so
`return_type=Dict[str, int]` is one type and `return_type=Dict[str, int]|bool` is two. On `return_type` and `param_type` a bar
with a space on each side belongs to the type too: `return_type=str | None` lists the functions that return exactly that, and
`return_type=str|None` those that return `str` or `None` (or the type written `str|None`).

---

### Numeric Comparisons (`>`, `<`, `>=`, `<=`)

**Number comparison**:
- The bound is read as a number, and so is a text value that is one (`"60"` meets `lines>50`)
- `lines>50` matches 51, 100, 200

**No text order**: `>`, `<`, `>=`, `<=` compare numbers and dates. A field value that is neither matches nothing, and a
bound that is neither (`name>m`) exits 2 on every noun. Use a range (`name=m..`) for text order. A `true` or `false` value has
no order.

---

### Dates

A date is a YAML date in front matter, a commit's `date`, or text that is wholly a date or a time (`2026-02-01`,
`2026-02-01T12:00:00Z`). A bound is `today`, a period (`2026`, `2026-02`, `2026-02-01`) or a time.

- A period bound means the whole period, `P`: `F=P` is any time in it, `F>P` after its end, `F<P` before its start; `F>=P`,
  `F<=P` and a range include all of it
- A time bound compares the time. When the value and the bound both have a zone (`Z`, `+02:00`), they compare as instants;
  otherwise, and for every period bound, the clock is read as it is written: `2026-02-01T23:30:00+02:00` is in `2026-02-01`
- A time written to the minute starts at its first second, on every noun: `date=2026-02-01 12:00` is 12:00:00, not 12:00:30
- A value without a time orders as its start, and a month (`2026-02`) as its first day
- git writes commit dates in the local time of the machine, so a git bound with a zone is converted to that time first
- `date` on git takes only a date, `today`, a range of them or a wildcard; any other value exits 2

---

### Regex Match (`~=`)

**Pattern matching**:
- Uses Python `re` module (a search, not a full match)
- Ignores case except on ast (prefix `(?i)` there to ignore case)
- `message~=bug.*fix` matches "Bug fix for login"

**Common patterns**:
```bash
~=^test_          # Starts with "test_"
~=.*util.*        # Contains "util"
~=login$          # Ends with "login"
~=(foo|bar)       # Matches "foo" or "bar"
~=\d{4}-\d{2}     # Date pattern YYYY-MM
```

**Error handling**:
- A pattern that is not a valid regex, or is longer than 200 characters, exits 2 naming the error

---

### Range (`..`)

**Numeric ranges**:
- Inclusive on both ends
- `lines=50..200` matches 50, 150, 200

**Date ranges**: whole periods, both included: `created=2026-01..2026-02` is January and February.

**Text ranges**:
- Text order, ignoring case except on ast
- `name=a..n` matches "alice", "bob", "mike" (`a..m` would drop "mike", since "mike" > "m")
- When every end given is a number, only numbers and text that is one are compared: `priority=5..` lists what
  `priority>=5` lists, not "high", and `version=1.0..2.0` does not list the text "1.10.2"

**Open ranges**: leave out either end: `lines=100..`, `created=..2025`, `name=n..`.

**Syntax**:
- Use with `=` operator: `field=min..max`; `!=` lists what is outside the range
- Example: `age=25..35`, `lines=100..500`
- A value that starts with `../` or holds `...` is text, not a range: `path=../lib`, `title=wait...`
- Any other text that holds `..` still equals itself: `path=a/../b` finds that path, beside what lies in the range

---

## Multiple Filters (AND Logic)

Repeat `--where` - every filter must match:

```bash
# JSON: Admin users over 30
reveal json data.json --where role=admin --where 'age>30'

# Markdown: High-priority Python docs
reveal markdown docs/ --where 'tags~=python' --where 'priority>=5' --where status=draft

# Metrics: Large, complex files
reveal metrics src/ --where 'lines>200' --where 'complexity>10'

# Git: John's bug fixes this year
reveal git . --where author=John --where 'message~=bug' --where 'date>2026-01-01'

# AST: Long, complex functions
reveal ast src/ --where 'lines>100' --where 'complexity>15' --kind function
```

**Behavior**:
- Filters are ANDed together
- Each filter narrows results
- One `--where` is one condition, and its value is the text as typed: `--where 'age>25&status=active'` is not two
  conditions, and exits 2 because `25&status=active` is no number
- A field may repeat and every condition applies: `reveal ast src/ --kind function --where 'kind!=method'`,
  `reveal json data.json --where 'age>30' --where 'age<40'`
- No general OR operator: ast's `--kind` accepts `'function|method'`; elsewhere use a regex `~=(foo|bar)`

---

## Advanced Patterns

### Progressive Filtering

Start broad, narrow down:

```bash
# 1. See all files
reveal metrics src/

# 2. Filter to large files
reveal metrics src/ --where 'lines>100'

# 3. Add complexity filter
reveal metrics src/ --where 'lines>100' --where 'complexity>10'

# 4. Sort and limit
reveal metrics src/ --where 'lines>100' --where 'complexity>10' --sort=-complexity --limit 10
```

---

### Top-N Queries

Find worst/best items:

```bash
# Top 10 most complex functions
reveal ast src/ --kind function --sort=-complexity --limit 10

# 20 largest files
reveal metrics src/ --sort=-lines --limit 20

# Most active committers (recent)
reveal git . --view history --limit 50 --format json | jq '.history | group_by(.author) | map({author: .[0].author, count: length}) | sort_by(-.count)'

# Worst quality files
reveal metrics src/ --sort quality --limit 10
```

---

### Range + Sort Queries

Filter by range, sort within range:

```bash
# Medium-sized files by complexity
reveal metrics src/ --where lines=100..500 --sort=-complexity

# Functions 20-50 lines, most complex first
reveal ast src/ --where lines=20..50 --sort=-complexity

# Commits from January, newest first
reveal git . --where date=2026-01 --sort=-date
```

---

### Pagination

Paginate large result sets:

```bash
# Page 1 (first 10)
reveal json data.json --where status=active --sort name --limit 10

# Page 2 (next 10)
reveal json data.json --where status=active --sort name --limit 10 --offset 10

# Page 3 (next 10)
reveal json data.json --where status=active --sort name --limit 10 --offset 20
```

---

### Regex OR Queries

Use regex for OR logic:

```bash
# Bug fixes or features
reveal git . --where 'message~=(bug|feat)'

# Python or JavaScript files
reveal metrics src/ --where 'file~=\.(py|js)$'

# Test or spec files
reveal ast src/ --where 'name~=(test_|spec_)'

# Admin or moderator roles
reveal json users.json --where 'role~=(admin|moderator)'
```

---

## What Differs Between Nouns

An operator means the same on every noun. One thing is set per noun, case: ast compares text with its case, because
names in code are case-sensitive; json, markdown, metrics and git ignore it, for every operator that reads text.

---

## Common Patterns

### Code Quality Analysis

```bash
# Refactoring candidates (large + complex)
reveal metrics src/ --where 'lines>200' --where 'complexity>10' --sort=-complexity

# Technical debt hotspots
reveal metrics src/ --where 'quality<50' --sort quality --limit 20

# Overly complex small functions
reveal ast src/ --where 'lines<50' --where 'complexity>10' --kind function

# Long functions needing splitting
reveal ast src/ --where 'lines>100' --kind function --sort=-lines
```

---

### Documentation Management

```bash
# Unfinished high-priority docs
reveal markdown docs/ --where status=draft --where 'priority>=5'

# Stale documentation
reveal markdown docs/ --where 'updated<2025-01-01'

# Python API documentation
reveal markdown docs/ --where 'tags~=python' --where 'tags~=api' --where status=complete

# Missing publication dates
reveal markdown docs/ --where '!published' --where status=complete
```

---

### Git Analysis

```bash
# Bug fix commits this month
reveal git . --where 'message~=bug' --where 'date>2026-02-01' --sort=-date

# Feature commits by author
reveal git . --where 'message~=^feat:' --where author=John --sort=-date

# Commits from external contributors
reveal git . --view history --where 'email!~@company.com' --sort=-date

# Recent work by file
reveal git app.py --view history --sort=-date --limit 10
```

---

### Data Analysis

```bash
# Active admin users
reveal json users.json --where role=admin --where status=active --sort last_login

# High-value customers
reveal json customers.json --where 'lifetime_value>10000' --sort=-lifetime_value

# Recent orders over $100
reveal json orders.json --where 'total>100' --where 'date>2026-01-01' --sort=-date

# Age demographics
reveal json users.json --where age=25..35 --where status=active
```

---

## Best Practices

### 1. Use Quotes

Quote a filter whose value holds a shell character (`>`, `<`, `|`, `&`, `*`, `$`, `!`, `(`):

```bash
reveal json data.json --where 'age>25'   # ✅ Correct: the quotes keep > in the value
reveal json data.json --where age>25     # ❌ Unquoted, the shell reads >25 as a redirect to a file named 25
```

---

### 2. Start Broad, Then Filter

```bash
# 1. See structure
reveal metrics src/

# 2. Filter
reveal metrics src/ --where 'complexity>10'

# 3. Sort and limit
reveal metrics src/ --where 'complexity>10' --sort=-complexity --limit 10
```

---

### 3. Combine Complementary Filters

```bash
# Good: Specific, actionable query
reveal metrics src/ --where 'lines>200' --where 'complexity>10' --sort=-complexity --limit 20

# Less useful: Too broad
reveal metrics src/ --where 'lines>100'
```

---

### 4. Use Result Control

Always sort and limit large result sets:

```bash
# Good: Top 10 results
reveal json data.json --where status=active --sort name --limit 10

# Overwhelming: All results
reveal json data.json --where status=active
```

---

### 5. Test Incrementally

Build complex queries step by step:

```bash
# Step 1: Basic filter
reveal git . --where author=John

# Step 2: Add message filter
reveal git . --where author=John --where 'message~=bug'

# Step 3: Sort and limit
reveal git . --where author=John --where 'message~=bug' --sort=-date --limit 10
```

---

## See Also

- [Query Parameter Reference](QUERY_PARAMETER_REFERENCE.md) - Each noun's own options
- [Adapter Authoring Guide](../development/ADAPTER_AUTHORING_GUIDE.md) - Add query support to custom adapters
- [Agent Help](../AGENT_HELP.md) - AI agent integration guide
- [Output Contract](../development/OUTPUT_CONTRACT.md) - Adapter output specification

---

## Implementation Details

**Phase 3 Completion** (2026-02-08):
- Unified query parser in `reveal/utils/query_parser.py`, operators in `reveal/utils/query_eval.py`, sort/limit/offset in `reveal/utils/query_control.py` (`reveal/utils/query.py` re-exports all three)
- Single `compare_values()` function powers all operators
- 299 lines of duplicate code eliminated
- All 5 adapters migrated: json, markdown, stats, ast, git
- Backward compatible with existing queries
- Result control (sort/limit/offset) standardized

**Key Functions**:
- `parse_query_filters()` - Parse query string into filter objects
- `compare_values()` - Universal comparison logic
- `parse_result_control()` - Parse sort/limit/offset
- `apply_result_control()` - Apply sorting and pagination
