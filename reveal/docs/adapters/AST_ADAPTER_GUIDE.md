---
title: AST Adapter Guide
category: guide
---
# AST Adapter Guide

**Status**: 🟢 Stable - Production Ready
**Command**: `reveal ast PATH`

```bash
reveal ast src/ --kind function --where 'complexity>10' --sort=-complexity --limit 10
reveal ast src/ --where 'complexity>10' --kind function --sort=-complexity --limit 10
```

Repeat `--where` to AND expressions, including two bounds on the same field. `--kind` names the element
type (`kind` is also the where field; `type` is its legacy word, noted). `--view` selects `dict-heatmap` or
`dict-schemas`; `--reveal-type NAME` gives one variable's type evidence. Those three Python-evidence answers
read no row control: `--where`, `--kind`, `--sort`, `--limit`, `--offset` or `--builtins` beside them exits 2.
The legacy `show=` is noted as `--view`; `show=calls`/`--view calls` is retired to the Calls noun, the home
for call-graph questions. Mixing two spellings of one control is rejected, and an option given with no value
(a bare `limit` in a URI's query string) exits 2.

`--limit 0` (or `--all`) is no cap: every result, past the 200-result automatic cap; negative
limit/offset values reject before analysis. Typed API keyword controls now apply
after validated URI controls, including zero and false; unsupported keywords reject.
A filename given as a path keeps a literal `?` or `%`; in a URI, reveal first tries the
text as an existing path before decoding it.

---

## Table of Contents

- [Quick Start](#quick-start)
- [Overview](#overview)
- [Features](#features)
- [Query Parameters](#query-parameters)
- [Operators](#operators)
- [Output Formats](#output-formats)
- [Common Workflows](#common-workflows)
- [Result Control](#result-control)
- [Performance](#performance)
- [Limitations](#limitations)
- [Error Messages](#error-messages)
- [Tips & Best Practices](#tips--best-practices)
- [Integration with Other Tools](#integration-with-other-tools)
- [Related Documentation](#related-documentation)
- [Version History](#version-history)

---

## Quick Start

The AST adapter lets you query code as a database - find functions, classes, and methods by their properties like complexity, size, name patterns, and decorators.

**Common examples:**

```bash
# 1. Find all code structure in a directory
reveal ast ./src

# 2. Find functions with more than 50 lines (refactor candidates)
reveal ast ./src --where 'lines>50'

# 3. Find complex functions (industry threshold: >10 needs refactoring)
reveal ast ./src --where 'complexity>10'

# 4. Find functions by name pattern
reveal ast ./src --where 'name=*authenticate*'

# 5. Find all @property decorated methods
reveal ast . --where decorator=property

# 6. Combine filters: complex AND long functions
reveal ast ./src --where 'complexity>10' --where 'lines>50'

# 7. Top 10 most complex functions (NEW: sort + limit)
reveal ast ./src --where 'complexity>5' --sort=-complexity --limit 10

# 8. Get JSON output for scripting
reveal ast ./src --where 'complexity>10' --format=json
```

**Note**: Quote `--where` expressions containing `>` or `<` to prevent shell redirection.

The `ast://` URI was removed: `reveal ast PATH` takes the path as typed, and an `ast://` request exits 2
naming the `reveal ast` command that replaces it.

---

## Overview

### What is the AST Adapter?

`reveal ast` provides **semantic code search** - it parses source code into an Abstract Syntax Tree (AST) and lets you query code elements by their structural properties, not just text matching.

**Why use `reveal ast` instead of grep?**

| Task | grep | reveal ast |
|------|------|--------|
| Find function by name | ❌ Matches comments, strings | ✅ Only actual functions |
| Find complex code | ❌ Can't measure complexity | ✅ McCabe complexity built-in |
| Find long functions | ❌ Manual counting | ✅ `lines>50` filter |
| Find decorated functions | ❌ Text matching only | ✅ `decorator=property` filter |
| Structured output | ❌ Plain text | ✅ JSON with metadata |

**Key capabilities:**

- 🔍 **Query by properties**: Find functions by complexity, size, type, decorators
- 🎯 **Pattern matching**: The `*` wildcard and regex (`~=`) for name searches
- 📊 **Complexity analysis**: McCabe cyclomatic complexity calculation
- 🔗 **Multi-language**: Supports every language `reveal help://languages` lists
- 📈 **Result control**: Sort, limit, offset for efficient queries
- 🤖 **AI-friendly**: JSON schema for agent integration

---

## Features

### 1. **AST Structure Queries**

Extract complete code structure from files or directories:

```bash
# All functions, classes, methods in a file
reveal ast app.py

# All code in a directory (recursive)
reveal ast ./src
```

**Output includes:**
- Function/class/method names, plus import rows (and structs, interfaces and the like where the language has them)
- Line numbers
- Line counts
- Complexity metrics
- Decorator lists
- Type information

### 2. **Complexity Filtering**

Find code that needs refactoring using McCabe cyclomatic complexity:

```bash
# Industry threshold: >10 needs attention
reveal ast ./src --where 'complexity>10'

# Danger zone: >20 is high risk
reveal ast ./src --where 'complexity>20'

# Prime refactoring targets: complex AND long
reveal ast ./src --where 'complexity>15' --where 'lines>100'
```

**Complexity thresholds:**
- **1-5**: Simple, easy to test
- **6-10**: Moderate complexity
- **11-20**: Needs refactoring
- **21+**: High risk, difficult to maintain

### 3. **Size Filtering**

Find oversized functions that violate single-responsibility principle:

```bash
# Functions with >50 lines
reveal ast ./src --where 'lines>50'

# Functions with >100 lines (likely doing too much)
reveal ast ./src --where 'lines>100'

# Range queries: functions between 50-200 lines
reveal ast ./src --where lines=50..200

# Simple but long (splitting candidates)
reveal ast ./src --where 'complexity<5' --where 'lines>50'
```

### 4. **Name Pattern Matching**

Find code elements by name using wildcards or regex:

```bash
# Wildcard matching: the whole name, * is any run of characters
reveal ast ./src --where 'name=test_*'           # Starts with test_
reveal ast ./src --where 'name=*helper*'         # Contains "helper"

# Regex matching (NEW: ~= operator)
reveal ast ./src --where 'name~=^test_'          # Regex: starts with test_
reveal ast ./src --where 'name~=.*Manager$'      # Regex: ends with Manager
reveal ast ./src --where 'name~=^get_.$'         # Regex: get_ + one character
```

### 5. **Type Filtering**

Filter by code element type:

```bash
# Functions, methods included (not classes)
reveal ast ./src --kind function

# Only methods (functions that belong to a class, struct or impl)
reveal ast ./src --kind method

# Only classes
reveal ast ./src --kind class

# Multiple types (OR logic)
reveal ast ./src --kind 'class|function'
reveal ast ./src --kind class,function   # Comma also works

# Everything except functions (NEW: != operator)
reveal ast ./src --where 'kind!=function'
```

**Valid types:**
- `function` - Every function, methods included (a method is reported with `category: "functions"`)
- `method` - Functions whose nearest enclosing definition is a type: a class, struct, impl, trait, interface or object, and a Go receiver method. A function in a Rust `mod` or a namespace, and a function nested in a method's body, still carry an `owner` (the container `--outline` nests them under) but are marked `method: false` and are not methods
- `class` - Class definitions
- `struct`, `interface`, `module`, `namespace` - Where the language has them
- `trait` - What the language calls a trait: PHP's, and Rust's and Scala's, which are `interface` too (their rows have `category: "interfaces"`)
- `import` - Import statements
- `test` - Test blocks (languages whose analyzer reports them)
- Any other category an analyzer reports (`enum`, `union`, `type`, `property`, `variable`, `section`, ...) - By its singular or its
  plural, in any case: `--kind enum` and `--kind enums` list the same rows. The `category` of each row is the plural

### 6. **Decorator Filtering**

Find functions/classes by their decorators:

```bash
# Find all @property methods
reveal ast . --where decorator=property

# Find all cached functions (wildcard matching)
reveal ast . --where 'decorator=*cache*'
# Matches: @lru_cache, @cached_property, @cache, etc.

# Find static methods
reveal ast . --where decorator=staticmethod

# Find abstract methods
reveal ast . --where decorator=abstractmethod

# Find complex properties (code smell - properties should be simple)
reveal ast . --where decorator=property --where 'lines>10'

# Exclude specific decorators
reveal ast . --where 'decorator!=property'

# Annotations and bracket attributes match by name the same way
reveal ast . --where decorator=Override      # Java/Kotlin @Override
reveal ast . --where decorator=HttpGet       # C# [HttpGet], [HttpGet("{id}"), Authorize]
reveal ast . --where decorator=Route         # PHP #[Route("/x")], C# [Route("api/x")]
reveal ast . --where decorator=derive        # Rust #[derive(Debug)]; *Debug* globs its arguments
reveal ast . --where decorator=nodiscard     # C++ [[nodiscard]]; GNU __attribute__((noinline)) by its name too
reveal ast . --where decorator=override      # Dart @override
```

### 7. **Combined Filters**

Stack multiple filters with AND logic:

```bash
# Complex AND long functions
reveal ast ./src --where 'complexity>10' --where 'lines>50'

# Long but simple (good splitting candidates)
reveal ast ./src --where 'complexity<5' --where 'lines>50'

# Complex properties (code smell)
reveal ast . --where decorator=property --where 'lines>10'

# Test functions that are too long
reveal ast ./tests --where 'name=test_*' --where 'lines>100'

# Entry points that are complex
reveal ast ./src --where 'name=main*' --where 'complexity>10'

# A key may repeat; every condition applies
reveal ast ./src --where 'kind!=method' --kind function   # functions that are not methods
reveal ast ./src --where 'lines>20' --where 'lines<50'            # same as lines=20..50 but exclusive
```

---

## Query Parameters

Declared controls (CLI flags use the same names):

| Parameter | Type | Description |
|-----------|------|-------------|
| `where` | repeated expression | AND constraints using the fields below |
| `kind` | string | Element kind, including `function`, `method`, `class` and `struct` |
| `view` | string | `dict-heatmap` or `dict-schemas` (Python only) |
| `builtins` | boolean | Include calls of a builtin itself (`len(x)`, `open(p)`) in each row's `calls`; a method that shares the name (`q.filter(1)`, `re.compile(p)`) is always listed |
| `reveal-type` | string | Python type evidence for a named variable |
| `sort` | string | Any field `where` takes, prefixed with `-` for descending |
| `limit` | integer | Page size; `0` = no cap (every result); omitted keeps the automatic 200-result cap |
| `offset` | integer | Rows to skip after sorting |

Expression fields for `where`:

| Field | Type | Description | Examples |
|-----------|------|-------------|----------|
| `lines` | integer | Number of lines in function/class | `lines>50`, `lines=10..100` |
| `complexity` | integer | McCabe cyclomatic complexity (>10 needs refactoring, >20 high risk) | `complexity>10`, `complexity<5` |
| `nesting_depth` | integer | How deep the code in a function nests, the number C905 checks. Its old name `depth` exits 2, in `--where` and in `--sort`. An Elixir, Haskell, SQL or Zig row has none: nesting is not measured there, so no comparison lists it and `nesting_depth=null` does | `nesting_depth>4` |
| `kind` | string | Element kind: `function` (methods included), `method` (functions that are members of a type), `class`, `struct`, `import`, `interface`, `module`, `namespace`, `test`. Supports OR with `\|` or `,` | `kind=function`, `kind=method`, `kind=class\|function` |
| `name` | string | Element name, with the `*` wildcard (any run of characters) or regex | `name=test_*`, `name~=^test_`, `name=AuthService.login` |
| `decorator` | string | Decorator, annotation or attribute name (bracket attributes match by name, qualified names by trailing segments), with wildcards or regex | `decorator=property`, `decorator=HttpGet`, `decorator=*cache*` |
| `calls` | string | Retired (exits 2): use `reveal calls '<path>' --callers NAME`, or `--grep 'PATTERN'` for a pattern | `calls=validate_item` |
| `callee_of` | string | Retired (exits 2, in `--sort` too): use `reveal calls '<path>' --callees NAME` | `callee_of=main` |
| `callers` | integer | Number of inbound callers in the same file (length of `called_by`). For project-wide counts use `reveal calls '<path>' --callers NAME`. High values find high-coupling functions | `callers>5`, `callers>3&complexity>10`, `callers==0` |
| `param_type` | string | Find functions where any parameter has a given type annotation (parses the signature string; glob supported; bare type name matches generics too; written as in the source) | `param_type=dict`, `param_type=Dict*`, `param_type=Dict[str, int]` |
| `return_type` | string | Find functions with a given return type annotation (parses the `-> TYPE` suffix; glob supported; written as in the source) | `return_type=bool`, `return_type=List*`, `return_type=Dict[str, int]` |
| `has_annotations` | boolean | Filter by presence of type annotations — `has_annotations=false` finds fully unannotated functions | `has_annotations=false`, `has_annotations=true` |

**Parameter capabilities:**

- **Numeric parameters** (`lines`, `complexity`): Support all comparison operators
- **String parameters** (`name`, `decorator`): Support wildcards, regex, negation
- **Every field**: Supports OR logic for several values (`kind=class|function`). A `|` or `,` inside brackets is part of the
  value (`return_type=Dict[str, int]`)
- **A union** (`return_type`, `param_type`): a bar with a space on each side is part of the type, so `return_type=str | None`
  lists the functions that return exactly that, and `return_type=str|None` those that return `str` or `None`. Of a
  parameter's type only the first name and its brackets are read: `x: str | None` is held as `str`, which `param_type=str`
  finds and `param_type=str | None` does not
- **True/false fields** (`has_annotations`, `method`, `is_abstract`, `is_test_callback`, `trait_impl`): take `true`, `yes`, `1`,
  `false`, `no`, `0` or `null`, in any case; another value exits 2. `is_abstract`, `is_test_callback` and `trait_impl` are held only
  where they are true, so `!is_abstract` or `is_abstract!=true` lists the rest, and `is_abstract=false` nothing
- **All parameters**: Combine with AND logic by repeating `--where`

---

## Operators

### Comparison Operators

Used with numeric parameters (`lines`, `complexity`):

| Operator | Meaning | Example |
|----------|---------|---------|
| `>` | Greater than | `lines>50` |
| `<` | Less than | `complexity<5` |
| `>=` | Greater than or equal | `lines>=100` |
| `<=` | Less than or equal | `complexity<=10` |
| `==` | Equal to | `lines==50` |
| `!=` | Not equal to; also lists elements that lack the field (imports and classes have no complexity) | `complexity!=0` |
| `..` | Range (inclusive; either end may be left open) | `lines=50..200` |

### String Operators

Used with string fields (`name`, `kind`, `decorator`, `param_type`, `return_type`, `owner`):

| Operator | Meaning | Example |
|----------|---------|---------|
| `=` | Exact match, or a `*` wildcard over the whole value | `name=main`, `name=test_*` |
| `~=` | Regex match | `name~=^test_` |
| `!=` | Exactly the elements `=` leaves out, for a wildcard and for alternatives too; an element without the field is listed | `kind!=class\|function`, `decorator!=property` |
| `!~` | Exactly the elements `~=` leaves out | `return_type!~^Optional` |

`return_type!=bool` therefore also lists functions with no annotation, and classes and imports. `return_type=null`
lists the elements without one, `return_type!=null` those with one, and the same holds for `decorator`, `param_type`
and the numbers: `complexity=null` lists classes and imports, which have no complexity.

A `kind` value that no scanned element has and ast does not name (`kind!=functoin`) is answered with an `unknown_type_value`
warning that lists the kinds found, exit 0. A regex, a wildcard or a range reads the category itself: `kind~=^enums$`, `kind=enum*`.
A word beside a wildcard is still a word: `kind=enu*|struct` lists the enums and the structs.

A `name` term that writes a dot is an address, as in `reveal FILE AuthService.login`: the whole one or its last parts
(`Inner.deep` for `Outer.Inner.deep`), with `::` read as a dot. `name=AuthService.*` lists the members of `AuthService`, and
`name=*.login` every member named `login`. A term without a dot reads the name alone, so `name=Auth*` does not list members of
`AuthService`. In a regex a dot is any character, so write `\.` to read the address: `name~=^AuthService\.log`.

A `name` term with a wildcard and no `--kind` leaves import rows out, so `name=al*` and `name!=al*` together miss an import
whose text matches; add `--kind import` to search imports.

### Wildcards

Used in string values for pattern matching:

| Wildcard | Meaning | Example |
|----------|---------|---------|
| `*` | Zero or more chars | `name=test_*` → `test_user`, `test_data` |

Every other character is itself, `?` and `[` included; for one character use a regex (`name~=^get_.$`).

### Logic Operators

Combine multiple conditions:

| Operator | Meaning | Example |
|----------|---------|---------|
| repeated `--where` | AND - all conditions must match, including two on the same field | `--where 'lines>50' --where 'complexity>10'`, `--where kind=function --where 'kind!=method'` |
| `\|` or `,` | OR - any of the values matches, on any field; `!=` leaves out all of them. Only ast has this | `kind=class\|function`, `name=main\|init`, `kind!=class\|import` |

---

## Output Formats

The AST adapter supports three output formats:

### 1. Text Format (Default)

Human-readable output with color coding:

```bash
reveal ast ./src --where 'complexity>10'
```

**Output** (run against reveal's own `adapters/ast`):
```
AST Query: ./adapters/ast
Filter: complexity>10
Files scanned: 51
Results: 104

File: adapters/ast/analysis.py
  : 234  create_element_dict [65 lines, complexity: 14]
           calls:     item.get, cast, _add_function_metrics
           called by: _flatten_structure
  ...
  : 493  call_sources [16 lines, complexity: 13]
           calls:     file_struct.get, _element_source, _with_shadows, _class_field_sources, s.get, dict.fromkeys
...

  ⚠ complexity is McCabe cyclomatic complexity (a count of decision points), not weighted by nesting depth -- ...
```

Results are grouped under a `File:` line; each row is `:LINE  name [N lines, complexity: C]`,
followed by `calls:` and `called by:` lines when the function has them (a call resolved to
another file shows as `name (→ file.py::name)`). A member's row names it by its address,
`Owner.name` (`AuthService.authenticate`, `Outer.Inner.deep`), as the outline does: `reveal FILE
AuthService.authenticate` reads it. `--format grep` prints the same name (`file:line:Owner.name`).

### 2. JSON Format

Structured data for programmatic processing:

```bash
reveal ast ./src --where 'complexity>10' --format=json
```

**Output structure:**
```json
{
  "contract_version": "1.1",
  "type": "ast_query",
  "source": "./src",
  "source_type": "directory",
  "path": "./src",
  "query": "complexity>10",
  "total_files": 15,
  "total_results": 8,
  "displayed_results": 8,
  "results": [
    {
      "file": "src/auth.py",
      "category": "functions",
      "name": "authenticate",
      "line": 45,
      "line_count": 67,
      "signature": "(self, token: str) -> bool",
      "decorators": [],
      "bases": [],
      "owner": "AuthService",
      "qualified_name": "AuthService.authenticate",
      "complexity": 15,
      "nesting_depth": 3,
      "calls": ["decode", "self.lookup"],
      "called_by": ["login"],
      "provenance": "first_party"
    }
  ],
  "meta": {
    "parse_mode": "tree_sitter_full",
    "confidence": 1.0,
    "warnings": [
      {"type": "complexity_is_unweighted", "message": "complexity is McCabe cyclomatic complexity ..."}
    ],
    "errors": []
  }
}
```

**JSON fields:**
- `contract_version`: Output contract version (currently 1.1)
- `type`: Always `"ast_query"`
- `query`: Formatted query string
- `total_files`: Number of files scanned
- `total_results`: Number of matches before limit/offset
- `displayed_results`: Number of results in output
- `results`: Array of matched code elements — each has `name` (not `symbol`), `category` (not `type`; the plural of the element kind: `functions`, `classes`, `imports`, `structs`, `interfaces`, `modules`, `namespaces`, `tests`; methods are `functions` with an `owner` and a `qualified_name`, `Owner.name`, the address `reveal FILE Owner.name` reads (both absent on a top-level definition); an owned function that is not a method, such as a Rust `mod` member or a function nested in a method, also has `method: false`), and `line_count` (not `lines`). Functions also carry `signature`, `nesting_depth` (how deep the code in it nests; absent for Elixir, Haskell, SQL and Zig, and for a Kotlin function recovered from a parse error, where it is not measured), `calls` and `called_by`; classes carry `bases`. Import rows have no `complexity`.
- `meta`: Trust metadata (parse mode, confidence) and `warnings`. When `results` holds fewer
  than `total_results` (`--limit`, `--offset`, the 200-result cap on any query without `--limit`,
  `--max-items`, `--head`), one warning says so: `{"type": "truncated", "field": "results",
  "shown", "total", "exact", "cause", "message"}`. Text output prints the same message last.
  When the query filters on `complexity`, a `complexity_is_unweighted` warning is there too.

### 3. Grep Format

Machine-readable format for piping to other tools:

```bash
reveal ast ./src --where 'complexity>10' --format=grep
```

**Output:**
```
src/auth.py:45:authenticate
src/auth.py:120:validate_token
src/api.py:78:process_request
```

**Format**: `<file>:<line>:<symbol>`

---

## Call Graph Analysis

The AST adapter extracts call graph data from every function and method during analysis. This includes:

- **`calls`** — list of function names called by this function (outgoing calls)
- **`called_by`** — list of function names that call this function, within the same file. A call is matched by its last name, as `reveal calls` does (`$this->g`, `S::new`, `new A`), unless its qualifier says it goes elsewhere: a name the file imports (`json.load`), another C++ scope, or `super`/`parent::` from the method itself
- `resolved_calls` is retired: where a call lands across files is `reveal calls '<path>' --callees FILE:NAME --depth 2`, whose `levels[].callees[]` give each call's `callee_file` and `callee_def_line` by the import resolution `imports://` uses

Call graph fields appear automatically in JSON output and in the default text renderer (as `calls:` and `called by:` lines below each function).

### Retired call filters

The `calls=<name>`, `callee_of=<name>` and `show=calls` query parameters are retired (Phase 2b):
each exits 2 with `error: ... was removed; use ...`. `calls=` matched
call text in every scanned file rather than going through the callers index, so the two could give
different callers for the same name; callers and callees questions go to `reveal calls`:

| Retired | Use instead |
|---------|-------------|
| `ast://<path>?calls=NAME` | `reveal calls <path> --callers NAME`; for a pattern (`calls=*send*`), `reveal <path> --grep 'send'` |
| `ast://<path>?callee_of=NAME` | `reveal calls <path> --callees NAME` |
| `ast://<path>?show=calls` | `reveal calls <path> --callers NAME` or `--callees NAME`; the `calls`/`called_by` JSON fields below |

The `calls` and `called_by` fields and the `callers>N` filter are not retired; `resolved_calls` is (see above).

### Cross-file call queries

For project-wide callers use `reveal calls`:

```bash
# Who calls validate_token across the entire project?
reveal calls src/ --callers validate_token

# Two levels deep (callers-of-callers)
reveal calls src/ --callers validate_token --depth 2

# Graphviz dot output
reveal calls src/ --callers main --format dot   # Graphviz: | dot -Tsvg > call_graph.svg
```

See [CALLS_ADAPTER_GUIDE.md](CALLS_ADAPTER_GUIDE.md) for the full `reveal calls` documentation.

### JSON output — call fields

```bash
reveal ast src/auth.py --kind function --format=json | \
  jq '.results[] | {name, calls, called_by}'
```

Example result:
```json
{
  "name": "authenticate",
  "calls": ["validate_token", "hash_password"],
  "called_by": ["login_handler"]
}
```

Which file `validate_token` is: `reveal calls src/ --callees auth.py:authenticate --depth 2 --format=json`.

---

## Common Workflows

### Workflow 1: Find Refactoring Targets

**Scenario**: Codebase feels messy, need to prioritize cleanup.

```bash
# Step 1: Find complex functions (industry threshold: >10)
reveal ast ./src --where 'complexity>10'

# Step 2: Find oversized functions (>100 lines)
reveal ast ./src --where 'lines>100'

# Step 3: Find the worst offenders (complex AND long)
reveal ast ./src --where 'complexity>15' --where 'lines>100'

# Step 4: Sort by complexity to prioritize
reveal ast ./src --where 'complexity>10' --sort=-complexity --limit 10

# Step 5: Drill into a specific problem file
reveal src/problem_file.py --outline

# Step 6: Extract a specific function for analysis
reveal src/problem_file.py big_function
```

**Expected outcome**: Prioritized list of refactoring targets, worst offenders first.

### Workflow 2: Explore Unknown Codebase

**Scenario**: New project, need to understand structure and entry points.

```bash
# Step 1: Find entry points
reveal ast . --where 'name=main*'
reveal ast . --where 'name=*main*'

# Step 2: Find CLI handlers
reveal ast . --where 'name=*cli*|*command*'

# Step 3: Survey class hierarchy
reveal ast . --kind class

# Step 4: Find configuration loading
reveal ast . --where 'name=*config*'

# Step 5: Drill into a key file
reveal src/core.py --outline
```

**Expected outcome**: Mental map of codebase architecture and key components.

### Workflow 3: Pre-Commit Quality Check

**Scenario**: About to commit, want to ensure code quality.

```bash
# Check complexity of changed files
git diff --name-only | grep '\.py$' | \
  xargs -I{} reveal ast {} --where 'complexity>10'

# Find long functions in changed files
git diff --name-only | grep '\.py$' | \
  xargs -I{} reveal ast {} --where 'lines>50'

# Run full quality checks on changed files
git diff --name-only | xargs -I{} reveal check {}
```

**Expected outcome**: Catch quality issues before they enter the codebase.

### Workflow 4: Analyze Decorator Patterns

**Scenario**: Understand caching strategy, API surface, code patterns.

```bash
# Step 1: Find all properties
reveal ast . --where decorator=property

# Step 2: Find all cached/memoized functions
reveal ast . --where 'decorator=*cache*'
# Matches: @lru_cache, @cached_property, @cache

# Step 3: Find static methods (might not need class)
reveal ast . --where decorator=staticmethod

# Step 4: Find abstract interface
reveal ast . --where decorator=abstractmethod

# Step 5: Find code smells (complex properties)
reveal ast . --where decorator=property --where 'lines>10'

# Step 6: Get JSON for analysis
reveal ast . --where 'decorator=*cache*' --format=json | \
  jq -r '.results[] | "\(.file):\(.line) \(.name)"'
```

**Expected outcome**: Understanding of caching patterns and potential issues.

### Workflow 5: Test Suite Analysis

**Scenario**: Understand test coverage and identify problem tests.

```bash
# Step 1: Find all test functions
reveal ast ./tests --where 'name=test_*'

# Step 2: Find long tests (>100 lines = potential issues)
reveal ast ./tests --where 'name=test_*' --where 'lines>100'

# Step 3: Find complex tests (hard to maintain)
reveal ast ./tests --where 'name=test_*' --where 'complexity>10'

# Step 4: Count tests per file
reveal ast ./tests --where 'name=test_*' --format=json | \
  jq -r '.results[].file' | sort | uniq -c | sort -rn
```

**Expected outcome**: Test quality assessment and problem test identification.

### Workflow 6: API Surface Documentation

**Scenario**: Generate API documentation from code structure.

```bash
# Step 1: Find all public classes
reveal ast ./src --kind class --format=json

# Step 2: Find all public functions (not starting with _)
reveal ast ./src --kind function --format=json | \
  jq '.results[] | select(.name | startswith("_") | not)'

# Step 3: Find all @property methods (getters/setters)
reveal ast ./src --where decorator=property --format=json

# Step 4: Create API index
reveal ast ./src --kind 'class|function' --format=json | \
  jq -r '.results[] | "\(.file):\(.line) [\(.category)] \(.name)"' | \
  sort > api_index.txt
```

**Expected outcome**: Complete API surface documentation.

### Workflow 7: Trace Function Call Graph

**Scenario**: Understand execution paths and call chains through a codebase.

```bash
# Step 1: See what a function calls
reveal calls src/ --callees authenticate

# Step 2: Find callers of a specific function
reveal calls src/ --callers validate_token

# Step 3: Explore callers-of-callers (who triggers the chain?)
reveal calls src/ --callers validate_token --depth 2

# Step 4: Extract call data for a specific function (JSON)
reveal ast src/auth.py --where name=authenticate --format=json | \
  jq '.results[0] | {calls, called_by}'

# Step 5: Generate a visual graph
reveal calls src/ --callers authenticate --format dot   # Graphviz: | dot -Tsvg > auth_calls.svg
```

**Expected outcome**: Complete picture of call chains — who triggers what, and how deep it goes.

---

### Workflow 8: Find Implicit Dict Contracts (Python)

**Scenario**: Records passed between modules as `Dict[str, Any]` — produced in one place, read by
string key in many — have a real shape nobody declared, so a renamed or missing key fails silently.

```bash
# Step 1: Shapes read in several places, and any TypedDict that already covers one
reveal ast src/ --view dict-schemas

# Step 2: Every untyped-dict name (params, loop vars, locals, self.<attr>), most keys first
reveal ast src/ --view dict-heatmap

# Step 3: Params whose key reads an existing TypedDict already covers (line-level, CI-gateable)
reveal check src/ --select T006

# Step 4: Where one variable's shape comes from
reveal ast src/ --reveal-type elem
```

Scan the package root: TypedDicts are matched only if defined under the scanned path. A
`drift:` line lists keys readers use that the TypedDict doesn't declare — decide whether the
TypedDict or the reader is wrong before annotating. Keys may be literals or ALL_CAPS constants;
dict type aliases (`ConfigType = dict[str, Any]`) count as untyped dicts.

These Python-only modes (`dict-heatmap`, `dict-schemas` and `--reveal-type`) also count the
other languages under the path, to hint which files they cannot read. A directory that
count could not list gets its own warning: the other-language counts cover what was seen,
and the files missed are unknown. That warning is about the hint only, not about missing
rows or failed parsing. It appears in JSON and text, and on stderr with `--format grep` so
stdout stays data.

A directory the analysis itself could not list is reported as `W-AST-DICT-SOURCE` (dict
views) or `W-AST-TYPE-SOURCE` (`--reveal-type`) beside `analysis_incomplete`, and the answer
exits 3. Usages, schemas and type evidence from what was read are still shown, and
`meta.confidence` is left out. Empty text describes what
is displayed in the analyzed portion; presentation cuts can hide positive uncapped
observations, so an empty display does not establish absence. The analysis and hint warnings
stay separate even when the same directory fails in both. On MCP an incomplete answer is a
normal result with its warnings. Under type-source loss, the occurrence-count
footer also describes displayed evidence in the analyzed portion. Loss in the hint count alone
changes neither the confidence nor the wording of an empty answer. Separate file-read, analyzer and parse
failures are outside this directory-discovery disclosure.

**Expected outcome**: A short list of record types worth declaring (or adopting), with
locations for the observed readers.

---

## Result Control

**NEW in v0.49.0**: Result control parameters for efficient queries.

### Sort Results

Sort by any field `--where` takes:

```bash
# Sort by complexity (ascending)
reveal ast ./src --where 'complexity>5' --sort complexity

# Sort by complexity (descending - most complex first)
reveal ast ./src --where 'complexity>5' --sort=-complexity

# Sort by lines (shortest first)
reveal ast ./src --sort lines

# Sort by lines (longest first)
reveal ast ./src --sort=-lines

# Sort by name (alphabetical)
reveal ast ./src --sort name
```

**Sortable fields:**
- `complexity` - McCabe complexity
- `lines` - Line count
- `name` - Function/class name
- `line` - Line number in file
- `nesting_depth`, `callers`, `kind`, `owner`, `has_annotations`, `method`: a number by size, text as text, no before yes
- `decorator`, `param_type`, `bases` and other lists: by their first item

A row without a value (a class has no `complexity`, a Zig function no `nesting_depth`) comes last in either direction. A field no result has a value for
leaves the rows unsorted, and an `unknown_sort_field` warning says so.

### Limit Results

Restrict output to first N results:

```bash
# Top 10 most complex functions
reveal ast ./src --sort=-complexity --limit 10

# Top 5 longest functions
reveal ast ./src --sort=-lines --limit 5

# First 20 results
reveal ast ./src --limit 20
```

### Offset Results

Skip first N results (pagination):

```bash
# Skip first 10 results
reveal ast ./src --offset 10

# Pagination: skip 10, take 10 (results 11-20)
reveal ast ./src --limit 10 --offset 10

# Next page (results 21-30)
reveal ast ./src --limit 10 --offset 20
```

### Combined Result Control

All three can be combined:

```bash
# Most complex functions, paginated
reveal ast ./src --where 'complexity>5' --sort=-complexity --limit 20 --offset 10

# Longest functions, top 10
reveal ast ./src --kind function --sort=-lines --limit 10
```

**Performance note**: Result control happens **after** filtering, so:
1. All files are scanned
2. Filters are applied (e.g., `complexity>10`)
3. Results are sorted/limited/offset
4. Output is generated

This means `--limit 10` still scans all files but only returns 10 results.

---

## Performance

### Query Speed

AST queries require parsing source code, so they're slower than text search but much more accurate:

| Operation | Typical Speed | Notes |
|-----------|---------------|-------|
| Single file | 10-50ms | Tree-sitter parsing |
| Small project (<100 files) | 100-500ms | Parallel processing |
| Medium project (100-1000 files) | 1-5s | Scales linearly |
| Large project (1000+ files) | 5-30s | Consider narrowing path |

**Optimization tips:**

1. **Narrow the path**: Query specific directories instead of entire codebase
   ```bash
   # ❌ Slow: scans entire codebase
   reveal ast . --where 'complexity>10'

   # ✅ Fast: only scans src/
   reveal ast ./src --where 'complexity>10'
   ```

2. **Use result control**: Limit output for large codebases
   ```bash
   reveal ast ./src --where 'complexity>10' --limit 20
   ```

3. **Cache results**: For repeated queries, save JSON output
   ```bash
   reveal ast ./src --kind function --limit 100000 --format=json > structure_cache.json
   jq '.results[] | select(.complexity > 10)' structure_cache.json
   ```

An `ast` query without `--limit` is capped at 200 results, filtered or not (`meta.warnings` entry with
`cause: auto_cap`); pass `--all` (or `--limit N`) whenever the output feeds a script or export.

### Large Codebase Strategies

For projects with 1000+ files:

**Strategy 1: Divide and conquer**
```bash
# Query subdirectories separately
for dir in src/*; do
  reveal ast "$dir" --where "complexity>10"
done
```

**Strategy 2: Progressive filtering**
```bash
# First pass: find problem files
reveal ast ./src --where 'complexity>15' --format=json | \
  jq -r '.results[].file' | sort -u

# Second pass: deep dive into problem files
reveal ast src/problem_file.py
```

**Strategy 3: Use CI/CD for incremental analysis**
```bash
# Only analyze changed files
git diff --name-only origin/main | grep '\.py$' | \
  xargs -I{} reveal ast {} --where 'complexity>10'
```

### Caching and Pre-computation

For very large codebases, consider pre-computing structure:

```bash
# Generate structure cache (run nightly); --limit lifts the 200-result cap
reveal ast ./src --kind function --limit 100000 --format=json > structure_cache.json

# Query cache with jq (instant)
jq '.results[] | select(.complexity > 10)' structure_cache.json
jq '.results[] | select(.line_count > 100)' structure_cache.json
```

**Cache invalidation**: Regenerate when files change.

---

## Limitations

### What AST Queries CAN'T Do

**1. Cross-file analysis**

AST queries operate on individual code elements, not relationships between files:

❌ Find all callers of X with a `reveal ast` filter — ✅ use `reveal calls '<path>' --callers X`
✅ Find all classes that inherit from Y: filter `bases` in JSON,
`jq '.results[] | select(.bases | index("Y"))'`
✅ Use `reveal imports` for dependency analysis

**2. Runtime behavior**

AST is static analysis only:

❌ "Find functions that throw exceptions"
✅ `reveal file.py fn --view effects` lists a function's db/http/cache/log/file calls

**3. Comment/docstring content**

AST doesn't parse documentation:

❌ "Find functions with TODO comments"
❌ "Find functions with missing docstrings"
✅ Use grep or markdown adapter for documentation analysis

**4. Variable/data flow**

AST doesn't track data flow:

❌ "Find functions that modify global state"
❌ "Find unused variables"
✅ Use linters (pylint, ruff) for data flow analysis

**5. Semantic equivalence**

AST can't understand code meaning:

❌ "Find functions that do authentication"
✅ Use name patterns: `name=*auth*` (approximation)

### Current Implementation Limitations

**Complexity calculation**: Tree-sitter-based McCabe cyclomatic complexity for supported languages; keyword-count estimate (`fallback_complexity`, the same one metrics:// and C901 use) for others. Check `reveal help://languages` to see what your target language supports.

**Complexity of iterator-method loops**: a loop written as a block-taking method call (Ruby `items.each do ... end`, JS/TS/Kotlin `forEach`, Rust `.iter().for_each(...)`, Scala `foreach`) is a call, not a loop node, so it adds nothing to complexity: such a function scores 1 where the equivalent `for` loop in Python, Go or Java scores 2. This is deliberate: treating every block-taking call as a decision point would also count `map`, `tap`, `File.open { }` and similar non-loops. Complexity is therefore a lower bound for code written mostly in iterator style. Swift `guard` and `for`/`while` forms are counted like any other branch.

**Language support**: Structure extraction covers every language `reveal help://languages` lists, but complexity extraction may not. Check language support:

```bash
reveal help://languages
```

**Decorator matching**: Python decorators, Java/Kotlin annotations, C# attributes, PHP and Rust `#[...]`, C and C++ `[[...]]` and `__attribute__((...))`, and Dart, Swift, Scala, JavaScript and TypeScript annotations all match by bare name (see Decorator Filtering above).

---

## Error Messages

### Common errors and solutions:

**Note**: For direct filter queries, `show=dict-heatmap`, `show=dict-schemas` and nonempty `reveal_type` modes, a nonexistent path or rejected regex/control is a usage error (exit 2; JSON includes an `error` field). Required source/parse loss and requested-output failures exit 3, even when surviving results are useful. Healthy empty results, advisory warnings and display cuts exit 0. Element/check operations, stdin and mixed batches keep their legacy policy.

Dict and type-evidence JSON includes `analysis` counts for discovered required source candidates, successfully analyzed files, failed files and directory-discovery failure events. Candidate counts do not estimate files hidden by failed directory discovery. Type evidence additionally counts recovered trees and advisory unsupported single-file targets. A successfully analyzed file counts even if it supplies only schema context or no observations for the selected variable. Required loss removes full confidence; recovered type evidence remains available with an incompleteness warning. MCP marks fully failed analysis as an error and returns an incomplete answer as a normal result when some source was analyzed, including answers with zero observations.

An unsupported operator or malformed filter (`lines>>50`, `name>5`) still fails soft: the files are scanned and the result is `Results: 0` / `No matches found.`, exit 0. If a query returns nothing, double-check the operator syntax below rather than expecting every malformed expression to be rejected.

**1. No matches (bad operator or malformed query)**

```
AST Query: ./src
Filter: lines>>50
Files scanned: 51
Results: 0

No matches found.
```

**Cause**: An unsupported operator for the parameter type, or a malformed query string (e.g. `lines>>50`).
**Solution**: Check the [Operators](#operators) table for valid operators per parameter type, and use single operators (`lines>50`, not `lines>>50`).

**2. No results (query is valid, nothing matches)**

```
No matches found.
```

**Cause**: No code elements match filters.
**Solution**: Relax filters or verify you're querying the right path.

**3. Tree-sitter parsing error**

```
  ⚠ 1 file(s) contain syntax tree-sitter could not read; their elements may be incomplete or wrong: src/broken.py
```

**Cause**: File contains syntax errors or unsupported language features. The file's elements
are still listed but may be incomplete; JSON carries the same as a `meta.warnings` entry
`{"type": "parse_recovered", "count", "files", "message"}`.
**Solution**: Fix syntax errors or exclude file from query.

---

## Tips & Best Practices

### Progressive Disclosure

Start broad, then narrow:

```bash
# 1. Survey entire codebase
reveal ast ./src

# 2. Filter by complexity
reveal ast ./src --where 'complexity>10'

# 3. Sort and limit to top offenders
reveal ast ./src --where 'complexity>10' --sort=-complexity --limit 10

# 4. Drill into specific file
reveal src/problem_file.py --outline

# 5. Extract specific function
reveal src/problem_file.py problematic_function
```

### Wildcard Best Practices

**Use wildcards for exploration:**

```bash
# Find authentication-related code
reveal ast ./src --where 'name=*auth*'

# Find all test setup functions
reveal ast ./tests --where 'name=setup_*'

# Find all getter methods
reveal ast ./src --where 'name=get_*'
```

**Use regex for precision:**

```bash
# Only functions starting with test_ (not contains)
reveal ast ./tests --where 'name~=^test_'

# Only Manager classes (not ManagerFactory)
reveal ast ./src --where 'name~=.*Manager$' --kind class
```

### Filter Combination Strategies

**AND logic** (all conditions must match):

```bash
# Complex AND long
reveal ast ./src --where 'complexity>10' --where 'lines>100'

# Properties that are too complex
reveal ast . --where decorator=property --where 'lines>10'
```

**OR logic** (any field; ast only):

```bash
# Classes OR functions (methods are functions, so they are included)
reveal ast ./src --kind 'class|function'
```

**Negation** (exclude matching):

```bash
# Everything except functions
reveal ast ./src --where 'kind!=function'

# Everything not decorated with @property (undecorated elements included)
reveal ast . --where 'decorator!=property'
```

### Quote Consistently

**Always quote URIs** to prevent shell interpretation:

```bash
# ✅ GOOD: Quoted
reveal ast ./src --where 'complexity>10'

# ❌ BAD: Unquoted (shell redirects > to file)
reveal ast ./src --where 'complexity>10'

# ✅ GOOD: Quoted with wildcards
reveal ast ./src --where 'name=test_*'

# ❌ BAD: Unquoted (shell expands * to files)
reveal ast ./src --where 'name=test_*'
```

### Use JSON for Scripting

When piping to other tools, use JSON output:

```bash
# Count functions per file
reveal ast ./src --kind function --format=json | \
  jq -r '.results[].file' | sort | uniq -c | sort -rn

# Find top 10 most complex functions
reveal ast ./src --kind function --sort=-complexity --limit 10 --format=json | \
  jq -r '.results[] | {name, file, complexity, line_count}'

# Generate CSV report (--limit lifts the 200-result cap)
reveal ast ./src --kind function --limit 100000 --format=json | \
  jq -r '.results[] | [.file, .name, .complexity, .line_count] | @csv' \
  > code_metrics.csv
```

### Complexity Thresholds

Use industry-standard thresholds:

```bash
# Low complexity (1-5): good examples
reveal ast ./src --where 'complexity<=5'

# Moderate (6-10): acceptable
reveal ast ./src --where 'complexity>5' --where 'complexity<=10'

# Needs attention (11-20): refactor soon
reveal ast ./src --where 'complexity>10' --where 'complexity<=20'

# High risk (21+): refactor now
reveal ast ./src --where 'complexity>20'
```

### Don't Query What You Don't Need

**Bad: Query everything, filter later**
```bash
# ❌ Slow: scans all files, returns everything (and only the first 200 rows)
reveal ast . --format=json | jq '.results[] | select(.complexity > 10)'
```

**Good: Filter at query time**
```bash
# ✅ Fast: only returns complex functions
reveal ast . --where 'complexity>10' --format=json
```

---

## Integration with Other Tools

### With jq (JSON processing)

```bash
# Top 10 most complex functions
reveal ast ./src --kind function --sort=-complexity --limit 10 --format=json | \
  jq '[.results[] | {name, complexity}]'

# Functions by file with complexity
reveal ast ./src --where 'complexity>10' --format=json | \
  jq -r '.results | group_by(.file) |
         .[] | "\(.[0].file): \(length) complex functions"'

# Generate HTML report (--limit lifts the 200-result cap)
reveal ast ./src --kind function --limit 100000 --format=json | \
  jq -r '.results[] |
         "<tr><td>\(.name)</td><td>\(.complexity)</td></tr>"' \
  > report.html
```

### With CI/CD Pipelines

**GitHub Actions example:**

```yaml
- name: Check code complexity
  run: |
    # Fail if any function has complexity >20
    if reveal ast ./src --where 'complexity>20' --format=json | \
       jq -e '.total_results > 0' > /dev/null; then
      echo "::error::Found functions with complexity >20"
      exit 1
    fi
```

**GitLab CI example:**

```yaml
code_quality:
  script:
    - reveal ast ./src --where 'complexity>15' --format=json > complexity.json
    - |
      if [ $(jq '.total_results' complexity.json) -gt 0 ]; then
        echo "Warning: Found complex functions"
        jq '.results[]' complexity.json
      fi
```

### With pre-commit hooks

**`.pre-commit-config.yaml`:**

```yaml
- repo: local
  hooks:
    - id: complexity-check
      name: Check code complexity
      entry: bash -c 'reveal ast . --where "complexity>15" --format=json |
                      jq -e ".total_results == 0"'
      language: system
      types: [python]
```

### With Python scripts

```python
import subprocess
import json

# Run ast query
result = subprocess.run(
    ["reveal", "ast", "./src", "--where", "complexity>10", "--format=json"],
    capture_output=True,
    text=True
)

# Parse JSON output
data = json.loads(result.stdout)

# Process results
for item in data["results"]:
    print(f"{item['file']}:{item['line']} - "
          f"{item['name']} (complexity: {item['complexity']})")
```

### With pandas (data analysis)

```python
import subprocess
import json
import pandas as pd

# Get every function (--limit lifts the 200-result cap)
result = subprocess.run(
    ["reveal", "ast", "./src", "--kind", "function", "--limit", "100000", "--format=json"],
    capture_output=True,
    text=True
)

data = json.loads(result.stdout)
df = pd.DataFrame(data["results"])

# Analyze
print(df.describe())
print(df.groupby("category")["complexity"].mean())
print(df.nlargest(10, "complexity"))
```

### With SQLite (code database)

```bash
# Export to CSV (--limit lifts the 200-result cap)
reveal ast ./src --limit 100000 --format=json | \
  jq -r '.results[] | [.file, .name, .category, .line, .line_count, .complexity] | @csv' \
  > code_structure.csv

# Import to SQLite
sqlite3 code.db <<EOF
CREATE TABLE code (
  file TEXT,
  symbol TEXT,
  type TEXT,
  line INTEGER,
  lines INTEGER,
  complexity INTEGER
);
.mode csv
.import code_structure.csv code
EOF

# Query with SQL
sqlite3 code.db "SELECT file, symbol, complexity
                 FROM code
                 WHERE complexity > 10
                 ORDER BY complexity DESC
                 LIMIT 10"
```

---

## Related Documentation

**Core reveal documentation:**
- [QUICK_START.md](../QUICK_START.md) - Getting started with reveal
- [QUERY_SYNTAX_GUIDE.md](../guides/QUERY_SYNTAX_GUIDE.md) - Query parameter reference
- [AGENT_HELP.md](../AGENT_HELP.md) - Complete agent help

**Related adapters:**
- [reveal imports](IMPORTS_ADAPTER_GUIDE.md) - Dependency analysis
- [reveal metrics](METRICS_ADAPTER_GUIDE.md) - Codebase metrics and hotspots

**Workflow guides:**
- [RECIPES.md](../guides/RECIPES.md) - Reveal recipes and patterns
- [RECIPES.md](../guides/RECIPES.md) - Recipes and code review workflows

**Language support:**
- Run `reveal help://languages` for complete list of supported languages

---

## Version History

### v1.1 (reveal 0.49.0+)

**Features:**
- ✅ Query by complexity, lines, type, name, decorators
- ✅ Wildcard and regex pattern matching
- ✅ Result control (sort, limit, offset)
- ✅ Multiple output formats (text, JSON, grep)
- ✅ Multi-language support via tree-sitter
- ✅ Combined filters with AND logic
- ✅ OR logic for the values of a field
- ✅ Tree-sitter-based McCabe complexity for supported languages

**Operators added:**
- `!=` - Not equal to (negation)
- `~=` - Regex pattern matching
- `..` - Range operator

**Known limitations:**
- Cross-file callers and call targets live in `calls://`; `ast://` call fields are per-file

---

## FAQ

**Q: What's the difference between `name=test_*` and `name~=^test_`?**

A: `name=test_*` uses the `*` wildcard (simpler), `name~=^test_` uses regex (more powerful). For most cases, the wildcard is sufficient and clearer.

**Q: Why are my results slow?**

A: AST queries parse all source files. Narrow your path (`reveal ast ./src` instead of `reveal ast .`) or use result control (`--limit 20`).

**Q: Can I query across multiple languages?**

A: Yes! reveal supports every language `reveal help://languages` lists. However, some features may be language-specific.

**Q: How accurate is complexity measurement?**

A: Tree-sitter-based McCabe complexity for supported languages; keyword-count estimate fallback for others (the same one metrics:// and C901 use). Run `reveal help://languages` to see language-specific capabilities.

**Q: Can I find all callers of a function?**

A: Yes, with `reveal calls` (`ast://?calls=` is retired; see
[Retired call filters](#retired-call-filters)):
  ```bash
  reveal calls src/ --callers validate_token           # direct callers
  reveal calls src/ --callers validate_token --depth 2   # callers-of-callers
  ```

See [CALLS_ADAPTER_GUIDE.md](CALLS_ADAPTER_GUIDE.md) for full documentation.

**Q: How do I exclude test files?**

A: Query a specific directory: `reveal ast ./src` (not `reveal ast .`), or filter results with `jq`.

**Q: Can I save queries as shortcuts?**

A: Yes! Create shell aliases:
```bash
alias reveal-complex="reveal ast ./src --where 'complexity>10' --sort=-complexity --limit 20"
```

---

**End of AST Adapter Guide**

*This guide covers reveal v0.49.2+. For updates, see CHANGELOG.md.*
