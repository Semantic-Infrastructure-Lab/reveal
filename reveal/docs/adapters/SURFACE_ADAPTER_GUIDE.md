---
title: Surface Adapter Guide
category: guide
---

# Surface Adapter Guide

`reveal surface` maps known boundary indicators in source: CLI arguments,
HTTP routes, MCP tool registrations, environment variable reads, network/db/sdk
imports, filesystem writes, and subprocess/shell execution. It answers "what
does this system talk to?" without reading the whole tree by hand.

It is taxonomy-based: a curated list of known libraries and language-specific
syntax patterns per category. Project-specific clients outside that taxonomy
are not detected, and dynamic registrations (e.g. plugin-loaded routes) are
not tracked.

## What reveal surface is and is not

**It is** a source map of recognized boundary sites to review.
One entry is one site (`file` and `line`) where something comes in (a CLI argument, an HTTP
route, an MCP tool, an environment variable), goes out to a client library (network, database,
SDK), or acts on the machine (a file write, a launched process).

**It is not**:

- *Internal structure.* Modules, classes and functions that never touch a boundary do not appear.
  Start with `reveal overview PATH` for project scope and the import map; use `reveal <file>`
  for structure and `reveal calls PATH --callers NAME` for who calls whom.
- *Layers or dependency direction.* Configured import-layer violations are checked by `reveal imports PATH --violations`,
  and the full import graph is `reveal imports PATH`. `reveal surface` only lists the imports that are boundary clients
  (the `network`, `db` and `sdk` buckets) and, with `--view dir`, which directory owns them.
- *Data flow or behavior.* An entry says a boundary exists at that site, not what flows through it
  or whether the path is reachable at run time.
- *Complete.* It matches a curated list of libraries and call shapes (see Limits), so project-specific
  clients can be missed. Scope, coverage and diagnostics describe those limits.

The categories do not all detect the same way, and the difference changes how to read a count:
`network`, `db` and `sdk` are **import-detected** (importing a known client is the entry; no call is
needed), `subprocess` is **call-shaped** (a launch call is the entry), `fs` records **writes only**
(a read is never an entry), and `env` records **reads**.

For Python, `network`, `db` and `sdk` identify **known client import sites**.
Unused and conditional imports still count. Aliases preserve the imported module
name; `from requests import get, post` yields two names on one line. Rows deduplicate
by name and line within each file/category, so totals are observations, not distinct
services or operations. The categories use separate name sets: an SDK import need
not also appear under network.

Module origin is unresolved: a local `requests.py` imported as `requests` still
matches. Dynamic imports, project wrappers and request-shaped calls without a
matching import can be absent. These counts establish neither external-provider
identity nor executed network/database/SDK activity. A source-only filter changes
observations; the broad language census is not its filtered denominator.

## Categories at a glance

One row per category, in the order the JSON `surfaces` object and the text report use. "No detector
for" is read from the language coverage matrix (`reveal/adapters/ast/surface_matrix.py`): a `0` in
those languages means "no detector", not "scanned, found nothing".

| Category | One entry is | Entry `type` and key fields | Detected by | No detector for |
|----------|--------------|-----------------------------|-------------|-----------------|
| `cli` | a command-line entry point: an argument, subcommand or command declaration, or a program `main` | `type` is `argument`, `subcommand`, `command` or `main`; `name`, plus `expr` or `decorator` | language scanner (argparse `add_argument`/`add_parser`, click/typer decorators, Go/Rust `main`) | php, ruby |
| `http` | a route: the path, methods and handler that serve it | `type` is `route`; `name` (handler), `path`, `methods`, `decorator`, `test_origin` | language scanner (route decorators and registration calls) | none |
| `mcp` | an MCP tool registration | `type` is `tool`; `name`, `decorator` | language scanner (Python and TypeScript/JavaScript only) | cpp, csharp, go, java, kotlin, php, ruby, rust, swift |
| `env` | a read of an environment variable | `type` is `env_var`; `name` (the key), `expr` (the call form) | rule table for Go, Java, Kotlin, C#, Rust; hand-coded scanner for the rest | none |
| `network` | an import of a known network client library | `type` is `import`; `name` (the module) | import taxonomy (rule table; TypeScript/JavaScript has its own scanner) | none |
| `db` | an import of a known database client library | `type` is `import`; `name` (the module) | import taxonomy, as `network` | none |
| `sdk` | an import of a known cloud or service SDK | `type` is `import`; `name` (the module) | import taxonomy, as `network` | none |
| `fs` | a file write or file creation | `type` is `fs_write`; `name` (the call), `target` when known | rule table for Go, Java, Kotlin, C#, Rust, Ruby, Swift; hand-coded scanner for Python, TypeScript/JavaScript, PHP, C++ | none |
| `subprocess` | a process launch, matched by call shape | `type` is `subprocess`; `name` (the call, e.g. `subprocess.run`) | rule table, except TypeScript/JavaScript and PHP (own scanners) | none |

