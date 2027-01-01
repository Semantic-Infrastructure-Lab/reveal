---
title: "reveal Subcommands"
type: guide
help_topic: subcommands
help_description: "High-level workflow subcommands (dev, health, pack, ...)"
help_category: feature_guides
---

# reveal Subcommands

Reference for reveal's top-level subcommands. These are high-level workflow commands distinct from URI adapters.

---

## reveal dev — Developer Tooling

Scaffolding and introspection tools for extending Reveal.

### Commands

```
reveal dev new-adapter NAME [--uri SCHEME]        # Scaffold a new URI adapter
reveal dev new-analyzer NAME [--ext EXT]          # Scaffold a new file analyzer
reveal dev new-rule CODE NAME [--category CAT]    # Scaffold a new quality rule
reveal dev inspect-config                         # Show effective .reveal.yaml config
```

### CLI Flags

Check displays medium and above by default. Low findings are counted once in text and
in JSON `summary.low_count`; `summary.severity_counts` includes the full finding set.
`--max-items`, `--limit` and `--severity` change displayed rows, while severity gates
use the full set. Incomplete analysis or required output failure still exits 3.

| Flag | Description |
|------|-------------|
| `--uri SCHEME` | URI scheme for new adapter (e.g., `mydb`) |
| `--ext EXT` | File extension for new analyzer (e.g., `.myext`) |
| `--category CAT` | Rule category (bugs, maintainability, performance, etc.) |

### Examples

```bash
reveal dev new-adapter mydb --uri mydb        # Creates adapters/mydb/ scaffold
reveal dev new-analyzer toml --ext .toml      # Creates analyzers/toml.py scaffold
reveal dev new-rule M999 "Too Long" --category maintainability
reveal dev inspect-config                     # See config applied to current dir
```

### Scaffold Output

New adapters and analyzers are created in the current reveal source tree.
Rules are added to `reveal/rules/`.

### See Also

- `reveal help://scaffolding` — Full scaffolding guide
- `reveal help://adapter-authoring` — How to write adapters
- `reveal dev --help` — Full flag reference

---

## reveal review — Retired

`reveal review` is retired and was removed at 1.0: it exits 2 and names `reveal check --changed RANGE` (the rule pass)
and `reveal diff` (the structural diff). `reveal check --changed` uses `check`'s exit table: `0` no
high-severity finding, `1` one or more, `2` an unusable range, `3` incomplete; `--fail-on low` counts every finding, and `--fail-on none` reports findings without failing.

### Replacements

| Was | Now |
|-----|-----|
| the rule pass over a git range | `reveal check --changed main..feature` |
| the rule pass over a directory | `reveal check ./src` |
| the structural changes section | `reveal 'diff://git://main/.:git://feature/.'` |
| the hotspots section | `reveal metrics <path> --view hotspots` |
| the complex-functions section | `reveal ast '<path>' --where 'complexity>10' --sort=-complexity` |

### CI/CD Integration

```bash
# Fail on a high or critical finding in the files a PR changed
reveal check --changed main..HEAD

# Fail on any finding
reveal check --changed main..HEAD --fail-on low

# The same gate written against the JSON
reveal check --changed main..HEAD --format json | jq -e '.summary.total_issues == 0'
```

`jq -e` is what makes the jq line a gate: without it jq prints `false` and exits 0.

### See Also

- `reveal check` — Run quality rules on files, directories or a git range
- `reveal health` — Health check for services (ssl, domain, mysql, sqlite, nginx)

---

## reveal health — Ops Health Check

Health check across the operational resource types. Routes automatically based on
target type — no need to know which adapter to use. Code quality is `reveal check`:
a local code path exits 2 here, naming `reveal check`.

### Usage

```
reveal health TARGET [TARGET ...]
reveal health [TARGET ...] --all
```

### CLI Flags

| Flag | Description |
|------|-------------|
| `--all` | Also check `health.targets` from `.reveal.yaml` (with no target named and none listed it exits 2) |
| `--stdin` | Check the targets piped in, one per line: one report and one exit code. Takes no TARGET and no `--all` |
| `--only-failures` | List only the targets that are not healthy; the counts still cover every target |
| `--summary` | Print the counts and the verdict, without a row per target |
| `--expiring-within DAYS` | `ssl://` targets: a certificate expiring within DAYS is a finding; exits 2 when no target is `ssl://` |
| `--format json` | Machine-readable output |

An option no target reads is an error, exit 2: health takes no rule selection (`reveal check --select`) and walks no
tree, so `--select` and `--respect-gitignore` are not its options.

### Target Types (Auto-detected)

| Target | What it checks |
|--------|----------------|
| `site.conf` | nginx config health |
| `ssl://example.com` | SSL certificate validity, expiry, chain |
| `mysql://host` | MySQL connectivity, replication health |
| `domain://example.com` | DNS, registrar, HTTPS availability |

### Exit Codes

| Code | Meaning |
|------|---------|
| `0` | Every target checked and passed |
| `1` | A finding matches the gate (`--fail-on findings`, the default) |
| `3` | A check was lost: target not found or not reachable (a refused connection, a host that does not resolve), unsupported scheme, child error, signal, timeout or malformed answer |

