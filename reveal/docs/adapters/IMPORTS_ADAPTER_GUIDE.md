---
title: Imports Adapter Guide
category: guide
---
# Imports Adapter Guide

**Command**: `reveal imports PATH`
**Purpose**: Import graph analysis for detecting unused imports, circular dependencies, and layer violations
**Type**: Analysis adapter
**Output Formats**: text, json

## Table of Contents

1. [Quick Start](#quick-start)
2. [Syntax](#syntax)
3. [Import Graph Overview](#import-graph-overview)
4. [Unused Import Detection](#unused-import-detection)
5. [Circular Dependency Detection](#circular-dependency-detection)
6. [Layer Violation Checking](#layer-violation-checking)
7. [Multi-Language Support](#multi-language-support)
8. [Query Parameters](#query-parameters)
9. [CLI Flags](#cli-flags)
10. [Output Types](#output-types)
11. [Workflows](#workflows)
12. [Integration Examples](#integration-examples)
13. [Performance & Best Practices](#performance--best-practices)
14. [Troubleshooting](#troubleshooting)
15. [Limitations](#limitations)
16. [Tips & Best Practices](#tips--best-practices)
17. [Related Documentation](#related-documentation)
18. [FAQ](#faq)

---

## Quick Start

```bash
# 1. Import graph overview (all imports)
reveal imports src

# 2. Find unused imports (dead code)
reveal imports src --unused

# 3. Detect circular dependencies
reveal imports src --circular

# 4. Check layer violations (requires .reveal.yaml)
reveal imports src --violations

# 5. Single file import inspection
reveal imports src/main.py

# 6. Verbose output: every file of each cycle group, plus the cycle edges
reveal imports src --circular --detail full

# 7. JSON output for CI/CD
reveal imports src --unused --format=json

```

**Why use `reveal imports`?**
- **Clean codebase**: Find and remove unused imports (dead code)
- **Architecture health**: Detect circular dependencies (refactoring opportunities)
- **Layer enforcement**: Check architectural boundaries (clean architecture)
- **Multi-language**: Python, JavaScript/TypeScript, Go, Rust, Java, C++, and more
- **CI/CD integration**: JSON output for automated quality checks

---

## Syntax

```
reveal imports <path> [--unused|--circular|--violations|--sort=-fan-in|--importers [FILE]|...] [--lazy include|exclude|only]
```

### Components

| Component | Required | Default | Description |
|-----------|----------|---------|-------------|
| `path` | No | `.` (current directory) | Directory or file to analyze |
| flags | No | (none) | A view flag (`--unused`, `--circular`, `--violations`, ...), plus `--lazy include\|exclude\|only` (see [Which edges count](#which-edges-count-lazy)) |

### Examples

```bash
# Directory analysis
reveal imports src
reveal imports lib/utils
reveal imports .  # Current directory

# File analysis
reveal imports src/main.py
reveal imports app/__init__.py

# Quality checks
reveal imports src --unused
reveal imports src --circular
reveal imports src --violations

# Absolute paths
reveal imports /absolute/path/to/project

# Current directory
reveal imports
reveal imports .
```

---

## Import Graph Overview

The default view builds a complete import graph:

```bash
reveal imports src
```

**Returns** (~300 tokens):

```
============================================================
Import Analysis: src
============================================================

  Files:         52 scanned, 45 with imports
  Total Imports: 238
  Cycles Found:  ❌ Yes

  Rule: Cycles Found uses static imports between files under the scan root, tests included; TYPE_CHECKING imports excluded; function-level (lazy) imports excluded (default); ...

  ⚠️  16 code file(s) skipped — no import support for: .sh (10), .ipynb (2), ...
      (these are not counted above; import graph excludes them)

Next steps:
  reveal imports src --unused        # Find unused imports
  reveal imports src --circular      # Detect circular deps
  reveal imports src --violations    # Check layer violations
  reveal imports src --sort=-fan-in  # Rank files by fan-in (core abstractions)
```

**What you get**:
- **Total files**: Number of source files analyzed
- **Total imports**: Count of import statements
- **Cycles found**: Quick indicator if circular dependencies exist
- **Rule**: The counting rule behind the answer (edges, scope, tests, lazy imports); the full line is longer than shown here
- **Skipped files**: Code files in languages with no import support, counted separately from the totals (the count is for the whole scan root, which can be wider than the requested path)
- **Query options**: Suggested follow-up commands

**Use cases**:
- Quick health check
- Understand import complexity
- Determine next steps (unused vs circular vs violations)

---

## Unused Import Detection

Find imports that are declared but never used in code:

```bash
reveal imports src --unused
```

**Returns** (~500 tokens):

```
============================================================
Unused Imports: 12
============================================================

  api/routes.py:3 - typing (unused: Dict)
  api/routes.py:5 - datetime
  models/user.py:8 - typing (unused: Optional)
  utils/helpers.py:2 - sys
  db/session.py:4 - sqlalchemy.orm
  config.py:7 - pathlib (unused: Path)
  services/auth.py:12 - jwt.exceptions
  handlers/errors.py:5 - traceback
  middleware/logging.py:3 - json
  tests/test_api.py:15 - pytest (unused: fixture)

  ... and 2 more unused imports
  Run with --detail full to see all 12 unused imports
```

### Verbose Output

```bash
reveal imports src --unused --detail full
```

**Returns**: Full list of all unused imports with file paths and line numbers

### JSON Output

```bash
reveal imports src --unused --format=json
```

**Returns**:
```json
{
  "contract_version": "1.1",
  "type": "unused_imports",
  "source": "src",
  "source_type": "directory",
  "count": 12,
  "unused": [
    {
      "file": "src/api/routes.py",
      "line": 3,
      "module": "typing.Dict",
      "names": ["Dict"],
      "type": "from_import",
      "is_relative": false,
      "alias": null
    },
    {
      "file": "src/api/routes.py",
      "line": 5,
      "module": "datetime",
      "names": [],
      "type": "import",
      "is_relative": false,
      "alias": null
    }
  ],
  "meta": {
    "total_imports": 238,
    "total_files": 45,
    "analyzer": "imports"
  }
}
```

### How It Works

1. **Extract imports**: Parse all import statements in files
2. **Extract symbols**: Find all identifier references in code
3. **Cross-reference**: Match imports against symbol usage
4. **Flag unused**: Report imports with zero references

**Detection logic**:
- ✅ Detects: `import os` (never used)
- ✅ Detects: `from typing import Dict` (never used)
- ❌ Ignores: `from module import *` (can't verify usage)
- ❌ Ignores: Imports in `__all__` (re-exports)
- ❌ Ignores: `TYPE_CHECKING` imports (type hints only)

Each verdict uses the imports and references in that same file. A parse/read
failure or worker loss outside the requested path does not make this local answer
incomplete; it is disclosed separately. Failed target inputs, scan caps and
required directory-discovery loss still exit 3. An incomplete zero-result answer
says no unused imports were observed in the available inputs, rather than claiming
the target is clean. See [input failure and cycle metadata](#output-types).

**Use cases**:
- Clean up dead code
- Reduce import overhead
- Improve code clarity
- Speed up module loading

---

## Circular Dependency Detection

Find import cycle groups (A imports B, B imports A):

```bash
reveal imports src --circular
```

**Returns** (~400 tokens):

```
============================================================
Circular Dependencies: 3 cycle groups
============================================================

  1. 2 files  user.py, auth.py
  2. 2 files  routes.py, users.py
  3. 3 files  models.py, session.py, base.py

  Rule: cycles use static imports between files under the scan root, tests included; TYPE_CHECKING imports excluded; ...
```

Each entry is one **strongly-connected component** (SCC) — a group of files that
mutually depend on each other. This is the meaningful count: 30 analyzers all
cycling through a shared registry appear as 1 group, not 30 separate paths.

In TypeScript, type-only imports (`import type`, `import { type X }`, `export type ... from`,
`import('x').T`) load nothing, so they close no cycle, whatever `--lazy` says. They are still
edges in every other view (importers, fan-in, components). Each `Rule:` line says which holds.
Python's `TYPE_CHECKING` imports are no edge in any view.

### Verbose Output

```bash
reveal imports src --circular --detail full
```

**Returns**: All groups and all files (no truncation), plus each group's cycle edge sequence (`cycle: a.py → b.py → c.py → a.py`)

### JSON Output

```bash
reveal imports src --circular --format=json
```

**Returns**:
```json
{
  "contract_version": "1.1",
  "type": "circular_dependencies",
  "source": "src",
  "source_type": "directory",
  "count": 3,
  "cycles": [
    ["src/models/user.py", "src/services/auth.py"],
    ["src/api/routes.py", "src/handlers/users.py"],
    ["src/db/base.py", "src/db/models.py", "src/db/session.py"]
  ],
  "meta": {
    "total_imports": 238,
    "total_files": 45,
    "has_cycles": true,
    "analyzer": "imports"
  }
}
```

Each inner array is the **members of one SCC** (sorted, no repeated last node).
`count` = number of distinct cycle groups, not number of simple paths.

### How It Works

1. **Build graph**: Create directed graph of import relationships
2. **Detect groups**: Tarjan's SCC algorithm finds all strongly-connected components
3. **Report members**: Show all files in each cycle group (≥2 members)

**Detection notes**:
- ✅ Detects: Direct cycles (A → B → A)
- ✅ Detects: Indirect cycles (A → B → C → A)
- ✅ Collapses: Hub cycles — N files cycling through a shared module = 1 group
- ❌ Ignores: `TYPE_CHECKING` imports (not runtime cycles)
- ❌ Leaves out by default: function-level (lazy) imports, which run after every module has loaded and are the usual way to break a cycle; `--lazy include` counts them (see [Which edges count](#which-edges-count-lazy))
- ✅ Reports: All members of each cycle group, sorted
- ❌ Not searched: Go and Swift. An import there names a whole package or module, not a file, and the language's own build refuses a cycle between two of them (`go build`: `import cycle not allowed`). For a tree of only these languages the answer says so instead of "No circular dependencies found", and `meta.has_cycles` is `null`; in a mixed tree the verdict names the languages it covers. `meta.known_limits` holds the sentence

**Why circular dependencies are bad**:
- **Testing difficulty**: Can't test modules in isolation
- **Load order issues**: Module initialization becomes fragile
- **Tight coupling**: Changes cascade across modules
- **Refactoring obstacles**: Hard to restructure architecture

**How to fix**:
1. **Extract interface**: Move shared types to separate module
2. **Dependency injection**: Pass dependencies as parameters
3. **Inversion**: Make one module depend on abstraction
4. **Merge**: If modules are tightly coupled, merge them

---

## Fan-in Ranking

Rank files by how many other files import them — the single most useful architectural signal derivable from code alone:

```bash
reveal imports src --sort=-fan-in
reveal imports src --sort=-fan-in --limit 20
```

**Returns** (~200 tokens):

```
Fan-in ranking: src
Files: 10 of 45  (fan-in = number of files that import this file)

  Rule: fan-in and fan-out count static imports between files under the scan root, tests included; ...

  FILE                            FAN-IN   FAN-OUT
  ----------------------------   -------  --------
  db/session.py                       18         2
  utils/__init__.py                   15         3
  models/base.py                      12         0
  config.py                            9         1
  api/deps.py                          7         4
  auth/tokens.py                       5         2
  core/exceptions.py                   4         0
  services/cache.py                    3         3
  api/routes.py                        0         8
  main.py                              0         3

  Note: static imports only — files loaded via dynamic dispatch
  (importlib, require(variable), Class.forName, autoload, etc.) show lower fan-in than actual.

⚠ Truncated entries: showing 10 of 45 — raise --limit N (0 = all)
```

**Reading the output:**

| Pattern | Meaning | Action |
|---------|---------|--------|
| High fan-in (top rows) | Core abstractions — base classes, shared utils, session factories | Change carefully — ripples everywhere |
| Fan-in = 0, fan-out > 0 | Entry points — `main.py`, CLI handlers, route files | Safe starting points for exploration |
| Fan-in = 0, fan-out = 0 | Dead code candidates or standalone scripts | Investigate before deleting |

**`--limit N`** (`0` = all; it replaces the retired `top=N`):

```bash
# Top 10 most-imported files
reveal imports src --sort=-fan-in --limit 10
```

### JSON Output

```bash
reveal imports src --sort=-fan-in --format=json
```

**Returns**:
```json
{
  "contract_version": "1.1",
  "type": "fan_in_ranking",
  "source": "src",
  "source_type": "directory",
  "total": 45,
  "entries": [
    { "file": "db/session.py", "fan_in": 18, "fan_out": 2 },
    { "file": "utils/__init__.py", "fan_in": 15, "fan_out": 3 }
  ],
  "meta": { "total_imports": 238, "total_files": 45, "has_cycles": false }
}
```

### How It Works

1. **Build graph**: Scan all files with supported extensions, extract import statements
2. **Resolve imports**: Map module names to file paths using language-specific resolver
3. **Count reverse dependencies**: For each file, count unique files in `reverse_deps` (the files that import it)
4. **Count forward dependencies**: For each file, count unique files in `dependencies` (the files it imports)
5. **Sort**: Descending by fan-in, then fan-out, then filename

**Coverage notes**:
- ✅ Includes files with zero imports (they appear with fan-in from others)
- ✅ Includes files never imported (they appear with fan-in=0)
- ✅ Includes function-level (lazy) imports; `--lazy exclude` counts load-time imports only
- ❌ Dynamic imports (`importlib.import_module`) not captured
- ❌ Decorator-based registration (e.g. `@app.route`) not captured

### Which edges count (lazy)

The graph keeps every static import edge except `TYPE_CHECKING` ones, tagged with where the
import sits (module level or inside a function). Each edge-derived answer prints the rule it
counted by, as a `Rule:` line in text and an `edge_rule` object in JSON (`lazy`, `lazy_default`,
`type_checking`, `tests`, `scope`, `unclassified_edges`, `unclassified_languages`, `text`):

| `--lazy` | Edges counted | Default for |
|----------|---------------|-------------|
| `include` | every edge | fan-in, `--entrypoints`, `--components`, `--violations` |
| `exclude` | load-time edges only (the architecture view) | `--circular`, `meta.has_cycles` (`meta.cycles_lazy` says which) |
| `only` | function-level edges only | none |

`--external` and `--unused` count no edges, so they refuse `--lazy` (exit 2).

`exclude` and `only` split the edges: per file, fan-in under `include` is the sum of the other
two. Importers anywhere under the scan root count, tests included unless `--tests exclude`
(`--entrypoints` never counts importers under a test path); `--scope path` makes the requested path
the scan root. Python, PHP,
JavaScript, TypeScript, TSX, Rust, Lua, Zig, GDScript and Scala record import scope (positionally:
an import, `import()` or `require()` in a function, method, arrow or function expression is
function-level; a class field initializer or static block is module level, and so is a JS/TS
function called where it is written, `(function () { ... })()` or a UMD wrapper, whose body runs as
the file loads). Unclassified edges stay in `include` and
`exclude`, and are omitted by `only`; the rule names their languages and counts. An unknown
parameter value is an error.
`overview://` and `pack` print the same rule for the numbers they take from this
graph; none of them accepts `--lazy`.

PHP `require`/`include` variants inside named functions, methods, closures and arrows
are local; a conditional include at module level remains module-level. A pair with
both module and local contributions counts under `exclude`, not `only`. These are
lexical positions, not a claim that an include executes or that its path is known.
PHP loader expressions have `ImportStatement.dynamic=True`; namespace `use`
declarations have `False`. This flag does not describe static path resolvability.

A Rust `use` inside a `fn` body is local: a free function, an `impl` or `trait` method, a
nested block, an inline `mod` declared inside a `fn`, or a closure inside a `fn`. File level,
an inline `mod` at module level and a `const`/`static` initializer block are module level. A
closure outside every `fn` (a `static` or `const` initializer) confers no scope, so that edge
is unclassified. A `use` binds names at compile time and never runs, so local is a lexical
position, not deferred loading. As in the other languages, the default `--circular` view
leaves out a pair made only by fn-local `use` declarations. A `use` inside a macro body is a token
tree and is not extracted at all. Rust `use` declarations have `dynamic=False`.

Lua, Zig, GDScript and Scala:

- A Lua `require` in any function body (`local function`, a global or `M:method` function, an
  anonymous function) is local and runs when the function is called, the usual way to break a
  circular `require`; such a pair leaves the default `--circular` view. `dynamic=True`.
- A Zig `@import` in a `fn` body is local; one in a struct's `const` is module level. Zig
  resolves imports at compile time and allows cycles, so local is a position. `dynamic=False`.
- A Scala `import` in a `def` body is local (it binds names in that block). An import in a
  lambda outside every `def` is unclassified. `dynamic=False`.
- A GDScript `load()` in a `func` or lambda is local. `preload()` is resolved when the script is
  parsed, wherever it is written, so one inside a `func` is unclassified: it keeps counting as a
  load-time edge and in its cycles. `extends` is module level (`dynamic=False`); a `load()` in a
  property getter or setter body is local. `load`/`preload` have `dynamic=True`.

Ruby's bounded subset is an implicit `require`, `require_relative` or `load` call
with exactly one plain quoted ASCII path literal matching `[A-Za-z0-9_./-]+`.
Top-level, class, module and singleton-class bodies are module scope; named instance
and singleton methods confer local scope, including their nested blocks or lambdas.
Standalone blocks, `define_method` blocks and lambdas do not make a scope local on their
own. Interpolation, escapes, computed paths, explicit receivers, additional
arguments and implicit Zeitwerk convention edges remain unclassified; their statements
and resolved edges are still listed, without a scope. Loader calls in the supported subset
have `dynamic=True`, meaning a loader expression, not an unknown path or runtime
execution claim. Ruby remains outside default recall coverage. The
[opt-in native relative-loader pilot](../../../VALIDATION.md#bounded-ruby-relative-loader-pilot-opt-in)
measures only its declared importer/target population, not whole-language or runtime loading.

```bash
reveal imports src --sort=-fan-in --lazy exclude   # module-level imports only
reveal imports src --circular --lazy include      # a lazy back-edge closes a cycle too
```

**When to use `--sort=-fan-in` vs `importers`:**

| Query | Question | Granularity |
|-------|----------|-------------|
| `reveal imports src --sort=-fan-in` | Which files are most central? (ranked list) | Codebase-wide |
| `reveal imports src --importers utils.py` | What exactly imports this one file? | Per-file |

Use `--sort=-fan-in` for orientation; use `--importers` for targeted impact analysis.

---

## Layer Violation Checking

Enforce architectural boundaries (requires .reveal.yaml configuration):

```bash
reveal imports src --violations
```

### Configuration (.reveal.yaml)

```yaml
architecture:
  layers:
    - name: presentation
      paths: [api, cli]                     # prefixes, relative to the path you pass to imports://
      allow_imports: [services, handlers, models]   # if set, may import only itself and these

    - name: application
      paths: [services, handlers]
      allow_imports: [models, entities]

    - name: domain
      paths: [models, entities]
      deny_imports: [db, external, api]     # targets this layer must not reach

    - name: infrastructure
      paths: [db, external]
      allow_imports: [models, entities]
```

A layer has `name`, `paths`, `allow_imports` and `deny_imports`, and `architecture:` has only
`layers`. There is no `rules:` or `can_import` key. `paths`, `allow_imports` and `deny_imports`
are prefixes relative to the path given to `imports://`: for `reveal imports src --violations` write
`models`, not `src/models`; for `reveal imports . --violations` write `src/models`.
The three keys read a prefix the same way: `db`, `./db`, `db/` and `db/**` are the folder `db` and everything in it
(not `dbutils/`), `store.py` or `store` is that one file, and `.` or `**` is everything under the path. Any other glob
(`db/*`, `**/db`), an absolute path and an empty string match nothing, so they are refused (exit 2).
A file outside that path is spelled from it: `allow_imports: [../lib]`. For one file
(`reveal imports src/models/user.py --violations`) the prefixes are read from the outermost folder of the
project from which the file is in a layer, so it is judged as its directory's request judges it. When no
scanned file belongs to a layer the answer says so, with a `no_layer_matched` warning, instead of passing.

A malformed `architecture:` block is an error, not a skipped layer, so a config in another shape
cannot pass with 0 violations. `reveal imports PATH --violations`, and a `reveal check` that runs I003,
exit 2 and name the config file and the bad entry
when `architecture:` or `layers:` has the wrong type, a layer is not a mapping
(`architecture.layers[0] must be a mapping, got str`), `architecture:` or a layer has a key
outside the ones above (`has unknown key(s) 'rules'`, with a "did you mean" for a near
miss), a layer has no `name` or no `paths`, a layer has neither `allow_imports` nor a non-empty `deny_imports`, or `allow_imports` or
`deny_imports` is not a list of prefixes (a key written with no value is refused: for `allow_imports`
"no value" and `[]` mean opposite things).

`allow_imports` is an allow list. When the key is present, a layer may import only its own files and the
listed prefixes; `allow_imports: []` means "nothing outside this layer" (write it for a domain layer
that must depend on nothing), and leaving the key out means no allow list. `deny_imports` always wins.
Only imports of other files in the project are judged: standard-library and third-party imports are
never checked.

### Example Output

```
Layer Violations: 1
  models/user.py -> db/session.py  [domain] domain layer cannot import from db
```

Rows carry no line number. In JSON:

```json
{
  "count": 1,
  "violations": [
    {"from_file": "models/user.py", "to_file": "db/session.py",
     "layer": "domain", "reason": "domain layer cannot import from db"}
  ]
}
```

### Without Configuration

If no config file declares layers:

```bash
reveal imports src --violations
```

**Returns**:
```
Layer Violations: NOT CONFIGURED
  ℹ️  Layer violation detection requires architecture.layers in a config file

  Add layer rules to .reveal.yaml, pyproject.toml or another config file reveal reads to enable this check.
```

**Use cases**:
- Enforce clean architecture
- Prevent presentation → database direct access
- Ensure domain layer purity
- Maintain layer boundaries in large codebases

---

## Multi-Language Support

imports:// supports multiple programming languages:

### Supported Languages

Support comes in tiers — be aware of which query modes actually work per language:

- **✅ Full** — listing, cross-file resolution (`--sort=-fan-in`, and `--circular` except in Go), and
  unused-import detection (`--unused`).
- **📦 Listing + graph** — imports listed and resolved to files (`--circular`, except in Swift, and
  `--sort=-fan-in` work); `--unused` is **not** reported (textual `#include` has no
  reliable per-symbol usage semantics).
- **📝 Listing only** — imports listed (counts, per-file view); cross-file
  resolution and `--unused` are not claimed (would need classpath/namespace
  resolution). `--circular`/fan-in will show no edges for these.

| Language | Extensions | Status | Notes |
|----------|-----------|--------|-------|
| Python | `.py`, `.pyi` | ✅ Full | Imports, symbols, exports, TYPE_CHECKING |
| JavaScript | `.js`, `.jsx`, `.mjs`, `.cjs` | ✅ Full | require, import/export |
| TypeScript | `.ts`, `.tsx` | ✅ Full | import/export, type imports |
| Go | `.go` | ✅ Full | import statements; an edge ends at the package directory, so `--circular` does not search Go |
| Rust | `.rs` | ✅ Full | use statements |
| C | `.c`, `.h` | 📦 Listing + graph | `#include` (quoted resolves to files; `<system>` listed, not resolved) |
| C++ | `.cpp`, `.cc`, `.cxx`, `.hpp`, `.hxx` | 📦 Listing + graph | `#include` directives (same resolution rules as C) |
| Java | `.java` | 📦 Listing + graph | `import com.pkg.Type` → `com/pkg/Type.java`: the whole package path must match, so an outside class never lands on an in-tree namesake in another package; `import static com.pkg.Type.member` and nested types resolve to `Type.java`; wildcards and JDK classes skip |
| PHP | `.php` | 📦 Listing + graph | `use App\Models\User` → `.../Models/User.php` (longest-unique suffix, tolerant of PSR-4 prefix), when the file declares that namespace: `use Exception;` names the global class, never another namespace's `Exception.php`; each name of `use A\{B, C};` and `use A, B;` is its own import; `require`/`include` file literals resolve relative to the file, and so do paths built on `__DIR__`, `dirname(...)` (nested or with levels) and `define()` constants. A target that is only partly text (`$dir . '/x.php'`) is listed under its own expression and counted as unresolved; one with no text (`require $file;`) is not listed |
| Ruby | `.rb` | 📦 Listing + graph | `require_relative './x'` → `x.rb`; `require_relative 'x'` the same; `load`/`require` of a real in-tree `.rb`. A one-word `require 'x'` resolves only to an `x.rb` directly in a load path folder (the scan root, a gem's `lib/`, `lib/`, `spec/`, `test/`, a folder of `app/`), so `require 'json'` skips although `lib/mygem/json.rb` exists |
| Kotlin | `.kt`, `.kts` | 📦 Listing + graph | `import com.pkg.Bar` → `com/pkg/Bar.kt` when the file is named for the class (best-effort; Kotlin doesn't enforce filename==class) |
| Swift | `.swift` | 📦 Listing + graph | `import Foo` names a module: every file of the target `Foo` (SwiftPM manifest, or a `Sources/Foo`, `Tests/Foo` folder), else a `Foo.swift` under a folder named `Foo`; system frameworks skip, also where a file shares the name (`SwiftUI.swift`) |
| Scala | `.scala` | 📦 Listing + graph | `import a.b.C` → `a/b/C.scala` (package==dir); each name in a selector list `import a.b.{C, D => E}` and a type-member wildcard `import a.b.Obj._` resolve like `import a.b.C`; a package wildcard `import a.b._` lists but resolves to no file (it names a package) |
| Dart | `.dart` | 📦 Listing + graph | relative `import './x.dart'` resolves; `package:x/y.dart` names a pub package (skipped unless it maps into the tree). `export`/`part` are out of scope for v1 |
| Lua | `.lua` | 📦 Listing + graph | `require("a.b")` → `a/b.lua` (`.`-separated path); a one-word `require "x"` resolves only to `x.lua` or `x/init.lua` directly in the scan root or in a `lua/`, `src/` or `lib/` folder, so the C module `cjson` skips although `kong/tools/cjson.lua` exists. A file of that name beside the importer may be what a script run from that folder loads: no edge, counted as unresolved |
| Zig | `.zig` | 📦 Listing + graph | `@import("foo.zig")` → relative to the importing file; `@import("std")`/`"builtin"` and other non-`.zig` names skip |
| GDScript | `.gd` | 📦 Listing + graph | `preload`/`load`/`extends "res://path.gd"` — `res://` resolves against the Godot **project root** (nearest `project.godot`, or scan root), not the importing file |
| C# | `.cs` | 📝 Listing (+ sparse graph) | `using` directives (incl. `global using`, `using X = Y` aliases). `using X.Y` names a *namespace* (a directory), not a file, so its edges go to the files that declare it, or to a matching `Y.cs`; a one-word `using System;` never lands on a `System.cs` |

Every resolver above resolves **only to a file that exists in the tree** and
skips (never fabricates) when the import names a package/namespace/gem/system
module with no single backing file — the same honest-skip contract as C/C++
angle-bracket includes.

> **Note on the long tail:** the coverage above is broad but not exhaustive —
> other tree-sitter-parseable code files may not have an import extractor yet.
> Rather than silently reporting zero imports for such a file, `imports://`
> prints a "code file(s) skipped — no import support for: …" note so a low count
> is never mistaken for a clean result. Likewise `--unused`, `--external`, and `check`
> (W-CAP-2, single-file and recursive) say "Unused imports not checked" for the 📦/📝 languages
> instead of reporting ✅ (field `meta.unused_not_checked_extensions`).

### Language-Specific Examples

#### Python

```bash
# Find unused imports
reveal imports src --unused

# Detect circular imports (common in Python)
reveal imports src --circular

# Example unused:
# from typing import Dict  # Never used
# import os  # Never used
```

#### JavaScript/TypeScript

```bash
# Find unused ES6 imports
reveal imports src --unused

# Example unused:
# import { useState } from 'react';  // Never used
# const _ = require('lodash');  // Never used
```

#### Go

```bash
# Find unused imports (Go compiler catches most)
reveal imports cmd --unused

# Which packages are imported most (an import names a package directory)
reveal imports cmd --sort=-fan-in

# Import cycles are not searched in Go: the compiler refuses them
# go build ./...   ->   import cycle not allowed
```

#### Rust

```bash
# Find unused use statements
reveal imports src --unused

# Example unused:
# use std::collections::HashMap;  // Never used
```

---

## Query Parameters

`--tests exclude` omits edges from test importers but keeps production imports into
test targets. Test paths are relative to the selected project: checkout ancestors
and the project directory's own name do not classify its files as tests. A `--scope path`
scan of a subdirectory still classifies tests by the project around it. `--root` picks
that project explicitly; `--scope path` ignores it.

If no project marker is found, the scanned directory stands in for the project, and the
answer says so: its own name counts, so `reveal imports tests/` on a directory with no
marker still treats unnamed helpers there as tests. Without a marker, a narrower scan can
therefore classify a file differently from a wider one. The text and JSON
`edge_rule.test_scope` name the basis used; package tables use `meta.test_scope`.
Entrypoint `is_test` labels use the same basis after paths are shortened for display.
Project-local `test_layout.additional_paths` adds literal files and component-bounded
subtrees to conventions. The same selected policy governs importer exclusions,
external packages, entrypoint labels and non-test fan-in before projection.
Configured `test_scope` includes normalized selectors, declaration provenance,
effective policy identity and observed scanned-source counts. Missing optional
selectors are valid; a non-match is not proof of a production role. See
[project test and support paths](../guides/CONFIGURATION_GUIDE.md#project-test-and-support-paths)
for selection, validation and the supported-consumer matrix.

### Query Flags

Each option is a flag on `reveal imports PATH` (the `imports://PATH?key` spellings exit 2 naming the
flag):

| Flag | Description | Example |
|--------------|-------------|---------|
| `--unused` | Find unused imports | `reveal imports src --unused` |
| `--circular` | Detect circular dependencies | `reveal imports src --circular` |
| `--violations` | Check layer violations | `reveal imports src --violations` |
| `--sort=-fan-in` | Rank all files by fan-in (importer count), most imported first | `reveal imports src --sort=-fan-in` |
| `--limit N` | Rows of any view that lists rows: the fan-in ranking, `--importers`, `--entrypoints`, `--components`, `--circular` (cycle groups), `--unused`, `--violations`, `--external` (each package list). Default: all; `0` = all. `total`/`count` keep the full figure, and an explicit cap replaces the few rows a text view prints by itself. The default summary lists no rows and refuses it (exit 2) | `reveal imports src --sort=-fan-in --limit 20` |
| `--entrypoints` | Files with fan-in=0 — entry points, scripts, or dead code; sorted by fan-out | `reveal imports src --entrypoints` |
| `--components` | Per-directory cohesion + coupling scores; top bridge file | `reveal imports src --components` |
| `--external` | Package table: unresolved (third-party or unresolved-local) and stdlib packages by use, the languages importing each, import statements per file (`external_packages`; the deps dashboard's table, now JSON) | `reveal imports src --external` |
| `--importers [FILE]` | Who imports what: on a file (or `--importers FILE`, relative to the path) each importer with its import line, scope and cascade stage (`via`); on a directory every module under it with its sorted importers | `reveal imports src/utils.py --importers` |
| `--scope root\|path` | `root` (default): resolve at the project root, rows under the path; `path`: the path itself is the scan root | `reveal imports src --sort=-fan-in --scope path` |
| `--tests include\|exclude` | Count importers selected by the scoped conventional/configured test-support policy, or exclude them | `reveal imports src --tests exclude --importers` |
| `--root DIR` | Pin the scan root (must contain the path; not a filesystem/home/system root; a refused value is a warning). Needs `--scope root`, the default: with `--scope path` the request exits 2 naming both | `reveal imports src/app.py --root . --importers` |
| `--lazy include\|exclude\|only` | Function-level (lazy) import edges: include them, exclude them (load-time edges only) or show only them. Default: `--circular` excludes, every other view includes | `reveal imports src --sort=-fan-in --lazy exclude` |
| `--format text\|json\|dot` | Output for `--importers` on a directory: `dot` draws one importer -> module edge per listed importer as Graphviz | `reveal imports src --importers --format dot` |
| `--detail normal\|full` | `full` shows everything instead of a summary: every file in a cycle group, all unused imports, all violations, every package; JSON adds `"verbose": true` (the global `--verbose` means `full`) | `reveal imports src --circular --detail full` |
| `--scan-limit N` | Source files the walk may keep (default 20000, minimum 1): an input budget, not a row cap. A cut is incomplete analysis (exit 3), `meta.scan_budget.capped` and a `scan_capped` warning (the URI key `scan_limit` is the same) | `reveal imports . --scan-limit 50000 --importers` |
| `--exclude PATTERN` | The walk's scope: matching files and directories are not scanned, combined with `REVEAL_IGNORE` and config `ignore`; an excluded file is in no ranking, importer list or count, and imports of it still resolve; because its own imports are not read, the importer, fan-in, entry-point, cycle and component answers warn how many source files or directories were left unread (`excluded_unread`, exit code unchanged); a file you name directly (`reveal imports FILE --importers`) still answers; config `ignore` also stops imports of the file from resolving; an empty pattern exits 2; repeatable, comma-separated (`.gitignore` syntax) | `reveal imports src --exclude vendor` |

**Note**: the view flags (`--unused`, `--circular`, `--violations`, `--entrypoints`, `--components`, `--external`)
take no value. A request takes one view: two (`--circular --unused`, or `--importers` with `--sort=-fan-in`) exit 2
naming both. `--sort`, `--limit`, `--detail` and `--scan-limit` take values.

**Replaced spellings** (each exits 2 naming its replacement): `rank=fan-in` (`--rank
fan-in`) is replaced by `--sort=-fan-in`, `top=N` by `--limit N`, `verbose` by `--detail full` and
`max_files=N` (`--max-files`) by `--scan-limit N`. Imports takes no `--offset`, `--where`, `--match`, `--kind`,
`--depth`, `--since` or `--until`: they exit 2.

**Where an answer is resolved**: at the project root the shared climb finds (`--root`,
`root: true` in `.reveal.yaml` or `pyproject.toml` `[tool.reveal]`, the nearest package marker, the VCS root, else the requested directory),
through the shared resolution cascade (also behind `--importers`: direct, PHP `define()` constants, namespaces,
members, Swift modules, Ruby Zeitwerk naming). Rows are the requested path's files; importers come from
anywhere under the root, so `reveal imports pkg --sort=-fan-in` counts `tests/` and `scripts/` importers of
`pkg/core.py`. `--scope path` reads only the path's files and counts only edges between
them, while module paths still resolve from the project root (what `overview://`, `pack` and
the overview comparison use). `edge_rule` adds `root` (relative to the path), `root_source` (`root_param` for `--root`,
`declared` for a config file's `root: true`, `package_marker`, `vcs`, `inferred`, or `path`), `scope_param`,
`tests_param`, `via` (counted edges by stage) and `ungated_languages`/`ungated_edges` (languages no recall
oracle measures). Swift module and Zeitwerk convention edges count as importers but never close a cycle.
A package wildcard (`import a.b.*`, Scala `import a.b._`) names a package, not a file, and is never an edge;
when the scan holds one whose package some scanned file declares, `edge_rule.package_wildcards` and the
`Rule:` line say how many statements and files, under which packages, and whether the requested file's
own package is one of them: importers and fan-in are then lower bounds for those files.
External wildcards (`java.util.*`) are not counted.

**How paths are spelled**: every path in an answer (rows, `resolved`, cycle members, components,
`meta.files_failed`, `files_lost` and `extraction_diagnostics`, failed-directory warnings) is relative to
the requested directory, which for a file target is the file's own directory: `reveal imports pkg/a.py` names
itself `a.py`, a sibling `b.py` and a module above it `../top.py`. A file outside the requested path is
spelled with `../`, including a target outside a pinned `--root` or a `--scope path` root
(`../assets/x.css`). These fields never print a host path; a module the source itself writes as an absolute
path outside the project (`#include "/opt/vendor/x.h"`) is shown as written.

```bash
# Correct
reveal imports src --unused

# Also works (but unnecessary)
reveal imports src --unused
```

---

## CLI Flags

### Standard Flags

| Flag | Description | Example |
|------|-------------|---------|
| `--format=<type>` | Output format (text, json) | `reveal imports src --format=json` |
| `--detail full` | Full cycle groups and their edges (`--circular`; other views ignore it and say so); the URI spells it `--detail full`, and the global `--verbose` it replaces still means `full` | `reveal imports src --circular --detail full` |

### Examples

```bash
# Verbose unused imports
reveal imports src --unused --detail full

# JSON output for CI/CD
reveal imports src --circular --format=json

# Filter unused imports to one package
reveal imports src --unused | grep "api/"
```

---

## Output Types

### 1. imports

**Use case**: Repository import overview (the default result)

**Schema**:
```json
{
  "contract_version": "1.1",
  "type": "imports",
  "source": "src",
  "source_type": "directory",
  "files": {"src/app.py": [{"module": "os", "line": 1}]},
  "meta": {
    "total_files": 45,
    "total_imports": 238,
    "has_cycles": true,
    "analyzer": "imports"
  }
}
```

**Input failure and cycle metadata.** The default listing, the `--external` package table and the
`--unused` verdicts describe files under the requested path. These views
count parse/read failures and worker losses under that path as required input failures (exit 3).
`--external` and `--unused` read only those files (other files are parsed only where a language
resolves imports through their declarations, such as Java packages), so on a subdirectory of a large project they are much faster than the listing;
their `meta` counts cover the path's files and has no `has_cycles`. The default listing reads the whole project:
failures outside the path are counted in `meta.files_failed_outside_target_count` and do
not make it incomplete. They can hide a cycle, so when any file failed and no cycle was seen,
`has_cycles` is `null` and the default listing's text says `Cycles Found:  Unknown`;
a cycle that was found stays `true`.
`--importers`, `--circular`, fan-in, `--entrypoints` and `--components` keep exit 3 on any failed file in the scan.
Every view names the files it counts as failed in `meta.warnings`, one entry per cause (`parse_recovered`
for a file parsed only through error recovery, the type every noun uses, `analysis_failed` for one that could not be read, `worker_lost` for one a
dead pool worker took), and its text prints each warning once; a failure the view counts apart is not a warning.
Import, file and scanned counts describe the target; the counts of unsupported-language
files and of extensions `--unused` does not check describe the whole scan. `--fields` and
list caps change what is printed, not the exit code.

### 2. unused_imports

**Use case**: Find dead code

**Schema**:
```json
{
  "contract_version": "1.1",
  "type": "unused_imports",
  "source": "src",
  "source_type": "directory",
  "count": 12,
  "unused": [
    {
      "file": "src/api/routes.py",
      "line": 3,
      "module": "typing.Dict",
      "names": ["Dict"],
      "type": "from_import",
      "is_relative": false,
      "alias": null
    }
  ],
  "meta": {
    "total_imports": 238,
    "total_files": 45
  }
}
```

`count` is statements, not names. For a partly-used `from x import a, b`, `names`
lists everything the statement imports and `unused_names` only what is never
referenced (`["b"]`). The decision is shared with rule I001
(`reveal/analyzers/imports/unused.py`), so `--unused` and `check --select I001`
flag the same lines: per-name for `from` imports, honoring `# noqa`,
`// eslint-disable`, `// nolint` and `#[allow(unused)]`, and skipping star/glob
imports, `TYPE_CHECKING` imports and names re-exported via `__all__` or an `__init__.py`.

### 3. circular_dependencies

**Use case**: Architecture health check

**Schema**:
```json
{
  "contract_version": "1.1",
  "type": "circular_dependencies",
  "source": "src",
  "source_type": "directory",
  "count": 3,
  "cycles": [
    ["src/models/user.py", "src/services/auth.py"],
    ["src/db/base.py", "src/db/models.py", "src/db/session.py"]
  ],
  "meta": {
    "total_imports": 238,
    "total_files": 45,
    "has_cycles": true
  }
}
```

**Note**: `cycles` contains one entry per SCC (strongly-connected component).
Each inner array is the sorted list of files in that cycle group — no repeated
last node. `count` = number of distinct groups, not simple paths.

### 4. layer_violations

**Use case**: Clean architecture enforcement

**Schema**:
```json
{
  "contract_version": "1.1",
  "type": "layer_violations",
  "source": "src",
  "source_type": "directory",
  "violations": [
    {
      "from_file": "models/user.py",
      "to_file": "db/session.py",
      "layer": "domain",
      "reason": "domain layer cannot import from db"
    }
  ],
  "count": 1,
  "edge_rule": {"lazy": "include", "tests": "included", "text": "Rule: violations check static imports ..."},
  "meta": {
    "total_imports": 238,
    "total_files": 45,
    "has_cycles": true
  }
}
```

`from_file` and `to_file` are relative to the path given to `imports://`; a violation carries no
line number. `edge_rule` states which edges were counted (abridged above).

### 5. fan_in_ranking

**Use case**: Architectural orientation — surface core abstractions and entry points

**Schema**:
```json
{
  "contract_version": "1.1",
  "type": "fan_in_ranking",
  "source": "src",
  "source_type": "directory",
  "total": 45,
  "entries": [
    { "file": "db/session.py", "fan_in": 18, "fan_out": 2 },
    { "file": "utils/__init__.py", "fan_in": 15, "fan_out": 3 },
    { "file": "main.py", "fan_in": 0, "fan_out": 3 }
  ],
  "meta": {
    "total_imports": 238,
    "total_files": 45,
    "has_cycles": false
  }
}
```

**Fields**:
- `total` — total files in the ranked list (before any `--limit N` cut)
- `entries[].fan_in` — number of files that import this file (higher = more central)
- `entries[].fan_out` — number of files this file imports

---

### 6. entrypoints

**Use case**: Find where execution starts — CLIs, runners, scripts — and surface potential dead code

**Schema**:
```json
{
  "contract_version": "1.1",
  "type": "entrypoints",
  "source": "src",
  "source_type": "directory",
  "total_scanned": 45,
  "entries": [
    { "file": "main.py", "fan_out": 8, "is_test": false, "test_only_importers": 0 },
    { "file": "cli.py", "fan_out": 3, "is_test": false, "test_only_importers": 2 },
    { "file": "legacy_util.py", "fan_out": 0, "is_test": false, "test_only_importers": 0 }
  ],
  "edge_rule": {"lazy": "include", "tests": "importers_not_counted", "text": "Rule: fan-in counts static imports ..."},
  "meta": {"total_files": 40, "scanned_files": 45}
}
```

**Fields**:
- `total_scanned` — total files analyzed (entrypoints are a subset)
- `entries[].is_test` — the file itself sits under a test path
- `entries[].test_only_importers` — how many files under test paths import it (they are not counted as importers, which is why a tested-only file still lists as an entry point)
- `meta.total_files` counts files with an import extractor; `meta.scanned_files` and `total_scanned` count every scanned code file, so the two differ on a tree with files in languages without import support
- `entries[].fan_out` — how many files this entry point imports (high = real entry point; zero = likely dead code or test scaffold)

**Note**: Files loaded via dynamic dispatch (plugin registries, `importlib`, etc.) appear here as false positives — they have fan-in=0 statically but are actively loaded at runtime.

---

### 7. components

**Use case**: Validate directory-as-component hypothesis — score how self-contained each directory is

**Schema**:
```json
{
  "contract_version": "1.1",
  "type": "components",
  "source": "src",
  "source_type": "directory",
  "total": 8,
  "components": [
    {
      "component": "utils",
      "files": 4,
      "internal": 6,
      "outgoing": 0,
      "incoming": 22,
      "cohesion": 1.0,
      "top_bridge": null
    },
    {
      "component": "api",
      "files": 12,
      "internal": 8,
      "outgoing": 14,
      "incoming": 3,
      "cohesion": 0.364,
      "top_bridge": "api/router.py"
    }
  ]
}
```

**Fields**:
- `total` — number of directories analyzed
- `components[].internal` — import edges where both source and target are in this directory
- `components[].outgoing` — import edges leaving this directory
- `components[].incoming` — import edges arriving from outside this directory
- A Go import names a package, so its edge ends at the package directory (`--sort=-fan-in` lists it as a row such as `pkg/b`); so does a Python import of a namespace package (a directory without `__init__.py`). That directory node belongs to the component of the same directory, so the edge counts as `internal` or `incoming` there and agrees with fan-in
- `components[].cohesion` — `internal / (internal + outgoing)`; 1.0 = fully self-contained; 0.0 = all imports cross boundaries. `null` (text: `n/a`) when more than half the directory's files are in Go, Java, Kotlin, C#, Scala or Swift: files of one package or module use each other without an import, so `internal` would read ~0 whatever the structure. The row then carries `cohesion_reason`, the response carries one `cohesion_rule` sentence, and declined components sort after every measured one (never as 0.00). Other languages keep their number
- `components[].top_bridge` — file in this directory with the most outgoing cross-boundary edges (null if none)

**Scan root**: rows are the directories under the requested path (nested directories at any depth). Edges resolve at the project root (the default `--scope root`), so scanning a subdirectory still sees absolute-package imports and importers from outside it. With `--scope path` the subdirectory is the scan root: its own absolute-package imports are still seen, but edges from or to files outside it are not counted.

---

### 8. external_packages

**Use case**: Which third-party and stdlib packages the code imports, and how often (`--external`,
`reveal imports PATH --external`). This is the package table the retired `deps://` dashboard printed in
text only; that dashboard read it at `--scope path`, so add that for the same numbers.

```json
{
  "type": "external_packages",
  "total_imports": 3412,
  "total_files": 397,
  "internal_imports": 1479,
  "external_packages": [{"package": "kombu", "uses": 250, "languages": ["python"]}],
  "stdlib_packages": [{"package": "unittest", "uses": 97}],
  "top_importers": [{"file": "celery/app/base.py", "imports": 51}]
}
```

**Fields**: every import of the files under the path is classified on resolution truth first: relative,
resolved in the tree or a declared project namespace counts in `internal_imports`; stdlib needs a
language rule or marker (Python's list is never applied to another language); the rest is an unresolved
package, which may be third-party or an unresolved local. `top_importers` counts import statements per
file. `--tests exclude` drops the files under a test path.

**Package names** (`package`) follow the importing file's language: Go counts a module path
(`github.com/owner/repo`, `golang.org/x/net`, `go.uber.org/zap`; the host rule, go.mod `require` lines
are not read), Rust a crate (`serde` for `serde::ser::Serialize`), Java, Kotlin and Scala the first two
segments (`com.google`: a prefix, so unrelated libraries under one prefix share a row), Python and
JavaScript the first dotted segment. `languages` says which language each row came from.

---

## Workflows

### Workflow 1: Clean Up Unused Imports

**Scenario**: Remove dead code and improve maintainability

```bash
# 1. Find unused imports
reveal imports src --unused

# 2. Review list (check for false positives)
reveal imports src --unused --detail full

# 3. Remove unused imports
# (manually or with automated tools)

# 4. Verify cleanup
reveal imports src --unused
# Should show: "✅ No unused imports found!"

# 5. Commit changes
git add -u
git commit -m "refactor: Remove unused imports"
```

**Expected result**: Zero unused imports

---

### Workflow 2: Detect and Fix Circular Dependencies

**Scenario**: Find and break circular import cycles

```bash
# 1. Detect circular dependencies
reveal imports src --circular

# Example output:
# 1. 2 files  user.py, auth.py   (add --detail full for the edge sequence: cycle: user.py → auth.py → user.py)

# 2. Analyze the cycle
reveal imports src/models/user.py
reveal imports src/services/auth.py

# 3. Identify the problematic imports
# - user.py imports auth.py for token generation
# - auth.py imports user.py for User model

# 4. Refactor to break cycle
# Option A: Extract interface
#   Create src/interfaces/user.py with User protocol
#   auth.py imports interface, not concrete model

# Option B: Dependency injection
#   Pass User model to auth functions as parameter

# Option C: Inversion
#   Move token generation from auth.py to user.py

# 5. Verify fix
reveal imports src --circular
# Should show: "✅ No circular dependencies found!"

# 6. Commit refactoring
git add -A
git commit -m "refactor: Break circular dependency between user and auth"
```

**Expected result**: Zero circular dependencies

---

### Workflow 3: Enforce Architecture Layers

**Scenario**: Ensure clean architecture with layer boundaries

```bash
# 1. Create .reveal.yaml with layer rules. Paths are prefixes relative to the path
#    passed to imports:// (here src/), and the rules live on each layer.
cat > .reveal.yaml <<EOF
architecture:
  layers:
    - name: presentation
      paths: [api, cli]
      allow_imports: [services, models]
    - name: application
      paths: [services]
      allow_imports: [models]
    - name: domain
      paths: [models]
      deny_imports: [api, cli, services, db]
    - name: infrastructure
      paths: [db]
      allow_imports: [models]
EOF

# 2. Check for violations
reveal imports src --violations

# Example output:
#   models/user.py -> db/session.py  [domain] domain layer cannot import from db

# 3. Fix violations
# - Move database logic from domain to infrastructure
# - Use dependency injection for database access
# - Refactor models to be pure business logic

# 4. Verify compliance
reveal imports src --violations
# Should show: "✅ No violations found"

# 5. Add to CI/CD (--fail-on findings exits 1 when a violation is found;
#    without it the command exits 0 and the step never fails)
cat >> .github/workflows/ci.yml <<EOF
  - name: Check architecture layers
    run: reveal imports src --violations --fail-on findings
EOF

# 6. Commit layer config
git add .reveal.yaml .github/workflows/ci.yml
git commit -m "feat: Add architecture layer enforcement"
```

**Expected result**: Zero layer violations

---

### Workflow 4: Codebase Health Check

**Scenario**: Comprehensive import analysis

```bash
# 1. Import overview
reveal imports src

# 2. Check for unused imports
reveal imports src --unused

# 3. Check for circular dependencies
reveal imports src --circular

# 4. Generate health report
cat > import_health_report.md <<EOF
# Import Health Report - $(date +%Y-%m-%d)

## Overview
$(reveal imports src --format=json | jq '.meta')

## Unused Imports
$(reveal imports src --unused --format=json | jq '.count')

## Circular Dependencies
$(reveal imports src --circular --format=json | jq '.count')

## Status
$(reveal imports src)
EOF

# 5. Address issues
# - Remove unused imports
# - Break circular dependencies
# - Fix layer violations

# 6. Track progress over time
# Save reports: import_health_report_YYYY-MM-DD.md
```

**Expected result**: Health report with metrics

---

### Workflow 5: CI/CD Integration

**Scenario**: Automated import quality checks

```bash
# .github/workflows/import-quality.yml
name: Import Quality

on: [push, pull_request]

jobs:
  import-quality:
    runs-on: ubuntu-latest

    steps:
      - uses: actions/checkout@v3

      - name: Install reveal
        run: pip install reveal-cli

      - name: Check for unused imports
        run: |
          UNUSED=$(reveal imports src --unused --format=json | jq '.count')
          if [ "$UNUSED" -gt 0 ]; then
            echo "❌ Found $UNUSED unused imports"
            reveal imports src --unused
            exit 1
          fi
          echo "✅ No unused imports"

      - name: Check for circular dependencies
        run: |
          CYCLES=$(reveal imports src --circular --format=json | jq '.count')
          if [ "$CYCLES" -gt 0 ]; then
            echo "❌ Found $CYCLES circular dependencies"
            reveal imports src --circular
            exit 1
          fi
          echo "✅ No circular dependencies"

      - name: Check layer violations
        run: |
          if [ -f .reveal.yaml ]; then
            VIOLATIONS=$(reveal imports src --violations --format=json | jq '.count')
            if [ "$VIOLATIONS" -gt 0 ]; then
              echo "❌ Found $VIOLATIONS layer violations"
              reveal imports src --violations
              exit 1
            fi
            echo "✅ No layer violations"
          fi
```

**Expected result**: CI fails on import quality issues

The same gate without `jq`: `--fail-on findings` exits 1 when the `--circular`, `--unused` or `--violations`
answer has a row (an incomplete answer exits 3 first; the default `--fail-on none` exits 0):

```bash
reveal imports src --circular --fail-on findings
reveal imports src --unused --fail-on findings
```

---

### Workflow 6: Refactoring Safety Check

**Scenario**: Ensure refactoring doesn't introduce cycles

```bash
# Before refactoring
reveal imports src --circular > before_refactor.txt

# Perform refactoring
# - Move functions between modules
# - Reorganize imports
# - Rename modules

# After refactoring
reveal imports src --circular > after_refactor.txt

# Compare
diff before_refactor.txt after_refactor.txt

# If new cycles introduced:
if [ "$(cat after_refactor.txt | grep 'Circular Dependencies:' | awk '{print $3}')" -gt \
     "$(cat before_refactor.txt | grep 'Circular Dependencies:' | awk '{print $3}')" ]; then
  echo "❌ Refactoring introduced new circular dependencies!"
  reveal imports src --circular
  exit 1
fi

echo "✅ Refactoring did not introduce new cycles"
```

**Expected result**: No new circular dependencies

---

## Integration Examples

### Integration 1: Combine with jq

```bash
# Count unused imports by directory
reveal imports src --unused --format=json | \
  jq -r '.unused[] | .file | split("/")[0]' | \
  sort | uniq -c

# Find files with most unused imports
reveal imports src --unused --format=json | \
  jq -r '.unused[] | .file' | \
  sort | uniq -c | sort -rn | head -10

# List unused imports from specific module
reveal imports src --unused --format=json | \
  jq -r '.unused[] | select(.file | startswith("api")) | "\(.file):\(.line) - \(.module)"'

# Extract circular dependency chains
reveal imports src --circular --format=json | \
  jq -r '.cycle_paths[] | join(" -> ")'
```

### Integration 2: Automated Cleanup Script

```bash
#!/bin/bash
# cleanup-unused-imports.sh - Remove unused imports (Python)

set -e

echo "Finding unused imports..."
UNUSED=$(reveal imports src --unused --format=json)
COUNT=$(echo "$UNUSED" | jq '.count')

if [ "$COUNT" -eq 0 ]; then
  echo "✅ No unused imports found"
  exit 0
fi

echo "Found $COUNT unused imports"

# Group by file (paths are relative to the scanned directory, so run from there: cd src)
# Only whole-statement rows are safe to delete; partly-used `from x import a, b` rows keep their used names
UNUSED=$(echo "$UNUSED" | jq -c '{unused: [.unused[] | select((.unused_names // .names) == .names)]}')
FILES=$(echo "$UNUSED" | jq -r '.unused[] | .file' | sort -u)

for file in $FILES; do
  echo "Cleaning $file..."

  # Get unused lines for this file
  LINES=$(echo "$UNUSED" | jq -r ".unused[] | select(.file == \"$file\") | .line")

  # Remove lines (in reverse order to preserve line numbers)
  for line in $(echo "$LINES" | sort -rn); do
    sed -i "${line}d" "$file"
  done
done

echo "✅ Removed $COUNT unused imports"
echo "Run tests to ensure nothing broke!"
```

### Integration 3: Pre-commit Hook

```bash
#!/bin/bash
# .git/hooks/pre-commit - Prevent commits with unused imports

echo "Checking for unused imports..."

UNUSED=$(reveal imports src --unused --format=json | jq '.count')

if [ "$UNUSED" -gt 0 ]; then
  echo "❌ Cannot commit: Found $UNUSED unused imports"
  reveal imports src --unused
  echo ""
  echo "Remove unused imports before committing:"
  echo "  reveal imports src --unused"
  exit 1
fi

echo "✅ No unused imports"
```

### Integration 4: Python Integration

```python
#!/usr/bin/env python3
import subprocess
import json
from pathlib import Path

def get_import_health(path='src'):
    """Get import health metrics using reveal."""
    result = subprocess.run(
        ['reveal', 'imports', path, '--format=json'],
        capture_output=True,
        text=True
    )
    return json.loads(result.stdout)

def get_unused_imports(path='src'):
    """Get unused imports."""
    result = subprocess.run(
        ['reveal', 'imports', path, '--unused', '--format=json'],
        capture_output=True,
        text=True
    )
    return json.loads(result.stdout)

def get_circular_dependencies(path='src'):
    """Get circular dependencies."""
    result = subprocess.run(
        ['reveal', 'imports', path, '--circular', '--format=json'],
        capture_output=True,
        text=True
    )
    return json.loads(result.stdout)

def generate_report(path='src'):
    """Generate import health report."""
    health = get_import_health(path)
    unused = get_unused_imports(path)
    circular = get_circular_dependencies(path)

    report = {
        'summary': health['meta'],
        'issues': {
            'unused_count': unused['count'],
            'circular_count': circular['count']
        },
        'health_score': calculate_health_score(health, unused, circular)
    }

    return report

def calculate_health_score(health, unused, circular):
    """Calculate health score (0-100)."""
    total_imports = health['meta']['total_imports']
    unused_count = unused['count']
    circular_count = circular['count']

    # Deduct points for issues
    score = 100
    score -= (unused_count / total_imports * 100) * 0.3  # 30% weight
    score -= min(circular_count * 10, 50)  # Max 50 points deduction
    return max(0, int(score))

if __name__ == '__main__':
    import sys
    path = sys.argv[1] if len(sys.argv) > 1 else 'src'

    print(f"Analyzing {path}...")
    report = generate_report(path)

    print(f"\n{'='*60}")
    print(f"Import Health Report")
    print(f"{'='*60}\n")
    print(f"  Total Files:   {report['summary']['total_files']}")
    print(f"  Total Imports: {report['summary']['total_imports']}")
    print(f"  Unused:        {report['issues']['unused_count']}")
    print(f"  Circular:      {report['issues']['circular_count']}")
    print(f"  Health Score:  {report['health_score']}/100")
    print()

    if report['health_score'] < 70:
        print("⚠️ Import health needs attention")
        sys.exit(1)
    else:
        print("✅ Import health is good")
```

### Integration 5: Dependency Graph Visualization

```bash
#!/bin/bash
# visualize-imports.sh - Create import graph visualization

set -e

echo "Building import graph..."

# Get circular dependencies
reveal imports src --circular --format=json > cycles.json

# Generate GraphViz dot file
cat > imports.dot <<EOF
digraph imports {
  rankdir=LR;
  node [shape=box];

  // Nodes (files)
EOF

# Add nodes from cycles
jq -r '.cycles[][] | unique' cycles.json | sort -u | while read node; do
  echo "  \"$node\";" >> imports.dot
done

echo "" >> imports.dot
echo "  // Edges (imports)" >> imports.dot

# Add edges from cycles
jq -r '.cycle_paths[] | . as $cycle | range(0; length-1) | "\($cycle[.]) -> \($cycle[.+1])"' cycles.json | while read edge; do
  echo "  $edge [color=red];" >> imports.dot
done

echo "}" >> imports.dot

# Render to PNG
dot -Tpng imports.dot -o import_graph.png

echo "✅ Graph saved to import_graph.png"
```

### Integration 6: Multi-Language Analysis

```bash
#!/bin/bash
# analyze-multilang.sh - Analyze imports across languages

echo "Analyzing Python..."
reveal imports src --unused --format=json > python_unused.json

echo "Analyzing JavaScript..."
reveal imports frontend/src --unused --format=json > js_unused.json

echo "Analyzing Go..."
reveal imports cmd --unused --format=json > go_unused.json

# Aggregate results
cat python_unused.json js_unused.json go_unused.json | \
  jq -s '{
    total_unused: map(.count) | add,
    by_language: [
      {language: "Python", count: (.[0].count // 0)},
      {language: "JavaScript", count: (.[1].count // 0)},
      {language: "Go", count: (.[2].count // 0)}
    ]
  }'
```

---

## Performance & Best Practices

### Performance Characteristics

| Operation | Speed | Scalability |
|-----------|-------|-------------|
| Import extraction | Fast | Linear O(n) files |
| Graph construction | Fast | O(n) imports |
| Unused detection | Medium | O(n*m) cross-reference |
| Circular detection | Medium | O(n+e) graph traversal |
| Layer validation | Fast | O(n) imports |

### Performance Tips

1. **Scope analysis**
   ```bash
   # Good: Analyze specific directory
   reveal imports src --unused

   # Bad: Analyze entire project including tests, docs, etc.
   reveal imports . --unused
   ```

2. **Use JSON for large results**
   ```bash
   # Fast: JSON output, pipe to jq
   reveal imports src --unused --format=json | jq '.count'

   # Slow: Text output for 1000s of results
   reveal imports src --unused
   ```

3. **Cache results**
   ```python
   # Cache import graph (expensive to build)
   @cache(ttl=300)  # 5 minutes
   def get_import_health():
       return get_imports('src')
   ```

4. **Progressive checks**
   ```bash
   # Check overview first (fast)
   reveal imports src

   # Then specific checks if needed
   if has_cycles; then
     reveal imports src --circular
   fi
   ```

### Best Practices

1. **Regular cleanup**
   - Run `--unused` weekly in development
   - Add to PR review checklist
   - Automate in CI/CD

2. **Monitor cycles**
   - Check `--circular` during refactoring
   - Track cycle count over time
   - Break cycles before they multiply

3. **Layer enforcement**
   - Define layers in `.reveal.yaml`
   - Add `--violations` to CI
   - Review violations during design

4. **Multi-language projects**
   - Analyze each language separately
   - Aggregate results for reporting
   - Use consistent tooling

---

## Troubleshooting

### Issue: "Path not found: src"

**Problem**: Directory doesn't exist or wrong path

**Solution**:
```bash
# Check path exists
ls -la src

# Use correct relative path
reveal imports ./src

# Or absolute path
reveal imports /absolute/path/to/src
```

### Issue: No unused imports detected (but there are some)

**Problem**: Symbol extraction missed references

**Solution**:
```bash
# Check file is being analyzed
reveal imports src --format=json | jq '.meta.total_files'

# Verify import is actually unused (not in __all__)
grep -n "from module import unused" src/file.py
grep -r "unused" src/

# Report false negatives on GitHub
```

### Issue: Circular dependency not detected

**Problem**: TYPE_CHECKING imports are ignored (by design)

**Solution**:
```python
# These are NOT runtime cycles (ignored)
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from module import Class

# This IS a runtime cycle (detected)
from module import Class
```

### Issue: Layer violations not working

**Problem**: No `.reveal.yaml` configuration

**Solution**:
```bash
# Create .reveal.yaml with layer rules
cat > .reveal.yaml <<EOF
architecture:
  layers:
    - name: presentation
      paths: [api]
      allow_imports: [models]
    - name: domain
      paths: [models]
      deny_imports: [api]
EOF

# Then run check
reveal imports src --violations
```

---

## Limitations

An answer says when it may be short although the scan succeeded. These are lines in text and
`meta.warnings` entries in JSON, and they do not change the exit code:

| Warning `type` | Said on | When |
|---|---|---|
| `autoload_regime` | every view | a Rails, Django or Laravel project, whose code loads by naming convention, or a Spring project, whose beans are found by classpath scanning |
| `convention_autoload` | graph views | a Ruby scan where few files declare a `require` (Zeitwerk suspected) |
| `unresolved_imports` | an empty `--importers` list | an import inside the project resolved to no file |
| `root_inferred` | `--importers` | no project marker was found, so only the target's directory was scanned |
| `module_level_importers` | one Swift file's `--importers` | Swift imports name modules, not files |

Under any of the first four, or a partial scan, an empty list reads `... observed; ... may be
incomplete` instead of `... found`.

Required directory-enumeration failures appear in JSON warning metadata and once
in text across Imports query modes. Surviving imports remain available, but zero
observed cycles, unused imports or entry points cannot establish a clean graph.
Diagnostics identify failed directories; the number of missing files is unknown.
A directory that cannot be read can hide edges even when the count of scanned files is
unchanged, so a scan that lost one neither reads nor writes the graph cache, and every view
exits 3 with an `analysis_incomplete` warning. That includes a narrower target (a
subdirectory, a file, `--scope path`), whose imports are resolved against the whole
project. A single file that fails outside a narrower target is different: the target's
answer is complete and exits 0 (the default listing counts the file in
`meta.files_failed_outside_target_count`; `--external` and `--unused` do not read it); the
views that read the whole project (`--importers`, fan-in, cycles) exit 3, as above.

To resolve an import, reveal may look inside gitignored directories and files your patterns
exclude, though it does not scan them as sources. Directories you exclude and reveal's own
ignore rules are omitted on purpose; a directory that could not be read is reported as loss,
not as an omission.

The I002 check rule builds its project root through the same analysis service and
reads the default `--circular` view (load-time edges to files under the scan root), so
the files it flags are the members of `--circular`'s groups at that root, one finding per
file per group, in the languages where a load-time cycle breaks the program (Python,
JavaScript/TypeScript, PHP, Lua, Ruby; W-CAP-3 names the rest). It also
reports a directory it could not read, among the sources or where it resolves imports, so
an empty cycle list from such a scan is incomplete, not clean; such a graph is not written
to the disk cache. A graph with loss is reused only within the same run (for the per-file
checks of one `reveal check`); the next MCP request builds it again. A complete graph is
reused across MCP requests while its files' paths, modification times and sizes are
unchanged, which does not prove their contents are.

1. **Language support**
   - ✅ Fully supported (incl. `--unused`): Python, JS/TS, Go, Rust
   - 📦/📝 Every other language in [Supported Languages](#supported-languages): listing/graph only, `--unused` not checked
   - ⚠️ Partial: Dynamic imports (`__import__`, a computed `require(x)`)
   - ❌ Not supported: Custom import mechanisms

2. **Dynamic dispatch (all languages)**
   - All query modes analyse static imports only — the graph is built from `import`/`require`/`use` declarations in source
   - Dynamic loading is invisible regardless of language: Python `importlib.import_module`, JS/TS `require(variable)`/`import(variable)` (a string literal is an edge), Java `Class.forName`, Ruby `autoload`, plugin registries, CLI subcommand dispatch tables, etc.
   - **Effect on fan-in**: dynamically-loaded files show lower fan-in than their true importer count
   - **Effect on entrypoints**: dynamically-loaded files appear as false-positive entry points (fan-in=0)
   - **Effect on unused**: dynamically-imported symbols may be flagged as unused
   - **Effect on circular**: cycles that pass through a dynamic call are not detected
   - This is a fundamental property of static analysis, not a Reveal limitation specifically

3. **Type-only imports**
   - `TYPE_CHECKING` imports are not counted as cycles
   - `--unused` skips `TYPE_CHECKING` imports, names listed in `__all__` and lines marked `# noqa`

4. **Layer violations**
   - Requires `.reveal.yaml` configuration
   - Manual rule definition required (`allow_imports` / `deny_imports` per layer)
   - Violations carry no line number

5. **Performance**
   - Large codebases (10k+ files) can be slow
   - Unused detection is O(n*m) complexity
   - Consider scoping analysis to specific directories

6. **Re-exports**
   - `__all__` exports are correctly handled
   - `*` imports cannot be fully validated
   - May have false positives for barrel files

---

## Tips & Best Practices

### 1. Start with Overview

```bash
# Always check overall health first
reveal imports src

# Then drill into specific issues
reveal imports src --unused
reveal imports src --circular
```

### 2. Use Verbose for Details

```bash
# Summary (first 10 results)
reveal imports src --unused

# Full list
reveal imports src --unused --detail full
```

### 3. Automate in CI/CD

```bash
# Add to .github/workflows/ci.yml
- name: Check import quality
  run: |
    reveal imports src --unused --format=json | jq -e '.count == 0'
    reveal imports src --circular --format=json | jq -e '.count == 0'
```

### 4. Track Metrics Over Time

```bash
# Daily import health snapshot
reveal imports src --format=json | \
  jq '{date: now, files: .meta.total_files, imports: .meta.total_imports, cycles: .meta.has_cycles}' \
  >> import_metrics.jsonl
```

### 5. Fix Cycles Immediately

```bash
# Don't let cycles accumulate
# Fix them as soon as they appear
reveal imports src --circular

# If found, refactor immediately:
# - Extract interface
# - Dependency injection
# - Inversion of control
```

### 6. Review Unused Before Removal

```bash
# Not all "unused" imports are truly unused
# Check for:
# - Re-exports (__all__)
# - Type hints (TYPE_CHECKING)
# - Side-effect imports

reveal imports src --unused --detail full | \
  grep -v "__all__" | \
  grep -v "TYPE_CHECKING"
```

### 7. Combine with Other Adapters

```bash
# Find complex files with circular dependencies
reveal ast src --where 'complexity>10' --format=json | \
  jq -r '.results[].file' | sort -u | while read file; do
    reveal imports "src/$file"
  done
```

---

## Related Documentation

- **AST Adapter**: `AST_ADAPTER_GUIDE.md` - Code structure analysis (find complex code)
- **Metrics Adapter**: [METRICS_ADAPTER_GUIDE.md](METRICS_ADAPTER_GUIDE.md) - Codebase metrics and hotspots
- **Reveal Overview**: `../../../README.md` - Full reveal documentation

---

## FAQ

### Q: How accurate is unused import detection?

**A**: Very accurate for most cases:
- ✅ Detects: `import os` (never used)
- ✅ Detects: `from typing import Dict` (never used)
- ✅ Skipped: `TYPE_CHECKING` imports, names listed in `__all__`, lines marked `# noqa`
- ❌ False negative: Dynamic imports (`__import__("module")`)

### Q: Can I ignore specific unused imports?

**A**: Yes, use comments:

```python
# Python
from module import unused  # noqa: F401

# JavaScript
import unused from 'module';  // eslint-disable-line no-unused-vars
```

### Q: Why are TYPE_CHECKING imports not flagged as unused?

**A**: `TYPE_CHECKING` imports are type hints only, not runtime dependencies. They don't cause circular dependencies and are intentionally ignored.

```python
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from module import TypeOnly  # Not flagged as unused (correct)
```

### Q: How do I fix circular dependencies?

**A**: Three main approaches:

1. **Extract interface**: Move shared types to separate module
2. **Dependency injection**: Pass dependencies as parameters
3. **Inversion**: Make one module depend on abstraction

See [Workflow 2](#workflow-2-detect-and-fix-circular-dependencies) for detailed examples.

### Q: Can I use this on projects with multiple languages?

**A**: Yes! Analyze each language separately:

```bash
# Python
reveal imports backend/src --unused

# JavaScript
reveal imports frontend/src --unused

# Go
reveal imports services/cmd --unused
```

### Q: What about dynamic imports / lazy loading?

**A**: All query modes cover static imports only. Dynamic dispatch is not tracked in any language:

| Language | Not tracked |
|----------|-------------|
| Python | `importlib.import_module(x)`, `__import__(x)` |
| JavaScript/TypeScript | `require(variable)`, `import(variable)` |
| Java | `Class.forName(name)` |
| Ruby | `autoload`, `require variable` |
| Any | Plugin registries, CLI dispatch tables, framework loaders |

The practical effect: files loaded this way appear with lower fan-in than their true importer count, and show up as false positives in `--entrypoints`. This is a fundamental property of static analysis — every import analysis tool shares this limitation.

Every `--entrypoints` run ends with a reminder: `Note: static imports only — files loaded via dynamic dispatch (importlib, require(variable), Class.forName, autoload, etc.) are false positives here.` It does not say which files those are.

### Q: How often should I check import health?

**A**: Recommended schedule:
- **Weekly**: Manual check during development
- **Per PR**: Automated check in CI/CD
- **Monthly**: Comprehensive audit with reports

### Q: Can I configure layer rules per team/project?

**A**: Yes, use `.reveal.yaml` in each project root (the nearest one above the scanned path
applies). Each layer needs `allow_imports` (possibly `[]`) or a non-empty `deny_imports`; a layer with
only `paths` is an error. Paths below are for `reveal imports src --violations`:

```yaml
# Project A (microservice)
architecture:
  layers:
    - name: api
      paths: [api]
      allow_imports: [models]
    - name: domain
      paths: [models]
      deny_imports: [api]

# Project B (monolith)
architecture:
  layers:
    - name: presentation
      paths: [web, cli]
      allow_imports: [services, entities]
    - name: application
      paths: [services]
      allow_imports: [entities]
    - name: domain
      paths: [entities]
      deny_imports: [web, cli, services]
```

### Q: What if analysis is slow?

**A**: Optimize scope:

```bash
# Good: Specific directory
reveal imports src --unused

# Bad: Entire project
reveal imports . --unused

# Good: Exclude tests
reveal imports src --unused

# Bad: Include tests (often have many unused test fixtures)
reveal imports src --unused && reveal imports tests --unused
```

### Q: Can I get diffs between branches?

**A**: Yes, compare JSON outputs:

```bash
# Main branch
git checkout main
reveal imports src --circular --format=json > main_cycles.json

# Feature branch
git checkout feature/new-code
reveal imports src --circular --format=json > feature_cycles.json

# Compare
diff <(jq '.count' main_cycles.json) <(jq '.count' feature_cycles.json)
```

### Q: How do I integrate with pre-commit?

**A**: Add to `.pre-commit-config.yaml`:

```yaml
repos:
  - repo: local
    hooks:
      - id: check-imports
        name: Check import quality
        entry: bash -c 'reveal imports src --unused --format=json | jq -e ".count == 0"'
        language: system
        pass_filenames: false
```

---

## Version History

- **v1.0** (2025-02-14): Initial comprehensive guide
  - All 4 output types documented
  - Multi-language support (Python, JS/TS, Go, Rust, Java, C++, etc.)
  - Unused import detection
  - Circular dependency detection
  - Layer violation checking
  - 6 complete workflows
  - Integration examples (jq, Python, CI/CD, pre-commit)
  - Performance optimization tips
  - 52 references consolidated

## See Also

- [GIT_ADAPTER_GUIDE.md](GIT_ADAPTER_GUIDE.md) - Git repository analysis
- [QUICK_START.md](../QUICK_START.md) - General reveal usage reference
