---
title: "Reveal Architecture"
type: reference
beth_topics:
  - reveal
  - architecture
  - adapter
  - output-contract
  - progressive-disclosure
---

# Reveal Architecture

> **One mental model**: Structure → Element → Detail, enforced by the base class, expressed through URI schemes, rendered as token-efficient structured output.

This document explains how Reveal works end-to-end: URI routing, the adapter lifecycle, output contract, query parameter pipeline, help system tiers, and subcommand orchestration. Read it before contributing an adapter or subcommand.

---

## Contents

1. [System Overview](#system-overview)
2. [URI Routing](#uri-routing)
3. [Adapter Lifecycle](#adapter-lifecycle)
4. [Output Contract](#output-contract)
5. [Query Parameter Pipeline](#query-parameter-pipeline)
6. [Help System Tiers](#help-system-tiers)
7. [Subcommand Orchestration](#subcommand-orchestration)
8. [Renderer Layer](#renderer-layer)
9. [Adding an Adapter (Checklist)](#adding-an-adapter-checklist)
10. [Known Design Decisions](#known-design-decisions)

---

## System Overview

```
User input (CLI)
      │
      ▼
  main.py              — entry point; dispatches to special modes or _main_impl
      │
      ▼
  cli/routing.py       — URI vs file detection; adapter instantiation; rendering
      │
  ┌───┴──────────────┐
  │                  │
  ▼                  ▼
Adapter            FileAnalyzer
(URI scheme)       (file path)
  │
  ▼
get_structure() / get_element()
  │
  ▼
Output Contract dict
  │
  ▼
Renderer / JSON / grep
```

Reveal has two parallel paths:
- **File path** → `FileAnalyzer` (tree-sitter + language analyzers) → structured output
- **URI scheme** (`ssl://`, `ast://`, etc.) → `ResourceAdapter` → structured output

Both converge on the same rendering layer and the same Output Contract format.

---

## URI Routing

**Entry point**: `reveal/cli/routing.py` → `handle_uri()`

### Detection

A target is a URI if it:
1. Matches `scheme://...` where `scheme` is a registered adapter
2. Or is explicitly treated as a file path otherwise

### Parsing

`scheme://resource[/element][?query_params]`

| Component | Example | Role |
|-----------|---------|------|
| scheme | `ssl` | Selects the adapter class from `_ADAPTER_REGISTRY` |
| resource | `example.com` or `./src` | Passed to adapter `__init__` |
| element | `users` in `sqlite:///app.db/users` | Selects `get_element()` instead of `get_structure()` |
| query_params | `?complexity>10&format=json` | Parsed by `parse_query_params()` in `utils/query.py` |

### Adapter Registry

`reveal/adapters/base.py` maintains `_ADAPTER_REGISTRY: Dict[str, type]`. Adapters register at import time via `@register_adapter('scheme')`. The registry is populated by `import reveal.adapters` (which imports all sub-packages).

```python
@register_adapter('sqlite')
@register_renderer(SqliteRenderer)
class SQLiteAdapter(ResourceAdapter):
    ...
```

---

## Adapter Lifecycle

Adapter queries select construction, analyze, then render or extract an element:

```
from_uri(scheme, resource, element) / declared or bound API construction
      ▼
__init__(resource, query) or __init__(resource, params=bound_controls)
      │
      ▼
get_structure() / get_structure(**kwargs) / get_element(name, **kwargs)
```

The base class `ResourceAdapter` (`reveal/adapters/base.py`) enforces:
- `get_structure()` — **required**, abstract
- `get_element()` — optional (returns `None` by default)
- `get_available_elements()` — optional (for autonomous agent exploration)
- `get_schema()` — static, machine-readable schema (for `help://schemas/<adapter>` and `--discover`)
- `get_help()` — static, human-readable help (for `help://<adapter>`)

### Constructor Conventions

Builtins declare `LEGACY_INIT = False` and use the canonical factory in
`reveal/adapters/factory.py`: resource/query arguments construct once and constructor
errors propagate unchanged. Already-bound `params=` keeps literal question-mark paths
out of URI serialization. Custom `from_uri` implementations may own specialized
resource formats.

The deprecated five-strategy chain remains for unadopted legacy plugins. With a
resource it tries query-parsing, resource-argument, keyword `base_path`/query,
no-argument, then full-URI construction; without a resource, no-argument construction
comes first. This compatibility chain does not select builtin construction.

### Constructor-bound structure calls

Every declared noun is constructor-bound: a class's own `PARAM_SPECS` with the canonical
constructor, or a class-local `BOUND_QUERY_CALL = True` on a class that inherits its declarations
(the retired `stats://` and `architecture://`). Their real `get_structure(self)` methods receive
already-bound controls, and the shared structure boundary bypasses signature-name keyword
forwarding. API structure queries bind typed keyword overrides through the same `ParamSpec`
declarations, and the same checks (unsupported, unread and element refusals), before analysis.
Other adapter methods and check dispatch retain their contracts.

Adoption is class-local: a subclass declares it explicitly, so an inherited declaration
does not bypass a plugin's custom `from_uri`. The developer protocol and normalization
rules live in the [output contract](reveal/docs/development/OUTPUT_CONTRACT.md).
The existing boundary ratchet tracks remaining bare class-body
`get_structure(**kwargs)` methods; removing one signature sink still requires semantic
input/transport qualification at that owner.

---

## Output Contract

**Spec**: `reveal/docs/OUTPUT_CONTRACT.md`

Every `get_structure()` and `get_element()` return must include these required fields:

| Field | Type | Value |
|-------|------|-------|
| `contract_version` | string | `"1.0"` or `"1.1"` |
| `type` | string | Matches a declared entry in `get_schema()['output_types']` |
| `source` | string | The URI or path that was queried |
| `source_type` | string | Semantic type: `"directory"`, `"database"`, `"host"`, `"table"`, etc. |

**v1.1 addition** — `meta` dict for parse confidence (tree-sitter adapters):

```python
{
    'contract_version': '1.1',
    'type': 'ast_query',
    'source': 'src/',
    'source_type': 'directory',
    'meta': ResourceAdapter.create_meta(
        parse_mode='tree_sitter_full',
        confidence=0.95,
        warnings=[...],
        errors=[...]
    ),
    ...
}
```

### Compliance Testing

`tests/test_output_contract_compliance.py` — 30 tests. Calls `get_structure()` on all locally-testable adapters (14 of 22) and verifies required fields + schema consistency. Network adapters (ssl, mysql, domain, autossl, cpanel) are explicitly skipped with documented skip reasons.

Run: `pytest tests/test_output_contract_compliance.py`

---

## Query Parameter Pipeline

**Parser**: `reveal/utils/query_parser.py` → `parse_query_params(uri_or_query_string)`

All adapters MUST use `parse_query_params()`. Never parse `?` strings manually — this was unified in v0.63.0 replacing 4 hand-rolled loops.

`utils/query.py` is a backward-compat re-export shim. The logic lives in three focused modules (BACK-184, kotowiro-0417):
- `query_parser.py` — `coerce_value`, `parse_query_params`, `QueryFilter`, `parse_query_filters`
- `query_eval.py` — `compare_values`, `apply_filter`, `apply_filters`
- `query_control.py` — `ResultControl`, `parse_result_control`, `apply_result_control`, `apply_budget_limits`

Import from whichever module is appropriate; `utils/query.py` still works for existing code.

### Supported Operators

| Operator | Meaning | Example |
|----------|---------|---------|
| `=` | Equals | `?type=function` |
| `!=` | Not equals | `?type!=method` |
| `>` / `<` | Numeric comparison | `?complexity>10` |
| `>=` / `<=` | Numeric comparison | `?lines>=50` |
| `~=` | Regex / glob match | `?name~=test_*` |
| `..` | Range (inclusive) | `?lines=10..50` |

### Budget Limits

`reveal/utils/query_control.py` → `apply_budget_limits(data, adapter)` applies `--max-items` to the adapter's declared `BUDGET_LIST_FIELD`. Adapters opt in by setting the class attribute to the name of the top-level list field in their `get_structure()` output:

```python
class MyAdapter(ResourceAdapter):
    BUDGET_LIST_FIELD = 'results'   # --max-items trims data['results']
```

`None` (the default) means the adapter has no budget-limitable list field and `--max-items` is a no-op.

**Current adopters** (field name → adapter):

| Field | Adapters |
|-------|---------|
| `'results'` | `ast://`, `ssl://`, `claude://`, `markdown://` |
| `'commits'` | `git://` |
| `'files'` | `metrics://` |
| `'checks'` | `domain://`, `mysql://` |
| `'levels'` | `calls://` |

### Universal Params

These params are handled at the routing layer, not per-adapter:
- `format=json` — emit JSON instead of text
- `format=grep` — emit grep-compatible lines
- `format=dot` — emit Graphviz DOT (where supported)
- `show=dict-heatmap` / `show=dict-schemas` — override display mode (ast://; `show=calls` is retired, use `calls://`)

---

## Help System Tiers

Three help tiers serve different consumers:

| Tier | Command | Audience | Token cost |
|------|---------|----------|------------|
| 1 | `reveal --help` | Humans — argparse-generated flag/subcommand reference | Low |
| 2 | `reveal help://<topic>` | Humans + agents — progressive per-topic discovery | Medium |
| 3 | `reveal --agent-help` | AI agents — comprehensive task-pattern recipe reference | High (~12K tokens) |

### Schema Discovery

`reveal help://schemas/<adapter>` → calls `get_schema()` → returns JSON schema for programmatic consumers.

`reveal help://schemas/all` → dumps every public adapter's schema in one JSON document (output_types, query_params, cli_flags, examples, notes) — 24 public adapters; `reveal help://schemas/reveal` answers reveal's own internal self-check adapter. Designed for agent capability detection.

### Help Data Sources

Adapters serve help via two patterns:

1. **`help.py` module** — rich Python-generated help (ast://, calls://, json://, etc.)
2. **YAML files** — `reveal/adapters/help_data/<adapter>.yaml` loaded via `load_help_data()` (sqlite://, domain://, ssl://, imports://, metrics://, mysql://, diff://, nginx://, xlsx://)

---

## Subcommand Orchestration

Several subcommands compose adapters into higher-level workflows. The full list is `COMMANDS` in `reveal/cli/invocation.py`:

| Subcommand | File | What it composes |
|------------|------|-----------------|
| `reveal check <dir>` | `cli/commands/check.py` | Runs quality rules (B/M/I/V/L/N series) |
| `reveal review <diff>` | `cli/commands/review.py` | Retired (BACK-2068): replaced by `reveal check --changed <range>` and `reveal diff`; answers until the cut |
| `reveal health <dir>` | `cli/commands/health.py` | CI-oriented: exit 0 pass, 1 findings, 2 usage, 3 a check failed or was incomplete (`--fail-on none` skips 1) |
| `reveal pack <dir>` | `adapters/pack.py` (declared) | Token-budgeted context snapshots for LLMs |
| `reveal hotspots <dir>` | `adapters/hotspots.py` (declared) | Retired (BACK-2149): `reveal metrics <dir> --view hotspots` (files) and `reveal ast <dir> --where 'complexity>=10' --sort=-complexity` (functions) replace it; it answers until the cut |
| `reveal dev <cmd>` | `cli/commands/dev.py` | Developer tooling (new-adapter scaffold, etc.) |

`main()` parses the command line once, into an `Invocation`, which names the subcommand. `main._dispatch_and_run` runs a subcommand and the path/URI form the same way: parse with the command's own parser, apply the global flags and `--copy`, and run. A subcommand runs through `cli/routing/subcommand.py`, which applies the flag ledger and the `--exclude`/REVEAL_IGNORE walk scope (BACK-1058, BACK-1539). Subcommands call adapters programmatically (not via URI routing) and compose their outputs.

### Example: `reveal check --changed` (replaces retired `reveal review`)

```
reveal check --changed main..feature
      │
      ├─ git diff main..feature              → changed files in range
      ├─ reveal check <changed files>        → rule violations (B/M/I/V/L/N series)
      └─ reveal diff git://main/. git://HEAD/. → structural diff + complexity delta
             │
             ▼
         Unified check/diff workflow (text or JSON)
```

---

## Renderer Layer

**Location**: `reveal/rendering/`

Rendering is separate from data production. Adapters return dicts; renderers format them.

### Dispatch

`reveal/adapters/base.py` → `_RENDERER_REGISTRY` maps scheme → renderer class. `@register_renderer(MyRenderer)` on an adapter class wires this automatically.

For adapters without a custom renderer, the base renderer handles JSON, grep, and generic text output.

### Format Flags

- `--format json` → skip renderer, emit `json.dumps(result)`
- `--format grep` → grep-compatible `file:line:match` lines
- `--format dot` → Graphviz DOT (calls://)
- (default) → text renderer for the adapter's type
- An adapter's `get_help()['output_formats']` is enforced (`cli/routing/formats.py`, BACK-1425): an explicit `--format` it does not declare exits 2 rather than falling back to text. Declare a format only once its renderer actually produces it.

### Field Selection

`reveal/display/formatting.py` → `filter_fields(data, fields)` applies `--fields name,complexity` filtering post-render. Works with any adapter that returns a dict with a list field.

---

## Adding an Adapter (Checklist)

1. **Create** `reveal/adapters/<scheme>/` directory with `__init__.py`, `adapter.py`, `renderer.py`
2. **Inherit** from `ResourceAdapter`; decorate with `@register_adapter('scheme')` and `@register_renderer(MyRenderer)`
3. **Implement** `get_structure()` — required; `get_element()` — if element drill-down makes sense
4. **Output Contract**: return `contract_version`, `type`, `source`, `source_type` from both methods
5. **Schema**: implement `get_schema()` returning `output_types`, `query_params`, `cli_flags`, `example_queries`, `notes`. Every `type` returned by `get_structure()`/`get_element()` must appear in `output_types`
6. **Help**: implement `get_help()` or add `reveal/adapters/help_data/<scheme>.yaml`
7. **Tests**: add `tests/test_<scheme>_adapter.py`. Run `pytest tests/test_output_contract_compliance.py` — it will automatically test your new adapter
8. **Docs**: add `reveal/docs/<SCHEME>_ADAPTER_GUIDE.md` and link it from `reveal/docs/INDEX.md`
9. **CHANGELOG**: add entry under `[Unreleased]`

### Adapter Quality Tiers (Target)

| Tier | Requirements |
|------|-------------|
| Experimental | `get_schema()` + `get_structure()` + output contract + basic tests |
| Beta | + `get_element()` + conformance suite pass + 20+ tests + adapter guide doc |
| Stable | + production incident survival + 50+ tests + well-linked docs |

---

## Known Design Decisions

Intentional choices that look like bugs but aren't.

### `file_handler.py` re-exports nginx handlers

`reveal/file_handler.py` re-exports ~25 symbols from `reveal/adapters/nginx/handlers.py` with a `# noqa: F401 — re-exported for backward compat` comment. This is intentional: the nginx handlers were originally defined in `file_handler.py` and moved to `adapters/nginx/` in v0.67.0. The re-exports preserve the import path for any external code that imports them from `reveal.file_handler`. New code should import directly from `reveal.adapters.nginx.handlers`.

### `_grep_extract()` always returns `None`

`FileAnalyzer._grep_extract()` exists as a documented intentional no-op. Substring search across source produces confidently wrong results (hits comments, strings, variable references). Analyzers that need element extraction override `extract_element()` directly with language-aware logic.

### `_extract_relationships()` — file-level call graph hook

`FileAnalyzer._extract_relationships(structure)` is called by `_render_json_output()` after `get_structure()`. When non-empty, its result appears as a top-level `relationships` key in `--format json` output.

`TreeSitterAnalyzer` overrides it to flatten per-function `calls` lists into a flat edge list:
```python
{'calls': [{'from': 'caller_name', 'from_line': 10, 'to': 'callee_name'}, ...]}
```

The base `FileAnalyzer` implementation returns `{}` (no-op). Analyzers for non-code formats (markdown, CSV, nginx config, etc.) inherit the no-op and produce no `relationships` key. Future work: import edges could be added as a second key (`imports`) for languages where `imports://` cross-file analysis is overkill.

### Per-thread parse cache in `treesitter.py`

`_get_parse_cache()` returns a `threading.local()`-scoped `OrderedDict` (max 128 entries per thread), reachable via `_parse_cache_local`. It exists to avoid redundant parses during multi-pass analysis within one thread (e.g., `reveal check` running multiple rules against the same file). It was a single module-level dict shared across all analyzers in a process until BACK-1136: reveal-mcp dispatches each tool call onto its own `anyio` worker thread, and tree-sitter's `Tree`/`Node` objects are pyo3 types that are not `Send` — a second thread touching, overwriting, or garbage-collecting one built by a different thread panics or raises an unraisable `RuntimeError` in the Rust extension, which could kill the whole server process. Making the cache thread-local means no thread ever *explicitly* touches another thread's Tree/Node objects; the trade-off is that cache hits no longer cross threads (each reveal-mcp worker thread rebuilds its own cache for a file the first time it lands on that thread), which only matters for the concurrent MCP-server case — the single-threaded CLI's behavior is unchanged.

The same rule holds for every cache whose values hold trees or nodes: `get_tree`'s recent-parse memo (BACK-2050), `tree_root`'s root memo and the rules' kind index are per thread, and markdown's inline trees and the rules' parses come from `get_tree` instead of a process-wide cache of their own (BACK-2115). An entry is keyed on `(path, mtime_ns, size)` from the stat `FileAnalyzer` takes before it reads the content, the same stat the structure disk cache's fingerprint uses, so an edit that keeps the mtime but changes the size, or that lands after the read, is never served the old tree or stored under the new file's key (BACK-2116).

**This is a mitigation, not a complete fix — do not read it as "the thread-safety problem is solved."** A thread-local cache stops threads from reaching into each other's cache entries, but it cannot stop CPython's *cyclic garbage collector*, which runs on whichever thread happens to trigger a collection and will reclaim cycles holding `Tree`/`Node` objects created on some other thread. That path violates the same pyo3 `unsendable` contract and is not addressable from reveal's side. Measured directly against the pinned language-pack version (minimal harness, no reveal code): dropping a `Tree` cross-thread and collecting a `Tree`-bearing reference cycle from another thread each raise `RuntimeError: Tree is unsendable, but is being dropped on another thread`, and a concurrent-GC stress loop produces thousands of them plus a **`SIGABRT` hard abort** that cannot be caught from Python (see [PyO3 #3688](https://github.com/PyO3/pyo3/issues/3688), [#5067](https://github.com/PyO3/pyo3/issues/5067)).

The root cause was the `tree-sitter-language-pack>=1.8.1,<1.12.5` pin that used to live in `pyproject.toml`: at or below `1.12.2` the pack supplies a *vendored* pyo3-backed parser whose `Parser`/`Tree` are `#[pyclass(unsendable)]`. Past that pin (`1.12.5`+) `get_parser` hands back the installed **core `tree_sitter` C binding**, which carries no thread-affinity constraint — the same stress test then reports zero errors and exits cleanly. As of `BACK-1161`, that `<1.12.5` ceiling has been dropped from `pyproject.toml` (now `tree-sitter-language-pack>=1.8.1`, paired with a new `tree-sitter<0.26.0` core ceiling for an unrelated refcounting bug), which should resolve this failure class on a fresh install — but it is not yet independently re-verified against this specific crash (`BACK-1146` note #6).

### Complexity metrics in `complexity.py`

Cyclomatic complexity and nesting depth calculations live in `reveal/complexity.py` as standalone functions (BACK-187, kotowiro-0417). `TreeSitterAnalyzer._calculate_complexity_and_depth()` delegates to `calculate_complexity_and_depth(node)` — `self` is not used. This separates the structure-parsing concern from the metrics concern and allows the complexity module to be imported independently of the analyzer base class.

### `staticmethod` aliases in `ClaudeAdapter` preserve test interface after handler split

`reveal/adapters/claude/handlers/` contains module-level functions extracted from `ClaudeAdapter` (BACK-241, strong-scepter-0426). Tests in `test_back035_036_037.py` and `test_claude_adapter_gaps.py` call these as class methods (e.g. `ClaudeAdapter._extract_project_from_dir(...)`). Rather than update all test call sites, the class re-imports the moved functions and wraps them with `staticmethod()`:

```python
from .handlers.sessions import _extract_project_from_dir, ...
_extract_project_from_dir = staticmethod(_extract_project_from_dir)  # type: ignore[assignment]
```

This is intentional: the `# type: ignore` suppresses mypy's complaint about re-assigning a module-level name to a descriptor. The interface is semantically correct — the function takes no `self` and is callable as both `ClaudeAdapter._extract_project_from_dir(...)` and `_extract_project_from_dir(...)`.

---

*Last updated: session strong-scepter-0426*