`health` exits 2 only for a malformed command line (bad flag or value); every target problem,
including a missing path, is 3. `--fail-on none` reports findings without failing. A lost
check is never reported as healthy: the text summary says `INCOMPLETE` and the JSON
carries `overall_exit: 3` and an entry in `meta.errors` for each such target. JSON also records an `outcome`, a `verdict`, a `severity` (`warning` or
`failure`, for a finding) and the target's own `exit_code` (0, 1 or 3, as above) for each file, directory or URI target. An expired certificate
is a finding (1); a host the probe could not reach is `unavailable` (3), which `--fail-on none`
does not hide. A domain whose DNS answers that it does not exist is a finding of the domain check.

### Examples

```bash
reveal health ssl://example.com         # SSL cert health
reveal health domain://example.com      # Domain + DNS health

# Composable: check multiple targets
reveal health ssl://api.example.com mysql://localhost

# Configure targets in .reveal.yaml for `--all`:
# health:
#   targets: [ssl://api.example.com, mysql://localhost]

# CI/CD: fail on warnings or failures
reveal health ssl://example.com --format json | jq -e '.overall_exit == 0'
```

### See Also

- `reveal check --changed RANGE` — Rules on the files a PR changed
- `reveal check` — Code quality rules
- `reveal health --help` — Full flag reference

---

## reveal pack — Token-Budgeted Context Snapshot

Creates a context snapshot: it picks files whose raw size fits a token budget. A plain
`reveal pack PATH` ranks by file name and recency only, so name what matters: `--architecture`
ranks by import fan-in (core files first) and `--focus TOPIC` by relevance to a topic. With `--content`, it also emits changed files raw and the reveal structure of
the key files, so an agent gets context without a second round of `Read` calls. The budget
bounds the files selected, not the output: the output is names plus structure, usually far
smaller than the budget.

### Usage

```
reveal pack PATH [--budget N] [--focus TOPIC] [--against REF] [--content] [--detail full]
```

`PATH` accepts a directory or a single file. For a file with `--since`, Git
discovery starts from its containing directory, while only that file remains
eligible for the pack. The changed-file count describes the repository diff;
other changed files are not added to a single-file selection.

### CLI Flags

| Flag | Description |
|------|-------------|
| `--budget N` | Token budget (e.g., `--budget 4000`). Default: 2000 |
| `--budget N-lines` | Line budget instead of tokens (e.g., `--budget 500-lines`) |
| `--since REF` | Boost files changed since `REF` (branch, commit, or `HEAD~N`) to top priority |
| `--focus TOPIC` | Emphasize files matching this name pattern (e.g., `--focus auth`), plus files structurally related to a match via the import/dependency graph (a personalized-PageRank relevance score, so a helper a matching file imports ranks above an unrelated file even without a name match) |
| `--content` | Emit content for the selected files: changed files raw (first 500 lines), key files as structure, the rest by name only |
| `--architecture` | Boost high fan-in (core abstraction) files; prepend architecture brief |
| `--detail full` | Show per-file token/line counts (replaced `--verbose`) |
| `--format json` | Machine-readable output |

`--architecture` fan-in and `--focus` relevance read the import graph and state their rule in `edge_rule` (JSON),
which the text names in its `Rules:` line under the header; neither flag given, there is no edge rule. Every static import edge except
`TYPE_CHECKING` ones counts, function-level imports and test importers included. `pack` takes no `--lazy`;
`reveal imports <dir> --sort=-fan-in --lazy exclude` is the load-time view.

### Discovery evidence and exit codes

A directory pack could not list is an `analysis_incomplete` warning, in text and JSON and on
MCP: counts and rankings then cover the files pack saw, and the number it missed is unknown.
The files it did select are still shown. When nothing was found at all, the text says the
candidate population is unavailable rather than blaming the budget; an empty selection from a
healthy scan is a plain empty answer.

A file whose size or line count cannot be read is a `file_measurement_failed` warning naming the
file and the cause. A file whose size cannot be read is left out; a file whose size is known but
whose lines are not can still be selected by a token budget, from its size. Under such loss
these JSON values are `null` instead of a guess:

| Field | Meaning under measurement loss |
|-------|--------------------------------|
| `files[].lines: null` | This selected file's line count is unavailable. |
| `meta.used_lines: null` | A token-budget selection contains an unknown line count; no complete selected line total is available. |
| `meta.line_budget_incomplete: true` | Line-budget selection omitted candidates whose line costs were unavailable. |

A line budget skips files whose line count is unknown and keeps the exact total of the files it
selected. Text names unknown line counts instead of printing zero, and says whether a skipped
file was over budget or unmeasured.

Exit codes: `0` for a complete pack (an empty one included), `2` for an invalid option or
path, `3` when a directory or a file could not be read, with the selected files still
printed. The `pack://` URI form was removed: it exits 2 naming `reveal pack`.

### Priority Algorithm

Files are scored and selected in this order:

1. **Changed files** (when `--since` is used) — files under PATH in `git diff --name-only --no-renames <ref>...HEAD` (the `Changed files: N` line, JSON `meta.changed_files_count`), boosted above all else. A changed file larger than the remaining budget is still skipped, and a warning names it (JSON: a `meta.warnings` entry of type `changed_files_over_budget` with its `files`); the exit code stays 0. Raise `--budget` until no changed file is named
2. **Entry points** — `main.py`, `app.py`, `index.js`, the root config file (`package.json`, `pyproject.toml`, ...)
3. **`--focus` matches** — files whose path contains the topic, then files tied to them by imports
4. **Key directories** — `api/`, `core/`, `models/`, `auth/`, `routes/`, ... and, with `--architecture`, widely imported files
5. **Other files** — fill the remaining budget; tests, vendor code and docs rank last

