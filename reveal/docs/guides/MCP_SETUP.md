---
title: "Reveal MCP Server Setup"
type: guide
beth_topics:
  - reveal
  - mcp
  - claude-code
  - agent-integration
help_topic: mcp
help_description: "MCP server setup — 11 tools for Claude Code, Cursor, Windsurf"
help_category: ai_guides
---

# Reveal MCP Server

Reveal ships a first-class MCP (Model Context Protocol) server that exposes reveal's
capabilities as structured tools — no subprocess overhead, no stdout parsing,
native integration with Claude Code, Cursor, Windsurf, and any MCP-compatible agent.

## Installation

```bash
pip install "reveal-cli[mcp]"
```

The `reveal-mcp` command is an entry point of `reveal-cli` — no separate package — but it
needs the `mcp` extra: a plain `pip install reveal-cli` installs the command without the
`mcp` package, and `reveal-mcp` then exits 1 with the install hint.

The same command adds the extra if reveal is already installed and `mcp` isn't.

## Configuration

### Claude Code

Register the server with `claude mcp add` (Claude Code keeps MCP servers in `~/.claude.json`
and a project's `.mcp.json`, not in `settings.json`):

```bash
claude mcp add --scope user reveal -- reveal-mcp     # all projects
```

Or, per project, commit a `.mcp.json` at the repo root (`claude mcp add --scope project`
writes the same file):

```json
{ "mcpServers": { "reveal": { "command": "reveal-mcp" } } }
```

Claude Code asks you to approve a server it finds in a project `.mcp.json` the first time
(`claude mcp list` shows it as "Pending approval" until you do).

### Cursor / Windsurf

Add `reveal-mcp` as an MCP server in your IDE's MCP configuration.
Uses stdio transport by default — no port configuration needed.

### HTTP / SSE Transport

For HTTP-based clients:

```bash
reveal-mcp --transport sse --host 127.0.0.1 --port 8000
reveal-mcp --transport streamable-http --port 8080
```

## Available Tools

**Error handling:** an unambiguous call failure (bad path, unresolvable element,
unknown flag, an underlying exception) returns the call with `isError: true` in
the MCP result — check that field rather than string-matching the response text.
Input and operating-system failures retain actionable diagnostics. Unexpected
crashes return generic feedback; their original details are logged on the server.
Ordinary source text beginning with an error-like prefix remains tool output.
Declared queries (architecture, contracts, deps, hotspots, overview, surface, trace)
retain canonical analysis and output outcomes: fully failed analysis or required
output failure signals an error even when a renderer printed text. Usable partial
analysis stays a normal result with an explicit incompleteness warning.
A negative *verdict* from the tool itself (e.g. `reveal_health` returning FAIL, or
`reveal_check` finding issues) is not a call failure and always comes back with
`isError: false` — that's real output, not an error.

### `reveal_structure(path, depth=3, ext='', exclude='', files=False)`

Get the semantic structure of a file or directory — the first step of progressive
disclosure. Returns function signatures, imports, and class definitions for files;
file trees for directories. `depth`/`ext`/`exclude`/`files` scope the directory
case only, mirroring the CLI's `--depth`/`--ext`/`--exclude`/`--files`.

```
reveal_structure("src/auth.py")                    → all functions with signatures
reveal_structure("src/")                            → directory tree
reveal_structure("docs/", files=True, ext="md")     → doc-triage: flat, newest-first, *.md only
reveal_structure("src/", depth=1)                   → shallow tree on a large monorepo
reveal_structure("src/", exclude="vendor,*.log")    → tree with noise excluded
```

Token cost: ~150-750 tokens for a file (~1,300 for a 1,000-line module), ~100-3,000 for a directory.

### `reveal_element(path, element)`

Extract the full implementation of a specific function or class. Use after
`reveal_structure` to drill into exactly the code you need. It answers as
`reveal PATH ELEMENT` does: every element spelling the CLI takes (`Class.method`,
`:LINE`, `:START-END`, `function:2`, `@2`), the CLI's text, and the CLI's outcome. A name
that matches nothing is a tool error with the CLI's message and hint; a file that could not
be parsed is a tool error naming the parse error, not "not found".

```
reveal_element("src/auth.py", "validate_token")
reveal_element("src/auth.py", "TokenStore.refresh")
```

### `reveal_run(args)`

Run one reveal command line: `args` is everything after `reveal`, one list item per word.
It runs the CLI's own parsing and dispatch, so the grammar, the answer and its meaning are
the CLI's: nouns take flags, a path reads a file or one element of it, and a resource URI
(`git://FILE@REF`, `claude://session/NAME`, `sqlite://DB/TABLE`, `json://FILE/KEY`,
`help://TOPIC`) takes the same flags.

```
reveal_run(["calls", "src", "--callers", "validate_token", "--depth", "3"])
reveal_run(["ast", "src", "--kind", "function", "--sort=-complexity", "--limit", "10"])
reveal_run(["imports", "src", "--unused"])
reveal_run(["src/auth.py", "validate_token"])
reveal_run(["git://src/auth.py@main", "--format", "json"])
reveal_run(["calls", "--help"])                     → the noun's own flags
```

With `--format json` the result is the CLI's JSON answer exactly. An invalid request (an
unknown flag, a value outside its choices, a target that matches nothing: CLI exit 2) is a
tool error whose text names what the noun accepts, carrying the CLI's JSON document in JSON
mode; findings (exit 1) and an incomplete answer that says so in itself are results. The tool
is read-only: `--stdin`, `--copy`, file sinks (`--output FORMAT=PATH`) and the `dev` and
`offline` commands are refused.

