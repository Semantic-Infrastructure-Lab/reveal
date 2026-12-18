---
title: Output Contract Specification
category: reference
help_topic: output
help_description: "Output contract specification for adapter authors"
help_category: dev_guides
---
# Output Contract Specification

**Current Version**: 1.1.0
**Status**: Released
**Date**: 2026-02-06
**Stability**: Stable 🟢

## Version History
- **v1.1** (2026-02-06): Added trust metadata (`meta` field)
- **v1.0** (2026-01-17): Initial release with core contract fields

### Path reads and element content

File outlines, extracted elements and element views carry the current envelope
through `ResultBuilder`, including `meta.warnings` and `meta.errors` arrays even
when empty. `source` identifies the file. Extracted code or section text is
`content`, including each span in a multi-section result. Scripts that read code
from element JSON or Python `element()` must use `content` instead of `source`
(BACK-2601). Internal analyzer extraction records are unchanged.

The Python API answers these documents through the CLI's own path-read route (D21,
BACK-2325): `reveal.api.analyze(PATH, **flags)` returns the document
`reveal PATH --format json` prints (a file's envelope with its outline under
`structure`, or a directory's `directory_tree`), its keywords the flags of `reveal PATH`
with `-` as `_` (`head=2`, `range='2-4'`); `reveal.api.element(PATH, NAME, **flags)` returns the
document `reveal PATH NAME --flags --format json` prints, for every element spelling the CLI takes,
its keywords the flags of `reveal PATH NAME` (`view='effects'`, `in_loops=True`; BACK-2627).
Both raise as the noun form of `reveal.api.query` does ("Invalid requests"): a request the
CLI exits 2 on raises `RequestValidationError` with the CLI's message (a missing path
`PathNotFoundError`, also a `FileNotFoundError`; an element that matches nothing
`ElementNotFoundError`), a file whose parse failed raises `AnalysisFailedError` with the
CLI's document as its `result` (exit 3), an unreadable file its `OSError`; an invalid `--grep`
pattern is an invalid request (exit 2, `RequestValidationError`; in JSON the path read's
invalid-request document). An element read
of a file whose parse failed answers that failure on every transport, exit 3 naming it,
never "not found" (BACK-2775).

File outlines retain their file-format `type` variant and all structure fields.
Navigation keeps its selection in `meta` and its existing `findings` payload.
Check JSON uses `files` and `summary` for both file and directory targets; the
single-file `detections`, `total` and `file` aliases remain during the additive
stage. Imports keeps analysis counts and trust diagnostics together in `meta`;
its `metadata` alias of that object was removed before 1.0 froze payload keys
(BACK-3021): read `meta`. These shape changes do not establish analysis completeness:
the producer's execution facts still determine failures and exit codes.

JSON's declared file reads and inspection views carry the current envelope and
qualified execution evidence. Missing/invalid requests exit 2; required source
loss exits 3. Canonical raw flatten detail keeps the envelope. The existing
first bare `?flatten&data-only` / `?gron&data-only` spelling retains its bare
array document, with identical stdout and JSON artifact content; producer facts
still determine its exit. The Python API retains its result dictionary.

Git's declared views use the repository namespace rather than filesystem existence
as their resource boundary. Selected view identity survives failures. Historical
semantic blame reads the selected blob; parser loss in element history cannot prove
absence. `meta.blob_text`, `meta.blob_analysis` and repository `meta.ref_sources`
retain source decisions. Known loss is incomplete (3), a proven invalid named target
is usage (2), and unsupported structural analysis is distinct from a valid empty file.
Canonical aggregate display caps apply after counting; `scan-limit` bounds input.
A legacy aggregate `type=` request's limit binds as `scan-limit` (its input meaning) until that spelling retires.

---

## Purpose

This document defines the **Output Contract** for all Reveal adapters and analyzers. It establishes:
- Required fields that MUST be present in all outputs
- Optional recommended fields for common patterns
- Versioning strategy for backwards compatibility
- Validation rules for compliance

**Why this matters:**
- **AI agents** need stable, predictable JSON schemas
- **Contributors** need clear contracts for new adapters
- **Users** can depend on consistent output structure
- **Tool builders** can parse Reveal output reliably

---

## Contract v1.0 Schema

### Required Fields (4)

Every adapter/analyzer output MUST include these fields:

```python
{
    'contract_version': '1.0',     # String: Contract version (semver)
    'type': str,                   # String: Output type (snake_case)
    'source': str,                 # String: Data source identifier
    'source_type': str,            # String: Source category
}
```

#### Field Definitions

**`contract_version`** (required)
- **Type**: String (semantic version)
- **Format**: `"MAJOR.MINOR"` (e.g., `"1.0"`, `"2.1"`)
- **Purpose**: Identifies which contract version the output conforms to
- **Example**: `"1.0"`

**`type`** (required)
- **Type**: String
- **Format**: `snake_case` (lowercase with underscores)
- **Purpose**: Identifies the output schema variant
- **Examples**: `"ast_query"`, `"mysql_server"`, `"environment"`, `"python_structure"`
- **Rules**:
  - Must start with lowercase letter
  - Only lowercase letters, numbers, underscores
  - No leading/trailing underscores
  - Regex: `^[a-z][a-z0-9_]*$`

**`source`** (required)
- **Type**: String
- **Purpose**: Identifies where the data came from
- **Examples**:
  - File: `"src/main.py"`
  - Directory: `"src/"`
  - Database: `"localhost:3306/mydb"`
  - Runtime: `"env://"`
  - URL: `"https://api.example.com"`
