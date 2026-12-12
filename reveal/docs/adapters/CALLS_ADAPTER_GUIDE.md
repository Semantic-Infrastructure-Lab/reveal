---
title: Calls Adapter Guide (calls://)
category: guide
beth_topics:
  - reveal
  - call-graph
  - calls-adapter
  - ast-adapter
  - static-analysis
---
# Calls Adapter Guide (calls://)

**Adapter**: `calls://`
**Purpose**: Cross-file call graph queries — find callers of any function across your entire project
**Type**: Analysis adapter (project-level index)
**Output Formats**: text, json, dot (Graphviz)

## Table of Contents

1. [Quick Start](#quick-start)
2. [Syntax](#syntax)
3. [How It Works](#how-it-works)
4. [Query Parameters](#query-parameters)
5. [Output Formats](#output-formats)
6. [Workflows](#workflows)
7. [Call Graph in ast://](#call-graph-in-ast)
8. [Limitations](#limitations)
9. [Performance & Caching](#performance--caching)
10. [FAQ](#faq)
11. [Retired spellings](#retired-spellings)
12. [Related Documentation](#related-documentation)

---

## Quick Start

```bash
# Who calls validate_item anywhere in the project? (reverse lookup)
reveal calls src/ --callers validate_item

# What does validate_item call? (forward lookup)
reveal calls src/ --callees validate_item

# ... and what those call, level by level (not measured beyond depth 1: W-CALLS-9)
reveal calls src/ --callees validate_item --depth 2 --detail full

# Include callers-of-callers (2 levels deep)
reveal calls src/ --callers validate_item --depth 2

# Graphviz dot output (pipe it to dot for SVG/PNG: | dot -Tsvg > call_graph.svg)
reveal calls src/ --callers main --format dot

# Per-function calls/called_by fields of one file (reveal ast — no project index)
reveal ast src/auth.py --kind function --format json
```

`--target` and `--root` are retired spellings (see [Retired spellings](#retired-spellings)): they still
answer, with a note naming `--callers` and `--callees NAME --depth N`.

**Why use calls://?**
- **Impact analysis**: Before changing a function, find all callers across the codebase
- **Understand behaviour**: Find what a function calls to trace its dependencies
- **Trace execution paths**: Follow call chains to understand how a feature triggers
- **Dead code detection**: A function with no callers may be unused
- **Visualize architecture**: Export call graphs to Graphviz for documentation

---

## Syntax

```
# Reverse lookup: who calls function X? (the retired --target is the same)
reveal calls <path> --callers <name> [--depth N] [--format <fmt>]

# Shorthand (colon syntax): same as --callers, only when no mode is given
reveal calls <path>:<name>

# Forward lookup: what does function X call? FILE:X picks one file's definitions
reveal calls <path> --callees <name>|<file>:<name> [--depth N] [--detail normal|full] [--format <fmt>]

# Ranking: most-called functions in the project
reveal calls <path> --sort=-callers [--limit N]
```

| Component | Description |
|-----------|-------------|
| `path` | Directory (or file) to index — typically `src/` or `.` |
| `callers` | Function name to find **callers of** (reverse lookup); `target` is its older name |
| `callees` | Function name, or `FILE:NAME`, to find **callees of** (forward lookup) |
| `rank` | Set to `callers` to rank the functions and classes the path defines by in-degree (coupling metrics) |
| `top` | Max results for `?sort=-callers` (default: 10; `0` = all) |
| `depth` | Levels for `?callers` and `?callees` (default: 1, max: 5) |
| `detail` | `?callees` only: `full` adds each reached definition's params and effects |
| `format` | Output format: `text` (default), `json`, or `dot` (Graphviz) |

### Colon Shorthand

The colon syntax `reveal calls path:name` is equivalent to `reveal calls path --callers name`. Reveal detects that the portion before the colon is an existing filesystem path and the portion after is a bare name (no slashes), and automatically routes it as the callers mode. With an explicit mode (`reveal calls src/a.py:main --callees x`) it names a second mode and exits 2; it used to ignore `:main` silently:

```bash
# These are equivalent:
reveal calls src/auth.py:validate_token
reveal calls src/ --callers validate_token

# Works with directories too:
reveal calls src:validate_token
reveal calls src/ --callers validate_token
```

### Examples

```bash
# Direct callers of process_batch (reverse lookup)
reveal calls src/ --callers process_batch

# What does process_batch call? (forward lookup)
reveal calls src/ --callees process_batch

# Callers-of-callers (2 levels)
reveal calls src/ --callers process_batch --depth 2

# Full transitive tree (5 levels max)
reveal calls src/ --callers entry_point --depth 5

# Graphviz for visual diagram (| dot -Tsvg > main_callers.svg)
reveal calls src/ --callers main --format dot

# JSON for programmatic use
reveal calls src/ --callers validate_item --format json

# Whole-project index (use . for current dir)
reveal calls . --callers my_function
```

---

## How It Works

JSX component uses are typed source references, not runtime invocation proof.
`<Button/>`, paired tags and namespace components contribute records marked
`relationship: jsx_reference`, with `reference_lines`; an expression that is also
called has `call_and_jsx_reference`. Intrinsic tags and template strings contribute
no component edge. Named render functions and `memo`/`forwardRef` function values
retain their existing owners, including named function expressions whose inner
name differs from the wrapped variable, `memo(fn, areEqual)` with a comparator,
`React.memo`, `memo(forwardRef(fn))` and `Object.assign(wrapper(fn), {...})`. Any other
plain call with exactly one function-literal argument (`withFallback("X", fn)`) names that
function after the variable only when the same file calls or constructs the name, or uses it as
a capitalised JSX tag (`<X/>`); otherwise the variable holds a value (`const t = setTimeout(fn)`,
`const store = derived(fn)`) and is not listed as a function, so a function a project only
exports or passes around is not listed either. A callback passed to an array method (`xs.map(x => <B/>)`)
is not a component, so its references belong to the function that runs the `map`. The nearest tracked function owns nested
callback references, and an unnamed callback (`it`, `describe`, `beforeEach`, hooks)
belongs to the smallest tracked element that contains it, as call sites do; a deferred
body with no tracked element around it is marked
`<anonymous>` and excluded from module callers. Only references outside deferred
bodies belong to `<module>`. Class-field initializer references keep class
source ownership and are outside JSX reference navigation (calls in the initializer have the field as caller); render methods remain indexed. Imported aliases are resolved through the shared
name-resolution seam. Callees and trace use the same references; callees text labels a name that is only rendered
`(JSX reference)` and a name that is both called and rendered `(includes JSX reference)`. Callers text
names each kind of site: `[call line 3, JSX line 4]` (JSON: `call_lines` and `reference_lines`), `[JSX line 6]`,
and `[lines 4, 6]` for a caller that calls the name more than once (one record per caller, see
Limitations). `--view effects --transitive` follows a
render-only reference as a hop (rendering a child runs it) and labels it `(JSX render)`; the `chain` of
the JSON findings ends in `<Child/>`. Dynamic render scheduling, Angular/HTML strings and Vue/Svelte
navigation remain outside this relationship model. Known limit: a scope is identified by its name and line, so two same-named functions
on one line (minified or generated code) are one scope and share each other's JSX references. The existing conservative
`uncalled` suppression remains separate from caller attribution.

The `calls://` adapter builds a **project-level callers index** from all code files under the given path:

1. **Collect structures** — runs the same analysis as `ast://` on every code file in the directory
2. **Build inverted index** — maps each callee name → list of (file, caller, caller_def_line, call_lines) caller records
3. **Cache by mtime** — the index is cached per directory; any file change triggers a rebuild
4. **BFS traversal** — for `depth > 1`, performs a breadth-first walk up to `depth` levels of callers

```
callee → [(file, caller_func, caller_def_line, call_lines), ...]
```

**Callee normalisation**: `self.foo` is normalised to `foo` for lookup. The original call expression (`self.foo`) is preserved in the `call_expr` field of each result record.

---

## Query Parameters

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `callers` | string | — | Function name to find **callers of** (reverse lookup). A bare name: `callers=FILE:NAME` exits 2, because the callers index has no file filter |
| `callees` | string | — | Function name, or `FILE:NAME` for the definitions in one file, to find **callees of** (forward lookup). Depth 1 lists each definition's calls (`matches`); depth 2-5 walks level by level (see [`callees`](#callees)) |
| `detail` | normal or full | normal | `?callees` only: full adds `params` and `effects` to every definition the walk reaches (`definitions[]`); with any other mode it exits 2. Not measured (W-CALLS-9) |
| `sort` | string | — | `-callers` selects the existing in-degree ranking operation |
| `uncalled` | flag | — | Retired (D8): lists functions/methods with no static callers, with no confidence; use `?callers=NAME` for one function (see [Retired spellings](#retired-spellings)) |
| `limit` | integer | 10 for ranking, all for `?uncalled` | Max results for `?sort=-callers` or `?uncalled`; `0` = all; a negative or non-whole value exits 2. Zero is truly uncapped; walk modes retain their existing warning instead of cutting graph rows |
| `depth` | integer | 1 (the retired `?root`: 2) | Levels for `?callers` and `?callees` (and the retired `?root`): a whole integer 1–5 (1 = direct only); `depth=0`, `depth=6`, `depth=abc` or `1.5` exits 2 (`depth must be 1..5, got N` for a whole number outside the range). A callee walk beyond depth 1 is not measured (W-CALLS-9) |
| `builtins` | boolean | `false` | Include Python builtins in output (applies to `?callees` at every depth, the retired `?root` and `?sort=-callers`); in `?sort=-callers` also ranks names the scan does not define, such as library methods |
| `format` | string | `text` | Output format: `text`, `json`, or `dot`; another value exits 2 |
| `root` | string | — | Retired: use `callees=NAME&depth=N`, the same walk (`?root` defaults to depth 2). A replaced-by note is printed. Root function name (or `FILE:NAME`) for a level-by-level callee walk. Every matching definition is a starting point and each definition is expanded once, at the shallowest level it is reached. Every call site of an expanded definition is an edge (`call_expr`), including one to a definition already reached, which has `expanded: false`. A callee name that several definitions share, with none in the caller's file or imports, is listed as `ambiguous` with its candidates and not expanded. Totals count edges: `total_edges` = `total_resolved` (ambiguous included, also counted in `total_ambiguous`) + `total_unresolved` |
| `modules` | boolean | `false` | Retired: a module-level graph, one edge per import that resolves under the path (`imports://<path>?importers&scope=path`, no call count; see [Retired spellings](#retired-spellings)) |
| `external` | boolean | `false` | Retired, with `modules`: importers from the whole project root (`scope=root`) |
| `test-framework` | boolean | `false` | Include test-framework entrypoints as callers in `?sort=-callers`, and as dead-code candidates in `?uncalled` |
| `tests` | `include` or `exclude` | `include` | Test/support files, selected by the shared project test/support policy (conventional names plus `test_layout.additional_paths`): `include` them (default) or `exclude` them from `--callers`, `--callees`, and `--uncalled` answers |
| `exclude` | pattern, repeatable | — | The the walk's scope, the same as `--exclude PATTERN`: matching files and directories are not scanned, combined with `REVEAL_IGNORE` and config `ignore`; a file target needs no pruning and answers as without it; an empty pattern exits 2. |

> Exactly one of `callers`, `callees`, `sort`, `uncalled` or `modules` per request (the retired
> `root` counts as a selector too; the retired `target` is `callers` under its older name). The `path:name` shorthand is the
> callers mode, so with any other mode it exits 2. Two modes exit 2 and name both;
> before calls was a declared noun they resolved silently by a hidden precedence. No mode exits 2.
> Values are typed, never coerced: `callers=123` is the name `123`; a malformed value (`depth=abc`,
> `top=-1`, `rank=often`, `type=klass`, `builtins=maybe`) exits 2 naming the parameter. Boolean
> keys take `true/false/yes/no/1/0` or bare presence.

Canonical `sort=-callers`, `limit=N` and `kind=KIND` share their declared
CLI/URI/API binding. Legacy `rank=callers`, `top=N` and `type=KIND` keep working
with one replaced-by note until the cut. Equal cap aliases coalesce; conflicting
values exit 2. `target` is `callers` spelled the old way: the same name twice is one value, two names exit 2.

`kind=function` retains the module-function selection for `uncalled`.
`kind=method` retains the current unfiltered function-and-method population;
it does not promise method-only results. No population changed.
`detail=normal|full`; the older valueless `--detail` (`?detail`) and `true`/`false` are deprecated and work until 1.0 with a note naming `--detail full` (`--detail normal`).
`--max-items` remains a separate output budget: zero means an empty page,
whereas `limit=0` is uncapped. `where`, `match`, `offset`, `since` and `until`
are unsupported on Calls and reject with per-symbol lookup guidance.
`format=dot` is `--format dot` on the subcommand (only calls and imports offer `dot`). Ranking keeps
its existing URI-format behavior; use global `--format json` for ranked JSON.

### Python API

```python
from reveal.api import query
answer = query("calls://src", callers="validate_item", depth=2)
```

Canonical keyword controls override validated URI values before the mode is selected.
Explicit `False` and `0` retain their meanings; `None` restores the declared default
(and clears an optional mode selector). Unknown keywords raise `TypeError` and malformed
values or contradictory effective modes raise `ValueError`. Direct `CallsAdapter` calls
supply controls through constructor `params=` and then call `get_structure()` without
keywords.

### Subcommand and exit codes

`reveal calls <path>` takes the same parameters as flags (`--callers NAME`, `--callees NAME`, `--depth N`, `--detail full`, `--sort=-callers`, `--limit N`, `--uncalled`, `--type KIND`, `--modules`,
`--external`, `--builtins`, `--test-framework`, `--tests {include,exclude}`, and the retired `--target`/`--root`, which print the
same note as `?target=`/`?root=`); both spellings give equal JSON through one execution path. `?format=dot` is `--format dot`. Details: [SUBCOMMANDS_GUIDE](../guides/SUBCOMMANDS_GUIDE.md#reveal-calls--cross-file-call-graph).

| Exit | Meaning |
|------|---------|
| 0 | Complete answer (an empty one included: a defined function with no callers, or a name with call sites and no definition, such as a library function) |
| 2 | Rejected before analysis: two modes, no mode, a malformed value, a missing path, `callers=FILE:NAME`, `detail` outside `callees`. Also a complete answer whose name names nothing: `callees` finds no definition, or `callers` finds no definition and no call site (`error`: "Function 'X' not found in PATH"; the empty answer is still printed). A tree `.gitignore` hid is never absent (0, with `scope_hidden`), nor is a tree with a file tree-sitter read only through error recovery (3: the recovered region may hold the definition) |
| 3 | Required analysis or output incomplete: a file or directory could not be read, or a file has syntax tree-sitter could only recover from, so its callers and callees may be missing (the answer is still printed with its `analysis_failed`/`parse_recovered`/`analysis_incomplete` warning, naming the files), or a requested `--output json=PATH` could not be written |

`--fail-on` accepts `none` only: calls reports facts, not findings.

### `callers`

Reverse lookup — who calls this function? The bare function name, no file qualifier needed:

```bash
# Bare name (most common)
reveal calls src/ --callers validate_item

# Method names work the same way
reveal calls src/ --callers process
```

In JS/TS a call inside an anonymous callback that no listed function, method or class contains
(`app.get('/', (req) => helper(req))`, `setTimeout(() => helper())`) is reported under the caller `<module>`, as is
a file that only holds such calls. The callback runs later, not at load: `<module>` here means "no named scope owns it".
In JS/TS the initializer of a class field (`x = helper()`, `_save = debounce(async () => helper())`) is a scope of its
own: the field is the caller, named like a method (`x`, `_save`), never `<module>`. The record has `caller_kind: class_field`,
the field's line as `caller_def_line`, and the calls inside the initializer as `call_lines`. A field that holds a function
(`f = () => helper()`) is a listed method as before, and a call inside a method stays that method's.

### `callees`

Forward lookup — what does this function call? Scans all definitions of the function name across the project:

```bash
# What does validate_item call? (builtins hidden by default)
reveal calls src/ --callees validate_item

# Include Python builtins (len, str, sorted, ValueError, open, eval, etc.)
reveal calls src/ --callees validate_item --builtins

# Useful when a function is defined in multiple files
reveal calls src/ --callees handle_request
```

Python builtins (`len`, `str`, `sorted`, `ValueError`, `open`, `print`, etc.) are hidden by default — they add noise without revealing project structure. Use `?builtins=true` when you specifically want to audit dangerous builtins like `eval`, `exec`, or `open`.

`FILE:NAME` picks the definitions in one file (`?callees=pkg/util.py:fmt`); a relative `FILE`
matches the trailing path parts.

**Depth 2-5 (a callee walk).** `&depth=N` walks level by level from every definition of the
name. Each definition is expanded once, at the shallowest level it is reached; every call site of
an expanded definition is an edge (call text de-duplicated per definition), including one to a
definition already reached (`expanded: false`). A call resolves within the caller's language family
to its one definition, else to a same-file one or the one its imports name, else it is `ambiguous`
with its `candidates` and not expanded. A call whose qualifier or bare name is bound only by imports
that `imports://` resolves to no project file (`json.loads`, `readFileSync` from `'fs'`, `pytest.raises`
from an installed package) is external, never a project function of the same name, unless the
import's verdict could not place it (no `go.mod`, a monorepo package root): then it reaches only a
definition where the import names it, by its language (a Python module path, a Go package directory,
a Rust item's module: `use write::write_to_db` reaches `write.rs`). An import that is in the project
by its verdict or its relative spelling (Rust `crate::` in a crate with no `Cargo.toml`) blocks
nothing when resolution misses it. A qualifier the calling function declares itself (a parameter or
local `src` in `src.MapType()`, beside `import "cmd/internal/src"`) is that value, so no import binds
it there. A JS/TS call through a language global nothing imports (`Math.max`, `JSON.parse`) reaches no
project definition outside the caller's file, and a class field holding an object
(`static max = new OffsetPair()`) is a caller but never a callee. `?callers=` applies the same rules.
A bare call to a name the file itself defines reaches that definition. Imports resolve as `imports://` resolves them for
the walked directory (from its project root, so a `tsconfig.json` alias above it counts, whether the
directory is spelled `.`, `pkg` or an absolute path), but only the walked
directory's files are read, plus, outside it, the files of languages whose package or namespace
declarations other files resolve through (C#, Java, Kotlin, Scala, PHP, Swift, Ruby). An import that binds no
name (`#include`, Ruby `require`, C# `using`) binds nothing here. The answer keeps type `calls_callees` and its depth-1
`matches`, and adds `depth`, `levels[].callees[]` (one per edge: `caller`, `caller_file`,
`caller_def_line`, `call_lines`, `call_expr`, `callee`, `resolved`, `callee_file`/`callee_def_line` or `ambiguous` and
`candidates`, `relationship` and `reference_lines` for a JSX use, `expanded`), `definitions[]` (every definition reached: `name`, `file`, `line`,
`level`, 0 for the roots, and `expanded`), the edge totals (`total_edges` = `total_resolved` +
`total_unresolved`; `total_ambiguous` counts resolved edges with several candidates) and a
`walk_rule` stating all of this (text: a `Rules:` pointer to JSON). `&detail=full` adds `params` and `effects` to each
definition, also at depth 1. Text is a depth-indented tree: `[external]`, `[ambiguous: N ...]`,
and `(expanded above)` / `(expanded below)` for a definition whose calls are listed elsewhere.

**Callee records name each line.** A definition record (`matches[]`, `definitions[]`, `candidates[]`) has `line`, the
definition line (a decorated function: its first decorator line; `<module>`: 1, as on a callers record). A match also
has `call_lines_by_callee`: call text -> the sorted lines of its calls, keyed exactly like `calls` (builtins hidden from
both alike); a name it only renders as JSX maps to `[]`, its JSX lines are `references[].line`. A walk edge names both
definition lines, `caller_def_line` and `callee_def_line`, and carries `call_lines`, the lines of that call in the
caller: the same list the callers record of that (caller, call text) holds; a JSX use adds `reference_lines`. Text puts
the lines beside each callee (`→ target [lines 7, 9]`, `→ Btn (includes JSX reference) [call lines 8, 11, JSX line 10]`,
`→ Btn (JSX reference) [JSX line 6]`); the trailing `file:line` of a walk row is the callee's definition. Because
`<module>`'s line is 1, it comes first among its file's definitions wherever the walk orders them by file and line
(its roots and candidates).

Parameter names are syntax facts carried from the analyzer, not parsed from the display
signature. Qualified forms cover Python, JavaScript/TypeScript/TSX, Go, Rust, Java, C#,
PHP, Ruby, C and C++. `params: []` means a known empty list; `params: null` (text:
`unavailable`) means the language or binding shape is not qualified. Other languages,
legacy structures without these facts, and unsupported forms explicitly decline parameter
names. Trace uses the same facts. This is syntax conformance coverage, not a parameter
accuracy measurement.

No oracle scores a callee walk beyond depth 1 or `detail=full`'s params and effects in any language:
those answers carry W-CALLS-9 ("... not measured in any language"), and `walk_rule.measured` is
`{depth_1: true, beyond_depth_1: false, detail: false}`. The callees snapshot measures depth-1 call
lists only.

```bash
reveal calls src/ --callees handle_request --depth 3
reveal calls src/ --callees handle_request --detail full --format=json   # each definition's effects: .definitions[].effects
```

> `?builtins` applies to both `?callees` (forward lookup) and `?sort=-callers`. The `?callers` (reverse lookup) is unaffected — callers of builtins are always shown.

### `rank`

Rank the functions, methods and classes defined under the path by how many unique callers they have (in-degree coupling metric). Zero new infrastructure — uses the same cached index as `?callers`, and each count is what `?callers=NAME` reports for that name. Called names the scan does not define (library methods such as `dict.get` or `list.append`, stdlib classes, builtins) are counted in `undefined_callees` and not ranked; `builtins=true` ranks every name the index records instead, under each spelling it is keyed by. Matching is by name, so a defined method named like a library method (`get`) also collects that library method's calls, except where an import says otherwise: a call whose qualifier or bare name is bound only by imports that reach no file defining the name (`json.loads`, `ts.createProgram`, `join` from `os.path`) is no caller of the project's `loads`, `createProgram` or `join`. It stays under its own text, or a bare one under its import's spelling (`os.path.join`), which `builtins=true` lists; callee resolution reads the same rule.

```bash
# Top 10 most-called functions
reveal calls src/ --sort=-callers

# Top 20, every called name including builtins and library methods
reveal calls src/ --sort=-callers --limit 20 --builtins
```

Output:

```
Most-called functions: src/
Ranking by:            unique callers of each function, method or class defined under the path, …
Showing:               10 of 87 called definitions
Not ranked:            412 called names defined elsewhere (library methods, builtins)

  validate_item  (5 callers)
    utils/auth.py:42  check_token
    api/routes.py:18  post_handler
    api/routes.py:31  put_handler
    workers/batch.py:9  run_job
    workers/batch.py:55  process_item

  parse_config  (3 callers)
    …
```

High in-degree = potential coupling hotspot. Functions at the top are load-bearing — changes ripple wide.

### `depth`

Expands callers transitively (level 1 = direct callers, level 2 = callers of those callers, etc.),
or walks callees level by level (see [`callees`](#callees)):

```bash
reveal calls src/ --callers validate_item --depth 1   # default — direct callers
reveal calls src/ --callers validate_item --depth 2   # direct + their callers
reveal calls src/ --callers validate_item --depth 5   # up to 5 levels deep (capped)
```

---

## Output Formats

### Text (default)

Human-readable summary with file path, line, and caller context:

```
Rules: --format json (walk_rule.text, meta.warnings)
Callers of: validate_item
Project:    src/
Total:      3

  src/auth/handlers.py:45  authenticate  (calls validate_item) [lines 45, 51]
  src/api/routes.py:80     process_request  (calls validate_item)
  src/worker/jobs.py:20    run_job  (calls self.validate_item)
```

Each row leads with the caller's first call to the name; a caller that calls it more than once lists every line in
brackets. The `--sort=-callers` ranking prints its caller rows the same way.

Callers match by name, so a name defined in more than one place merges the callers of every definition. When
there are several, the answer names them under `Defined in:` (JSON `definitions`, `{file, line}` each) and says the
callers are matched by name; a single definition, or a library name with none, adds nothing.

> File paths are printed under the path you queried (relative if you passed a relative path, absolute if absolute) — never just the basename, so `auth/handlers.py` and `utils/handlers.py` are never confused.

Every callers and callees answer points to its full JSON `walk_rule.text` and standing caveats in
`meta.warnings`. The other `walk_rule` fields (`direction`, `depth`, `measured`,
`unmeasured_languages`, plus direction-specific fields) are unchanged. Default text prints one
`Rules:` pointer; callees `--detail full` also prints the full rule and standing caveats.
Request-specific failures, incomplete scans, ambiguity, unmeasured languages and cuts remain visible.

With `depth=2`:

```
Rules: --format json (walk_rule.text, meta.warnings)
Callers of: validate_item
Project:    src/
Depth:      2
Total:      5

Direct callers:
  src/auth/handlers.py:42  authenticate  (calls validate_item)
  src/worker/jobs.py:17    run_job  (calls self.validate_item)

Level 2 callers:
  src/api/routes.py:78  process_request  (calls authenticate)
  src/main.py:12        main  (calls run_job)
```

When no callers are found:

```
Rules: --format json (walk_rule.text, meta.warnings)
Callers of: orphan_fn
Project:    src/
Total:      0

  No callers found for 'orphan_fn'.

```

Standing language caveats stay verbatim in JSON `meta.warnings`; the pointer names that field.

If `.gitignore` (or `--exclude`/REVEAL_IGNORE) hid every file under the path, the zero is
not the code's: the output adds `⚠ No files left to analyze: N entries hidden by .gitignore
(use --respect-gitignore off to show)`, and JSON carries a `scope_hidden` entry in `meta.warnings`
with `count`, `hidden` (per cause) and `suggestion`.

**Callees text output** (`?callees=`):

```
Rules: --format json (walk_rule.text, meta.warnings); --detail full for full text
Callees of: validate_item
Project:    src/
Total:      4 call(s) across 1 definition(s)
            (6 builtin(s) hidden — use --builtins to include)

  src/auth/validators.py:55  validate_item
    → check_required [line 57]
    → normalize_value [lines 58, 61]
    → log_validation [line 63]
    → raise_error [line 65]
```

The pointer prints first, before `Callees of:`; callees `--detail full` also prints the full rule and standing caveats. With `?builtins=true` the `(N builtin(s) hidden ...)` line under `Total:` disappears and the full raw list (including `len`, `str`, `isinstance`, etc.) is shown. That line only appears when at least one builtin was filtered.

When the function is not found (exit 2; stderr has `Error (reveal calls): Function 'unknown_fn' not found in src/`):

```
Rules: --format json (walk_rule.text, meta.warnings); --detail full for full text
Callees of: unknown_fn
Project:    src/
Total:      0 call(s) across 0 definition(s)

  No definition of 'unknown_fn' found.
```

**Confidence.** `meta.confidence` is a file-weighted mean of the per-language recall figures. A
scanned language that yields call sources and has no recall snapshot (today Elixir and
Objective-C; the 19 measured pairs cover python, typescript/tsx, javascript, go, rust, java, ruby,
php, csharp, kotlin, swift, cpp, c, scala, zig, lua, gdscript and dart) withholds it: the envelope
carries no `confidence`, and W-CALLS-10 names each such language with its file count, in text and
JSON. Files that yield no call edge (shell, SQL, GraphQL, protobuf, YAML, ...) do not withhold it.
A scope whose census counts no source file (an empty directory, only non-code files, or every file
hidden by `.gitignore`) has nothing to weight: no `confidence`, and W-CALLS-12 says so. A census that could not
be taken (an error outside directory enumeration) withholds it the same way, and W-CALLS-12 then names the
error (`could not be taken (PermissionError: ...)`), not an empty scope.
W-CALLS-13 says the import analysis behind call resolution stopped at its file cap (20,000 source files): the
callers, `--sort=-callers` and callee walks that read it match calls from the files past the cap by bare name
only. It is not a loss of evidence and does not withhold the confidence; a project under the cap never sees it.
`?uncalled` (retired) withholds it in every language, because the figure is call-extraction recall and
says nothing about dead code; over a JavaScript, TypeScript, TSX, Java or PHP scan W-CALLS-11 also names the
language and states the figures of the languages in scope: a source review of 20 claims per corpus found 0 of 20
(three.js), 12 of 20 (VS Code), 1 of 20 (Excalidraw), 1 of 20 (Elasticsearch server, one directory scanned),
0 of 20 (Guava) and 0 of 20 (WordPress) dead, so the list is a review list, not findings.

**Function values left out.** In JavaScript and TypeScript, `const NAME = callee(fn)` is listed as a function only
when the file calls `NAME` (or `callee` is `memo`, `forwardRef` or `useCallback`): `setTimeout(fn)` and `derived(fn)`
return a value, not `fn`. The rule cannot see a callee that returns a function but is defined in another file, so
such a declaration is left out and a caller of it is missing. Every `calls` answer over a tree with any says so in one
`function_values_dropped` warning (not a loss: the exit code, `confidence` and `parse_mode` are unchanged). It gives the
count, up to five files, and the callees, those the file imports apart from the rest (`imported_callees`: a function
factory such as `Fn` is among them; `other_callees` is mostly `setTimeout` and the like, which are values). The count
is declarations the rule did not list, not functions lost. A `?callers=NAME` or `?callees=NAME` for a name that is one
of those declarations does not answer "not found" (exit 2): the name is declared, so the answer is empty and the
warning stands beside it.

One such callee is declared: `JS_FUNCTION_FACTORIES` in `reveal/conventions.py` names callees that return a function,
keyed by the module they are imported from (today `Fn` from `TSLBase`, `TSLCore` or `three/tsl`). `const x = Fn(...)`
with that import is a function whether or not the file calls `x`; the same spelling from another module, or declared
in the file, stays a value. Adding a callee is a one-line change there, shown first to return its function.

### JSON

Structured data for programmatic processing:

```bash
reveal calls src/ --callers validate_item --format=json
```

```json
{
  "contract_version": "1.1",
  "type": "calls_query",
  "source": "src/",
  "source_type": "directory",
  "path": "src/",
  "meta": {"parse_mode": "tree_sitter_full", "confidence": 1, "warnings": [...], "errors": []},
  "target": "validate_item",
  "depth": 1,
  "total_callers": 3,
  "walk_rule": {
    "direction": "callers",
    "match": "bare_name_or_import_alias",
    "expansion": "by_name_with_import_target_evidence",
    "once_per": "file_caller_definition",
    "depth": 1,
    "measured": {"depth_1": true, "depth_2": true, "beyond_depth_2": false},
    "unmeasured_languages": [],
    "text": "Rule: callers whose body calls validate_item by bare name or import alias, except a call its imports bind to no file defining validate_item (json.loads is no caller of a project loads); ..."
  },
  "levels": [
    {
      "level": 1,
      "callers": [
        {
          "file": "src/auth.py",
          "caller": "authenticate",
          "caller_def_line": 42,
          "call_expr": "validate_item",
          "call_lines": [45, 51],
          "callee": "validate_item"
        },
        {
          "file": "src/worker.py",
          "caller": "run_job",
          "caller_def_line": 17,
          "call_expr": "self.validate_item",
          "call_lines": [20],
          "callee": "validate_item"
        }
      ]
    }
  ]
}
```

### Dot (Graphviz)

Directed graph format for visualisation. It draws callers, a callees walk (`depth=2-5` or `detail=full`), the
retired `?root` and `?modules`; `?callees=NAME` at depth 1, `?sort=-callers` and `?uncalled` have no graph,
and `format=dot` on them exits 2 naming the views that have one.

```bash
# Text preview
reveal calls src/ --callers validate_item --format dot

# SVG or PNG: pipe it to Graphviz (| dot -Tsvg > call_graph.svg, or | dot -Tpng > call_graph.png)
reveal calls src/ --callers main --format dot
```

Example dot output:

```dot
digraph calls {
  rankdir=LR;
  node [shape=box fontname="monospace"];
  "authenticate" -> "validate_item";
  "run_job" -> "validate_item";
  "process_request" -> "authenticate";
}
```

---

## Workflows

### Workflow 1: Impact Analysis Before Changing a Function

Before modifying a function, understand all callers to assess risk:

```bash
# Step 1: Direct callers
reveal calls src/ --callers parse_config

# Step 2: Expand to understand full impact (transitive)
reveal calls src/ --callers parse_config --depth 3

# Step 3: Extract files to review
reveal calls src/ --callers parse_config --format=json   # then: | jq -r '.levels[0].callers[].file' | sort -u
```

### Workflow 2: Is This Function Used?

```bash
reveal calls src/ --callers validate_item      # every caller the index sees, with file and line
reveal calls src/ --callers validate_item --depth 2  # and their callers
```

An empty answer means no static caller, not that the function is dead: runtime dispatch (framework entry points, console scripts, dispatch tables) leaves no call. For a whole-project dead-code list use the language's own tool (vulture, knip, staticcheck/deadcode, rustc `dead_code`, Roslyn IDE0051, Periphery, Psalm); `?uncalled` is retired because its bare-name matching measured too imprecise to list candidates (see [Retired spellings](#retired-spellings)).

### Workflow 3: Trace an Execution Path

Starting from an entry point, trace who it calls and what calls it:

```bash
# Who calls the entry point?
reveal calls src/ --callers handle_request

# What does handle_request call, two levels deep?
reveal calls src/ --callees handle_request --depth 2
```

### Workflow 4: Generate Architecture Documentation

```bash
# Visual call graph for documentation
reveal calls src/ --callers main --depth 3 --format dot   # Graphviz: | dot -Tsvg -Grankdir=TB > architecture.svg

# JSON for custom visualisation
reveal calls src/ --callers main --depth 5 --format=json   # save it (> call_tree.json) for your own tool
```

### Workflow 5: Verify Refactoring

After extracting a function, confirm the old callers now use the new name:

```bash
# Check old name has no callers (exit 2 "not found" once nothing defines or calls it)
reveal calls src/ --callers old_parse_config

# Check new name has callers
reveal calls src/ --callers parse_config
```

### Workflow 6: Understand What a Function Does (Forward Lookup)

Before reviewing or debugging a function, see what it delegates to:

```bash
# What does process_request call?
reveal calls src/ --callees process_request

# Useful for understanding a function you've never seen before
reveal calls src/ --callees initialize_app
```

This is faster than reading the full implementation when you just want to know the collaboration pattern — what it orchestrates, not how.

---

## Call Graph in ast://

For within-file analysis, `ast://` provides lighter-weight call graph features without building a project index:

| Feature | `ast://` | `calls://` |
|---------|---------|-----------|
| Scope | Within a single file | Across the whole project |
| `calls` outgoing | ✅ (via JSON or text renderer) | ✅ `?callees=<name>` (forward lookup) |
| `called_by` incoming | ✅ within-file reverse | ✅ `?callers=<name>` (full project) |
| Filters | `calls=`, `callee_of=` retired (a note names `calls://`) | `callers=<name>`, `callees=<name>` |
| Display mode | `show=calls` retired (a note names `calls://`) | text / json / dot |
| Cross-file resolution | no (`resolved_calls` retired) | `?callees=FILE:NAME&depth=2` names each target |
| Cache | No (per-request) | In-process only (MCP / `reveal.api`); each CLI run rebuilds |

**Use `ast://` when:**
- You're already inspecting a single file and want to see call structure inline
- You want each function's `calls`/`called_by` lists in its JSON record

**Use `calls://` when:**
- You need to know all callers across the entire project
- You need transitive call chains (`depth > 1`)
- You want Graphviz output for documentation
- You're doing impact analysis before changing a function

### ast:// call graph examples

The `calls=`, `callee_of=` and `show=calls` parameters are retired: each still answers with a
replaced-by note (see [Retired spellings](#retired-spellings)).

```bash
# JSON: get calls + called_by for a specific function
reveal ast src/auth.py --where name=authenticate --format=json | \
  jq '.results[0] | {calls, called_by}'
```

---

## Limitations

**Known missing inputs.** When a Calls query reports failed file analysis or
directory enumeration, surviving observations remain available with
`meta.parse_mode: tree_sitter_partial` and no numeric `meta.confidence`.
Directory diagnostics count identified directories; the number of missing files
is unknown. Text shows required-loss warnings once, and supported DOT views send
them to stderr to keep stdout a valid graph. These warnings retain Calls' legacy
exit behavior; exit 0 alone does not establish complete analysis. An uncalled
candidate remains a heuristic, not proof of dead code.

The non-Python reference pass for `?uncalled` also discloses actual file-read
failures. Losing callback or function-pointer evidence can make an active
function appear uncalled, so these classifications may be incorrect as well as
incomplete. Diagnostics identify the attempted file even if the OS error omits
its filename. They belong to that query and do not contaminate the healthy
caller index; a later successful read restores the normal result. A single-file
definition query can still require reference evidence from sibling files.

The independent language census used for confidence also reports actual directory
loss, even when a healthy retained query index supplies every observed caller.
Census loss withholds the score instead of silently substituting a default or a
score based on the surviving languages. Partial metadata qualifies the required
census input; it does not establish a parser failure or an identified missing
query row. Clean empty/unmeasured populations retain their normal fallback score.
Other census consumers and non-enumeration stat/configuration failures have
separate limits.

**Static analysis only.** The following patterns are not resolved:

- **Dynamic dispatch** — `getattr(obj, method_name)()`, callback tables, metaclasses
- **Method resolution order (MRO)** — `super().method()` is tracked as `method`, not resolved to a specific parent class
- **Lambdas and closures** — may appear in calls list but context is limited
- **Runtime-generated names** — `importlib.import_module()`, `__import__()`

**Scope is per-directory.** The index is built from `path` downward. Callers above the given path are not visible:

```bash
reveal calls src/ --callers fn   # won't see callers in tests/ above src/
reveal calls . --callers fn       # use project root for full coverage
```

**Top-level callers:** Python, JS/TS, PHP and Ruby source files include a synthetic
`<module>` caller for calls outside named functions/methods, including script loops
and Ruby DSL blocks. Caller JSON carries `caller_kind: module`, `caller_def_line: 1` (a module's scope starts at line 1)
and every matching call in `call_lines`; a name the module only renders has its JSX lines in `reference_lines`
(`--callees '<module>'` names line 1 too, and its calls' lines in `call_lines_by_callee`). Counts are unique caller scopes;
several sites in one module remain one caller. Deferred function bodies retain
their own scope. Extensionless Ruby DSL files and other
languages' top-level code remain outside this relationship scope and are disclosed; JS/TS class-field initializers are not
module code, the field is their caller.

```bash
reveal calls src --callees '<module>'
reveal calls src --callees 'script.py:<module>' --depth 2
```

**A caller record names both the caller and its calls.** Each record is built per caller (a function, method,
`<module>` or class field), not per call expression: repeat calls to the same name in one caller are one record.
`caller_def_line` is where the caller is defined (a decorated function: its first decorator line; `<module>`: 1;
a class field: the field's line). `call_lines` is the sorted list of lines where that caller calls the name (each
call's start line; empty for a name the caller only renders as JSX, whose lines are `reference_lines`). One caller
that calls the name under two spellings (an import alias and the original) is one record holding both lines. Jump to
a call with `call_lines`; locate the caller with `caller_def_line`, which later reverse hops (`--depth 2`) also use.

**`called_by` in `ast://` is within-file only.** If a function has callers only in other files, `called_by` will be empty in `ast://` output. The `calls://` adapter is the authoritative source for cross-file callers.

**Language support.** Call extraction relies on tree-sitter analyzers. Python has the best support. JS/TS/Go/Rust work but have shallower call extraction for complex expressions.

**JS/TS: calls inside a nested arrow cascade to every enclosing scope, not just the arrow's own.** A `let`/`const`-bound arrow gets its own element in the calls index, but the calls-computation walk for an *enclosing* function does not stop when it reaches that nested arrow — it only stops at a nested *declared* function/method. So a call made inside a nested arrow is credited to the arrow's own scope **and** every enclosing scope up to (and including) the nearest declared function/method, not just the innermost. For example:

```ts
trigger() {
  const fn = () => { this.doResolve?.(null); }
}
```

`reveal 'calls://.?callers=doResolve'` lists both `fn` and `trigger` as callers, since executing `trigger()` does transitively execute that call. This is intentional depth, not a bug — it doesn't cause false negatives — but it means callers counts for functions called from inline closures will be higher than a naive "innermost scope only" model expects. Each credited scope's `call_lines` holds that call's line too, from the same walk, so a component that both renders `<Btn/>` and holds `const cb = () => Btn()` names the closure's line beside its own calls. Plain anonymous/inline arrows (callback arguments, object-literal property values) don't get their own element at all and are attributed only to the nearest enclosing named scope, same as a Python `lambda`.

### False Positives in `?uncalled` (retired)

`?uncalled` is retired (D8) and answers unchanged until the cut. It uses static name matching and cannot see runtime dispatch. Common sources of false positives: framework entry points (`@mcp.tool()`, `@app.route()`), console scripts wired in `pyproject.toml`, dispatch table functions (`_RENDERERS = {'key': fn}`), and unsupported top-level/class-body call shapes.

A function used without being called is not listed, in any language: passed as a value, callback or function pointer (C `qsort(..., cmp)`, C++ `&Class::method` in Godot's `ClassDB::bind_method`, Go `wg.Go(l.run)`, Java `X::m`, a JS callback, object-literal value, `export` or JSX `<Button/>`), called outside a function body (module level, a Kotlin `init {}` block, a Scala class body), named in a PHP hook string or callable array (`add_action('init', 'fn')`, `[$this, 'm']`) or a Ruby symbol (`before_action :authenticate`). The rule is by name, like the rest of `calls://`: any other occurrence of the name counts, so an unrelated variable of the same name can hide a dead function. A function referenced only from a non-code file (Redis's `commands.def` table) is still listed. Constructors are excluded in Java, C#, C++ and Dart (recognized by their declaration: no return type), as are overrides wherever the language marks them (`override` in C#/Kotlin/Swift/C++, including a C++ `override` on the in-class declaration of an out-of-line definition, and `@Override`/`@override` in Java/Dart), framework-registered methods (Spring/JAX-RS/Dagger annotations, ASP.NET `[HttpGet]`/`[Route]`, ASP.NET `Invoke`/`Configure` by name), Swift `init`/`deinit`/operators, C/C++ `main`, operators, destructors and GoogleTest/Catch2 `TEST(...)` bodies, and Godot's GDCLASS hooks (`_bind_methods`, `_notification`, ...) in classes that declare `GDCLASS`. The exact list for the scanned language is printed with the result. Rust calls inside macro arguments (`format!("{}", h())`) are recovered best-effort from the macro's token tree.

Add `# noqa: uncalled` to a `def` line to exclude a specific function from results. The suppression is narrow — the function still appears in all other `calls://` queries.

---

## Performance & Caching

The project-level index is cached in memory per process per directory:

- **Cache key**: directory and immediate child-directory modification times, plus
  the active exclusion and gitignore scope. This avoids a full file walk on a
  matching hit; ordinary file overwrites and deeper membership changes can leave
  the key unchanged in a long-lived process.
- **Known missing inputs**: a supplied traversal-incomplete collection bypasses a
  matching callers index and prevents retention. An index in which a file could not
  be read (a denied permission, an I/O error) or was lost to a dead worker is returned
  but not retained either, so the next request reads that file again; a failure the
  file's content causes is retained. Python reference discovery,
  read or parse failures also prevent retaining the reference set, so access or
  source recovery can rebuild it. These guards do not establish general warm-cache
  freshness. The non-Python reference pass runs again per uncalled query and keeps
  its read-loss diagnostics local to that query; it does not evict healthy indexes.
- **Rebuild cost**: depends on the source population and analysis work; use a
  narrower directory when the question permits it.

Serialized MCP requests validate retained callers and Python-reference caches
with the shared path/mtime/size fingerprint, rebuilding changed roots while
preserving unchanged entries. Each distinct retained root incurs a validation
walk, including on unrelated tool requests. These fingerprints are not atomic
snapshots or content/readability guarantees; an edit that preserves size and
mtime can evade them. Outside a host request (a direct adapter or helper call)
nothing validates a retained entry, so the callers index and the Python-reference
set are neither read nor retained there: every call rebuilds. A `--stdin` batch is
one host request, so its lines share them.

`callees` (every depth, `detail`, `FILE:NAME`) keeps the structure collection it
reads per directory only inside a host request (MCP tools, `reveal.api`, a `--stdin` batch), validated
by that fingerprint alone, so a repeated query on an unchanged tree skips collection;
call resolution still runs per query, but each definition's language family is looked up once,
when the collection is made, and the language census behind the confidence meta is walked once per
kept collection (a census that lost a directory, kept no file, or was asked for a single file is
walked again by every query). The active exclusion and gitignore scope are
kept with the collection, one collected with gitignore off lasts for its request only,
and a collection that could not read a file is not kept. A CLI run or a direct helper
call collects every time.

For very large codebases (100K+ lines), point at a subdirectory:

```bash
# Faster — only indexes auth/ module
reveal calls src/auth/ --callers validate_token

# Full project — every CLI run indexes the whole tree; an MCP host reuses the index
reveal calls src/ --callers validate_token
```

---

## FAQ

**Q: What if the `callers` name is common and used in many places?**

A: The index returns all files that call it. Use JSON output and filter by file if needed:

```bash
reveal calls src/ --callers process --format=json   # then: | jq '.levels[0].callers[] | select(.file | contains("auth"))'
```

**Q: Can I search for method calls like `obj.method()`?**

A: Yes. The index normalises `self.foo` → `foo` for lookup. Pass the bare method name:

```bash
reveal calls src/ --callers validate   # matches self.validate(), obj.validate(), validate()
```

The `call_expr` field in results preserves the original form (`self.validate_item`).

**Q: The function exists but `total_callers` is 0. Is something wrong?**

A: A few possibilities:
- The function is never called (genuine dead code)
- It's called only from outside the indexed path — try `calls://.?callers=fn`
- It's called via dynamic dispatch (not statically resolvable)
- The caller is in a file type not indexed (e.g., `.yaml` or `.sh`)

**Q: How do I find functions that are never called (dead code)?**

A: For one function, ask who calls it: `reveal 'calls://src/?callers=NAME'`. For a whole-project list, use the language's own tool (vulture, knip, staticcheck/deadcode, rustc `dead_code`, Roslyn IDE0051, Periphery, Psalm). `?uncalled` is retired and measured low on precision; see [Retired spellings](#retired-spellings).

**Q: How do I audit code for dangerous builtins like `eval` or `open`?**

A: Use `?builtins=true` on a `?callees=` query to include builtins in the output, then grep:

```bash
# Find every function that calls eval
reveal calls src/ --callees process_input --builtins | grep 'eval'

# Or scan callers of eval directly (reverse lookup — always includes builtins)
reveal calls src/ --callers eval
```

The `?callers=` direction (reverse lookup) always returns results regardless of `?builtins` — builtins filtering only applies to the forward `?callees=` direction.

**Q: Is `calls://` the same as a full call graph tool like pycallgraph or pyCallGraph?**

A: No — `calls://` is a fast static analysis tool built on the same parse trees as `ast://`. It doesn't execute code, doesn't track dynamic dispatch, and doesn't generate flame graphs. For profiling and runtime call graphs, use profiling tools. For structural analysis, refactoring, and impact assessment, `calls://` is faster and doesn't require a running application.

## Retired spellings

Phase 2b merged the older call-graph spellings into `calls://`, and `?modules` moved to `imports://`. Until the cut release each one
still answers exactly as before, prints one `note: <old> is deprecated; use <new>.` line on stderr,
and carries a `retired_spelling` entry in JSON `meta.warnings` (MCP returns the note with the
result). At the cut the same text becomes an exit-2 error.

| Retired | Use instead |
|---------|-------------|
| `calls://<path>?target=NAME`, `reveal calls --target NAME` | `?callers=NAME`, `--callers NAME` (the same answer) |
| `calls://<path>?root=NAME[&depth=N]`, `reveal calls --root NAME` | `?callees=NAME&depth=N`, `--callees NAME --depth N` (the same walk; `?root` defaulted to depth 2) |
| `reveal trace PATH --from FUNC`, `trace://PATH?from=FUNC` | `reveal calls PATH --callees FUNC --depth N --detail full`, `calls://PATH?callees=FUNC&depth=N&detail=full` (the same walk; trace keeps its frames output until the cut; see [TRACE_ADAPTER_GUIDE.md](TRACE_ADAPTER_GUIDE.md)) |
| `ast://<path>?calls=NAME` | `calls://<path>?callers=NAME`; a pattern (`calls=*send*`) is a `reveal <path> --grep 'send'` text search |
| `ast://<path>?callee_of=NAME` | `calls://<path>?callees=NAME` |
| `ast://<path>?show=calls` | `calls://<path>?callers=NAME` or `?callees=NAME` |
| `calls://<path>?uncalled`, `reveal calls --uncalled` | `?callers=NAME`, `--callers NAME` for one function, or the language's own dead-code tool (vulture, knip, staticcheck/deadcode, rustc `dead_code`, Roslyn IDE0051, Periphery, Psalm). It still answers, unchanged in shape and with no `meta.confidence` in any language, until the cut (D8): a 20-claim source review found 0 to 12 real dead functions per corpus |
| `calls://<path>?modules`, `reveal calls --modules` | `imports://<path>?importers&scope=path`, `reveal imports <path> --importers --scope path`. The old spelling already answers from it: one edge per import with both ends under the path, so an import used without a call is an edge too (on the celery corpus the call-resolved graph had 79 of its 1,453 import edges), and edges have no `call_count`. An import that resolves outside the path (an `import '../package.json'`) is counted in `outside_path_edges`, not listed. Its `calls_module_graph` shape is kept, with the imports `edge_rule`; a file parsed only through error recovery (`parse_recovered`), an unreadable file or directory exits 3. `&format=dot` is `imports://<path>?importers&scope=path&format=dot` |
| `calls://<path>?modules&external`, `--external` | `imports://<path>?importers` (`scope=root`, the default): importers from the whole project root, spelled from the path. The old flag named no external module: on the 24 measured corpora every edge it added was a file under the path that the default had dropped for being spelled as a host path |

---

## Related Documentation

- [`AST_ADAPTER_GUIDE.md`](AST_ADAPTER_GUIDE.md) — `ast://` adapter, including its per-function `calls`/`called_by` fields
- [`IMPORTS_ADAPTER_GUIDE.md`](IMPORTS_ADAPTER_GUIDE.md) — import graph analysis (`imports://`)
- [`AGENT_HELP.md`](../AGENT_HELP.md) — complete agent workflow reference including call graph task patterns

Later reverse hops carry the reached caller's file and definition line. Explicit imports
of module-level functions supply per-hop target evidence from the forward resolver.
The name-candidate population and counting policy stay unchanged. A record whose import
reaches an unrelated definition is labelled `target_resolution: different_definition`,
with `target_file`/`target_line` and the reached `frontier_candidates`; text names the mismatch
and DOT marks the candidate edge dashed. It is not proof of an ancestor of the requested
definition. Other evidence states are `resolved`, `ambiguous` (with `target_candidates`)
and `name_only`. Class/member targets retain the name-candidate policy.

The private recall oracles score name expansion, not definition-qualified reverse paths.
Their scores cannot justify filtering these candidates. Filtering needs a separate
qualified contract and independent target-identity populations. Per-hop
identity evidence is not a completeness or receiver-inference claim.