### `reveal_query(uri, provenance=False)` (deprecated)

Deprecated, works until 1.0: `reveal_query` is replaced by `reveal_run([URI])`, which answers the same; the examples below use it.

Read one resource URI: a help topic, a git object, a session, a database table or a host.
Analysis nouns (call graphs, imports, metrics, AST queries, the overview) and every option go
through `reveal_run`, the same command line as the CLI. A query string on a noun's URI still
answers until 1.0, with a note naming its `reveal_run` form.

```
reveal_run(["ssl://api.example.com"])
reveal_run(["domain://example.com"])
reveal_run(["diff://git://main/.:git://HEAD/."])
reveal_run(["help://quick"])
reveal_run(["ast", "src/", "--where", "complexity>10", "--sort=-complexity"])
reveal_run(["calls", "src/", "--callers", "validate_token", "--depth", "3"])
reveal_run(["imports", "src/", "--unused"])
reveal_run(["xlsx", "model.xlsx", "--powerpivot", "tables"])
reveal_run(["git://src/auth.py@HEAD~1", "--format", "json", "--provenance"])
```

Options are flags on `reveal_run` (`--limit N`, `--sort [-]FIELD`, `--offset M`, `--format json`);
each noun lists its own with `reveal_run(["NOUN", "--help"])`, and `reveal_run(['help://schemas/<adapter>'])`
gives them as machine data. A declared noun refuses a flag it does not take, or one its
selected answer does not read (`reveal_run(["git", "FILE", "--view", "blame", "--limit", "5"])`),
naming its controls (exit 2). For severity/select filtering use the typed tool
(`reveal_check` has `severity`/`select`/`ignore`).