A route's `methods` is one string in every language: upper-case verbs joined by `|` (`GET`, `GET|POST`), or `ANY`.
`ANY` means the route takes every verb, or reveal could not read its verbs where the route is registered (a variable, a
framework default, axum's `routing::get(h)` with its module in front), so read `ANY` as "not narrowed", not as proof that every verb is answered. The verbs chained to a
route count: Express `app.route('/r').get(h).post(h)`, gorilla/mux `.Methods("GET", http.MethodPost)`, axum
`get(h).post(h)`, Crow `.methods("GET"_method)`.

Every entry also carries `file` and `line`, and `in_error_region` when the parser had to recover
around a syntax error at that site. For the exact call shapes and libraries behind each row, and
what is deliberately not detected, see Limits below.

## Quick Start

```bash
reveal surface ./src
reveal surface .
reveal surface . --limit 20
reveal surface . --kind env
reveal surface . --tests exclude
reveal surface . --tests exclude --kind sdk
reveal surface . --view dir --dir-depth 2
```

Text output prints at most 100 entries of each category (or 100 directories under `--view dir`) and says how many it
left out. `--limit N` sets the cap and `--limit 0` or `--all` lifts it; JSON keeps every entry.

Use JSON when another tool or agent will rank, filter, or store the result:

```bash
reveal surface . --format json
reveal surface . --kind env --format json
```

## Query Parameters

Each is a flag of `reveal surface` (`--kind env`, `--dir-depth 2`).

| Parameter | Values | Purpose |
|-----------|--------|---------|
| `kind` | `cli`, `http`, `mcp`, `env`, `network`, `db`, `sdk`, `fs`, `subprocess` | Keep one surface category (omitted: every category). |
| `tests` | `include` (default), `exclude` | `exclude` drops test/support files using conventional names and project `test_layout.additional_paths` (`test_*.py`, `*_test.py`, `conftest.py`, `tests/`, `__tests__/`, `*.test.ts`, `*.spec.ts`, etc.). |
| `view` | `dir` | Add the per-directory rollup (see below). |
| `dir-depth` | integer >= 0 (default `0`) | With `--view dir` only: keep the first N path segments of each directory, so `--dir-depth 2` folds `app/api/util` into `app/api`. `0` keeps the full directory. Any other answer exits 2. |
| `limit` | integer >= 0 (default: no cap) | Rows per category, and directories in `--view dir`, in JSON and text; `0` is no cap. A cut list is marked (`meta.warnings` `truncated`, and one line after the text); `total` stays the uncut count. `--all` is `--limit 0`. |
| `top` | integer >= 0 | Retired: exits 2 naming `limit`. |
| `exclude` | pattern, repeatable (comma-separated, `.gitignore` syntax) | The the walk's scope, the same as `--exclude PATTERN`: matching files and directories are not scanned, combined with `REVEAL_IGNORE` and config `ignore`; a file target needs no pruning and answers as without it; an empty pattern exits 2. |

The subcommand and the retired `surface://` spelling share parameter declarations, validation,
result identity (`surface_scan`) and output handling. Unknown categories, fractional/negative depths
and bare numeric values are rejected rather than silently becoming empty inventories or
truncated numbers. The words this page used to teach (`type`, `source_only`, `by`, `depth`,
`top`) exit 2 naming their replacement.

## Execution and compatibility

Direct requests follow the [declared execution policy](../development/OUTPUT_CONTRACT.md#declared-execution-policy).
A file that did not parse, or parsed only partly, keeps the facts it yielded and makes
the scan incomplete; the limits of what surface recognizes are listed as scope, not loss. `--fail-on none` is
supported and never hides incomplete analysis. Surface has no adverse-findings
predicate, so `--fail-on findings` is rejected.

Required source collection and independent language-coverage census walks disclose
actual directory enumeration failures separately. Usable requested rows produce an
incomplete result; no usable requested rows, or malformed required rows, produce a
failed analysis. These outcomes are decided before output cuts such as `--limit`.
Surface omits `meta.confidence`: its former fixed `0.6`
and `medium` values were unmeasured estimates. Missing confidence means unavailable,
so callers should inspect scope, coverage, diagnostics and `meta.known_limits`
rather than substitute zero or one. Parse mode and the contract version stay unchanged.
A healthy scan that finds nothing is complete; a census walk that lost a directory does not by
itself mean surface rows or parser results are missing.

`--output json=PATH` writes the answer beside human or JSON stdout in either
spelling; successful JSON mirrors equal stdout. A failed requested write preserves
the primary answer and exits 3. The subcommand's JSON `type` is now `surface_scan`,
matching the URI form; consumers of the former `surface` identity should update.
Stdin and mixed URI batches use the batch exit codes.

CLI paths are passed directly, including literal question marks and percent sequences
where the filesystem permits them. URI paths use literal-existing-path precedence,
then an existing once-decoded fallback. If both a literal percent-spelled path and its
decoded alternative exist, the literal path wins. URI `?` still separates the query;
encode a question mark in a filename. See the linked execution contract for encoding
and requested-output failure details.

### Python API controls

`reveal.api.query` accepts Surface's declared controls as typed keywords:

```python
from reveal import api

report = api.query("surface", "./src", kind="env", tests="exclude")
```

Explicit keywords override the defaults, including zero and empty strings; `None` selects
the declared default. Invalid typed values raise `ValueError` before scanning, and
unsupported API keywords raise `UnsupportedOverrideError` (a `TypeError`). `limit` cuts the
returned rows as it does on the CLI.

Direct adapter calls bind controls during construction:

```python
from reveal.adapters.surface import SurfaceAdapter

report = SurfaceAdapter("./src", params={"kind": "env", "tests": "exclude"}).get_structure()
```

`get_structure(tests="exclude")` raises `TypeError`: controls bind at construction. An API resource string is read as a URI path is: an existing literal
path first, and `?` separates the query.

## Language Coverage

Python, TypeScript/JavaScript, Java, C#, PHP, Swift, Kotlin, Ruby, Go, Rust,
and C++. A tree that's mostly outside this set triggers a coverage warning
rather than a false-clean "no surfaces" verdict.

Not every language detects every category. A `0` can mean "scanned, found
nothing" or "no detector exists", so the scan reports a `matrix` for the languages
it met: `cells` maps language -> category -> `rules` | `scanner` | `not_applicable`
| `not_implemented`, and `not_implemented` inverts that to category -> languages.
The text report lists those gaps ("mcp: Go, Rust") so they are not read as clean
results. `--kind CATEGORY` where no scanned language has a CATEGORY detector
(`reveal surface main.go --kind mcp`) declines instead of counting: exit 0,
`applicable: false` and a `reason` naming the scanned languages and the ones that
do detect it, on every transport. The single source of truth is
`reveal/adapters/ast/surface_matrix.py`.

## Reading The Output

`surfaces` groups entries by category (`cli`, `http`, `mcp`, `env`, `network`,
`db`, `sdk`, `fs`, `subprocess`); each entry carries `file`/`line` plus
category-specific fields (`name`, `type`, `methods`, `path`, `target`, ...).

`coverage` and `scope` describe how much of the tree reveal actually
understood — check `coverage.warning` before trusting an empty or
suspiciously small result on a mixed-language repo.

### Per-directory rollup

`--view dir` answers "which layer owns DB access, shells out, or
reads env" without inferring layering from paths. Text output replaces the
per-category listing with one line per directory, busiest first:

```
By directory (3):
  app/api     4  env 3  subprocess 1
  app/db      2  env 1  db 1
  .           1  env 1
```

JSON keeps `surfaces` unchanged and adds `by_dir`, a list of
`{"dir", "total", "counts": {category: n}}` rows in the same order. The key is
absent unless `--view dir` is requested. It honours `--kind` and `--tests`, and
its totals sum to the flat `total`; `--limit N` keeps the N busiest directories.

The same project policy labels HTTP entries with `test_origin` and filters
`--tests exclude`, including direct-file and child-directory requests. JSON `test_scope`
and text disclose the selected anchor and policy basis; configured declarations also
identify their source. Conventional directory names match exactly: `testimonials/`,
`testdata/` and `testing/` remain included unless explicitly declared. Non-matches are
not proof of production status or runtime reachability. The full census remains
unfiltered. Invalid or unreadable selected policy fails role-bearing requests;
non-HTTP category requests without `--tests exclude` do not adopt the policy.

## Good Review Questions

- Does every network/db/sdk import correspond to a boundary the team actually
  knows about and monitors?
- Are there filesystem writes or subprocess calls outside expected locations?
- Does the CLI/HTTP/MCP surface match what's documented as the public
  interface?
- With `--tests exclude`, which boundary indicators remain outside the selected
  test/support files?
- With `--view dir`, does each boundary kind sit in the layer that should own it,
  or is it scattered across the tree?

## Limits

- Taxonomy-based — project-specific clients outside known libraries are not
  detected.
- Dynamic surface registrations (plugin-loaded routes, runtime-constructed
  subprocess commands) are not tracked.
- `http` does not read Django urlconf entries (`path()`/`re_path()` in `urls.py`) or React Router's file-based
  `route()`: routes declared that way are missing from the answer.
- C++ that leans on project macros (export/inline/attribute macros inside declarations, function-like macro
  lines without a semicolon) often parses only with error recovery, because tree-sitter does not expand
  macros: in Godot's `core/` about 45% of files do. Those files are listed in `recovered_files` (warning
  `W-SURFACE-3`), entries inside a recovered region carry `in_error_region`, and surface inside such a region
  can be missed. Swift's lens operators (`..`, `.~`) cause the same in a few files.
- `network`/`db`/`sdk` are mostly import-based: importing a known client library (or anything
  beneath it) is the surface. Python classifies the full imported name (`from google import
  genai` is `google.genai`) and never a relative import (`from .http import x` is the package's
  own module); C++ matches `#include` header roots as plain prefixes (`mysql` covers
  `mysql_driver.h`). PHP also counts its I/O builtins (`curl_init`, `fsockopen`, `mysqli_connect`,
  `new PDO`, and `fopen`/`file_get_contents` on an `http(s)://` or `ftp://` URL). For Go, Java,
  Kotlin, C#, Rust, Swift, Ruby, C++, Python and PHP the modules live in one rule table
  (`reveal/adapters/ast/surface_rules_imports.py`), with stdlib socket clients (`net.Dial`,
  `TcpStream::connect`, `TCPSocket`, `TcpClient`, `URLSession`) and the PHP builtins as call rows
  beside them; TypeScript/JavaScript classifies in its own scanner.
- `subprocess` is matched by call shape, not data flow: `subprocess.*`/`os.system`
  (Python, resolved through imports), `exec.Command` (Go), `ProcessBuilder` and
  `Runtime.getRuntime().exec` (Java/Kotlin), `Command::new` (Rust, only when
  imported from a `process` module), `Process.Start`/`ProcessStartInfo` (C#),
  `Process()` (Swift), `system`/backticks/`Open3` (Ruby), `system`/`popen`/`exec*` (C++). A
  launcher held in a variable (`rt.exec(...)`) is not detected. For those nine languages the
  patterns live in one rule table (`reveal/adapters/ast/surface_rules_subprocess.py`);
  TypeScript/JavaScript and PHP detect it in their own scanners.
- `fs` covers writes only, matched by call shape: `os.WriteFile`/`os.Create` (Go),
  `Files.write`, `new FileWriter()` (Java/Kotlin), `File.WriteAllText`, `new StreamWriter()`
  (C#), `fs::write`/`File::create` (Rust), `File.write`/`FileUtils.mkdir_p` (Ruby),
  `FileManager.default.createFile` (Swift). Swift's `data.write(to:)` is not detected. Those
  languages share one rule table (`reveal/adapters/ast/surface_rules_fs.py`); Python,
  TypeScript/JavaScript, PHP and C++ detect it in their own scanners. PHP's `fopen` counts with
  a literal writing mode, whatever expression names the file. Python reports `open` in any writing
  mode (`'wt'`, `'r+'`), `os.mkdir`/`os.makedirs`, a pathlib-shaped `.mkdir()` (no path argument),
  `Path.write_text`/`write_bytes`, a handle's `.write`/`.writelines` and
  `shutil.copy`/`copy2`/`copyfile`/`copytree`/`move`; `target` is the path written (the
  destination for shutil). A handle's `.write` reports the path its `with open(PATH) as f`,
  `f = open(PATH)` or `with p.open('w') as f` opened in the same function
  (`tempfile.NamedTemporaryFile(...)` for a temporary file); when the handle cannot be traced (a
  parameter, `self.fh`, a name bound more than once) `target` is the handle expression, never
  the data written. A handle bound only to a memory buffer or a network object (`io.BytesIO`,
  `socket.socket`, `telnetlib.Telnet`, an `aiohttp.web` response, by constructor or annotation)
  is not a file write; any other `.write` receiver counts.
- `env` covers reads with a string-literal key, matched by call shape: `os.Getenv`/`os.LookupEnv`
  (Go), `System.getenv` (Java/Kotlin), `Environment.GetEnvironmentVariable` (C#),
  `env::var`/`env::var_os` (Rust). For these five a key held in a variable or built by
  interpolation is not reported. The Python scanner does report it for `os.getenv(...)`, `os.environ.get(...)` and
  `os.environ[...]`, with `name` set to the source text of the key expression (`k`, `f'P_{k}'`) and the row marked
  `computed_key: true` (`[computed key: variable name unknown]` in text): that name is not a variable's name. Those five languages share one rule table (`reveal/adapters/ast/surface_rules_env.py`);
  Python, TypeScript/JavaScript, Ruby, PHP, Swift and C++ detect it in their own scanners
  (subscript and property forms such as `ENV['X']` and `process.env.X` are not table-expressible yet).
  PHP reads `getenv` and `$_ENV` keys in either quoting; an interpolated `"X_$y"` is not a literal.
  The scanners read `process.env.X` / `process.env['X']` and Vite's `import.meta.env.X` (an exact
  allowlist of objects: a local named `env` is not the environment), Swift's `getenv("X")` and
  `ProcessInfo.processInfo.environment["X"]`.
- C# `File`, `Process`, `Environment` and the writer and socket types match with or without their
  BCL namespace (`System.IO.File.WriteAllText`, `global::System.Environment...`), as do Java's
  `System.getenv`, `Files`, writer types and `ProcessBuilder` and Kotlin's `System.getenv` and
  `Files` with their package (`java.lang.System.getenv`); the same name under another qualifier
  is another type.
- Names that the language does not distinguish by case match without it: PHP function and
  class names (`CURL_INIT()`, `new pdo()`) are found in any case; every other language stays exact.
- C++ reads a call after a bare macro line (`CLEAN_PIPES` then `execvp(..);`, which tree-sitter parses
  as the declaration `CLEAN_PIPES execvp(..)`) from the declaration, inside a block. A macro-looking
  type (`CLEAN_PIPES`, `Py_BEGIN_ALLOW_THREADS`) gives a plain entry; any other type
  (`Runner system(cfg);`) gives an entry tagged `declaration_shaped`, because it may be a variable.
- No calibrated accuracy estimate is supplied. Coverage counts supported scanner
  population, not successful parses or per-category accuracy; consult parse/recovery
  diagnostics too. Treat results as a map to review, not a compliance-grade inventory.

## See Also

- `reveal help://schemas/surface` - JSON schema
- `reveal imports <dir>` - full import graph behind the `network`/`db`/`sdk` buckets
- `reveal metrics <dir>` - quality metrics for the same tree