- **Paths are spelled as the user named the target** (BACK-1366): `reveal metrics src` and
  `reveal metrics src` both report `"source": "src"`, never the resolved
  `/home/<user>/.../src`, and an absolute input stays absolute. Separators are `/` on
  every OS. The URI router, `ResourceAdapter.compose` (for a composed sibling's
  `source`) and the subcommand emitter apply this once, through
  `reveal.utils.results.echo_source`; an adapter that emits other paths it found spells
  them with `reveal.utils.path_utils.as_spelled`. Paths inside a result are either
  relative to `source` (`imports://` files) or spelled from the cwd like `source` itself
  (`ast://`, `markdown://`'s `path`, suggested `next_commands`), so a consumer can always
  resolve them from where it ran reveal. Kept on purpose (BACK-1216): `pack://`'s per-file
  `path` is a drill-back anchor, and `imports` warnings name the absolute scan root
  that climbed. The contract harness
  (`tests/test_output_contract_compliance.py`, invariant `abs_path`) runs every
  registered adapter and subcommand on a relative path and fails on any absolute one.

**`source_type`** (required)
- **Type**: String (enum)
- **Values**: `"file"` | `"directory"` | `"database"` | `"runtime"` | `"network"` | `"unknown"` (a failed result the router built for a source that isn't an existing file or directory)
- **Purpose**: Categorizes the source for filtering/processing
- **Examples**:
  - `"file"` - Single file path
  - `"directory"` - Directory path
  - `"database"` - Database connection
  - `"runtime"` - Runtime/environment state
  - `"network"` - Remote resource

---

### Recommended Optional Fields (5)

These fields are OPTIONAL but recommended for common patterns:

**`metadata`** (optional, dict)
- **Purpose**: Generic counts, timestamps, metrics
- **Examples**:
  ```python
  'metadata': {
      'total_files': 42,
      'total_results': 156,
      'timestamp': '2026-01-17T14:30:00Z',
      'duration_ms': 234
  }
  ```

**`query`** (optional, dict)
- **Purpose**: Applied filters or search parameters
- **Examples**:
  ```python
  'query': {
      'complexity': {'op': '>', 'value': 10},
      'language': 'python'
  }
  ```

**`next_steps`** (optional, list of strings)
- **Purpose**: Progressive disclosure - what to explore next
- **Examples**:
  ```python
  'next_steps': [
      'reveal ast src/main.py:MainClass',
      "reveal metrics src/ --view hotspots"
  ]
  ```

**`status`** (optional, dict)
- **Purpose**: Health/state assessment
- **Examples**:
  ```python
  'status': {
      'health': 'healthy',  # 'healthy' | 'warning' | 'error'
      'warnings': ['Table has no primary key'],
      'errors': []
  }
  ```

**`issues`** (optional, list of dicts)
- **Purpose**: Problems/warnings found during analysis
- **Examples**:
  ```python
  'issues': [
      {
          'code': 'F401',
          'message': 'Unused import',
          'file': 'src/main.py',
          'line': 42
      }
  ]
  ```

---

## Contract v1.1 Schema (Added 2026-02-06)

### Trust Metadata Field

**Current v1.1 results carry `meta`**, including explicit `warnings` and `errors`
arrays. Legacy v1.0 results keep their qualified contract until adoption. Parse
quality and confidence fields remain optional and require their own evidence.

**`meta`** (optional, dict)
- **Purpose**: Parse quality, confidence, warnings, errors
- **Added**: v1.1 (2026-02-06)
- **Backward Compatible**: Yes (v1.0 clients ignore this field)

**Structure:**
```python
'meta': {
    'parse_mode': str,          # How parsing was performed
    'confidence': float,        # 0.0-1.0 overall confidence
    'warnings': [dict],         # Non-fatal issues
    'errors': [dict]            # Fatal issues (with fallback info)
}
```

**Field Details:**

**`meta.parse_mode`** (optional, string)
- **Values**: `"tree_sitter_full"` | `"tree_sitter_partial"` | `"fallback"` | `"regex"` | `"heuristic"`
- **Purpose**: Indicates how the data was parsed
- **Examples**:
  - `"tree_sitter_full"` - Full tree-sitter AST parsing (high confidence)
  - `"tree_sitter_partial"` - Partial tree-sitter parsing (some parse errors)
  - `"fallback"` - Tree-sitter failed, used fallback method
  - `"regex"` - Regular expression extraction
  - `"heuristic"` - Pattern-based heuristics

**`meta.confidence`** (optional, float)
- **Range**: 0.0 (no confidence) to 1.0 (complete confidence)
- **Purpose**: Overall confidence in the results
- **Guidelines**:
  - `1.0` - Perfect parse, all elements extracted correctly
  - `0.95-0.99` - High confidence, minor ambiguities
  - `0.80-0.94` - Good confidence, some elements may be incomplete
  - `0.50-0.79` - Partial results, fallback methods used
  - `< 0.50` - Low confidence, results may be unreliable

**`meta.warnings`** (optional, array of dicts)
- **Purpose**: Non-fatal issues encountered on this request (loss, cuts, declines about this input, unread controls),
  so a healthy answer has none. A caveat true of every answer of its kind (what call-graph analysis never resolves,
  that patch pressure is advisory: `results.STANDING_LIMIT_TYPES`) is a `meta.known_limits` sentence instead
  (`results.split_standing_limits`, COMMAND_MODEL "Standing limits", BACK-3023). `type` is the key every reader uses (`outcome_of`, the truncation and sort notes, the renderers' skip lists). `ResultBuilder`, prepared metadata and `note_warning` reject a warning without a nonempty string `type` with `ValueError`; `code` remains optional. `meta.errors` has a separate contract and does not require `type`.
- **Schema**:
  ```python
  {
      'type': str,         # Kind of warning, snake_case (e.g., 'encoding_uncertain'); required
      'code': str,         # (optional) Stable catalog id (e.g., 'W001', 'W-CALLS-9')
      'message': str,      # Human-readable message
      'file': str,         # (optional) Affected file
      'line': int,         # (optional) Line number
      'suggestion': str    # (optional) How to fix
  }
  ```
- **Examples**:
  ```python
  'warnings': [
      {
          'type': 'encoding_uncertain',
          'code': 'W001',
          'message': 'File encoding uncertain, assumed UTF-8',
          'file': 'legacy.py',
          'suggestion': 'Add # -*- coding: utf-8 -*- header'
      }
  ]
  ```

**`meta.errors`** (optional, array of dicts)
- **Purpose**: Fatal errors that prevented normal parsing
- **Schema**:
  ```python
  {
      'code': str,         # Error code (e.g., 'E002')
      'message': str,      # Human-readable error
      'file': str,         # Affected file
      'line': int,         # (optional) Error location
      'fallback': str      # What fallback method was used
  }
  ```
- **Examples**:
  ```python
  'errors': [
      {
          'code': 'E002',
          'message': 'Parse failed: malformed syntax',
          'file': 'src/broken.py',
          'fallback': 'Used regex fallback'
      }
  ]
  ```

**Complete v1.1 Example:**
```python
{
    'contract_version': '1.1',
    'type': 'ast_query',
    'source': 'src/',
    'source_type': 'directory',

    # NEW in v1.1
    'meta': {
        'parse_mode': 'tree_sitter_full',
        'confidence': 0.95,
        'warnings': [
            {
                'type': 'encoding_uncertain',
                'code': 'W001',
                'message': 'File encoding uncertain, assumed UTF-8',
                'file': 'src/legacy.py'
            }
        ],
        'errors': []
    },

    'results': [
        {
            'symbol': 'authenticate',
            'file': 'src/auth.py',
            'line': 42,
            # Per-item confidence (optional, adapter-specific)
            'confidence': 0.98,
            'parse_warnings': []
        }
    ]
}
```

**Per-Item Confidence** (optional, adapter-specific):
Adapters MAY include confidence/warning fields on individual result items:
- `confidence` (float 0.0-1.0) - Confidence for this specific item
- `parse_warnings` (array) - Item-specific warnings

**When to use v1.1:**
- ✅ Adapter uses tree-sitter or complex parsing
- ✅ Fallback methods are available
- ✅ Results may have varying quality
- ✅ AI agents need to know when to trust results
- ❌ Simple data extraction (no parsing complexity)

---

### Adapter-Specific Fields

Adapters MAY include additional fields beyond the contract. These fields:
- MUST NOT conflict with reserved field names
- SHOULD be documented in adapter help (`reveal 'help://<adapter>'`)
- SHOULD follow naming conventions (snake_case for dicts, lowercase for simple types)

**Example**: MySQL adapter with custom fields
```python
{
    'contract_version': '1.0',
    'type': 'mysql_server',
    'source': 'localhost:3306',
    'source_type': 'database',
    'metadata': {
        'total_tables': 45,
        'total_databases': 3
    },

    # MySQL-specific fields (not in contract)
    'connection_health': {...},
    'innodb_health': {...},
    'replication': {...},
    'tables': [...]
}
```

### Ignored inputs

A noun that declares its controls never answers past one its request cannot use. Each control
declares which answers read it (`answers` on the control in `help://schemas/<adapter>`; none listed
means every answer), and an answer is what the request selects: the result type its path and
operation predict together with that selection (a view, a mode, a ranking, a legacy operation, a
selector such as Claude `errors` or Codex `last`). A control the selected answer does not read is
refused before analysis, as an invalid request (next section): exit 2 on the subcommand, the URI,
the URI plus a flag, `reveal.api.query` (which raises `reveal.errors.UnreadControlError`, a
`RequestValidationError`), MCP and `--stdin`, on every resource of the noun. The message names the
control, the answer, the answers that read it and the controls this answer reads; a bare key folded
into `where` is named as typed:

```
control 'limit' is not read by this answer (imports, default); limit is read by: fan_in_ranking; controls this answer reads: lazy, scope, tests, root, scan-limit
```

The same check refuses a control given beside another control's value that leaves it unread, naming
both (Metrics `since` or `merges` with `churn off`: "control 'since' requires churn=on; this request
gives churn=off: give one or the other"), and one given without a control it needs (Codex `since`
without `filter` or `search`). A presence flag given off (`last=False`) selects nothing and is not
judged. `--all` lifts the selected answer's cap; on an answer with no row cap it is already
satisfied and answers as without it, exit 0, with no note.

A control that only the data shows to be unread (JSON's `where`, `sort`, `limit` and `offset` on a
value that is not a list; Metrics `since` and `merges` on a ranking whose files have no git history;
every control the answer had not read when it declined as not applicable, such as a Patches scan
with no test files or Git outside a repository) answers, exit 0, with one `control_unread_by_data`
warning whose `fields` are the controls and whose `message` says why ("'limit' has no effect on this
data: the value at (root) is an object, not a list").

On an adapter without declared parameters the parser owns unknown keys (`unknown_query_param`), and
the flag ledger names inputs that were accepted but not used by this operation (`unused_query_param`
or `unused_flag`), as it does for global presentation flags (`--max-items`) on every noun, and for a
flag a path read did not use (`reveal FILE --links --format json`, its tree, element and `--grep`
answers, and `reveal.api.analyze`, which prints nothing on stderr). Each entry
has a `type` and `code`, a human-readable `message`, and `fields`: the query keys or flag spellings
concerned. On a declared noun the ledger's warning for a declared control is reachable only through a
wrong declaration, and the test suite fails when it fires (COMMAND_MODEL "Applicability").

These warnings are informational diagnostics and do not make a usable answer fail. An
operation rejected before it could run does not gain an unused-input warning;
parser warnings already authored during preparation remain visible. The JSON
writer does not change execution facts or failure classification. Text dispatches
keep their stderr notes, including recovery hints; equivalent typed commands and
URI queries carry the same structured unused-input facts. JSON file artifacts
beside a text answer also retain these diagnostics.

MCP provenance queries receive the warnings inside the JSON document instead of
an appended stderr suffix. Unrelated stderr retains its existing behavior; this
does not convert arbitrary printed diagnostics into structured warnings.

### Invalid requests (`invalid_request`)

A request a declared noun cannot answer as written exits 2 before any analysis: an unknown URI key,
subcommand flag or filter field (on a noun with a fixed field list), a shared control the noun does not
take, a value outside a control's choices, one setting given twice with different values, two
controls that select different answers (BACK-2654), or a control the selected answer does not read
("Ignored inputs", BACK-2656). The message names what was typed and, for an
unknown name, the supported controls and fields. In text mode it is one `Error (reveal NOUN): ...` line on
stderr (`Error (NOUN://): ...` for the URI spelling) and stdout is empty. With `--format json` (or `--output json=PATH`) stdout is the invalid-request
document, on the subcommand and the URI form alike and for the argument parser's own usage errors too
(an unknown flag, a missing value, an extra argument); the message is also on stderr:

```json
{"contract_version": "1.1", "type": "<the noun's result type>", "source": "<target>", "source_type": "unknown",
 "meta": {"warnings": [], "errors": [{"code": "invalid_request", "message": "<message>"}]},
 "error": "<message>"}
```

A malformed `--output` spec writes no file. A scheme without declared parameters keeps the parser's
text usage error. A path read answers the same document with its read's `type` (`file_structure`,
`code_element`, `element_view` or `directory_tree`) for every request it refuses: a usage error, a
missing path, a file no analyzer reads, a directory's element, an element that matches nothing, an
invalid `--range`/`--head`/`--tail`; stderr keeps its text lines (BACK-2756, BACK-2325).
`reveal.api.analyze` and `reveal.api.element` raise as the noun form below does ("Path reads and
element content"). `reveal.api.query` raises the same message as `UnsupportedOverrideError`
for an unknown typed keyword ("Declared parameter bindings"), followed by the controls as the Python keywords it
takes: a keyword is its flag's words joined by underscores (`code_only=True`, `scan_limit=50`), and a hyphenated
keyword is refused naming that keyword (`'code-only' is code_only=`, BACK-2959); `UnreadControlError` for an unread one.
Its noun form, `reveal.api.query('calls', 'src', callers='main')`, runs the subcommand's own dispatch: every
request the subcommand exits 2 on raises `RequestValidationError` with the message above (an unknown keyword
`UnsupportedOverrideError`), a failed analysis raises its cause or `reveal.errors.AnalysisFailedError` (exit 3,
its `result` the JSON document), and every other answer is returned as the JSON document (BACK-2717).
Its URI form raises the same way on a declared noun, whose URI the CLI answers by the noun's own route:
`api.query('json://F/absent')` raises the CLI's `Key not found`, a missing path raises `PathNotFoundError`
(BACK-2788). A request that does not apply to its target is no failure on either form: `api.query('git://DIR')`
outside a repository, like `api.query('git', 'DIR')`, returns the declined document the CLI exits 0 on
(`applicable: false`; it raised `NotApplicableError`, BACK-2789). A scheme the CLI answers by its generic URI
route (a plugin, an undeclared adapter) returns its answer as before.

### Retired spellings (`retired_spelling`)

A spelling the surface program has retired (a flag, subcommand, URI scheme, query parameter
or parameter value, or an MCP tool name) is listed once in `RETIREMENTS` in
`reveal/cli/invocation.py`, with its replacement and a stage. At the `note` stage the command
still answers as before. Its exit code and answer do not change, and the fact is said once per
invocation, in one place. `--format json` stdout carries it as a `meta.warnings` entry, and nothing
is printed on stderr beside it (BACK-2659):
`{"type": "retired_spelling", "code": "retired_spelling", "message": ..., "field": "<table key>", "old": ..., "replacement": ..., "stage": "note"}`.
Any other answer prints one stderr line after the answer: `note: <old> is deprecated and works until 2.0; use <replacement>.` At the error stage the same sentence reads `<old> was removed; use <replacement>.` and the request exits 2.
`field` is the table key (`flag:--search`, `param:calls.root`, ...), so two retired spellings are
two entries. `reveal.api.query` returns the same entry in the answer's `meta.warnings` on every declared noun
(BACK-2654; earlier versions omitted it on most nouns). The MCP server never writes the note to stderr: a JSON
result carries the same entry, and a text result ends with a `[note: ...]` line. At the `error` stage (every spelling retired by 1.0) the
same text is an error and the exit code is 2: stderr says `error: <text>`, and `--format json` stdout is the
invalid-request document every other refusal of that route answers (one `meta.errors` entry with code `invalid_request`,
the text as its message and as `error`; BACK-2627). A command that is not a declared noun (`check`, `health`) answers no
refusal with that document, so its own retired spellings print the stderr line only. A spelling deleted outright rather
than renamed is a `removed` row: it is at the `error` stage from the start and prints
`error: <old> was removed; use <replacement>.` (`python://`, BACK-2225), its JSON document typed by the scheme. The
help topics of a removed noun (`help://NOUN`, `help://NOUN/SECTION`, `help://schemas/NOUN`) are the same refusal with
the same text (BACK-2771). A `phase7` row is recorded and prints nothing yet.

### Configuration warnings (`config_warning`)

A setting the answer reads that cannot be used is not a warning: it fails the request
(COMMAND_MODEL "Configuration failures", BACK-2677). `REVEAL_CONFIG` naming a file that does not
exist is an invalid request on every noun (exit 2); a config file that exists but cannot be read
or parsed (unreadable, not UTF-8, not YAML/TOML, not a mapping) fails every answer that reads
configuration (exit 3); a value of a read key that fails the schema (`ignore`, `rules`, `overrides`,
`adapters`, `plugins`), or a non-integer `REVEAL_C901_THRESHOLD`/`REVEAL_E501_MAX_LENGTH`, is an
invalid request naming the file or variable and the key (exit 2). The answer is the invalid-request
or failed document with that message in `error`; the library raises `ConfigValidationError` (a
`RequestValidationError`) or `ConfigLoadError`. `reveal://config` lists them (`load_failures`,
`invalid_values`) instead of failing.

A configuration problem that leaves the answer's settings known is a `meta.warnings` entry of type
`config_warning` in every JSON answer: the CLI's, `reveal.api.query`'s and MCP's (BACK-2659). The
`code` says what happened:

| `code` | When | Extra fields |
|---|---|---|
| `config_load_failed` | a standalone reader's file or settings could not be used: metrics' `.reveal/stats-quality.yaml` (the default quality scoring is used), a rule's settings, which used their defaults | `path` (when one file is meant), `reason`; `rule` for a rule's settings |
| `config_schema_invalid` | a key the schema does not know (only reported), or a value of a key no reader checks yet (`health`, `display`, `output`, ...: ignored and its default used) | `path`, `key` |
| `config_key_unknown` | a `rules.<CODE>` setting the rule does not have (it is ignored) | `rule`, `key` |

`path` is POSIX. Each problem is one entry however many times the config is read in one
invocation, including reads inside pool workers and child processes. The entry never changes
the exit code or the answer's completeness. With `--format json` it is not also printed on stderr; any other answer
prints it once on stderr after the answer, as `warning: <message>`, and an MCP text result ends
with a `[warning: <message>]` line. A plain library call outside any invocation (for example
`RevealConfig.get()`) logs it through the `reveal.config` logger as before.

### Plugin warnings (`plugin_warning`)

Code reveal loads from the user's or project's directories that did not load as written is a
`meta.warnings` entry of type `plugin_warning`, delivered exactly like a `config_warning` (once per
invocation, informational, never on stderr beside a JSON answer) (BACK-2659):

| `code` | When | Extra fields |
|---|---|---|
| `plugin_load_failed` | an analyzer plugin (`.reveal/analyzers/*_analyzer.py`, `~/.reveal/plugins/`), an adapter plugin (`.reveal/adapters/<name>/`, `~/.reveal/adapters/`) or a rule module (`.reveal/rules/<category>/<CODE>.py`, the user rules directory) raised on import; it is skipped (the traceback is logged at debug level only) | `path`, `kind` (`analyzer`, `adapter` or `rule`), `reason` |
| `rule_class_missing` | a rule module has no rule class named after its file; it is skipped | `path`, `rule` |
| `rule_severity_unknown` | a rule's `severity` is not one reveal knows; it is treated as `medium` | `rule`, `severity` |
| `rules_dir_legacy` | rules are read from the legacy `~/.reveal/rules/` directory | `path`, `replacement` (the directory to move them to) |

Plugins are discovered once per process; every later discovery replays what the first one met, so a
long-lived MCP server reports a broken plugin in every answer, not only the first.

One exception to "informational": on `reveal check`, a rule module that did not load (`plugin_load_failed`
of kind `rule`) means its rule checked no file, so the answer also carries a `check_rules_failed` warning
with code `rule_module_not_loaded` (`files` and `failures` name the module) and is incomplete, exit 3
(BACK-2668). Every other noun keeps the `plugin_warning` alone and its exit code.

`reveal check` names the files it could not fully check in `meta.warnings` like every other noun
(BACK-2682): `parse_recovered` for a file read only through parser recovery, `analysis_failed` with the
cause for a file its analyzer could not read (a notebook that is not JSON), and `check_rules_failed` for a
file where a rule raised. `summary.files_degraded`, `summary.files_errored` and each `files[]` entry's
`status` and `detail` are unchanged.

### Nothing beside a JSON answer

A `--format json` answer is the whole answer: it carries everything stderr says about it, and an MCP
`reveal_run` JSON result is one content block, the CLI's JSON exactly (BACK-2659). A failed request is the one
line kept on stderr beside the JSON: its `Error (...)` line, which the document also carries as `error` and
as a `meta.errors` entry with its `code` (`invalid_request` for a request that names nothing, BACK-3025), so a
caller that reads only stderr and the exit code still learns why. A miss's names are in the document as well
(`available_elements`, on the bare-path read as on the URI form); the prose `Hint:` lines that follow the error
line in text are not part of the document. Nothing else is printed on stderr beside a JSON answer. Per-file
failures are in the JSON (`analysis_failed`, `parse_recovered`, a rule's `unavailable` outcome, a
file's `check_rules_failed`), so the per-file lines a text answer prints (`Warning: Failed to analyze
<file>: <cause>`, `AST parse failed ... for <file>`,
`Check rules failed for <file>`, diff's `Skipping <file>@<ref> in directory scan`) are not printed in
JSON mode, by pool workers either. Where a warning
caps its file list, nothing is lost either: see the next section.

### Every failed subject (`failures`)

A warning that names up to five subjects in `files` (or `directories`) and `message` and counts the
rest also carries `failures`: every subject it counts, uncapped, each as
`{"path": ..., "cause": ..., "reason": ...}` (BACK-2659). `files` and `message` stay short and unchanged;
`failures` is where every file name and the full per-file reason reach a JSON answer, including the
text the text answer's per-file lines print.

- `path`: spelled as the warning's `files` spells it (POSIX; relative where `files` is relative);
  `null` for an `analysis_incomplete` enumeration error that named no directory. A raw spelling of the
  path inside `reason` is replaced by this one, so an absolute path does not leak through an error text.
- `cause`: the class of the reason, the text before its first colon (`PermissionError`,
  `invalid Python source`); for a warning whose subjects share one cause and record no per-file text it
  is the warning's kind (`worker_lost`, `parse_recovered`, `check_rules_failed`; metrics'
  `parse_recovered` reason is Python's parse message and line for a `.py` file, as in
  `invalid syntax (line 4)`, else the line of the parse error). Metrics also puts that text on the
  file's own row as `parse_error` (a string), including on a file tree-sitter still reads, where it is
  the only trace and the exit code does not change.
- `reason`: the full per-subject text (`PermissionError: Permission denied`), present when one was
  recorded.

The warnings that carry it: `analysis_failed`, `analysis_incomplete` (one entry per directory and
cause, plus each unlocated event), `worker_lost`, `parse_recovered`,
`check_rules_failed`, `unreadable_files`, `entries_skipped` (entry names), `sheets_unsearched` (sheet
names) and `file_measurement_failed` (the operation in parentheses after the reason). Entries are sorted
by `path`. The field is additive: no exit code, count or completeness changes.

---

## Outcomes: failed, not applicable, truncated, ok

A result says what happened through two top-level fields and one kind of `meta.warnings`
entry. `reveal.utils.results.outcome_of` is the one definition, and the URI router turns it
into the legacy exit code for adapters, in text and JSON alike (BACK-1059).
Declared operations, including direct hotspots requests, use the explicit policy
below. Legacy subcommands print their results through
`cli/routing/subcommand.emit_subcommand_result`, so a failed or cut answer reads
the same in both forms (BACK-1544). Their command-specific findings policies
apply after this legacy outcome handling:

| Outcome | How the result says it | Exit | Build it with |
|---|---|---|---|
| `failed` | a non-empty top-level `error` string | 1 | `ResultBuilder.create_error(...)` |
| `not_applicable` | `applicable: false` plus a `reason` | 0 | `raise NotApplicableError(reason)` |
| `truncated` | a `meta.warnings` entry `{"type": "truncated", "field", "shown", "total", "exact", "cause", "message"}` (plus `label` when named in reader terms, and `causes` when more than one cut shaped the list) per cut list | 0 | `note_truncation(result, field, shown, total, cause)` |
| `ok` | none of these; an empty answer is still `ok` | 0 | `ResultBuilder.create(...)` |

- **One entry per list, however many cuts.** When the adapter's own cut (`?limit`, `?top`) and the
  router's (`--max-items`, `--head/--tail/--range`) both shorten one list, the entry keeps the smaller
  `shown` and the larger `total`; `cause` is the cut that set `shown`, `causes` lists every cut once
  with that one first (`["max_items", "limit"]`), and `message` names each cut's hint in the same
  order (`results: showing 1 of 24 — raise --max-items; raise --limit N or page with --offset N`). A
  list cut once has no `causes` key (BACK-2653). The router also restates the noun's rows-shown counts
  (declared in `BUDGET_COUNT_FIELDS`, e.g. Metrics `population.displayed_files`) to the rows left;
  population totals stay uncut.
- **Return the error; don't exit or print it.** The router prints `Error (<scheme>://): <error>`
  on stderr before rendering and exits 1 after, so `--format json` still gets the whole
  envelope. A renderer adds only detail for an error result (an example, the valid names)
  and must not print the error again.
- **A raise is the same failure.** Every call the router makes into an adapter (construct,
  `--base-path`, `check`, `get_element`, `get_structure`, `post_process`) goes through
  `cli/routing/uri._call_adapter`, which turns an exception into an error result and handles
  it as above: the error once on stderr, text stdout empty, the envelope in JSON,
  `--output json=PATH` written, exit 1 (BACK-1553). An element lookup that returns `None` fails the
  same way, with the adapter's `available_elements`, but exits 2: a name that matches nothing is
  an invalid request (D6, BACK-2521), and MCP reports it as a tool error with that message. A
  positional element on an adapter with no element view is refused before the adapter is built
  (`invalid_request`, exit 2, naming the adapter's `uri_syntax`; BACK-2522), as declared nouns
  already refuse one; it used to be dropped and the whole resource answered. Such a
  result has `type` = the scheme,
  `source_type` `unknown` unless the source is an existing file or directory, and one
  `meta.errors` entry whose `code` (`adapter_error`, `element_not_found`) says the router
  built it. A `NotApplicableError` becomes a `not_applicable` result the same way.
- **Record a raw-list cut; don't print it.** `note_truncation` is the spelling of a raw-list cut
  (`cause`: `limit`, `auto_cap`, `max_items`, `head`, `tail`, `range`). The router records
  its own `--max-items`/`--head` cuts the same way and prints every cut once, after the
  render: `⚠ Truncated <field>: showing N of M — <how to see more>` on stdout for text, on
  stderr for grep. When `field` is an internal key path, pass `label=` to name the list in
  reader terms; the entry keeps `field` and gains `label`, and text prints one note per label
  (the smallest sample) when several fields hold one list. A `?sort=` that did not apply is recorded and printed the same way: a
  `meta.warnings` entry `unknown_sort_field` (no result has the field) or `sort_failed`
  (json:// values that do not compare), `RESULT_CONTROL_WARNINGS` in `utils/results.py`.
  Renderers leave these warnings alone. An adapter that shows a
  composed child's list as its own passes `compose(..., cut_as=(field, hint))`.
- **A cap the adapter applies itself is a cut too.** Count the whole list, then keep the top
  N and record it with the adapter's own flag as the hint (`hint='raise --limit N'`). Cut where
  the knob is read, not inside a shared helper: a helper that returns only the top N has lost
  the total (`identify_hotspots`, `group_patches` did, BACK-1543). A total field (`total`,
  `total_modules`, `count`) may stay for JSON readers, but it doesn't replace the marker for a raw list. The
  hint can also say how to narrow the question (help's search: `raise --limit N (0 = all), or
  add a search word to narrow it`); a cap with no knob still records the cut and says that.
- **A text view is bounded; JSON is whole.** An answer that lists one row per file or definition declares how many
  its text prints in `text_row_caps(result)` (dotted field -> rows; `TEXT_ROWS` is 100). The router cuts a copy for
  the text sinks, records the cut as `auto_cap` and prints it like any other; JSON keeps every row. `--limit`, `--all`
  or `--max-items` replaces the cap, so the answer must read `limit`: the notice names it. Print counts with
  `uncut_total(result, field)`, never `len()` of a list that may be cut. `tests/test_walking_nouns_path_spelling_back2988.py`
  holds every walking noun to a bound on a 400-file tree.
- **A bounded rows record carries its own presentation proof.** An intrinsic page such as
  overview's graph sections may use `{rows, total, returned, omitted}` instead of repeating
  the same cut in `meta.warnings`. All counts are nonnegative integers; returned equals
  the row-array length, total equals returned plus omitted, and total is the actual uncut
  observed population. Text states those bounds too. Each bounded cycle member/witness
  list has its own record. Source scan limits and input loss still require their separate
  coverage evidence: an exact observed total is not proof of an exhaustive project scan.
  Prefix ordering applies recursively to these pages: selected cycle rows keep their
  identities while their member and witness pages may have independently smaller bounds.
  Diagnostic details and router cuts of raw arrays continue to use `note_truncation`.
- **A cap cuts the answer; it doesn't bound what is read.** Build the whole answer, order it,
  then keep the first N. Stop reading early only when the reading order is the answer's order,
  and then read one past the page: that item proves more exist, so record a lower bound,
  `note_truncation(..., total=shown + 1, exact=False)`, printed `showing 50 of 51+`. git://
  walks history this way, one walk for every view (`git/commits.walk_history`), and reads all of
  it when `?sort=` asks for another order. Before, `?sort=date&limit=3` sorted the 3 commits it
  had walked and listed the 3 newest (BACK-1547). A read that fails partway fails the query; it
  doesn't return what it had as the whole answer.
- **A file's own parser failing is a failed outcome too.** An analyzer whose parser fails
  outright (XML, CSV, a notebook) returns `ResultBuilder.create_error`; the file view
  (`reveal <file>`) reports `Error (<path>): <error>` on stderr and the error at the top
  of its existing JSON document (BACK-1590). Producer execution facts now map invalid document
  resources to exit 2 and required parser/read failures to exit 3 (BACK-2588), through the shared
  execution/output finalizer. A tree-sitter parse that *recovered* around errors is not a failure: it
  sets `_has_errors`, prints the parse-recovered note, and exits 0.
- **Problems inside an answer are not a failure.** Per-file parse failures in a result that
  was still produced go in `meta.errors` (v1.1). An error on one item of a list stays on that
  item. Neither changes the outcome.
- **Total loss is a failure; partial loss is not (COMMAND_MODEL "Total loss", BACK-3019).** When
  required evidence is lost (a directory not listed, a file not read or parsed), a walking noun
  answers *incomplete* if it analyzed at least one required input, whatever that input holds, and
  *failed* if it analyzed none. Exit 3 either way. A failed answer carries one shared top-level
  `error`, `Required analysis failed: no required input could be analyzed` (`results.NOTHING_ANALYZED`,
  written by `note_completeness` from the owner's `ExecutionFacts`; owners decide with
  `results.loss_completeness(lost, analyzed)`). The noun's own explanation stays in `meta.errors`
  and the lost-evidence warnings name what was lost: text prints them once under the error line,
  and MCP and the Python API give `analysis_failure_text` (that sentence plus the warnings'
  messages) as a public failure. An owner's own `error` (which may quote an exception) stays
  private. `tests/test_total_loss_conformance_back3019.py` holds every walking noun to this.
- **A subcommand passes its result to `emit_subcommand_result`; it doesn't print its own
  JSON.** That function adds the envelope (the subcommand's name as `type`, the adapter's
  `contract_version` and `meta` kept) and acts on the outcome. `scripts/check_boundaries.py`
  counts `add_cli_contract_fields()` calls outside it (rule `subcommand-output`), and the count
  may only fall.
- `tests/test_result_outcome.py` and `tests/test_result_truncation.py` pin the definition,
  the exit path and the truncation line; `tests/test_output_contract_compliance.py` runs
  every registered adapter and subcommand against them. Its invariant 7 (`own_cap`) runs each
  adapter with its cap knob at 1 and uncapped, and fails on any list that got shorter without
  a `truncated` entry or a validated bounded-row parent, on a capped list that isn't the uncapped list's first N, and on a
  disclosed `total` that isn't the uncapped length (or, when `exact` is false, is above it).

---

## Declared execution policy

Direct surface, contracts and overview subcommands and their URI equivalents share declared
parameter binding and one answer/emission path. Surface retains `surface_scan`;
contracts retains `contracts`; overview selects `overview` or `overview_diff`.
Their execution policy
uses explicit completeness and failure causes from the analysis owner, independently
of `outcome_of()`'s legacy rendering categories:

| Code | Meaning |
|---|---|
| `0` | Requested work completed without an enabled findings gate matching. |
| `1` | Completed analysis matched a supported adverse-findings gate. |
| `2` | Invalid invocation, resource or parameter. |
| `3` | Required analysis or requested output failed or remained incomplete. |

Ordinary `ast://` filter queries use these execution facts (BACK-2338);
BACK-2613 adds generated CLI and constructor-bound API controls over that owner. Rejected query controls, invalid regex or missing resources
produce structured usage errors (`2`). Failed required source analysis, recovered
parses, lost files/directories and requested-output failures give `3`. The AST owner
classifies surviving source structures before filtering: an empty filtered result
does not erase partial loss; zero surviving structures with required loss is failed,
while useful partial observations remain usable through MCP. Healthy empty trees,
expected non-applicability, advisory warnings and presentation cuts remain `0`.
Python API validation still raises `ValueError`. Dedicated `show=dict-heatmap`,
`show=dict-schemas` and nonempty `reveal_type` modes use the same policy
(BACK-2341, BACK-2342), with their own operation identities and required source proof.
Their `analysis` object counts discovered required `candidate_files`, `analyzed_files`,
`failed_files` and `discovery_failures` (directory events, not a missing-file estimate).
Type evidence also records `recovered_files` and advisory `unsupported_files`;
unsupported single-file targets retain their existing scan behavior outside required
Python source counts. Required candidates equal analyzed plus failed files, and recovered
files are a subset of analyzed files. These counts precede observation selection and
schema clustering. No analyzed required source with required loss means failed;
surviving analyzed source with required loss, or any recovered type tree, means incomplete,
even when no observations remain. Healthy empty answers and advisory language-census
failures stay complete. Required loss omits full confidence and carries bounded source
diagnostics. Element/check operations, stdin and mixed batches retain their legacy policy.
This adoption adds no findings gate; the generated `ast` command shares its owner.

Direct Claude transcript URI views use owner execution facts (BACK-2617): overview,
summary, messages/prompts including raw records, thinking/tools/files/workflow,
session agents, context/timeline/errors/tokens, digest/exchanges, session search
and composite filters. Complete and genuine empty answers and disclosed display
cuts exit 0; healthy lookup absence and authored request rejections exit 2;
required source/selection loss and attempted output failure exit 3. The selected
`claude_*` view identity survives rejection and failure. No findings gate is added.

`meta.transcript_analysis` counts nonblank candidate JSONL records, decoded object
records and failed records, with their first failed physical line. These are parser
and object-shape decisions, not universal payload validation. Candidate equals
analyzed plus failed. `meta.transcript_selection` records distinct failure/recovery
kinds per source during lookup and first-timestamp selection. Recovery outside a
required timestamp field is advisory; damage to that field, failed prefix parsing
and lookup loss remain required loss. Selection preserves the existing timestamp
string ordering, filename tie-break and unknown-last rule. Read/decode failures
still raise in Python; returned partial data retains its receipts. MCP keeps usable
partial observations, rejects fully failed source and starts followups fresh.

Presentation cannot erase required source proof or observed containers without a
matching truncation receipt. The shared observation guard is also used by Git;
legacy message/workflow display cuts record their receipt without changing their
count fields. Store listings qualify directory and metadata acquisition before
name/date filters using `meta.session_catalog`: candidate entries equal acquired
plus failed metadata entries; directory discovery failures are counted separately.
Partial acquisition exits 3 even when filtering leaves no rows; a genuinely empty
catalog and receipted display cuts exit 0. Cross-session content search and file
tracking also qualify content acquisition through `meta.session_content`, after
date scope and before display cuts. Search measures the consumed prefix through
its first match; tracking measures full transcripts; a session a byte scan proved
to lack a required term is `source-absent` and consumes none. Receipts are counted per decision and
listed only when degraded, unless `--detail full` asks for every one. Failed records, repaired
decoding and required read/analysis failures give 3. Missing tracking paths give
2; an empty search term (`claude://search` with none, `?search=`) exits 2 before any read. The
legacy `sessions_scanned` field is a candidate count; receipts supply actual scan
decisions. MCP retains usable partial data and rejects fully failed scans.
Indexed `/message/N` and `/message` ranges share transcript source qualification.
Raw indices are 0-based decoded-object positions (metadata included); negative
indices count backward. Ranges are 1-based user/assistant turns and retain raw
indices. A healthy out-of-range request gives 2; lost records cannot establish
absence and give 3. Range cuts require receipts. Continuation chains qualify
README discovery and metadata through `meta.chain_analysis`, independently of
transcript lookup. Their envelope identifies the configured directory or the
unconfigured runtime resource. Healthy missing/unconfigured optional READMEs
retain null terminal entries and give 0; cycles are measured termination. Required
discovery, decoding, frontmatter/link loss and the 50-session source cap give 3.
Known metadata survives partial acquisition; MCP rejects fully failed source.
Prompt history qualifies consumed JSONL and payload decisions through
`meta.history_analysis`, before date/project/text/display filters. Malformed
records, decoding repair and required read/payload loss give 3 and retain preceding
entries; source receipts disclose interrupted scans. A genuine empty source and
receipted cuts give 0; a missing requested file gives 2 and a public MCP diagnostic.
Failure after opening remains source loss. The legacy `total_entries` counts
decoded objects consumed; receipts distinguish successfully interpreted payloads.
Operational failures retain their legacy error marker; measured owner facts keep
usable prefixes incomplete for qualified URI/MCP answers, including text output.
Settings/config JSON qualify source selection, parsing and decoding through
`meta.installation_analysis`. Missing files/settings keys give 2 with public
diagnostics; a missing config key keeps its existing successful `value: null`.
Required acquisition/parse loss gives 3. Config replacement decoding retains
usable partial values with source loss; settings remain strict. Scalar observations
preserve presence, type and value (`null`, `false` and zero included). Stage receipts
describe the existing reader, not universal document payload validation. Python
raises those failures as the CLI exits (BACK-2788); corrupted presentation fully fails an MCP answer.
Installation `info` qualifies its eight named path slots through
`meta.info_analysis` (aliases count independently). Confirmed optional absence is
complete; denied metadata uses `exists: null` and reports the failure. Directory
count loss retains known existence and the entries seen. Required inspection loss
gives 3 and retains other metadata. With no usable path metadata, MCP reports a
tool error.
Returned observations and source receipts survive presentation. Legacy metadata
error markers remain for unqualified transports; qualified partial text retains
the inventory. Partial MCP emission omits the duplicate legacy stderr error
announcement so requested JSON remains parseable.
Ordinary plan/agent/hook catalogs and memory listings qualify named-entry
acquisition through `meta.workspace_analysis`. Project scope precedes memory
acquisition; content filters follow required reads. Candidate entries equal
analyzed plus failed entries; required discovery/ordering loss and replacement
decoding are disclosed separately. Missing required roots give 2; complete/empty
catalogs give 0; required loss gives 3 with known entries retained. Existing list
fields and legacy error markers remain. Reserved namespace paths are routed
before session-chain selection, including names beginning with `chain`.
Singular plan/agent lookups and hook-event detail retain separate policies.
Other install resources, positional elements, Check, stdin and mixed batches retain their
separate policies. Qualified postprocessing recognizes explicit request validation;
unqualified transports preserve their prior classification.
See the [Claude guide](../adapters/CLAUDE_ADAPTER_GUIDE.md#malformed-transcript-lines).

Direct `sqlite://DB` overviews and `sqlite://DB/TABLE` views use owner execution facts
(BACK-2521): a missing file, a file that is not a SQLite database and a missing table are
`invalid_request` and exit `2`; a database that could not be read (permissions, lock,
corruption) is a failed analysis and exits `3`. The answers keep the `sqlite_database` and
`sqlite_table` identities. `--view health` (`sqlite_health`; its `--check` spelling was removed) uses the same owner
facts and gates on findings by default (`--fail-on findings`): a failed integrity check and a foreign-key violation are
findings and exit 1, `--fail-on none` reports them with 0, and an unreadable database exits 3 (BACK-2626, BACK-2753).

Direct `xlsx://FILE` views use owner execution facts the same way (BACK-2325): a missing file,
a file that is not an Excel workbook, a sheet, range or Power Query name that names nothing, and a
query value a parameter cannot apply (an unknown mode, a non-number limit, BACK-2525) are
`invalid_request` and exit `2`; an unreadable workbook or requested sheet exits `3`, and so
does an answer missing a part it is built from (a corrupt sheet in the overview, an unsearched
sheet, an unreadable Power Pivot or Power Query part), beside its warning. Each view keeps its
`xlsx_*` identity.

Direct `json://FILE` roots, ordinary filters/controls and navigation/index/slice
requests use owner execution facts. Complete values, including empty and null,
no-match results, warnings and presentation cuts remain `0`; rejected requests,
missing resources or directory misuse are `2`; required read/parse failures and
attempted output failures are `3`. All these answers retain the `json_value`
operation identity. Python library navigation/query rejections now return failed
`json_value` results with explicit `invalid_request` diagnostics, replacing
`json_error`; read/parse errors remain exceptions. Authored selector/control
exceptions are `RequestValidationError`, a `ValueError` subtype. Selector validation
precedes content loading; content loading precedes ordinary control validation.
MCP signals these failures as errors, exposing authored request diagnostics and
masking unexpected parse/analysis failures. Repair markers outrank request-error
evidence; postprocessing cannot manufacture a request rejection from prior work.

Introspection (`schema`, `flatten`, `gron`, `type`, `keys`, `length`), element/check
modes and stdin/batches retain their legacy execution policies. File preflight
resolves the underlying path without parsing selectors: malformed slice diagnostics
now pass through the adapter boundary, including legacy modes (exit `1` there),
instead of raising a preflight traceback. Existing primary-JSON file-mirror
suppression remains. Successful unused-input warning suffixes remain a separate
JSON parseability limitation; this adoption does not suppress them.

Direct ordinary `reveal markdown DIR --match TERM` searches with a nonempty term
retain `markdown_query` identity and use owner source-completeness facts
(BACK-2406). Complete searches, including healthy empty results and presentation
cuts, exit `0`; invalid resources or controls exit `2`; required source or output
loss exits `3`. Useful partial observations survive. Registered MCP preserves
disclosed partial answers and marks fully failed searches or output failures as
errors. Python API calls retain returned source-loss dictionaries and existing
validation exceptions; authored control errors are `RequestValidationError`, a
`ValueError` subtype, while a missing directory remains `FileNotFoundError`.

The `analysis` object counts discovered eligible `candidate_files`, completed
source decisions (`analyzed_files`), unique `failed_files`, and reached
`discovery_failures` (directory-enumeration events, not estimated missing files).
Candidates equal analyzed plus failed files. A successful prefilter nonmatch
or a successfully read file rejected by selection still counts as analyzed.
Required loss with completed source is incomplete; without completed source it
is failed. Counts precede filtering, pagination and field projection. One decoded
content read supplies frontmatter, body matching and relevance scoring; the
earlier whole-file prefilter remains a separate read, without a snapshot guarantee.

Direct active `aggregate=FIELD` queries also use this source-completeness policy,
with or without body filtering, and retain `markdown_aggregate` identity
(BACK-2414). Their `analysis` uses the same counts and classifications. Failed
sources never increment `matched_files` or `files_missing_field`; readable absent,
malformed or non-mapping frontmatter keeps its existing missing-field meaning.
List values expand per item, including duplicates, so aggregate frequencies can
sum to more than the number of matched files. Frontmatter and optional body
selection share one decoded read per candidate after any prefilter.

BACK-2614 extends these source-decision counts and direct-invocation execution
facts to ordinary listings, link graphs, backlinks and lint. Their current result
types remain intact. Readable malformed frontmatter stays a lint finding; read/decode
loss is incomplete analysis, with surviving observations retained. Lint findings
remain data in this legacy view, with no new findings gate. Element/check operations,
stdin and mixed batches keep their separate transport policy.

`reveal markdown PATH` and its URI form share declared `where`, `match`, `view`,
`field`, `backlinks`, `columns`, `explain`, `sort`, `limit` and `offset` bindings.
`fields=` remains an alias for listing columns; shared `--fields` still projects
JSON. Typed overrides now apply (including empty lists, zero and false) after the
original URI validates. Negative page controls reject before analysis; `limit=0`
is every row, as when `limit` is omitted (the Caps row, BACK-2654; it used to be an empty page). Canonical repeated controls retain every
value. Legacy inline expressions keep their codec and selection semantics.

Direct Markdown link-graph and backlink answers disclose root-stat or directory
enumeration failures in `meta.warnings` as `analysis_incomplete` (BACK-2416).
Its count is reached failed discovery events; the missing file population is
unknown. File/edge/backlink counts describe only observed sources. Discovery loss
bypasses graph cache reads and writes, including when the observed file set is
unchanged. Text and grep show the warning; incomplete empty backlink lists do
not claim a rename is safe. BACK-2614 now maps partial discovery to exit 3 and
fully lost source to a failed registered MCP answer; partial MCP evidence remains
usable. Stored graph entries require the source-decision payload before reuse;
cache keys and environmental/content failure retention rules are unchanged.
`--related` consumers retain their separate qualification.

Surface is an inventory and declares only `--fail-on none`, also its default; it
rejects `findings`. `none` never suppresses incomplete analysis or output failure.
`unparsed_files` or `recovered_files` make its scan incomplete; taxonomy limitations,
explicit scope exclusions and harmless warnings do not automatically do so. These
facts are evaluated before field projections or presentation cuts. A returned or
raised operational error retains the resolved `surface_scan` identity and exits 3;
an invalid resource/parameter produces a structured error when JSON is requested.
Unknown CLI options rejected by argparse still use stderr usage and empty stdout.

Surface withholds optional `meta.confidence`
because its former fixed estimates were unmeasured. Existing parse mode, limits,
scope, coverage and diagnostics remain available. Their omission uses the existing
optional-field contract; other adapters' confidence policies and the envelope version
are unchanged. Completeness and exit classification continue to use execution facts,
not the presence of a confidence value.

Overview and its deprecated architecture alias support only `--fail-on none`.
Ordinary scope census errors, import input loss and failed/recovered parses establish
incomplete execution; ranking cuts and harmless warnings do not. Comparison requires
explicit `analysis.complete`, basis and per-side component evidence. Proved-identical
comparisons have empty snapshots; analyzed comparisons require both base/head imports
and complexity states consistent with overall completeness. Required scan caps are
incomplete. A file whose syntax was only partly recovered but is byte-identical at both
refs is removed from both complexity populations and named in
`analysis.complexity_excluded` instead of making complexity incomplete; a changed,
one-sided or unlisted recovered file stays incomplete (BACK-2432, overview guide). Invalid-ref/non-repository requests rejected before analysis retain
`overview_diff` identity and exit 2; operational Git failures exit 3. Missing or
malformed comparison proof cannot become success or be masked by a later usage
diagnostic. Both transports share the canonical shapes and supported controls.
Ordinary `top`, `all` and `verbose` bound or expand the map in text and JSON;
comparison does not read `no_imports`, `all` or `verbose`: given, even false, they are refused before analysis
(exit 2, naming the controls the comparison reads; BACK-2656), while the global `--all` is satisfied there.
`pack --architecture` remains a separate live selection control.

Contracts supports only `--fail-on none`. Its `recovered_files`, `unparsed_files`
and producer-owned `E_CONTRACTS_ANALYSIS` errors establish incomplete execution;
surviving arrays and diagnostics remain available. Empty inventories, disclosed
unsupported languages and harmless warnings remain complete. `abstract_only` and
`implementations` affect analysis; `impls` is presentation only and retains complete
JSON arrays plus `impls_cap`. Its default is 5 and zero displays all implementers.
`--impls 3.0` and `?impls=3.0` both mean 3; fractions, negative values, booleans and
scientific notation are invalid. Boolean controls use strict declared conversion.

Deps declares default `none` and supports `findings`, selected from complete,
uncapped circular-group/unused-import counts. Its required `analysis` carrier
retains exact requested components, completeness states, failed/lost counts and
findings counts. Missing, malformed or contradictory proof cannot become success;
returned producer errors remain analysis failures even if labeled invalid request.
Skipped components are excluded from required work. Top and summary-only are
presentation controls: top never shrinks JSON, and summary-only applies solely to
primary JSON after execution facts exist. Text and human-primary artifacts retain
the full map. Both spellings return `deps_scan`; `--fail-on findings` restores the
previous text-mode findings gate. Whole-valued `top=3.0` and `top=1e2` are valid;
`--all` (subcommand and URI alike) and both `--verbose` expand text only.
Both deps spellings are retired (BACK-1054): each adds a `retired_spelling` warning and
otherwise keeps this shape and these exit codes; the three components are views of one
imports graph build. Imports declares default `none` and supports `findings`: exit 1 when
the `?circular`, `?unused` or `?violations` answer has a row (an incomplete answer exits
3 first); every other imports view has no findings verdict, so `--fail-on findings` there exits 2
naming the three views (BACK-2528; it exited 0, a gate that could never fire). Metrics gates its
`--view hotspots` answer the same way and refuses the policy on its other views.
An imports answer is incomplete (exit 3) when a file it reads failed to parse or was lost. The
scan covers the whole project root, so most views count every failed file in that scan: a file
outside the path can still be an importer or sit on a cycle. `?external` lists only the imports of
the files under the path, and so does the default listing, so both count the failures under the
path and report the rest in `metadata.files_failed_outside_target_count` without making the answer
incomplete. The listing's cycles verdict is a whole-graph claim: with any failed file in the scan
and no cycle seen, `metadata.has_cycles` is `null` (not determined); a cycle that was found stays
`true`.

Hotspots defaults to `none` and supports `findings` using the owner's pre-cap
`summary.has_findings`: quality below 70 or complexity above 20. Stats coverage
is required in every mode; AST coverage/results are required unless `files_only`.
Missing/malformed proof, errors and `check_rules_failed`,
`analysis_failed`, `parse_recovered` or `analysis_incomplete` warnings prevent successful execution.
With known required loss, positive uncapped Stats file coverage or surviving requested
function observations establishes usable partial work; without either, analysis is
failed. Clean zero populations remain complete. This conservative rule can classify
Stats loss as failed when healthy AST analysis yields no function matching the
requested threshold. Optional churn/test convention warnings, confidence and ranking cuts do not.
Top caps retained JSON and text rankings (zero all); negative top now rejects.
Signed min_complexity remains accepted; whole decimal/scientific numeric values
normalize consistently. `top=0` lifts caps on both transports (the legacy `--verbose` is `top=0`, with a
note). CLI `--all`
remains rejected; URI `--all` preserves an explicit top. Default text findings
now exit 0; explicit `--fail-on findings` restores the findings gate in either
format and transport. Neither fields nor output cuts erase captured facts.

Ordinary overview supports only `--fail-on none`. Required owners are the recognized-code
census and import analysis unless `no_imports` explicitly requests scope only. It does not
collect Stats, quality rules, complexity rankings or Git history. Qualified graph facts,
counting rules and source coverage are validated before bounded presentation; malformed
required evidence stays failed even at top zero. A validated partial graph and surviving
census can support useful incomplete orientation; wholesale required-owner failure stays
failed. Unsupported extensions and presentation cuts alone do not establish failure.

Top defaults to five and bounds graph rows, cycle members and witnesses in text and JSON;
zero retains observed totals without rows. Diagnostic details have a separate disclosed
five-to-fifty bound. All/verbose expand map rows only. Obsolete no_git/tests controls reject
with corrections toward their existing assessment queries. Exclusions/gitignore apply to
both census and graph. Hidden counts use entries, not an invented skipped-file population.
Validated execution facts survive postprocessing and `--fields`; an explicit field selection
may omit unselected payload sections while failure metadata, exits and MCP error state
remain honest. Human-primary artifacts use the same bounded map.

Overview with `against` selects `overview_diff` before ordinary map collection and
uses the existing comparison engine and comparison evidence qualification. Its live
head is labelled `working tree`. Top controls centroid population (`max(top,1)*4`);
ordinary-only no_imports/all/verbose controls reject. Invalid pre-analysis requests
keep canonical diff identity and exit 2; missing required snapshot proof or output
failure exits 3. Both operation identities retain validated execution facts before
explicit payload selection. Comparison snapshots and materialization use the existing
tracked-base/live-head exclusion and gitignore policies.

Directory enumeration failures collected by Stats, AST, trace, patch scanning and testability
are disclosed as `analysis_incomplete`. Its `count` with `unit: directories` counts
unique identified directories; `directories` and `causes` are bounded to five entries.
Distinct causes for a shown directory remain in its message. When the operating system
supplies no directory name, `unknown_directory_events` counts those error callbacks
separately; they do not increase the identified-directory count. Neither count estimates
the unknown missing file population. Policy exclusions are separate from I/O loss.
Stats retains these invocation-local diagnostics before filters, empty returns and
projections; direct legacy Stats exit behavior is unchanged. Overview and Hotspots
consume required Stats and AST loss before execution classification. Review recognizes
propagated directory loss as incomplete (exit 3), ahead of any finding. A high/critical
finding alone exits 1 (`overall_status` stays `fail`); exit 2 is usage rejection only (BACK-2051).
This does not yet add `--fail-on` to Review.
This is bounded consumer coverage: Classify, other walkers and the Calls, Contracts and transitive
side-effect collection carriers are not yet qualified for directory failure disclosure.

A policy exclusion that leaves an analysis nothing to analyze is disclosed as `scope_hidden`
(BACK-2065), so an ignored tree does not read as a clean zero. Every walking noun adds one when
its walk kept no candidate file but hid entries by `.gitignore`, `--exclude` or REVEAL_IGNORE:
AST, Calls, Check, Contracts, Depends, Imports, Metrics (and Hotspots), Overview, Pack, Patches'
pressure view (and Testability) and Surface, each from its own walk's `HiddenTally` through
`path_utils.hidden_entries_warning` (BACK-2848; `tests/test_gitignore_emptied_walk_back2848.py`
holds every noun in the flag ledger's `WALKERS` table to it). Diff adds one per directory side,
with `field` naming the side. Markdown names every cause too (BACK-2834, BACK-2851). `count` with `unit: entries` counts what the walk hid the way
the directory view's footer does (a pruned directory once, not its contents), `hidden` maps
each cause to its count, `causes` lists them, and `suggestion` is `--respect-gitignore off` when
gitignore is one. The `message` uses the footer's wording (`N entries hidden by .gitignore
(use --respect-gitignore off to show)`) and is printed once with the other warnings. It is not loss:
confidence and the outcome are unchanged, and a walk that kept any file reports nothing.
Depends walks from the project root, so it judges this at its target: nothing left to analyze
at the requested file or directory, with the target (or a directory holding it) hidden, is
disclosed even when the project has other files (BACK-2075).

Inspection failure for an ambiguous `build`/`dist` directory does not prove noise,
including a missing child from a stale listing. Normal descent remains eligible:
it may recover, or its error reaches the qualified traversal consumers above.
If inspection fails transiently and descent succeeds, otherwise-noise nested source
may conservatively enter the population. Reserved noise, known virtualenv markers
and explicit exclusion policies keep their rules. This does not qualify the other
walkers and consumers listed above.

Calls indexes built from known traversal-incomplete structure collections are
returned for the current request but are evicted rather than cached. This guard applies at
cache write and when explicitly supplied structures with known traversal loss would
otherwise reuse a matching warm hit. An index with a file skipped for an environmental
reason (an `OSError`, a lost worker) is likewise returned but not cached, since a recovered
file keeps its mtime and size. Healthy warm hits, including empty indexes,
retain their existing reuse behavior. The cheap directory-mtime/scope key does not
detect every file change. General warm/deep freshness, separate reference caches
and full Calls directory diagnostics remain outside this bounded repair.

Shared AST file analysis also discloses required parser loss as `analysis_failed`:
an existing `parse_error` (including an empty message), malformed consumed analyzer
output, or required `meta.errors` survives flattening into the answer. Usable
observations from the existing owned categories remain alongside the attributed
failure; arbitrary metadata does not prove usable partial analysis. Clean empty
structures, supported cached artifacts and optional import enrichment retain their
existing behavior. This is a producer repair, not an exhaustive row-schema validator
or adoption of the declared execution policy by legacy testability reports.

Trace supports only `none`. Required nonempty `from` preserves typed strings and
uses once-only percent decoding for URI scalars without plus decoding. Whole
`depth` defaults to 2 and is 1–5 (outside it: `depth must be 1..5, got N`); booleans,
fractions and scientific notation reject. Local proof validates renderer-consumed
frames and nonnegative edge totals without equating edge counts to frame counts. Definitive root absence
requires the canonical unresolved placeholder, zero totals and no known required
input failures/recovery/malformed evidence. It is usage 2; incomplete evidence
wins with 3. Postprocessing cannot fabricate absence from earlier successful or
incomplete analysis. Facts and safe authored absence diagnostics survive field
selection. Proven absence remains a normal MCP response for compatibility;
required output failure overrides that exception. Legacy mixed batches keep their
existing outcome policy.

Supported direct requests write every explicit `--output FORMAT=PATH` destination,
including JSON files beside JSON stdout. The retired `--also-json PATH` alias has
the same write semantics. When all requested writes succeed, direct JSON mirrors
equal the primary JSON document, including its provenance and diagnostics.
Unsupported file sinks are rejected instead of being treated as redundant. Closing stdout alone keeps the
conventional exit 0; it cannot erase an independent analysis or artifact failure.

Native `reveal check` supports text, grep and JSON file sinks on directories and
single files. Each format renders the same analysis; grep retains all findings
while text/JSON retain their own caps. Requested write failures use the shared
`write_requested_artifact` owner (`utils/json_utils.py`), are disclosed once on
stderr and exit 3 over findings or legacy `--exit-zero`; the primary answer survives.
Direct JSON answers include failed-write diagnostics in `meta.output_errors`.

`--stdin --check` keeps its existing per-file stdout stream. A JSON file sink uses
the existing aggregate shape (`files[]`, `summary`) rather than concatenated JSON
objects; text and grep file sinks hold their corresponding stream in input order.
Each destination is written once. File-sink stdin requests require native file
paths; URI inputs are rejected with exit 2 before analysis. Empty stdin writes an
empty text/grep stream or an aggregate with zero files. This does not migrate
legacy stdin or URI batch exit policies to declared D6 execution.

The reusable owner API is `ExecutionFacts`, `AnalysisCompleteness`, `FailureCause`,
`merge_execution_facts()` and `execution_exit_code()` in `utils.results`. Producers
supply completeness and adverse findings explicitly; aggregate facts before mapping
codes. Do not infer them from numeric child exits, arbitrary warnings or nonempty
lists. `NOT_STARTED` records rejected/unattempted work without asserting successful
analysis. Legacy `outcome_of()` behavior remains unchanged.

Adoption is explicit in `Invocation`'s command catalog. Other commands, adapter-specific
checks, element/metadata file views, stdin and mixed URI batches retain their existing policies.
`--fail-on` is rejected on unqualified operations/transports. This section does not
claim those paths have adopted the declared policy.

Ordinary file structures use analyzer-owned facts captured before display cuts (BACK-2588).
A non-Office ZIP or an archive missing its main document part is an invalid resource (2),
as is decoded notebook JSON with an incompatible document shape. Malformed XML/CSV/notebook
content, unreadable Office parts and renderer failures are required analysis/output failures (3).
Workbook overviews in both file and URI forms preserve failed workbook structures; corrupt or
oversized required worksheets are incomplete, with surviving sheet observations retained.
Optional Office metadata and the URI Power Pivot banner remain optional. Healthy empty answers,
recorded non-applicability, recovered file parses and display cuts keep their existing success
meaning. This does not add a findings gate, `--exit-zero`, file sinks or an envelope to file views;
unsupported controls still reject. Embedded Pack rendering retains its own execution owner.

### Declared parameter bindings

`ParamSpec` owns defaults, converters, bounds, choices, requiredness, zero semantics,
role and optional `CliBinding` metadata. Its historical fixed `cli_flags` mappings keep
their original meaning. A separate `ResourceSpec` owns the positional resource and its
transport defaults. Schema export and generated arguments use those declarations.
Global presentation, exclusions, gitignore and flag accounting retain their existing
owners.

Qualified declared subcommands retain the parser-aware flag ledger but establish
their walk scope once inside the declared runner, after resolving the operation.
An inaccessible resource during scope discovery produces its canonical analysis
failure answer. Legacy subcommands retain their outer dispatch scope unchanged.

`utils.query_binding.bind_declared_params()` accepts original typed values or a raw
URI query. It validates without marking application; `ParamSpec.read()` marks actual
use. Normalized reads do not rerun converters. Replacing a value invalidates its
normalization; mutating a normalized container requires rebinding. Optional percent
scalar and comma-percent list codecs decode exactly once, splitting lists before
item decoding and preserving plus signs. Comma-percent's empty query represents an
empty list; empty list members are rejected. Existing raw queries, exclude and filter
codecs are not globally reinterpreted. A typed key no declaration spells (a name, alias,
legacy word or CLI destination) raises `UnsupportedOverrideError` with the unsupported-controls
message, as an `api.query` keyword does; it is never dropped (BACK-2772). Noun constructors
bind through `bound_constructor_params()` (`prepared_constructor_params()` for JSON, which
binds after reading its source): params the declarations built pass unchanged, a mapping
binds as typed values, and a parsed but unbound query binds as the query text it came from.

The binder also exposes source preparation separately from conversion. A mode-aware
adapter's `result_type_for(params)` reads prepared parameter presence without
consuming or converting values; the common runner carries that expected identity
through validation and error construction. Which answers read a control is declared on it
(`ParamSpec.answers`, with `ParamSpec.requires` for a control that needs another's value) and
checked once, before analysis ("Ignored inputs"); `validate_request(params, args)`
keeps the request checks a declaration does not express.

Constructor-bound structure calls explicitly declare class-local
`BOUND_QUERY_CALL = True`, or own `PARAM_SPECS` with the canonical constructor; every core
noun adopts this protocol (the retired classify and depends and the ops schemes do not). Each
adopter's `get_structure(self)` takes no keywords, and one raises `TypeError` (BACK-2214); canonical construction owns declared
controls, and the structure boundary bypasses signature-name forwarding for that
class. Subclasses declare adoption themselves, preserving unadopted custom plugin
`from_uri` behavior. Check and element dispatch retain their existing contracts.

For adopted `api.query` structure calls, the shared binder validates the original URI
query before applying explicit typed keyword overrides by canonical declaration name.
This includes required URI selectors: Trace still requires a valid URI `from` before
an override can replace it. API overrides use `from` (via dictionary expansion), while
plain constructor `params=` retains its CLI destination name `root`.
Unknown API keys raise `reveal.errors.UnsupportedOverrideError`, a `RequestValidationError` that is also a
`TypeError` (so existing `except TypeError` callers still catch it), with the same "unsupported control ...;
supported controls: ..." message the CLI prints; this holds on every declared noun, including deps, hotspots, pack,
patches and testability, which used to ignore the key or raise Python's unexpected-keyword `TypeError`
(BACK-2654). False, zero and empty values participate, and
None follows the declaration's default policy. Typed values validate once without
URI serialization or decoding. Fresh bound parameters preserve normalization and
non-consuming validation; actual reads establish use. Raw analysis leaves presentation
controls such as Surface's top unconsumed. Contracts preserves its existing read of
presentation impls during result assembly and records `impls_cap`; its implementation
arrays stay complete. Existing API resource splitting/decoding and host-request
scope remain unchanged. A known typed keyword binds as its URI query key does on every declared
noun and meets the same checks, the unread-control refusal included; deps, hotspots, pack, patches and
testability used to drop it or raise Python's unexpected-keyword `TypeError` (BACK-2656). The noun's own
request checks run too, as on the CLI: `api.query('patches', 'P', view='pressure', test_paths=('nope',))` raises the CLI's
`Test path not found` as a `RequestValidationError` (BACK-2325). On a declared
noun `element_name` is refused as the CLI refuses a positional element, before the adapter is built,
naming the URI form (BACK-2687). Plugins and undeclared adapters keep forwarding keywords and the
element to their own methods.

For qualified direct URI operations without declared parameter binding, an optional
adapter-owned `uri_result_type(resource)` resolves identity from the original resource
before construction, including validation and preparation failures. The fallback is
the adapter's `RESULT_TYPE`; AST mode extraction retains its existing query spelling
and duplicate-key behavior.

Required answer qualification runs before and after postprocessing. Generic trust
frames allow optional `meta.errors`/`meta.warnings`; present fields must be lists of
diagnostic dictionaries. Each warning requires a nonempty string `type`; unknown
warning kinds remain valid and `code` is optional. Error diagnostics retain an
optional string `type` and do not become fatal solely because they exist.
Repair preserves valid warnings and usable errors, records malformed warning
details in a bounded `invalid_adapter_warning` error, and records
`invalid_adapter_answer` as required failure. The original answer is not mutated.
An optional adapter-owned `answer_requirement_error(result, expected_type,
prior_facts=None)` returns a diagnostic or `None` after generic frame validation.
The postprocess call receives immutable established execution facts, so copied and
in-place transformations cannot hide previously required comparison proof. A pure
usage rejection before analysis can legitimately lack that proof. Final field
selection happens afterward and retains the established analysis facts.

Adapters that opt into the existing-path-first resource codec, including AST, Surface
and Overview (and its architecture alias), preserve an existing literal path first. If it does not
exist, a once-decoded existing path can resolve URI-escaped characters. If both paths
exist, the literal path wins. The resolved path and raw query remain separate through
validation, exclusions and construction, so a decoded question mark never becomes a
new query delimiter. Canonical URI construction applies each explicitly declared
resource codec, including Python API calls without typed overrides. Already-bound
typed paths and undeclared/raw-codec resources retain literal spelling. Constructor-bound
query overrides still validate the original URI query before the resource is opened.
Invalid encoded UTF-8/NUL is explicit request validation; permission/I/O failure
remains operational failure, never permission to select another path. Qualified AST
queries classify these as invalid invocation versus required-analysis failure;
element/check/stdin/batch routes retain their legacy failed-answer policy. Preparation
failures clear dispatch exclusions before the next request.

---

## Reserved Field Names

The following field names are reserved and MUST NOT be used for adapter-specific data:

- `contract_version`
- `type`
- `source`
- `source_type`
- `meta` (v1.1+)
- `metadata`
- `query`
- `next_steps`
- `status`
- `issues`
- `error`: only for a failed result (see [Outcomes](#outcomes-failed-not-applicable-truncated-ok))
- `version` (use `contract_version` instead)

---

## Naming Conventions

### Type Field Values

**Format**: `snake_case` (lowercase with underscores)

```python
# ✅ Correct
"ast_query"
"mysql_server"
"environment"
"python_structure"

# ❌ Incorrect
"ast-query"        # No hyphens
"AstQuery"         # No camelCase
"AST_QUERY"        # No uppercase
```

### Payload Field Names

A declared noun's payload keys are part of what 1.0 freezes (BACK-2991): a later minor may add keys, and renaming or
removing one waits for 2.0. So a key is named for what it holds in the current vocabulary:

- no leading underscore: an answer's standing limits and the kind of analysis they qualify are `meta.known_limits`
  and `meta.analysis_kind` (`utils.results.note_known_limits`), never a payload `_meta` beside the envelope's `meta`;
- not a word the same noun retired as an option spelling (a count of the rows shown is `shown`, not `top`; pack's
  ref is `against`, not `since`), and the reserved `query` dict names each control by its current name.

`tests/test_payload_key_names_back2991.py` checks the top-level payload, `meta` and `query` of every noun's answers.

### Line Number Fields

For elements with source locations, use:
- `line_start` (int) - First line (1-indexed)
- `line_end` (int) - Last line (1-indexed, inclusive)

```python
# ✅ Correct
{
    'name': 'my_function',
    'line_start': 42,
    'line_end': 56
}

# ❌ Incorrect
{
    'name': 'my_function',
    'line': 42,         # Ambiguous
    'end': 56           # Not namespaced
}
```

---

## Validation Rules

### V023: Output Contract Compliance

Adapters MUST comply with the Output Contract specification.

**Checks**:
1. ✅ Required fields present (`contract_version`, `type`, `source`, `source_type`)
2. ✅ Type field uses snake_case format
3. ✅ Line fields use `line_start`/`line_end` (not `line`)
4. ✅ No conflicts with reserved field names

**Command**:
```bash
reveal check reveal/adapters/myadapter.py
```

**Implementation**: See `reveal/rules/validation/V023.py`

For shared adapter seams, run:

```bash
reveal reveal:// --check --select V023,V033,V034,V035
reveal reveal:// --check --format json
```

V023 also probes the live builder: payloads cannot replace envelope fields, and
supplied diagnostics must survive. `ResultBuilder.create()` accepts explicit
`scope=` and `meta=` fields; `data=` is reserved for the adapter payload. Trust
metadata arguments upgrade a legacy 1.0 result to the current contract so they
are preserved. An explicit `meta=` block cannot be combined with those arguments.
V033 checks returned/raised composition failures, confidence and consumption;
V034 rejects invalid/negative pagination controls and verifies zero/boundaries;
V035 checks text/JSON diagnostics, truncation disclosure and failure exits using
a recorded offline stats fixture plus the shared URI outcome seam.

Check results include rule execution coverage (`run`, `skipped`, `unavailable`,
`failed`, and reasons). Rules retain their detection-list interface and report
prerequisite outcomes through `BaseRule.unavailable()` or scope exclusions through
`not_applicable()`. Multi-subject probes record `completed(subject)` and preserve
subject details under one ledger entry per rule. An unavailable prerequisite, rule
crash or no applicable checks makes the run incomplete. Findings and incomplete
runs exit 1; a clean completed run exits 0. Ordinary target/config exclusions are
skips, not unavailable checks. V035 remains a bounded renderer canary.

`reveal check <file|dir>` carries the same ledger as `coverage` (`rules.coverage_report`, one
renderer): each rule once, with `files` = how many files it ran on, was not applicable to
(`skipped`), could not inspect (`unavailable`) or crashed on, its deduplicated `reason`, and
`subjects` for items inside a file that were skipped. A rule never looked at a file that has no
ledger (no analyzer, generated, lost with a pool worker), so it is not counted as having run on
it. Text prints one `Checks:` block before the summary: a rule unavailable on any file always
prints; rules not applicable to some files print only under `--select` (the default view would add
~50 "target does not match" lines for rules aimed at other targets); JSON carries every rule. The
block changes no exit code: unlike the `reveal://` self-check, an unavailable rule on a plain
`check` does not make the run incomplete.



---

## Versioning Strategy

### Contract Version Evolution

| Change Type | Version Bump | Example |
|-------------|--------------|---------|
| Add optional field | Patch (1.0 → 1.1) | Add `metadata.timestamp` |
| Change optional field | Minor (1.0 → 1.5) | Rename recommended field |
| Change required field | Major (1.0 → 2.0) | Rename `source` to `origin` |
| Remove required field | Major (1.0 → 2.0) | Remove `type` field |

### Backwards Compatibility

#### Phase 1: Additive (v1.0 - Current)
- **Add** contract fields to all adapters
- **Keep** legacy fields for compatibility
- **Emit** deprecation warnings via V023

Example output (transitional):
```python
{
    'contract_version': '1.0',
    'type': 'ast_query',
    'source': 'src/main.py',
    'source_type': 'file',
    'path': 'src/main.py',      # DEPRECATED: Use 'source' instead
    'results': [...]
}
```

#### Phase 2: Hard Migration (v2.0 - Future)
- **Remove** deprecated fields
- **Enforce** contract compliance strictly
- **Break** compatibility with pre-v1.0 consumers

---

## Migration Checklist

For adapter/analyzer authors migrating to v1.0:

### Step 1: Add Required Fields
```python
def get_structure(self, **kwargs):
    return {
        'contract_version': '1.0',           # ← Add this
        'type': 'my_adapter_type',           # ← Add/update this
        'source': self.source_path,          # ← Add this
        'source_type': 'file',               # ← Add this
        # ... rest of output
    }
```

### Step 2: Standardize Type Naming
```python
# Before
'type': 'my-adapter'

# After
'type': 'my_adapter'
```

### Step 3: Migrate Line Fields
```python
# Before
{
    'name': 'foo',
    'line': 42,
    'line_count': 10
}

# After
{
    'name': 'foo',
    'line_start': 42,
    'line_end': 51      # 42 + 10 - 1
}
```

### Step 4: Add Validation Tests
```python
def test_output_contract_compliance(self):
    """Verify adapter output conforms to v1.0 contract."""
    adapter = MyAdapter('test.py')
    result = adapter.get_structure()

    # Required fields
    assert 'contract_version' in result
    assert 'type' in result
    assert 'source' in result
    assert 'source_type' in result

    # Type naming
    assert re.match(r'^[a-z][a-z0-9_]*$', result['type'])

    # Source type
    assert result['source_type'] in ['file', 'directory', 'database', 'runtime', 'network']
```

---

## Checking Contract Compliance

Use the V023 rule to check adapter output compliance:

```bash
# Check a specific adapter implementation for contract compliance
reveal check reveal/adapters/myadapter.py --select V023

# Check all adapters at once
reveal check reveal/adapters/ --select V023
```

---

## Examples

### Minimal Compliant Output

```python
{
    'contract_version': '1.0',
    'type': 'file_structure',
    'source': 'src/main.py',
    'source_type': 'file'
}
```

### Full-Featured Output

```python
{
    'contract_version': '1.0',
    'type': 'ast_query',
    'source': 'src/api/',
    'source_type': 'directory',
    'metadata': {
        'total_files': 12,
        'total_results': 47,
        'timestamp': '2026-01-17T14:30:00Z',
        'duration_ms': 123
    },
    'query': {
        'complexity': {'op': '>', 'value': 5},
        'type': 'function'
    },
    'results': [
        {
            'file': 'src/api/auth.py',
            'name': 'authenticate',
            'type': 'function',
            'line_start': 42,
            'line_end': 67,
            'complexity': 8,
            'signature': 'def authenticate(username, password)'
        }
    ],
    'next_steps': [
        'reveal ast src/api/auth.py:authenticate',
        "reveal metrics src/api/ --view hotspots"
    ],
    'status': {
        'health': 'warning',
        'warnings': ['High complexity function found'],
        'errors': []
    }
}
```

---

## Implementation Status

Run `reveal check reveal/adapters/ --select V023` for a live compliance report. The static table that used to live here became stale faster than it could be maintained and was removed.

Element results (`help://ast`, `reveal 'reveal://<file>' <element>`) carry the envelope too: the router fills in `contract_version`, `type` (the adapter's `ELEMENT_RESULT_TYPE`, else `<scheme>_element`), `source` and `source_type` around the adapter's own fields, which win. The directory and `--files` views answer `directory_tree` / `file_list` (BACK-1591).

---

## FAQ

**Q: Why 4 required fields? Isn't that too rigid?**

A: 4 fields is the minimum needed for:
- Version tracking (`contract_version`)
- Schema identification (`type`)
- Data provenance (`source`)
- Source categorization (`source_type`)

Everything else is optional, allowing flexibility.

**Q: Can I add my own fields?**

A: Yes! Add any fields you need, just avoid reserved names. Put domain-specific data at the top level, generic metadata in `metadata`.

**Q: What if my adapter doesn't have a "source"?**

A: Every adapter has a source:
- Files: path
- Databases: connection string
- Runtime: `"env://"`
- Network: URL

**Q: Do I need to migrate immediately?**

A: No. V023 will emit warnings but not fail builds. You have until v2.0 (12+ months) to migrate.

**Q: How do I test contract compliance?**

A: Use the validation utilities:
```python
from reveal.contracts import validate_output
validate_output(result, version='1.0')
```

Or run V023 validation:
```bash
reveal check reveal/adapters/myadapter.py --select V023
```

---

## References

- **Validation**: `reveal/rules/validation/V023.py` - Contract enforcement
- **Adapter Guide**: `development/ADAPTER_AUTHORING_GUIDE.md` - Creating adapters

---

**Status**: This is a living document. Feedback welcome via GitHub issues.

**Next Steps**:
1. Implement V023 validation rule
2. Migrate 3-5 core adapters to v1.0
3. Add `reveal schema` command
4. Update adapter authoring guide
5. Release v0.38.0 with Output Contract support

## See Also

- [CONFIGURATION_GUIDE.md](../guides/CONFIGURATION_GUIDE.md) - Configuring output format and rules
- [QUICK_START.md](../QUICK_START.md) - Getting started with reveal

Every `diff://` pair (`reveal diff LEFT RIGHT`; BACK-2639, BACK-2214) uses complete 0,
an absent side or an element neither side has 2, and required read/analysis/output
loss 3: plain paths, `file://` and git sides, directories and element views alike.
Python callers retain `FileNotFoundError` compatibility for an absent side.
