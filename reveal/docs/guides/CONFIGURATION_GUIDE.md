---
title: Reveal Configuration Guide
category: guide
help_topic: configuration
help_description: "Configuration system (rules, env vars, precedence)"
help_category: feature_guides
---
# Reveal Configuration Guide

Reveal's configuration system provides flexible, hierarchical control over rule checking behavior through `.reveal.yaml` files and environment variables.

## Table of Contents

- [Quick Start](#quick-start)
- [Configuration Precedence](#configuration-precedence)
- [File Formats](#file-formats)
- [Configuration Options](#configuration-options)
- [Environment Variables](#environment-variables)
- [File-Specific Overrides](#file-specific-overrides)
- [Examples](#examples)
- [Troubleshooting](#troubleshooting)
- [Plugin Auto-Discovery](#plugin-auto-discovery)

---

## Quick Start

### Create a Project Configuration

Create `.reveal.yaml` in your project root:

```yaml
# .reveal.yaml
root: true  # Stop searching upward for configs

rules:
  # Disable specific rules
  disable:
    - E501  # Line too long
    - C901  # Complexity

  # Configure rule thresholds
  C901:
    threshold: 15  # Raised from default 10

  E501:
    max_length: 120  # Raised from default 100

# Ignore files/directories
ignore:
  - "*.min.js"
  - "vendor/**"
  - "node_modules/**"
```

### Verify Configuration

```bash
# See the config files read, the REVEAL_* variables applied and the merged config
reveal reveal://config

# Test with environment variable
export REVEAL_RULES_DISABLE="C901,E501"
reveal check file.py
```

---

## Configuration Precedence

Reveal merges configurations from multiple sources with the following precedence (highest to lowest):

1. **CLI flags** (`--select`, `--ignore`) - Highest priority
2. **Environment variables** (`REVEAL_RULES_DISABLE`, etc.)
3. **REVEAL_CONFIG file** — when set, it *replaces* levels 4-6 (no project, user or system config is read)
4. **Project configs** (walk up from the checked file's directory, so `reveal check /other/proj/f.py` uses `/other/proj`'s `.reveal.yaml` wherever you run it)
5. **User config** (`~/.config/reveal/config.yaml`)
6. **System config** (`/etc/reveal/config.yaml`)
7. **Built-in defaults** - Lowest priority

### Example Precedence

```bash
# File config disables E501
$ cat .reveal.yaml
rules:
  disable: [E501]

# Env var adds C901 (merges with file config)
$ export REVEAL_RULES_DISABLE="C901"
$ reveal check file.py
# Both E501 and C901 are disabled

# CLI flag overrides everything
$ reveal check file.py --select=E501
# Only E501 runs (env and file config ignored)
```

---

## File Formats

Reveal reads `.reveal.yaml`, and a `[tool.reveal]` table in `pyproject.toml` (same keys, TOML
syntax). `REVEAL_CONFIG` may point at a YAML or JSON file (JSON is valid YAML).
`.reveal.toml` and `.reveal.json` are not discovered: they are ignored without a warning.

`root: true` (`root = true` under `[tool.reveal]`) does two things in either file: it stops the search upward
for configs, and it makes the file's folder the project root. `overrides` and `ignore` patterns are matched
from there, and the commands that resolve at a project root (`imports`, `check`'s cross-file rules) use it ahead of
a package marker or the git root. In the file `REVEAL_CONFIG` names it does the second for targets below that
file's folder; for any other target it has no effect. It counts only in a file that is read: with `REVEAL_CONFIG` or
`REVEAL_NO_CONFIG` set, a project's own `root: true` does nothing, as the rest of that file. A value that is not
`true` or `false` exits 2 on any answer that reads the config.

Without `root: true` the patterns are matched from the git root. With no git either, they are matched from the folder of
the topmost config file read: the highest `.reveal.yaml` or `[tool.reveal]` on the way up from the checked file, or the
`REVEAL_CONFIG` file when it lies there. A file in your home folder is read but does not make that the project root. A
config file in a folder above the project therefore moves the anchor up: write `root: true` in the project's own.
With no git and no config file on the way up (the patterns are in your user config, or in a `REVEAL_CONFIG` file kept
elsewhere), they are matched from the directory you name: `reveal check DIR` and `reveal metrics DIR` match from `DIR`. For
one file, or a list on stdin, it is the folder you run reveal in when the file lies below it, else the file's own folder.
`reveal reveal://config` prints that folder as the project root when run in it.

A config file above the project moves the patterns only: a project's own rules (`.reveal/rules/`) come from the declared or git root, and without
either from the folder you run reveal in, as its analyzer and adapter plugins do.

### YAML (Recommended)
```yaml
# .reveal.yaml
rules:
  disable: [C901, E501]
```

### pyproject.toml
```toml
# pyproject.toml
[tool.reveal.rules]
disable = ["C901", "E501"]
```

### JSON (only through `REVEAL_CONFIG`)
```json
{
  "rules": {
    "disable": ["C901", "E501"]
  }
}
```

---

## Configuration Options

The settings are `root`, `rules`, `overrides`, `ignore`, `display`, `architecture.layers`, `test_layout`,
`health.targets`, `profiles` and `network`. Any other key, and any other name inside those blocks, is ignored
with one warning naming the file and the key (`rules.disabel: not a setting reveal reads (did you mean 'disable'?)`).
There is no `extends`: put shared settings in a parent folder's `.reveal.yaml`, or in the user config.

### Root Marker

Stop directory walk-up at this config:

```yaml
root: true
```

### Rule Configuration

#### Disable Rules

```yaml
rules:
  disable:
    - C901  # Cyclomatic complexity
    - C905  # Nesting depth
    - E501  # Line too long
```

#### Select Rules/Categories

```yaml
rules:
  select:
    - B  # Bug detection rules (B001, B002, etc.)
    - S  # Security rules (S701, etc.)
    - C901  # Specific rule
```

`select` and `disable` take what `--select` and `--ignore` take: a rule code or any prefix of one (`B`, `B00`,
`B001`), in upper case. When `select` is given only what it names runs, and `disable` wins over it. A code or prefix
no rule has exits 2 with the command line's message, naming the file and the key; the same holds in an
override, in the profile `--profile` names, and in `REVEAL_RULES_SELECT` and `REVEAL_RULES_DISABLE`. (Where the
project's own `.reveal/rules` were not loaded, because the project is not trusted or a rule file is broken, it is a
warning instead: the code may be one of theirs.) `--select` on the command line replaces the configured
selection, which is then not read. `--profile NAME` replaces `rules.select` only: a rule the config turns off, with
`rules.disable` or its own `enabled: false`, stays off under it.

The rules that are off by default, `D002` and `L002` (which makes network requests), run from a config only when
the rule's own `enabled` is true (below) and `select`, when given, covers it, or `select` names the full code:
`select: [L, L002]`. The `select` of an override and of the profile `--profile` names is read the same way. On the
command line `--select L` includes them.

#### Rule-Specific Settings

```yaml
rules:
  C901:
    threshold: 15  # Complexity threshold (default: 10)

  C905:
    max_depth: 5  # Max nesting depth (default: 4)

  E501:
    max_length: 120  # Max line length (default: 100)

  B001:
    severity: medium  # low, medium, high or critical

  D002:
    enabled: true  # Off by default
```

Every rule takes these two:

| Setting | Effect |
|---|---|
| `enabled` | `false` turns the rule off. `true` turns on one that is off by default, beside all the others. `rules.disable`, and a `rules.select` that does not name the rule, win over `true` |
| `severity` | the severity of every finding of the rule, so also whether it makes `check` exit 1 |

These rules have settings of their own:

| Rule | Setting | Default | Meaning |
|---|---|---|---|
| `B003` | `max_lines` | 8 | longest property getter, in lines |
| `C901` | `threshold` | 10 | highest complexity |
| `C905` | `max_depth` | 4 | deepest nesting |
| `E501` | `max_length` | 100 | longest line |
| `E501` | `ignore_urls` | `true` | skip lines with a URL, `# noqa` or `# type:` |
| `E501` | `skip_categories` | `[data, doc]` | kinds of file not checked (`code`, `config`, `data`, `doc`) |
| `L005` | `min_cross_refs` | 2 | fewest links to other Markdown files |
| `M501` | `ignore_patterns` | `[]` | texts, in any case, that excuse a marker on their line |
| `R913` | `max_args` | 5 | most arguments |

`reveal help://rules/CODE` shows a rule's settings, those of a rule of your own included. Numbers are whole and not
negative. A value of the wrong type or out of range exits 2 naming the file and the key, on any answer that runs the
rule: `check` and `metrics` do not fail on the settings of a rule they do not run, because the config turns it off, a
`rules.select` or a profile leaves it out, or it is off by default. A rule set to anything but
its settings (`E501: false`: use `disable`) exits 2 on any answer that runs rules. A name the rule does not have is
ignored with one warning. `check --select` replaces the configured selection, `disable` and `enabled` included, and reads
the settings of the selected rules only: `--select C905` runs C905 where the config disables it or sets its `enabled` to
`false`. A profile that selects C905 does not.

### Ignore Patterns

```yaml
ignore:
  - "*.min.js"
  - "vendor/**"
  - "node_modules/**"
  - "tests/fixtures/**"
  - "__pycache__/**"
```

Patterns support:
- Wildcards: `*.js`, `*.min.*`
- Globstar: `vendor/**/*.py`
- Negation: `!important.js` re-includes a file an earlier pattern ignored (`.gitignore` semantics; see `REVEAL_IGNORE` below)

### Display Options

```yaml
display:
  breadcrumbs: false  # Disable navigation hints (default: true for TTY)
```

**Note:** Breadcrumbs are hidden when output is piped, unless a config sets `display.breadcrumbs`
explicitly (an explicit `true` keeps them on in pipes). A value that is not `true` or `false`, here or in
`REVEAL_BREADCRUMBS`, exits 2 before anything is printed, on the text answers that end in hints (a file read,
an element read, `check`). Beside a typed `--breadcrumbs on` or `off` the variable is not read, as a typed `--format`
leaves `REVEAL_FORMAT`; a config file's bad value still exits 2.

### Update Check

```yaml
network:
  no_update_check: true  # No daily check for a newer reveal
```

This one is read only from the user config (`~/.config/reveal/config.yaml`), where
`reveal offline --disable-update-check` writes it; in any other file it is ignored with a warning.

### Layer Violations (I003)

```yaml
architecture:
  layers:
    - name: presentation
      paths: [src/ui]
      allow_imports: [src/domain, src/utils]   # may import only itself and these

    - name: domain
      paths: [src/domain]
      allow_imports: [src/utils]

    - name: utils
      paths: [src/utils]
      deny_imports: [src/ui, src/domain]       # targets this layer must not reach
```

A layer has `name`, `paths`, `allow_imports` and `deny_imports`, all prefixes
(`src/ui`, `./src/ui` and `src/ui/**` are the same folder; any other glob exits 2). `allow_imports` is an
allow list: when the key is present a layer may import only its own files and the listed prefixes, and
`allow_imports: []` means "nothing outside this layer"; leave the key out for no allow list.
`deny_imports` always wins. Only imports of other files in the project are judged: standard-library
and third-party imports are never checked. In any other shape
`reveal imports PATH --violations`, and a `reveal check` that runs I003, exit 2 naming the file and
the bad key; a file that cannot be read or parsed exits 3.

Both commands read the layers from every config source above (`.reveal.yaml`, `pyproject.toml`, the
`REVEAL_CONFIG` file, the user config). `check` reads the prefixes from the folder of the nearest project
file that declares layers; layers from a user config, or from a `REVEAL_CONFIG` file kept outside the folders
above the checked file, are read from the project root, which without git is the folder patterns are matched from ("File
Formats" above). `imports PATH` reads them from `PATH`. Full reference: the
imports guide, "Configuration (.reveal.yaml)".

---

## Environment Variables

Reveal supports configuration via environment variables with higher precedence than config files but lower than CLI flags.

### On/Off Variables

Every on/off variable takes the same words, in any case: `1`, `true`, `yes`, `on`, and `0`, `false`, `no`,
`off`. An empty value is the same as unset (except `REVEAL_DISK_CACHE`, where it means off).

| Variable | On means | Unset | Any other word |
|---|---|---|---|
| `REVEAL_NO_CONFIG` | skip every config file | off | exit 2 |
| `REVEAL_BREADCRUMBS` | print navigation hints | on at a terminal, off when piped | exit 2 on a command that prints hints |
| `REVEAL_DISK_CACHE` | use the disk cache | on | a warning, and the default |
| `REVEAL_NO_UPDATE_CHECK` | no daily check for a newer reveal | off (it checks) | a warning, and the default |
| `REVEAL_PERF_LOG` | log every call's time, as `--perf` does | off | a warning, and the default |
| `REVEAL_MCP_ACCESS_LOG` | `reveal-mcp` logs every tool call | off | a warning, and the default |

### Core Environment Variables

#### `REVEAL_NO_CONFIG`
Skip all config files. The other `REVEAL_*` variables still apply, so what is left is the defaults and the
environment. The project root is then the git root (without one, the folder being checked):

```bash
export REVEAL_NO_CONFIG=1
reveal check file.py
```

#### `REVEAL_CONFIG`
Load a specific config file instead of discovery (no project, user or system config is read
while it is set):

```bash
export REVEAL_CONFIG=/path/to/custom-config.yaml
reveal check file.py
```

A `REVEAL_CONFIG` that names no file is an invalid request on every command, the plain file read
(`reveal file.py`) included: exit 2 naming the path. A file that exists but cannot be parsed exits 3 on every
command that reads configuration.
`REVEAL_NO_CONFIG=1` runs without any config file.

### Rule Environment Variables

#### `REVEAL_RULES_DISABLE`
Comma-separated list of rules or prefixes to disable, added to `rules.disable`:

```bash
export REVEAL_RULES_DISABLE="E501,C901,D001"
reveal check file.py
```

#### `REVEAL_RULES_SELECT`
Comma-separated list of rules or prefixes to select, added to `rules.select`:

```bash
export REVEAL_RULES_SELECT="B,S,C901"
reveal check file.py
```

### Output Environment Variables

#### `REVEAL_FORMAT`
The default of `--format`: `text`, `json` or `grep`.

```bash
export REVEAL_FORMAT=json
reveal check file.py
```

Any other word exits 2 naming the variable. A typed `--format` (or `--output FORMAT`) wins, and the variable is
then not read. A command that does not render the format says so and prints text.

### Ignore Patterns

#### `REVEAL_IGNORE`
Comma-separated glob patterns to ignore:

```bash
export REVEAL_IGNORE="*.min.js,vendor/**,node_modules/**"
reveal check file.py
```

Every command that walks a directory honors it -- `scheme://` URIs and the subcommands
(`reveal surface`, `reveal pack`, `reveal check`, ...) alike. Patterns are added to any
`--exclude` and match relative to the analysed path, so `vendor/**` prunes `src/vendor/`
when you run `reveal surface src`.

`--exclude`, `REVEAL_IGNORE` and the config file's `ignore:` all use `.gitignore` syntax:
a bare name (`fixtures`, `*.min.js`) matches at any depth, a pattern with a slash
(`src/gen`, `app/*`) is anchored at the analysed path, a trailing `/` matches directories
only, `**` spans directories, `!` re-includes, and everything under a matched directory is
excluded. `*` does not cross a slash: `src/*.py` is `src/a.py` but not `src/a/b.py`.

### Rule-Specific Thresholds

#### `REVEAL_C901_THRESHOLD`
Set complexity threshold for C901:

```bash
export REVEAL_C901_THRESHOLD=20
reveal check file.py
```

#### `REVEAL_E501_MAX_LENGTH`
Set max line length for E501:

```bash
export REVEAL_E501_MAX_LENGTH=120
reveal check file.py
```

#### `REVEAL_I002_MAX_FILES`
Safety ceiling on the number of source files I002 (circular-dependency rule)
will scan when building its import graph for a project. Default `20000`.

I002 scans every source file under the detected project root. If root detection
ever points at a tree far larger than a single project, the scan would otherwise
run for minutes; instead it aborts past this ceiling, logs a warning, and skips
circular-dependency analysis for that run. Raise it only for genuinely huge
monorepos:

```bash
export REVEAL_I002_MAX_FILES=50000
export REVEAL_I002_CYCLE_LIMIT=0   # see below: otherwise cycles are still skipped past 5,000 files
reveal check very-large-monorepo/
```

#### `REVEAL_I002_CYCLE_LIMIT`
I002 skips whole-project cycle detection by default past 5,000 source files (and says so),
because it can take minutes on a correct but large root. Single-file `reveal check FILE`
skips I002 by scope (disclosed, exit 0) unless `--select I002` is passed. Set a higher number,
or `0`, to always run it on directory targets. This is separate from `REVEAL_I002_MAX_FILES`,
which aborts on a root that is probably mis-detected.

#### `REVEAL_D005_MAX_FILES` / `REVEAL_T006_MAX_FILES`
Same kind of ceiling for the two other rules that index the whole project once per run.
Both default to `5000` `.py` files.

- **D005** (duplicate literal clusters across files): past the ceiling, cross-file duplicate
  detection is skipped for that project.
- **T006** (TypedDict available but a param uses an untyped dict): past the ceiling, T006 still
  runs but only matches TypedDicts defined in the same module as the function.

Either skip is reported in `check` output (`summary.scan_disclosures` in JSON), so a capped scan
is never mistaken for "nothing found".

```bash
export REVEAL_T006_MAX_FILES=20000
reveal check large-python-monorepo/ --select T006
```

#### `REVEAL_BREADCRUMBS`
Control navigation hints after output:

```bash
# Disable breadcrumbs permanently
export REVEAL_BREADCRUMBS=off

# Or use the CLI command (updates config file)
reveal --disable-breadcrumbs
```

The command changes that one setting in `~/.config/reveal/config.yaml` and keeps the others, though not the
file's comments. A file it cannot read is left as it is and exits 3; a write that fails exits 3 too and
leaves the file as it was.

**Note:** Breadcrumbs are automatically hidden when output is piped (TTY detection). Setting the variable to
`on` prints them there too. A typed `--breadcrumbs on` or `off` wins, and the variable is then not read.

#### `REVEAL_DISK_CACHE`
Turn the on-disk cache off. It is on unless this is set to `0`, `false`, `no`, `off` or an empty
value; with it off nothing is read from or written to the cache directory.
See [Disk cache](#disk-cache) below.

```bash
export REVEAL_DISK_CACHE=0
```

#### `REVEAL_CACHE_DIR`
Where the disk cache lives, instead of `~/.reveal/cache`:

```bash
export REVEAL_CACHE_DIR=/var/tmp/reveal-cache
```

#### `REVEAL_STRUCTURE_CACHE_MAX_FILES`
How many per-file entries the `structure` and `surface-file` namespaces keep, each, before evicting the oldest. Default `100000`; raise it
only for a repository with more source files than that, or every entry is evicted before it can be
reused. A value that is not an integer is ignored.

### Environment Variable Combinations

```bash
# Disable some rules, configure others
export REVEAL_RULES_DISABLE="E501,D001"
export REVEAL_C901_THRESHOLD=20
export REVEAL_IGNORE="*.min.js,vendor/**"

reveal check src/
```

### Disk cache

Each `reveal` command is a fresh process, so an in-memory cache dies at exit. Agents and CI usually
run many commands against one unchanged checkout, so reveal keeps the expensive, deterministic
parts on disk and the second command on an unchanged tree is cheap. The cache only ever holds
values reveal can recompute; deleting it costs time, never correctness.

**Where:** `~/.reveal/cache/` (override with `REVEAL_CACHE_DIR`), laid out as

```
~/.reveal/cache/v2/<reveal version>-<build>/<namespace>/<key>.pkl
```

where `v2` is the cache schema version, `<build>` is a 12-character digest of the code that produced
the values, and `<namespace>` names the kind of artifact.

**What is cached** (one namespace each):

| Namespace | Holds |
|-----------|-------|
| `structure` | a file's parsed structure: imports, functions, classes, declarations, plus (once a full scan has collected them) the file's module-level call sites and JSX references, so a warm scan re-parses nothing for them |
| `structure-outline` | the lighter outline-only structure `--grep` uses to name each hit's enclosing function |
| `surface-file` | one source file's complete `surface` scanner result, before the type filter and the cross-file route passes, so a repeat run, or a run for another type, scans only the files that changed. A file the scanner could not parse is not stored |
| `adapter_import_graph` | the project import graph behind `imports://` and the `I002` rule (one build per scan root, file cap and extension set) |
| `python_imports`, `javascript_imports`, `go_imports`, `rust_imports`, `zig_imports`, `generic_imports` | per-language import extraction feeding those graphs |
| `markdown-headings` | a Markdown file's heading index |
| `markdown_link_graph` | the link graph behind `markdown://` link queries |
| `churn` | per-file commit counts behind `metrics://` `hotspots=true` |
| `d005_literals` | a Python file's repeated-literal clusters, the per-file input of the `D005` cross-file index |

**How it stays correct (invalidation):**

- *Per entry.* A file's structure is keyed on its absolute path, modification time (nanoseconds),
  size and language, so any edit misses. Project-wide artifacts such as the import graph are keyed
  on a fingerprint of every source file's path, mtime and size; the import graphs also key on the
  scan root they resolve imports against, so `reveal imports src` and `reveal imports src/pkg` never share an
  entry. What an import graph's build read outside that root (a `tsconfig.json` that `extends` reaches, the file
  `../lib/x` names, there or not) is stored with the graph and compared before each reuse. Churn counts are keyed on
  the commit being walked and the query options.
- *Per build.* `<build>` is computed from the path, mtime and size of every file in the `reveal`
  package plus `tree_sitter` and `tree_sitter_language_pack`. Upgrading reveal, editing a
  development checkout or swapping the language pack therefore lands in a different directory, and
  the old one is never read. A rule or extractor change cannot serve an answer computed by older code.
- *On any error* (unreadable directory, corrupt or truncated entry, full disk) reading is a miss and
  writing is skipped, so the command runs uncached and gives the same answer.
- *Failures the content did not cause.* A source file that could not be read (a denied
  permission, an I/O error), that a dead worker process never parsed, or whose analysis failed in
  reveal itself (the analyzer lookup raised, or tree-sitter could not load the grammar, for example
  when the language pack's download or cache lock failed) is reported as failed but not cached,
  nor is an `imports://` or `I002` graph that contains one, nor the outline of a JS, PHP, Ruby,
  Go, Lua, Zig or GDScript file whose imports it could not extract (the outline says its imports
  are missing), nor an `I007` project scan across MCP requests, so the next run reads it again even
  though its mtime and size did not change. A syntax error is cached like any other result: the
  same content fails the same way.

**Housekeeping:** when a new build directory appears, only the 4 most recently used build
directories are kept and the rest are deleted. Within a namespace the oldest entries are evicted past
64 entries (the `structure` and `surface-file` namespaces use `REVEAL_STRUCTURE_CACHE_MAX_FILES` instead).

**Turn it off or clear it:**

```bash
REVEAL_DISK_CACHE=0 reveal check src/    # one command, nothing read or written
rm -rf ~/.reveal/cache                   # clear everything; it is rebuilt on demand
```

Use `REVEAL_DISK_CACHE=0` when you are measuring cold-start cost or checking an analyzer change in
a development checkout. Entries are Python pickles, so do not point `REVEAL_CACHE_DIR` at a
directory other users can write to.

---

## File-Specific Overrides

Apply different rules to different files using glob patterns:

```yaml
# .reveal.yaml
root: true

rules:
  disable: [C901]  # Default: disable C901 everywhere

# Override rules for specific files
overrides:
  - files: "tests/**/*.py"
    rules:
      disable: [C901, R913]  # Tests can be complex
      E501:
        max_length: 150  # Longer lines in tests

  - files: "scripts/**/*.py"
    rules:
      disable: [C901, C905]  # Scripts can be messy

  - files: "src/core/**/*.py"
    rules:
      C901:
        threshold: 8  # Stricter for core code
```

### How Overrides Work

1. Base config is applied to all files
2. For each file, matching override patterns are applied in order
3. Later overrides merge with earlier ones
4. Final merged config is used for that file

### Override Pattern Matching

```yaml
overrides:
  - files: "*.py"          # Python files at the project root only
  - files: "**/*.py"       # All Python files
  - files: "src/*.py"      # Python files directly in src/ (not src/a/b.py)
  - files: "src/**/*.py"   # Python files anywhere under src/
  - files: "**/test_*.py"  # Test files by naming convention, at any depth
  - files: "**/__init__.py" # All __init__.py files
```

A pattern is matched against the whole path relative to the project root. `*`, `?` and `[...]`
never match `/`; only a whole `**` segment spans directories (`a/**/b`, `**/b`, `a/**`).

---

## Examples

### Example 1: Python Project

```yaml
# .reveal.yaml
root: true

rules:
  # Disable verbose rules
  disable:
    - E501  # Line length (using black formatter)
    - D001  # Duplicate function detection

  # Configure complexity
  C901:
    threshold: 12

ignore:
  - "*.pyc"
  - "__pycache__/**"
  - ".venv/**"
  - "build/**"
  - "dist/**"

overrides:
  - files: "tests/**/*.py"
    rules:
      disable: [C901, R913]  # Tests can be complex
```

### Example 2: Multi-Language Project

```yaml
# .reveal.yaml
root: true

rules:
  disable: [E501]  # Let formatters handle line length

ignore:
  - "node_modules/**"
  - "vendor/**"
  - "*.min.js"
  - "*.min.css"
  - "build/**"
  - "dist/**"

overrides:
  - files: "**/*.ts"
    rules:
      C901:
        threshold: 15  # TypeScript complexity threshold

  - files: "**/*.js"
    rules:
      C901:
        threshold: 15  # JavaScript complexity threshold

  - files: "**/*.py"
    rules:
      C901:
        threshold: 10  # Python complexity threshold

  - files: "tests/**/*"
    rules:
      disable: [C901, C905, R913]
```

### Example 3: CI/CD Strict Mode

```yaml
# .reveal-strict.yaml (for CI)
root: true

rules:
  # Every category (D002 and L002 are off by default: name them in full to add them)
  select: [B, C, D, E, I, L, M, N, R, S, U, V]

  # Lower thresholds
  C901:
    threshold: 8  # Strict complexity

  C905:
    max_depth: 3  # Strict nesting

  E501:
    max_length: 100  # Enforce line length

ignore:
  - "tests/fixtures/**"
  - "scripts/**"
```

Usage in CI:

```bash
export REVEAL_CONFIG=.reveal-strict.yaml
reveal check src/
```

### Example 4: Development vs Production

Development (lenient):
```yaml
# .reveal.yaml
root: true
rules:
  disable: [E501, C901, D001]
```

CI/Production (strict):
```bash
# Use environment variables to override
export REVEAL_NO_CONFIG=1  # Ignore .reveal.yaml
export REVEAL_C901_THRESHOLD=10
export REVEAL_E501_MAX_LENGTH=100
reveal check src/
```

---

## Troubleshooting

### Config Not Loading

**Problem:** Changes to `.reveal.yaml` not taking effect

**Solutions:**
1. Check file is in project root or parent directory
2. Verify YAML syntax: `python -c "import yaml; yaml.safe_load(open('.reveal.yaml'))"`
3. Check for `root: true` in parent directory stopping discovery
4. Use `reveal reveal://config` (or the shorter `reveal dev inspect-config`) to see which config files were read; a file that exists but could not be loaded is listed under `Could Not Load` with the parse error, and a value no command can use under `Cannot Be Used`. The view itself exits 0 on such a config; only a `REVEAL_CONFIG` that names no file fails it
5. A missing `REVEAL_CONFIG` file exits 2 and a config file (including `.reveal/stats-quality.yaml`) that could not be loaded exits 3 on every command that reads configuration (the plain file read included), naming the file; a value that fails the schema exits 2 on the commands that read that key (including `health`, `profiles`, `display`, and `.reveal/stats-quality.yaml` thresholds/penalties). Read the answer's own warnings for the rest: an unknown rule setting, or a key nothing reads, is a `config_warning` entry in `meta.warnings` with `--format json`, and one `warning:` line on stderr after any other answer

### Rule Still Running After Disable

**Problem:** Disabled rule still reports issues

**Possible causes:**
1. The request names the rules, so the config's `disable` is not read (see 2)
2. A `disable` in any layer (system, user, project, env) cannot be undone by a nearer layer: lists
   are concatenated, not replaced, and `disable` is checked before `select`. A request that names its rules
   overrides it: CLI `--select`, `reveal FILE.md --validate-schema NAME` (the F rules) and `reveal health nginx.conf`
   (the N rules). `--profile` does not.
3. An `overrides` pattern that does not match the file (see "Pattern Matching Not Working" below). A typo in the
   code itself is not a silent cause: it exits 2 naming the file and the key

**Debug:**
```bash
# Check effective config
python3 -c "
from reveal.config import RevealConfig
from pathlib import Path
cfg = RevealConfig.get(Path('.'))
print(cfg.dump())
"
```

### Precedence Confusion

**Problem:** Unsure which config is being used

**Solution:** Use `reveal://config` to see what was read and what it merged to:

```bash
reveal reveal://config

# Shows:
# - Every config file read (project files nearest first, user, system, or the REVEAL_CONFIG file)
# - Files that exist but could not be loaded (their settings are not applied)
# - Values that cannot be used, a rule code that does not exist included
# - The config REVEAL_* variables that are set, and apart from them any other REVEAL_* variable
#   set that the config loader does not read (a cache setting, or a misspelt name)
# - The merged active config for the current directory (rules, ignore, overrides, root)
# - Precedence order explanation
```

It discovers from the current directory, not from a file you name: run it from the directory you
check. `reveal dev inspect-config` prints the same sources and the merged settings as YAML:

```
Effective reveal configuration
  Search root: /home/user/project
  Project root: /home/user/project

Config files read (highest precedence first):
  project  /home/user/project/.reveal.yaml (root)

Environment variables:
  REVEAL_C901_THRESHOLD=20

Effective settings:
  rules:
    disable:
    - E501
    select:
    - E
    - C
    C901:
      threshold: 20
```

**Manual precedence check:**
1. Check for CLI flags first
2. Check environment variables: `env | grep REVEAL_`
3. Check for `REVEAL_CONFIG` env var
4. Check `.reveal.yaml` (and `pyproject.toml` `[tool.reveal]`) in current and parent directories
5. Check user config: `~/.config/reveal/config.yaml`

### Debugging with reveal://config

**Problem:** Need to understand current configuration state

**Solution:** Use `reveal://config` for the merged state:

```bash
# Human-readable output
reveal reveal://config

# JSON for scripting
reveal reveal://config --format json

# With environment variables
REVEAL_C901_THRESHOLD=20 reveal reveal://config
```

**What it shows:**
- **Overview**: Project root, working directory, no-config mode, the number of config files read
  and of config variables set
- **Sources**: the config `REVEAL_*` variables that are set (`REVEAL_NO_CONFIG`, `REVEAL_CONFIG`,
  `REVEAL_RULES_DISABLE`, `REVEAL_RULES_SELECT`, `REVEAL_IGNORE`,
  `REVEAL_C901_THRESHOLD`, `REVEAL_E501_MAX_LENGTH`, `REVEAL_BREADCRUMBS`), the `REVEAL_CONFIG`
  file, the project, user and system files read, files that could not be loaded, values that cannot be used, and any other
  `REVEAL_*` variable set (JSON `sources.other_env_vars`), which does not change the config
- **Active Config**: Merged rules (disabled, selected and per-rule settings), ignore patterns, root
  flag, overrides
- **Precedence**: 7-level hierarchy explanation

**Example output** (a project with `.reveal.yaml` = `root: true` and
`rules: {disable: [E501], select: [E, C]}`, run as
`REVEAL_C901_THRESHOLD=20 REVEAL_C905_MAX_DEPTH=3 reveal reveal://config`):
```
Overview:
  Project Root: /home/user/project
  Working Directory: /home/user/project
  No-Config Mode: False
  Config Files Found: 1
  Environment Variables Set: 1

Configuration Sources:

  Environment Variables:
    * REVEAL_C901_THRESHOLD = 20

  Project Configurations:
    * /home/user/project/.reveal.yaml (root)

  Other REVEAL_* Variables (set, not read by the config loader):
    * REVEAL_C905_MAX_DEPTH = 3

Active Configuration:

  Rules:
    Disabled: E501
    Selected: E, C
    C901:
      threshold: 20

  Root:
    * root: true (stops config search)
```

A `.reveal.yaml` that fails to parse is listed, with the parser's first line, under
`Could Not Load (settings not applied):` (JSON `sources.load_failures`). A value of the wrong type, or a rule
code no rule has, is listed under `Cannot Be Used (a command that reads the setting fails):` (JSON
`sources.invalid_values`).

### Pattern Matching Not Working

**Problem:** `ignore` or `overrides` pattern not matching files

**Common issues:**
- Overrides anchor at the project root (`reveal://config` prints it; "File Formats" above says how it is chosen): write `**/name.py` to match at any depth. `*` does
  not cross `/` (`src/*.py` matches `src/b.py`, not `src/a/b.py`; use `src/**/*.py` for both).
  (`ignore:` uses `.gitignore` rules instead, where a bare name matches at any depth.)
- Absolute vs relative paths: Patterns match relative to project root
- Case sensitivity: Patterns are case-sensitive on Linux/macOS

**Test patterns:**
```python
from pathlib import Path
from reveal.config import glob_match

path = Path("src/utils/helpers.py")
pattern = "src/**/*.py"
print(glob_match(path, pattern))  # Should print True
```

---

## Plugin Auto-Discovery

Reveal can load custom file analyzers at startup without any registration boilerplate. Drop a Python file matching `*_analyzer.py` into one of two locations:

| Location | Scope |
|----------|-------|
| `.reveal/analyzers/` under the current working directory | Project-local plugins (only for a trusted project, below) |
| `~/.reveal/plugins/` | User-global plugins (all projects) |

> Project-local plugins run code from the repository, so they load only when you trust the project: set `REVEAL_TRUST_PROJECT_PLUGINS=/path/to/project` (several roots with `:`; `all` trusts every project) or list the root in `~/.config/reveal/trusted-projects`, one per line. An untrusted project's plugins are skipped with one `project_plugins_untrusted` warning naming this opt-in. User-global directories need no opt-in. Run from your home folder, `~/.reveal` is still your own directory, not a project's: the same plugins load as from anywhere else, once, and `~/.reveal/analyzers/` is not one of them.

### Writing a Plugin

A plugin file must define a `FileAnalyzer` subclass decorated with `@register`:

```python
# .reveal/analyzers/myformat_analyzer.py   (relative to the directory you run reveal from)
from reveal.base import FileAnalyzer
from reveal.registry import register

@register('.myext', name='MyFormat')
class MyFormatAnalyzer(FileAnalyzer):
    def get_structure(self, **kwargs):
        # ... your analysis logic
        return {'sections': [{'name': 'hello', 'line': 1}]}
```

`register(*extensions, name=...)` is a decorator factory: pass the extensions it handles. It fires
on import — no manual registry entry needed. `reveal a.myext` then prints `Sections (1): :1 hello`.

### Discovery Behavior

- Discovery runs once per process (lazy, on first `get_analyzer()` call)
- A plugin file that fails to import is skipped without crashing reveal; the answer says so as a
  `plugin_warning` entry (`meta.warnings` with `--format json`, one `warning:` line on stderr otherwise)
- No command lists the loaded plugins; a successful load is logged only at debug level
  (`Loaded plugin: <path>`)

### Testing Plugins

```python
from reveal.registry import _reset_plugin_discovery, get_analyzer

def test_my_plugin():
    _reset_plugin_discovery()  # ensure clean state
    analyzer = get_analyzer("file.myext")
    assert analyzer is not None
```

---

## Advanced Topics

### Config Discovery Algorithm

1. Start at current file's directory
2. Check for `.reveal.yaml`, then a `pyproject.toml` `[tool.reveal]` table
3. If found and `root: true`, stop
4. If found, add to config stack
5. Move to parent directory
6. Repeat until reaching filesystem root or finding `root: true`
7. Merge all configs: scalars from the nearest win; lists (such as `disable`) are concatenated

### Config Caching

Within a process, Reveal caches each discovery directory and CLI override set. A file
and its parent directory share the same entry. Different directories can load separately
even within one project, so nested overrides do not depend on which directory was queried
first. Repeated lookups in the same context reuse its merged values and environment settings.

CLI commands start fresh. API and MCP host requests reset configuration on entry, so edits
are visible in the next request. Direct library callers and tests can reset all configuration
discovery and merged values explicitly:

```python
from reveal.config import RevealConfig
RevealConfig.reset_request_cache()
```

### XDG Base Directory Support

Reveal follows XDG Base Directory specification:

- Config: `$XDG_CONFIG_HOME/reveal/config.yaml` (default: `~/.config/reveal/config.yaml`)
- Data: `$XDG_DATA_HOME/reveal/` (default: `~/.local/share/reveal/`)
- Cache: `~/.reveal/cache/` (override with `REVEAL_CACHE_DIR`; not XDG)

Legacy path still read, with a migration warning:
- `~/.reveal/rules/` → `$XDG_DATA_HOME/reveal/rules/` (default `~/.local/share/reveal/rules/`)

---

## See Also

- [RECIPES.md](RECIPES.md) - Practical examples using configuration
- [MARKDOWN_GUIDE.md](../adapters/MARKDOWN_GUIDE.md) - Core functionality reference
- [AGENT_HELP.md](../AGENT_HELP.md) - Configuration mistakes to avoid
- [README.md](../README.md) - Documentation hub
- `reveal help://` - List all help topics
- `reveal check --help` - CLI usage


## Project test and support paths

Declare nonstandard test/support files or directory subtrees at the selected project
boundary. Conventional test names remain recognized:

```yaml
test_layout:
  additional_paths:
    - t/unit
    - t/integration
    - t/smoke
    - crates/searcher/src/testutil.rs
```

Each literal path selects itself and component-bounded descendants: `t/unit` does
not select `t/unitized` or `src/t/unit`. Separators and ordinary `.` components
normalize; duplicate paths collapse and effective selectors sort. Empty strings,
NUL, absolute/drive/UNC paths and every `..` component reject. Glob, home and
environment syntax has literal meaning; no expansion or runner execution occurs.
Explicit `.` selects the whole project scope and is prominently disclosed.
Missing optional paths are valid; observed counts cover scanned sources only.
A non-match does not prove production role, deployment or runtime reachability.

Only declarations at the selected anchor or in the selected `REVEAL_CONFIG` file
are eligible. Custom-file paths refer to the selected project. Custom selection
keeps its existing custom-only behavior. Existing local YAML/TOML precedence is
preserved; the highest present eligible list replaces lower lists, so `[]` clears
additional selectors. User/system and unrelated ancestor/descendant declarations
are ignored for this policy. `--no-config` uses conventions alone. Malformed
selected declarations are invalid requests (exit 2); a required configuration
source that cannot be loaded is an operational failure (exit 3).

| Operation | Configured additional paths |
|-----------|-----------------------------|
| `imports` views and entrypoint labels | Yes. `--tests exclude` removes edges from test importers but keeps edges into selected helper files; `include` leaves the graph and its counts unchanged. |
| `overview` map and `--against REF` comparisons | Yes; one policy applies to both sides of a comparison, identical trees included. |
| `metrics --view hotspots` with `--tests include` or `--tests exclude` | Yes; `exclude` narrows the ranking only, keeping the analyzed files and totals. |
| `surface --tests exclude` and HTTP test-origin labels | Yes; directory pruning, individual files and labels use the same policy. The language census still counts every file. |
| `calls --tests include\|exclude` | Yes (callers and callees). |
| `patches` and `--view pressure` | Yes. The default view selects files within its target; pressure also considers declared suite roots, and explicit `--test-paths` replace the policy. |
| M102 unimported-module exemption | Yes, for checked target files; every Python importer, selected support files included, still counts as evidence. |
| Other role labels | Their own conventional or language-specific rules; configured paths do not apply. |

Surface uses conventional component names plus declared paths, rather than treating
all directory names beginning with `test` as tests. Declare nonstandard suites such
as `testing` explicitly; production lookalikes such as `testimonials` stay selected.
The same source-only policy applies to direct files and scans within a test subtree.
Non-HTTP queries without source-only filtering do not adopt this role policy.
Metrics reports the ranking policy and excluded-file count in `test_scope`; Surface
reports the selected policy there for source-only and HTTP-label operations.
These labels describe file roles, not test coverage or runtime behavior.

M102 uses one selected project policy for a directory check, including files within
nested projects. Checking that nested project separately selects its own policy.
Direct file and Python API checks select the file's project; with no project marker, the
scanned directory stands in for the project, and the answer says so. Checkout directories above a known project, and
the project's own name, do not make its production files tests. M102's exemption is
file-level support selection, not proof of coverage or runtime usage. Its existing
Python importer root, import extraction and unfiltered import-set cache are separate
from the selected role policy. Declared helpers can still prove a source module is
imported. Exemptions appear as skipped outcomes with their policy basis in check
coverage; explicit `.` is labelled WHOLE SCOPE. When M102 is disabled for every target
or unselected, it does not validate this policy or preload its index. Invalid selected policy exits 2, required
policy-read failures exit 3, and Python callers receive the corresponding exception.

Patches uses the same selected project context for directory, narrowed and direct-file
default requests. A production-named Python file is no longer automatically treated
as a test merely because it was requested directly. Without a discoverable project,
the existing scan-root-name fallback remains explicit. Pressure reports keep their
source boundary-profile population separate from test-file selection. Their
`test_scope.suite_roots` lists candidate roots, including optional missing declarations;
it does not claim those roots exist or contain scannable tests. Existing conventional
sibling suites outside the selected anchor remain convention-based and are disclosed
in `outside_anchor_roots`, without loading those siblings' configuration.

Explicit pressure `--test-paths` roots keep their meaning: every Python file under them is
part of the suite, while JS/TS still requires recognized test filenames. This
override bypasses default test-layout selection, including invalid configured
additions; source-analysis requirements and diagnostics still apply.

`reveal reveal://config` describes the current directory's selected anchor,
effective policy and declarations actually read, including ignored sources. It
is not proof of the selection for another target or an explicit root pin. Import
JSON gives the normalized selectors, where each declaration came from (with an input digest),
the effective policy and the counts observed in the scan in `test_scope`. A new API or MCP
request sees configuration edits; an answer already returned does not change. Direct library
users can start a new `host_request` or reset configuration request caches.