Ties go to the most recently modified file. There is no complexity term in the score.

Near-empty files (e.g., stub `__init__.py`) are excluded automatically.

### Optional graph ranking

Fan-in (`--architecture`) and focus graph relevance (`--focus`) are additive ranking signals read
from the Imports graph. When that graph is partial, Pack keeps it, as `overview` does, and ranks by
the files it read. A fan-in count is then a lower bound. Pack names each loss once in `meta.warnings`
and exits 3. Text output prints a warning line after the pack. The losses are:

- a file parsed only through tree-sitter error recovery (`parse_recovered`, as `ast://` and
  `metrics://` name it);
- a directory the graph could not list (`analysis_incomplete` with `subject: import_graph`, folded into
  Pack's own candidate-discovery entry when Pack's walk lost the same directory);
- an unreadable file (`analysis_failed`, unless Pack's file-measurement warning already names it);
- a file a dead worker took (`worker_lost`).

The structure outlines `--content` shows for key files also name a recovered file in `parse_recovered`.
A plain `reveal pack` ranks by name, size and path and parses no file, so it never reports one.

`meta.relevance_warning` is advisory and keeps exit 0. It is present when no graph signal was computed:
without `--architecture`/`--focus` (the signals were not requested), or when building the graph raised
(it then names the cause). Files are then ranked by filename/entry-point heuristics and recency. In text, the
not-requested notice is one `Ranked by file name and recency only` line naming both flags; a graph that could not
be built is a stderr warning.

`--since` is not optional once given: outside a Git repository, or for a ref that names no commit (a base branch
a shallow clone did not fetch), Pack exits 2; a ref it cannot compare with `HEAD` (no common history) exits 3.

Lost candidate discovery or file measurement is different: Pack exits 3 (incomplete, or
failed when no candidate survived) on the command and the URI, and the generic MCP tool
returns the attributed cause as an error only when nothing survived. The check uses the
uncapped candidate counts, so `--budget`, `--fields` and `--max-items` cannot hide it.

The specialized `reveal_pack` MCP tool runs the same declared path, so
its architecture and focus flags build the same optional graph signals, a requested signal
that could not be built is named in its text, and a total loss of candidates is a tool
error. Its defaults remain 8000 tokens with content enabled, compared with the CLI/URI
defaults of 2000 tokens and content disabled, and it keeps its own text layout.
These presentation differences remain separate from candidate-measurement diagnostics. Native integrity notes do not
establish completeness of every parser, file-read or dynamic-import channel.

### Examples

```bash
reveal pack .                              # Default 2000-token budget
reveal pack . --budget 4000              # Larger budget
reveal pack . --budget 500-lines          # Line-based budget
reveal pack . --focus auth                # Emphasize auth module
reveal pack ./src --budget 8000 --detail full # Show per-file token counts
reveal pack . --content                   # Structure content, not just file list
reveal pack src/ --against main --content --budget 8000  # Full agent context: changed + structure
reveal pack src/ --against main --budget 8000    # PR context: changed files first (manifest only)
reveal pack src/ --against HEAD~3 --budget 4000  # Since 3 commits ago
reveal pack . --architecture              # Boost core abstractions; show architecture hint
reveal pack . --format json               # For agent consumption

reveal pack . --against main --content      # Changed files first, with their tiered content
```

### Agent-Ready Output with --content

Without `--content`, pack outputs a file manifest: the files it ranked highest. Agents still have to read those files themselves.

With `--content`, pack adds a content section after the manifest. Each selected file is shown
by tier: a changed file raw (first 500 lines), a key file as its reveal structure, and the
remaining selected files by name only. A small directory can have no key files, and then the
section is names only.

```
Pack: src/  [~8000 tokens budget]  [since main]
Changed files: 3 (boosted to top priority)
Selected 12 of 47 files (~7340 tokens, 892 lines)

── Changed files (since main) ──
  auth.py
  ...

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
CONTENT  (changed=full · key files=structure · low priority=names)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

── auth.py  ◀ CHANGED (full content) ──
import hashlib
...

── models/user.py ──
File: user.py (3.2KB, 94 lines)
Imports (3): ...
Functions (4): authenticate_user, refresh_token, ...

── Low-priority files (selected, structure omitted) ──
  utils/strings.py
```

### JSON Output for Agents

```bash
# File list only (for targeted Read calls):
reveal pack . --budget 8000 --format json | jq '.files[].file'

# Structure content in JSON (agent-consumable):
reveal pack . --budget 8000 --content --format json
```

Without `--content`: top-level JSON keys: `path`, `budget`, `since`, `meta`, `files`.
With `--content`: also includes `content` — a list of `{file, changed, content_type, content}` dicts, where `content_type` is `full`, `structure` or `name_only`, plus `error` when a file could not be read or analyzed.

### See Also

- `reveal check --changed RANGE` — Rules on the files a PR changed
- `reveal pack --help` — Full flag reference

---

## reveal calls — Cross-File Call Graph

Cross-file callers and callees. The flags are generated from the noun's parameter declarations;
the URI spelling `reveal 'calls://src?callers=helper'` was removed at 1.0 and exits 2 naming
`reveal calls src --callers helper`. The retired `--target`/`?target=` and `--root`/`?root=` exit 2
naming `--callers` and `--callees NAME --depth N` ([retired spellings](../adapters/CALLS_ADAPTER_GUIDE.md#retired-spellings)).

### Usage

```
reveal calls [PATH] --callers NAME [--depth N] [--limit N]
reveal calls [PATH] --callees NAME|FILE:NAME [--depth N] [--limit N] [--detail normal|full] [--builtins]
reveal calls [PATH] --sort=-callers [--limit N] [--builtins] [--test-framework]
```

### CLI Flags

| Flag | URI key | Description |
|------|---------|-------------|
| `--callers NAME` | `callers` | Who calls NAME (reverse lookup); a bare NAME (`FILE:NAME` exits 2). `PATH:NAME` as the path is shorthand when no other mode is given |
| `--target NAME` | `target` | Retired name of `--callers`: exits 2 naming `--callers` |
| `--callees NAME` | `callees` | What every definition of NAME (or `FILE:NAME`, one file's) calls (builtins hidden); with `--depth 2-5` a level-by-level walk, each definition expanded once at its shallowest level |
| `--detail LEVEL` | `detail` | With `--callees`: `normal` (default) or `full`, which adds the params and effects of every definition reached; any other mode exits 2. The valueless `--detail` and `true`/`false` are retired (exit 2 naming `--detail full`/`normal`) |
| `--root NAME` | `root` | Retired: `--callees NAME --depth N` is the same walk (`--root` defaulted to depth 2); exits 2 |
| `--depth N` | `depth` | Whole integer 1–5 (outside it exits 2, `depth must be 1..5, got N`): callers levels (default 1), callee walk levels for `--callees` (default 1) and the retired `--root` (default 2); other modes refuse it (exit 2) |
| `--rank callers` | `rank=callers` | Rank the functions and classes the path defines by caller count |
| `--top N` | `top` | Entries for `--rank` (default 10); 0 = all; negative values reject |
| `--modules` | `modules` | Retired: module graph, one edge per import under PATH (`reveal imports PATH --importers --scope path`); exits 2 |
| `--external` | `external` | Retired, with `--modules`: importers from the whole project root (`reveal imports PATH --importers`) |
| `--builtins` | `builtins` | Include language builtins in callees (every depth), the retired root and rank output; rank also lists names the path does not define (library methods) |
| `--test-framework` | `test-framework` | Count test-framework entrypoints as rank callers |

`--format dot` prints a Graphviz graph; `--format` also takes `text` and `json`.
`--limit N` caps the rows of every mode above but the retired ones, and `--all` (or `--limit 0`) lifts the cap, on the
subcommand and the URI. With no cap named, callers and callees print 100 rows in text and hold every row in JSON.

Exactly one mode per request: two modes (for example `--callers a --callees b`, or `--callers a
--target a`) exit 2 and name both, where the URI used to answer one of them silently; so does the
`PATH:NAME` shorthand with an explicit mode. A name is never coerced (`--callers 123` looks for the
name `123`), and a malformed value exits 2 naming the parameter (`--depth abc`, `--top -1`,
`--rank often`, `--callers a.py:f`, `--detail full` without `--callees`). Exits follow the declared-noun
policy: 0 complete; 2 rejected before analysis (bad request, no mode, missing path), or a name that
names nothing in PATH (`--callees`: no definition; `--callers`: no definition and no call site; the
empty answer is still printed); 3 required analysis or output incomplete (a file or directory could
not be read: the answer is still printed with the warning). `--fail-on` accepts `none` only.

A callee walk beyond depth 1 and `--detail full` are not measured in any language: the answer carries
W-CALLS-9 and its `walk_rule` (a `Rule:` line in text) says `beyond_depth_1: false, detail: false`.
A language in PATH that yields call sources and has no recall snapshot (Elixir, Objective-C)
withholds the confidence and is named (W-CALLS-10); shell, SQL and other files with no call edges do not.
A PATH with no source file counted (empty, or all of it hidden by `.gitignore`) withholds it too (W-CALLS-12).
`?uncalled`/`--uncalled` and `--type` were removed and exit 2: use `--callers NAME` for one function, and the language's own tool for a project-wide dead-code list.

A directory named `calls` in the current directory is shadowed by the verb: `reveal calls`
prints `note: ./calls/ exists — use ./calls or calls/ to target it`; `reveal calls/` is the path.

### Examples

```bash
reveal calls src --callers validate_item           # who calls validate_item?
reveal calls src --callers process --depth 2       # callers of callers
reveal calls src --callees validate_item           # what it calls
reveal calls src --callees main --depth 3 --detail full # what that calls, 3 levels, params/effects
reveal calls src --sort=-callers --limit 20           # most-called functions
reveal imports src --importers --scope path        # was: reveal calls src --modules (module graph)
```

### Side-effect tags

With `--detail full` each reached definition lists its classified side effects:

| Tag | Meaning |
|-----|---------|
| `db` | Database call |
| `http` | Outbound HTTP |
| `cache` | Cache read/write |
| `file` | Filesystem I/O |
| `log` | Logging call |
| `sleep` | Blocking sleep |
| `env` | Environment/config read |
| `hard_stop` | Process exit: `sys.exit`/`os._exit`, PHP `exit`/`die` (a `raise` is not a side effect) |

### See Also

- [CALLS_ADAPTER_GUIDE.md](../adapters/CALLS_ADAPTER_GUIDE.md) — the full parameter and output reference
- `reveal calls --help` — Full flag reference

---

## reveal trace — Retired and removed (use `reveal calls --callees`)

`reveal trace` and `trace://` are retired and removed: trace merged into `reveal calls`, whose callee
walk it answered from. Both exit 2 naming the replacement. The MCP tool `reveal_trace` was removed;
`reveal_run` replaces it.

| Retired | Use instead |
|---------|-------------|
| `reveal trace PATH --from FUNC [--depth N]` | `reveal calls PATH --callees FUNC --depth N --detail full` (trace's default depth was 2) |
| `reveal 'trace://PATH?from=FUNC&depth=N'` | `reveal calls PATH --callees FUNC --depth N --detail full` |
| `--from FILE:FUNC` | `--callees FILE:FUNC` |

`--detail full` adds each reached definition's `params:` and `effects:`; the effect tags are listed in
[the calls section](#side-effect-tags).

---

## reveal contracts — Contract & Seam Inventory

Find all architectural contracts in a codebase: ABCs, Protocols, TypedDicts, `@dataclass` classes, Pydantic BaseModels, and path-heuristic base classes. Lists abstract methods per contract and which classes implement each one.

### Usage

```
reveal contracts [PATH] [--abstract-only] [--implementations on|off] [--implementations-limit N] [--limit N] [--format FORMAT]
```

### CLI Flags

| Flag | Description |
|------|-------------|
| `--abstract-only` | Show only ABCs and Protocols; skip TypedDicts, dataclasses, path-heuristic |
| `--implementations on|off` | Show which classes implement each contract (default on) |
| `--implementations-limit N` | Implementers per contract in text (default 5; 0 displays all); JSON arrays remain complete |
| `--limit N` | Contracts of each kind to show, in text and JSON (default and 0: all); `total_contracts` stays the uncut count |
| `--output json=PATH` | Write the complete JSON result alongside text output; `--output text=PATH` writes the text render beside a JSON stdout, and the flag repeats for several files |
| `--fail-on none` | Default policy; required analysis/output failures still exit 3 |
| `--format` | `text` (default), `json` |

### Examples

```bash
reveal contracts ./src               # All contracts in src/
reveal contracts .                   # Entire project
reveal contracts . --abstract-only   # Only ABCs and Protocols
reveal contracts . --format json     # Machine-readable output
reveal contracts . --implementations-limit 0   # Display every implementer
```

`--implementations off` leaves implementations out; `--implementations-limit 3.0` is read as 3.
Boolean controls reject unrecognized values. Implementer limits reject booleans,
negative/fractional values and scientific notation. Complete answers exit 0;
invalid requests exit 2; required missing analysis or output failures exit 3.
A file that parsed only partly still contributes the contracts it yielded, and the answer
exits 3. A scan that finds no contracts, or none in a supported language, is complete (exit 0). See [the adapter guide](../adapters/CONTRACTS_ADAPTER_GUIDE.md)
for resource encoding and legacy batch boundaries.

### See Also

- `reveal surface` — External boundary map (HTTP routes, env vars, etc.)
- `reveal contracts --help` — Full flag reference

---

## reveal surface — External Boundary Map

Map every external surface the system touches: CLI arguments, HTTP routes, MCP tool registrations, environment variables, network I/O, database/SDK imports, and filesystem writes. Answers "what does this system touch outside itself?"

### Usage

```
reveal surface [PATH] [--kind KIND] [--tests include|exclude] [--view dir] [--limit N] [--format FORMAT]
```

### CLI Flags

| Flag | Description |
|------|-------------|
| `--kind KIND` | Keep one surface category (see table below) |
| `--limit N` | At most N rows per category, in JSON and text (default and `0`: all); a cut is marked and `total` stays uncut |
| `--tests exclude` | Exclude test files/dirs (`test_*.py`, `tests/`, `*.spec.ts`, etc.); `include` is the default |
| `--view dir` | Per-directory counts by category (which layer owns which boundary); `--limit N` then caps directories |
| `--dir-depth N` | With `--view dir`: roll directories up to their first N path segments (default 0: full directory) |
| `--format` | `text` (default), `json` |

### Surface Types

| Type | What it finds |
|------|--------------|
| `cli` | CLI arguments (`argparse`, `click`) |
| `http` | HTTP route handlers (Flask/FastAPI decorators) |
| `mcp` | MCP tool registrations |
| `env` | Environment variable reads (`os.getenv`, `os.environ.get`) |
| `network` | Outbound network imports (`requests`, `httpx`, etc.) and socket clients (Go `net.Dial`, Rust `TcpStream`, C# `TcpClient`, ...) |
| `fs` | Filesystem writes (`open(…,'w')`, `Path.write_text`) |
| `db` | Database/ORM imports |
| `sdk` | Third-party SDK imports |
| `subprocess` | Process spawns (`subprocess.run`, Go `exec.Command`, Java `ProcessBuilder`, C `system`/`popen`, ...) |

A category a language does not implement yet is reported as "not implemented", not as 0; `--format json` carries the full language × category `matrix`.

### Examples

```bash
reveal surface ./src                 # All surfaces in src/
reveal surface .                     # Entire project
reveal surface . --kind env          # Only env var reads
reveal surface . --kind http         # Only HTTP route handlers
reveal surface . --format json       # Machine-readable output
```

### Known Limitations

- **Taxonomy-based:** project-specific clients outside known libraries are not detected.
- **Per-language coverage:** a category a language does not implement is listed as "not implemented", not 0 (see `--format json` `matrix`).

### See Also

- `reveal contracts` — Architectural contracts (ABCs, Protocols, TypedDicts)
- `reveal surface --help` — Full flag reference

---

## reveal hotspots — Retired and removed (use `reveal metrics --view hotspots` and `reveal ast`)

`reveal hotspots` and `hotspots://` are retired and removed: both exit 2 naming the two commands that replace them.
The file ranking and its findings gate are `reveal metrics --view hotspots`; the function ranking is
`reveal ast`'s complexity sort.

| Retired | Use instead |
|---------|-------------|
| `reveal hotspots PATH` (files), `--files-only` | `reveal metrics PATH --view hotspots` |
| `reveal hotspots PATH` (functions), `--functions-only` | `reveal ast PATH --where 'complexity>=10' --sort=-complexity --limit 10 --format json` |
| `--min-complexity N`, `--top N` (functions) | `--where 'complexity>=N'`, `--limit N` on `reveal ast` |
| `--top N` (files) | `reveal metrics PATH --view hotspots --limit N` |
| `--fail-on findings` | `reveal metrics PATH --view hotspots --fail-on findings` |
| `has_test_hint` | no replacement field: it was an unmeasured test-name heuristic, not coverage; use the language's coverage tool |

`metrics --view hotspots --fail-on findings` exits 1 when any analysed file has quality below 70 or a
function with complexity above 20 (`summary.has_findings`). The verdict is taken over every analysed
file before the file filters and the `--top`, `--limit` and `--offset` cuts, so it does not move with
`--min-complexity` (an average-complexity filter on metrics). Each file entry carries a path-only
`provenance` tag. `reveal ast`'s text output groups the ranked functions by file; `--format json` keeps
the global order.

```bash
reveal metrics ./src --view hotspots                       # Worst 10 files
reveal metrics ./src --view hotspots --limit 20              # Worst 20 files
reveal metrics . --view hotspots --fail-on findings        # CI gate
reveal ast . --where 'complexity>=10' --sort=-complexity --limit 10 --format json   # Most complex functions
```

See the [metrics guide](../adapters/METRICS_ADAPTER_GUIDE.md#findings-gate) for the gate and file-hotspot fields.

---

## reveal overview — Compact Project Map

Orient with recognized code-file/language counts, major components, static import
relationships, entrypoint candidates and cycle evidence. Text and JSON contain
the same bounded map, with counting rules, coverage and drill-down commands.

```bash
reveal overview [PATH] [--limit N] [--imports on|off] [--all] [--fail-on none]
reveal overview ./src --format json
reveal overview . --limit 0
```

`--limit` defaults to five and bounds graph sections and nested cycle details;
`--limit 0` (or `--all`) shows every row. `--imports off` produces an explicitly
labelled scope-only map. The legacy `--top N` and `--no-imports` exit 2 naming
`--limit N` and `--imports off`. Exclude and gitignore
controls apply to the census and graph; hidden entries are not a measured count
of every skipped file. The old no-git and tests controls exit 2 naming
the command that answers each now.

Completed work exits 0, invalid resources/parameters exit 2, and required analysis
or requested output failure exits 3. There is no adverse-findings gate. Validated execution outcomes
survive field selection and presentation cuts; explicit fields may omit unselected
payload sections. Ordinary overview does
not collect metrics, quality rules, exhaustive complexity rankings or Git history.

`reveal overview PATH --against REF` selects `overview_diff`, comparing the tracked
base with the live working tree. It preserves explicit snapshot completeness and
uses the existing architecture diff engine. Comparison top controls the centroid
population (`max(top,1)*4`); omit ordinary-only no_imports/all/verbose controls.

See the [overview guide](../adapters/OVERVIEW_ADAPTER_GUIDE.md) for record shapes,
limits, comparison controls and drill-down examples.

---

## reveal architecture — Retired and removed: use reveal overview

`reveal architecture` and `architecture://` are retired and removed: both exit 2 naming
`reveal overview`. Use `reveal overview PATH` for the compact map and `reveal overview PATH --against REF`
for comparison with the live working tree. The former risks/next-commands brief
is removed; follow the map's imports, metrics, AST and check drill-downs instead.
See the [overview guide](../adapters/OVERVIEW_ADAPTER_GUIDE.md).

`pack --architecture` keeps its separate fan-in selection and context hint.

---

## reveal deps — Retired and removed (use `reveal imports`)

`reveal deps`, `deps://` and `depends://` are retired and removed: each exits 2 naming the `reveal imports` view
that replaces it. The dashboard's sections are imports views over one import graph build.

| Retired | Use instead |
|---------|-------------|
| `reveal deps PATH` (external packages) | `reveal imports PATH --external` (the package table, JSON too) |
| `reveal deps PATH` (circular dependencies) | `reveal imports PATH --circular`; `--fail-on findings` is the gate |
| `reveal deps PATH` (unused imports) | `reveal imports PATH --unused` |
| `--no-unused`, `--no-circular` | ask for the one view you want |
| `reveal 'depends://PATH'` (who imports a module) | `reveal imports PATH --importers` (one file: `--importers FILE`) |

```bash
reveal imports . --external                     # The package table
reveal imports ./src --circular                 # Circular dependency groups
reveal imports . --unused --format json         # Unused imports, machine-readable for CI
reveal imports . --circular --fail-on findings  # Gate on complete circular findings
```

See the [imports guide](../adapters/IMPORTS_ADAPTER_GUIDE.md) for the views, exit codes and `edge_rule`.

---

## reveal check — Quality Rule Engine

Run reveal's built-in quality rules against a file or directory (`reveal help://rules` lists them; `reveal help://rules --where internal=true` lists reveal's internal self-check rules). Covers bugs, complexity, imports, maintainability, security, types, and more. Exit codes: 0 = complete and clean, 1 = findings, 2 = usage error, 3 = incomplete analysis (including capped or skipped rule-wide scans, and a file that did not parse inside a project-wide rule's index, even when the file you checked is clean). A rule that does not apply to a file's language is a printed note and does not change the exit code. `--exit-zero` turns a findings (1) or incomplete-scan (3) exit into 0 and still prints every finding and warning; a usage error still exits 2.

A directory check skips files nobody edits there: vendored (`vendor/`, `third_party/`, `node_modules/`,
`deps/` and similar folders), minified (`*.min.js`, or JavaScript and CSS with very long lines) and
generated (a marker such as `@generated` near the top). The summary counts them, and JSON has
`scope.skipped_vendored`, `skipped_minified`, `skipped_generated` and `vendored_folders`.
`summary.files_checked` leaves them out. To check one, name the file or its folder.

Some rules read more than the file you check: T006 (TypedDict suggestions), I007 (unused
dependencies) and M102 (orphan modules) build a project-wide index of Python (and, for I007,
Rust) imports. When a directory or an importer file of that index cannot be read, the rule says
so in a note naming the project root (and, for M102, up to five unreadable files), in text, JSON
`summary.scan_disclosures` and MCP alike, and the scan is incomplete: exit 3 unless `--exit-zero`, even
when the file you checked is clean. Read its findings with that in mind: a dependency I007 calls
unused or a module M102 calls an orphan may be used in a file it could not read, and a missing
T006 suggestion does not prove no matching type exists. The next run reads the project again,
so the answer is complete once access is restored. `--select M102` runs M102 even where config
disables it. M102 is a cross-file rule, so it is not part of the quality scores and rankings of
`reveal metrics` (and its `--view hotspots` ranking), which count file-local rules only
([what the issue count counts](../adapters/METRICS_ADAPTER_GUIDE.md#what-the-issue-count-counts)).

### Usage

```
reveal check [path] [flags]
```

### CLI Flags

| Flag | Description |
|------|-------------|
| `--select RULES` | Run only specific rules or categories: `B,S` or `B001,I002`; repeat it to add more |
| `--changed RANGE` | Check only the files a git range changed (`main..HEAD`; a single ref such as `HEAD` means uncommitted changes). PATH, default `.`, bounds the search. `scope.changed` / a `Scope:` line states the range and file count; an unusable range exits 2 |
| `--ignore RULES` | Skip rules or categories; repeatable |
| `--profile NAME` | Apply a named rule preset (e.g., `maintenance`, `security`, `ci-strict`); list with `reveal help://profiles`. A rule the config turns off (`rules.disable`, or its own `enabled: false`) stays off; only `--select` runs it. A list (`--stdin`) is checked under the working directory's definition of the profile, whatever project each file is in |
| `--stdin` | Check the files piped in, one path per line: one report and one exit code for the list |
| `--exclude PATTERN`, `--respect-gitignore on\|off`, `--recursive, -r` | What a directory check walks (always recursive) |
| `--limit N` | Show the first N files with issues, in every format; `0` shows every file. Without it a directory's text report shows 50; JSON, grep and a list show every file |
| `--max-items N` | Stop after N findings in all, over the files; the totals and the exit code still count every one |
| `--severity LEVEL` | Display threshold: `low`, `medium` (default), `high`, `critical`; does not narrow the severity gate |
| `--fail-on LEVEL` | Exit 1 at `low`, `medium`, or `high` (default), including critical findings. `none` suppresses findings only; `findings` gates on displayed rows before pagination |
| `--format` | `text` (default), `json`, `grep` |
| `--profile-rules` | Print what each rule costs on a directory (with `--changed`, on its changed files) instead of the findings; text only |

An option the answer does not read exits 2 before any file is read, naming what reads it, so it never looks applied:

| Checked | Not read, exit 2 |
|---------|------------------|
| one file | `--exclude`, `--recursive`, `--respect-gitignore`, `--changed`, `--limit`, `--profile-rules` |
| a list (`--stdin`) | `--exclude`, `--recursive`, `--respect-gitignore`, `--changed`, `--profile-rules`; filter the list itself |
| a directory with `--profile-rules` | `--fail-on`, `--severity`, `--limit`, `--max-items`, `--output FORMAT=PATH`, `--group`, `--snippets`, `--format json` or `grep` |

A hook that passes `-r` or `--exclude` with a single file drops them: `reveal check "$FILE"`. A cut `--limit` or
`--max-items` makes is one `truncated` entry in `meta.warnings` (JSON), a line in the text report, or a line on stderr
(grep).

### Rule Categories

| Category | Code | What it checks |
|----------|------|----------------|
| Bugs | B | Bare excepts, bad decorators, unresolvable imports |
| Complexity | C | Cyclomatic complexity, function length, nesting depth |
| Duplicates | D | Duplicate function detection |
| Errors | E | Line length and style errors |
| Frontmatter | F | Markdown frontmatter presence, required fields, type validity |
| Imports | I | Unused imports, circular dependencies, layer violations |
| Links | L | Broken internal links, missing index files, low cross-reference density |
| Maintainability | M | File size, orphaned files, version mismatches, hardcoded lists |
| Infrastructure | N | nginx config: SSL, ACME, proxy headers, timeout mismatches |
| Refactoring | R | Too many function arguments |
| Security | S | Docker `:latest` tags and security anti-patterns |
| Types | T | Type annotation gaps: `Optional[]` on nullable params (T001–T004), annotation coverage (T005), TypedDict suggestions for bare-dict params (T006) |
| URLs | U | Insecure `http://` GitHub URLs, URL/canonical mismatches |
| Validation | V | Reveal self-checks: version consistency, adapter contracts, doc accuracy |

### Examples

```bash
reveal check src/                          # check all files recursively
reveal check file.py                       # single file
reveal check src/ --select B,S            # bugs and security only
reveal check src/ --format json           # machine-readable
reveal check src/ --severity high         # high/critical issues only
reveal check --changed main..HEAD          # rules on the files a PR changed
reveal help://rules                       # list active rules
reveal help://rules/C901                # explain the complexity rule
git diff --name-only | reveal check --stdin  # check only changed files
```

### Exit Codes

| Code | Meaning |
|------|---------|
| `0` | Complete with no high-severity violation (`--fail-on` moves the level), or explicit `--exit-zero` |
| `1` | One or more high-severity violations (or of the `--fail-on` level) with no known scan incompleteness |
| `2` | Usage error |
| `3` | Incomplete analysis, including disclosed rule-wide evidence loss, or a requested `--output json=PATH` artifact that could not be written |

Exit code 1 is set consistently across all invocation forms: single file, directory, and `check --stdin` piped file lists.

A line of `check --stdin` that is a URI or a command is refused and the rest are checked: exit 2, or 3 when a file could not be checked in full, and `--exit-zero` does not change the 2. With `--format json` the one document says so itself: each refused line is an `invalid_request` in `meta.errors`, and a file that did not parse gives the `parse_recovered` (or `analysis_failed`) and `analysis_incomplete` warnings that `reveal check DIR` gives. When no file was checked and a line was refused, the document has a top-level `error`.

A line of `check --stdin` that is gone, a directory or a file reveal does not read is passed over with a warning, and the others decide the exit. A list that names paths and reads none of them exits 2 (`Error: No listed path was read: a.py not found`), as `reveal check a.py` does, and `--exit-zero` does not change it; a list with no line exits 0. Leave deleted files out with `git diff --name-only --diff-filter=d`.

A requested `--output json=PATH` that cannot be written (the path is a directory, the parent is missing or read-only) exits 3 in all three forms: the report on stdout is still printed in full, and `Error: Requested JSON artifact failed: ...` is printed once on stderr. This outranks issues found (1) and the legacy `--exit-zero`. With `--format json` the file is written too, and equals the printed document. (Before this, `check` printed a `Warning:` and kept the scan's exit code, so a gate could read 0 for a run whose artifact was never written.) `printf 'a.py\nb.py\n' | reveal check --stdin --output json=PATH` writes PATH once, for the whole run, as one `check` document with a `files[]` entry per input; it used to be rewritten per file, so it held only the last one.

### See Also

- `reveal check --changed RANGE` — Rules on the files a PR changed (replaces the removed review)
- `reveal metrics --view hotspots` — Complexity- and quality-ranked files
- `reveal check --help` — Full flag reference

---

## reveal scaffold — Retired and removed: use reveal dev

`reveal scaffold` is retired and removed: it exits 2 naming `reveal dev new-adapter NAME`, `new-analyzer` or
`new-rule`. See [reveal dev](#reveal-dev--developer-tooling) for the three generators.

---

## reveal patches --view pressure — Testability Pressure Finder (was reveal testability)

Joins test patch usage with production boundary fan-out to find review targets
where repeated mocking and runtime-boundary complexity overlap — not "mocking
is bad," but where patching and boundary fan-out compound.

`reveal patches PATH --view pressure` returns `patches_pressure` (`patches://PATH?view=pressure` exits 2 naming it). The retired `reveal testability` and `testability://` were replaced by this command and exit 2 naming it. Direct requests reject
missing explicit test roots before scanning (exit 2), exit 3 when a file it needed
could not be read (decided before display cuts), and exit 0 for a clean zero and when
tests are left out, so the view does not apply. Only `--fail-on none` is supported.
See the [patches guide](../adapters/PATCHES_ADAPTER_GUIDE.md#combined-workflow) for uncapped observation counts, path encoding and artifacts.

### Usage

```
reveal patches [PATH] --view pressure [--test-paths PATHS...] [--limit N] [--where 'patches>=N'] [--where 'categories>=N']
```

### CLI Flags

| Flag | Description |
|------|-------------|
| `--test-paths PATHS...` | Test roots trusted as the suite (default: the project test/support policy over the source root and its sibling suites; `--tests PATHS` is its old spelling, refused naming `--test-paths`) |
| `--limit N` | Maximum patch and boundary groups to show (default: 20; 0 is all) |
| `--where 'patches>=N'` | Minimum patches for a target group to be reported (default: 3) |
| `--where 'categories>=N'` | Minimum boundary categories for unpatched functions to be reported (default: 3) |
| `--include-unresolved` | Include low-count unresolved patch targets in text/JSON results |
| `--format json` | Machine-readable output |

### Examples

```bash
reveal patches src --view pressure --test-paths tests
reveal patches . --view pressure --test-paths tests integration_tests --limit 20
reveal patches src --view pressure --test-paths tests --format json
```

### See Also

- `reveal patches tests --view target` — Raw patch-pressure scan (what this command joins against production boundaries)
- `reveal help://patches` — The patches guide (`--view pressure` joins patch pressure with boundary profiles)