The deprecated `reveal_query` takes the URI alone; its `provenance=True` is `"--format", "json",
"--provenance"` on `reveal_run`. A provenance manifest (git state, command, timestamp) attaches to
dict results only, so ask for it only when the caller needs it (e.g. a finding that must cite evidence).
Unknown or unused query inputs are retained in `meta.warnings` in the JSON answer,
with the input names in `fields`. Text queries retain their warning notes.
See the [ignored-input contract](../development/OUTPUT_CONTRACT.md#ignored-inputs).

### `reveal_pack(path, budget, since, content, focus, architecture)`

Token-budgeted context snapshot — ideal for PR review. Selects the most important
files, with changed files first (when `since` is set). Set `architecture=True` to
prepend an architecture brief (entry points + high fan-in core abstractions).

```
reveal_pack("src/", budget=8000, since="main", content=True)
reveal_pack("src/", budget=8000, architecture=True)
```

With `content=True` (default):
- Changed files → full raw content
- Key files → reveal structure (function signatures, imports)
- Low-priority files → names only

### `reveal_check(path, severity, select, ignore)`

Run quality checks. Detects complexity hotspots, maintainability issues, style
violations, broken links. `select`/`ignore` take comma-separated rule codes or
series (e.g. `"M"`, `"B006,S701"`) — same as the CLI's `--select`/`--ignore`, and an
unknown code is an error rather than a clean result.

```
reveal_check("src/")
reveal_check("src/auth.py", severity="high")
reveal_check("src/", select="M", ignore="N")
```

Directory mode has no built-in result-count cap — an unfiltered call on a large,
issue-heavy directory can return a very large payload (measured 200K+ characters
on reveal's own `reveal/adapters/`, unlike `reveal check`'s CLI text mode, which
dedupes remediation guidance per rule rather than per occurrence). Always pass
`severity` and/or `select` on large directories to keep results bounded
(`severity="high"` reduced the same call to ~7K characters in that measurement).

### `reveal_nav(path, element, view=...)`

Navigate inside a function — the final level of progressive disclosure. The
answer is `reveal PATH ELEMENT --view VIEW`'s.

```
reveal_nav("src/auth.py", "validate_token", view="boundary")  → inputs + environment + effects
reveal_nav("src/auth.py", "validate_token", view="effects")   → classified outbound calls (db/http/cache/log/file)
reveal_nav("src/auth.py", "validate_token", view="exits")     → exit paths with gate conditions
reveal_nav("src/auth.py", "validate_token", view="flow", kind=["if"])  → conditional branch map
reveal_nav("src/auth.py", "validate_token", "varflow", "token")  → data flow of one variable
```

The operations outside the views go in `flag`, with `flag_value`, which is required for `varflow`, `keys` and `narrow` (a variable name); it is optional
for `calls` (a range) and `around` (context lines). `varflow` without it returns a tool error.

Failure to open the requested navigation source or resolve a selected function or
method returns a tool error (`is_error=true`). Empty answers and warning-bearing
results keep their existing successful behavior. Unsupported-analyzer and other
legacy exits retain captured text; inspect diagnostics for their stated limits.

Answers "what does this function touch outside itself?" without ever reading source.

### `reveal_grep(path, pattern, ignore_case)`

Cross-file text/identifier search grouped by enclosing function — use instead of
shell grep when you want matches tied to the function/class they're in.

```
reveal_grep("src/", "API_TIMEOUT")
reveal_grep("src/auth.py", "validate_.*token", ignore_case=True)
```

### `reveal_trace(path, entry_point, depth)` (deprecated)

Deprecated, works until 1.0: `reveal_trace` is replaced by `reveal_run(["calls", PATH, "--callees", FUNC, "--depth", N, "--detail", "full"])`.

Depth-indented call-graph narrative from one entry point — each frame shows
location, parameters, classified side effects, and what it calls next. It is
the same callee walk as `reveal_run(["calls", "src/", "--callees", "process_order", "--depth", "2", "--detail", "full"])`,
which replaces it: the CLI's `reveal trace` and `trace://` are retired and print a
replaced-by note, as this tool does.
Both trace spellings retain a normal MCP response when canonical evidence proves the
entry point is absent; CLI/URI shell invocations use exit 2 for that request.
Incomplete evidence cannot prove absence. Required analysis/output failure remains
an MCP error, while usable partial narratives disclose incompleteness. For proven absence, provenance
JSON retains the structured error without a duplicate stderr echo. Ignored-input
diagnostics are included in `meta.warnings`, keeping the response parseable as one
JSON value. Other captured stderr keeps its existing behavior.

```
reveal_run(["calls", "src/", "--callees", "process_order", "--depth", "2", "--detail", "full"])
```

### `reveal_health(target, select)`

Unified PASS/WARN/FAIL health check for a path (code quality) or a URI
resource (`ssl://`, `mysql://`, `domain://`) — a quicker go/no-go read than
`reveal_check` when you just need a verdict per target.

```
reveal_health("src/")
reveal_health("ssl://api.example.com")
reveal_health("mysql://prod")
```

### `reveal_review(target, select)` (deprecated)

Deprecated, works until 1.0: `reveal_review` is replaced by `reveal_run(["check", "--changed", RANGE])` (a git range), `reveal_run(["check", PATH])` and `reveal_run(["diff", "git://A/.", "git://B/."])`.

PR-merge quality assessment: violations, hotspots, and complexity spikes in
one report. A git range (`"main..feature"`) scopes analysis to only the
changed files; a directory reviews the whole tree.

```
reveal_run(["check", "--changed", "main..feature"])
reveal_run(["check", "src/", "--select", "B,S"])
```

## Request freshness and incomplete scans

Each serialized tool request starts with fresh configuration and Python project
inventory. The rule-wide indexes (I002, D005, T006 and M102) are kept across requests
only while a stat fingerprint of their project tree is unchanged, so a repeated call on
an unchanged project is fast and any edit under the root rebuilds them on the next
request. Disk and grammar
caches retain their own validation, and other manifest/schema/deep-call caches
have separate freshness scope.

`reveal_check` and `reveal_review` disclose scan caps and parse losses for the
projects reached by that request. An incomplete zero-result scan says no findings
in the checked population, rather than claiming a clean scan. D005 shows the total
failed-file count, up to five examples, and the remaining count.
D005 also retains directory-discovery loss, qualifies potentially missing duplicate
clusters and participating-file observations, and rebuilds traversal-incomplete indexes
at the next request. Healthy and cap-only indexes retain their validated reuse.

`reveal_check` also reports directory-enumeration failures while discovering its
candidate files, including failures with no surviving files. Its notes identify the
requested root and known causes; file and scope counts cover only the discovered
population, and missing findings remain possible. Severity filters do not hide those
notes. A genuinely empty directory retains the normal no-files response. The CLI
uses its existing incomplete-scan exit 3 (or 0 with `--exit-zero`); `--profile-rules`
displays the discovery warning while retaining its profiling exit behavior.

## Available Resources

Unlike Tools (model-decided actions), Resources are read-only, non-side-effecting
reference data — an MCP host can load and cache them (`ttlMs`) instead of spending
a tool call every time an agent needs to check valid syntax. All five mirror
`reveal_run(['help://...'])` output, exposed via the protocol-native primitive too.

| Resource URI | Content |
|---|---|
| `help://agent` | The one-screen agent orientation, the same text as `reveal --agent-help`: read it first |
| `help://quick` | Router map of every adapter/task with a starter query |
| `help://adapters` | Full adapter catalog — one-line syntax + example per scheme |
| `help://rules` | Quality-check rule catalog (B/S/I/C/M categories) |
| `help://schemas/{adapter}` | Exact query syntax for one adapter, e.g. `help://schemas/calls` |

## Recommended Agent Workflow

```
# 0. Orient in an unfamiliar codebase first
reveal_run(["overview", "src/"])            # compact scope, component and import map with coverage

# 1. Understand the shape of a codebase area
reveal_structure("src/")                    # ~100-3,000 tokens by size: what files exist

# 2. Understand a specific file
reveal_structure("src/auth.py")             # ~150-750 tokens: all functions

# 3. Read only what you need
reveal_element("src/auth.py", "validate_token")  # ~100-600 tokens: one function

# 4. PR review context in one call
reveal_pack("src/", since="main", budget=8000, content=True)

# 5. Check whether a function is used before removing it
reveal_run(["calls", "src/", "--callers", "validate_item"])

# 6. Impact analysis before changing a function
reveal_run(["calls", "src/", "--callers", "validate_token", "--depth", "3"])
```

## Cross-Resource Workflows

Reveal adapters cover more than source code. A resource URI takes the same flags on `reveal_run`:

```
# Search prior Claude sessions for a topic
reveal_run(["claude://sessions/", "--match", "validate_token"])
reveal_run(["claude://sessions/", "--match", "auth", "--since", "2026-03-01"])

# Search OpenAI Codex CLI sessions
reveal_run(["codex://sessions/", "--where", "session~=validate_token"])
reveal_run(["codex://sessions/", "--match", "authentication"])

# Git history — commits mentioning a keyword
reveal_run(["git", ".", "--view", "history", "--where", "message~=fix"])

# Markdown docs — full-text + metadata filter
reveal_run(["markdown", "docs/", "--where", "type=procedure", "--match", "retry"])

# SQLite database introspection
reveal_run(["sqlite:///path/to/app.db"])

# Discover all available adapters (including project-local plugins)
reveal_run(["help://adapters"])

# Get machine-readable schema for any adapter
reveal_run(["help://schemas/claude"])
reveal_run(["help://schemas/git"])
```

When you're uncertain what adapter to use, start with:
```
reveal_run(["help://quick"])   # compact intent router, ~1,600 tokens
```

## Token Efficiency

| Tool | Typical tokens | Instead of |
|------|---------------|------------|
| `reveal_structure(dir)` | ~100–3,000 (by size) | — |
| `reveal_structure(file)` | ~150–750 (~1,300 for 1,000 lines) | reading the whole file |
| `reveal_element(file, fn)` | ~100–600 | reading the whole file for one function |
| `reveal_pack(dir, budget=8000)` | a few hundred to a few thousand (the budget bounds the files picked, not the answer) | One call instead of N calls |
| `reveal_run(["calls", DIR, "--callers", NAME])` | ~100 | grep hits with imports and comments |
| `reveal_grep(dir, pattern)` | 100–500 | each hit's line, grouped by function, vs raw grep output |
| `reveal_run(["calls", dir, "--callees", entry_point, "--detail", "full"])` | 300–1000 | one call vs manual multi-file call chasing |

## Debugging

```bash
# Verify reveal-mcp is installed
reveal-mcp --help

# Test directly (JSON-RPC over stdin; the server answers only after initialize)
printf '%s\n' \
  '{"jsonrpc":"2.0","id":0,"method":"initialize","params":{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"t","version":"1"}}}' \
  '{"jsonrpc":"2.0","method":"notifications/initialized"}' \
  '{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}' | reveal-mcp
```

### Access logging

reveal-mcp does not confine which paths/URIs a tool call can read — every
`path`/`uri`/`target` argument is trusted as-is. For a
post-hoc audit trail of what every tool call actually touched (useful if a
prompt-injection-driven call is suspected), opt in:

```bash
REVEAL_MCP_ACCESS_LOG=1 reveal-mcp             # append one JSON line per tool call
                                                # default path: ~/.reveal/mcp_access.jsonl
REVEAL_MCP_ACCESS_LOG_PATH=/custom/path.jsonl  # override the log location
```

Off by default (no disk writes, no perf cost) — best-effort and never fails
a tool call even if the log write itself fails.

### Resolved: the server used to die under heavy concurrent tool calls

Earlier releases could hit a server crash — the client reporting
`Connection closed`, or several in-flight tool calls failing at once — under
sustained heavy parallel `reveal_*` calls. This is fixed as of the
`tree-sitter-language-pack>=1.8.1` / `tree-sitter<0.26.0` pins
and no longer needs a workaround; kept here for anyone debugging an older
install.

**Cause.** reveal's previously-pinned `tree-sitter-language-pack<1.12.5`
supplied a parser whose `Tree` objects carried a hard thread-affinity
contract (they are pyo3 `unsendable` types). `reveal-mcp` runs each tool call
on its own worker thread, and Python's cyclic garbage collector could reclaim
a `Tree` on a *different* thread than the one that built it. That violated the
contract and could abort the process outright — an abort that cannot be caught
and handled from Python.

**Fix.** Moving past the `tree-sitter-language-pack<1.12.5` pin hands reveal
the core `tree-sitter` C binding (no thread-affinity constraint) instead of
the vendored pyo3 parser this bug depended on. `pyproject.toml` now requires
`tree-sitter-language-pack>=1.8.1` (its upper bound is the newest release reveal was tested on, never `<1.12.5` again) — verified fixed:
fresh venv, `tree-sitter-language-pack==1.14.3`, the
original concurrent-GC repro (previously ~4,900 errors + `SIGABRT`) now exits
clean. If you still hit a crash on a current install, restart the MCP server
and file an issue — see [PyO3 #3688](https://github.com/PyO3/pyo3/issues/3688)
for the underlying upstream behavior.

---

## See Also

- [../QUICK_START.md](../QUICK_START.md) — Ground yourself on the CLI before exposing reveal as MCP tools.
- [RECIPES.md](RECIPES.md) — Task patterns that map directly onto the `reveal_*` MCP tools.
- [../adapters/CLAUDE_ADAPTER_GUIDE.md](../adapters/CLAUDE_ADAPTER_GUIDE.md) — `claude://` adapter for inspecting Claude Code session transcripts.
