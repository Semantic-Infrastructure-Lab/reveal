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
from element JSON or Python `element()` must use `content` instead of `source`.
Internal analyzer extraction records are unchanged.

The Python API answers these documents through the CLI's own path-read route (D21): `reveal.api.analyze(PATH, **flags)` returns the document
`reveal PATH --format json` prints (a file's envelope with its outline under
`structure`, or a directory's `directory_tree`), its keywords the flags of `reveal PATH`
with `-` as `_` (`head=2`, `range='2-4'`); `reveal.api.element(PATH, NAME, **flags)` returns the
document `reveal PATH NAME --flags --format json` prints, for every element spelling the CLI takes,
its keywords the flags of `reveal PATH NAME` (`view='effects'`, `in_loops=True`).
Both raise as the noun form of `reveal.api.query` does ("Invalid requests"): a request the
CLI exits 2 on raises `RequestValidationError` with the CLI's message (a missing path
`PathNotFoundError`, also a `FileNotFoundError`; an element that matches nothing
`ElementNotFoundError`), a file whose parse failed raises `AnalysisFailedError` with the
CLI's document as its `result` (exit 3), an unreadable file its `OSError`; an invalid `--grep`
pattern is an invalid request (exit 2, `RequestValidationError`; in JSON the path read's
invalid-request document). An element read
of a file whose parse failed answers that failure on every transport, exit 3 naming it,
never "not found".

`reveal.api.check(FILE, select=, ignore=)` returns a list of findings, which cannot say that the check did not happen, so
it raises wherever `reveal check FILE` exits `2` or `3`: `RequestValidationError` for a rule reveal does not have, a
`select` that names none, an `ignore` that is an empty string (an empty list or tuple ignores nothing) or a file no analyzer reads, and `AnalysisFailedError` for a file that was not checked in full
(it did not parse, a rule crashed, a project-wide scan lost a file). The error's `result` is the CLI's document, with the
findings there were. An empty list means checked and clean. A neighbouring file that does not parse counts, because D005
compares files: `ignore=['D005']`, or a `select` without it, avoids that.

A file outline's `type` is `file_structure` for every file (`typed_structure` with `--typed`), and it carries every structure
field. `analyzer.language` names the language the file was read as, in the word `reveal help://languages/WORD` accepts (`hcl` for a
`.tf` file, `proto`, `tsx`), or the format where there is no language (`csv`, `xml`, `docx`); `analyzer.type` is `explicit`, or
`fallback` for the generic outline. The document has one envelope: what the file's analyzer reports of its own reading (warnings,
errors, and `parse_mode` and `confidence` when it gives them) is in the top-level `meta`, and a failed parse is the top-level
`error`, with `--typed` too; `structure` holds only what is in the file. `reveal git FILE@REF` gives the same `analyzer`, `structure` and `meta` facts
inside its own answer, but for a file known by its whole name (`Dockerfile`), a fallback language or an office file
([git guide](../adapters/GIT_ADAPTER_GUIDE.md#3-git_file_structure)).
Navigation keeps its selection in `meta` and its results in `findings`.
Check JSON has one shape for a named file, a directory and a list on stdin: `files[]`, `summary` and `coverage`, and `scope` for a
directory alone (a directory with nothing to check has neither `coverage` nor `scope`). A file entry has `file`, `total` (the findings `--severity` lists, those `--max-items` cut included), `detections`
and `severity_counts` (every finding); one that was not fully checked adds `status` (`warning`, `error` or `skipped`) with `detail`, and
`rule_errors` for the rules that crashed (`status` is then `warning` at least, with no `detail` if that is all). A finding has `line`, `column`, `rule_code`, `message`, `severity`, `suggestion` and `context`
(absent with `--snippets off`). `summary` has the same keys in each. A named file that was checked is listed, clean or not; a directory lists the files
with findings or a loss. A file named alone that cannot be read is a failed answer, `error` with no `files` and no `summary` (exit 3); in a
list it is an entry with `status` `error`. A line of the list that is missing, a directory or no file reveal reads has no entry, only an
`input_skipped` warning. `reveal FILE.md --validate-schema NAME` answers in the same shape without `coverage`, and `results[]` of its `--stdin`
document (`schema_validation_batch`) holds the same entries. Imports keeps analysis counts and trust diagnostics together in `meta`;
its `metadata` alias of that object was removed before 1.0 froze payload keys:
read `meta`. These shape changes do not establish analysis completeness:
the producer's execution facts still determine failures and exit codes.

JSON's file reads and inspection views carry the standard envelope, with its
failures and completeness. Missing/invalid requests exit 2; a file that cannot be
read exits 3. `reveal json FILE --view flatten --detail raw` keeps the envelope. The
Python API returns a result dictionary.

Git's declared views use the repository namespace rather than filesystem existence
as their resource boundary. Selected view identity survives failures. Historical
semantic blame reads the selected blob; parser loss in element history cannot prove
absence. `meta.blob_text`, `meta.blob_analysis` and repository `meta.ref_sources`
record which source each answer read. Known loss is incomplete (3), a proven invalid named target
is usage (2), and unsupported structural analysis is distinct from a valid empty file.
Aggregate display caps apply after counting; `scan-limit` bounds input.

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

## Contract Schema

### Required Fields (5)

Every adapter/analyzer output MUST include these fields. `ResultBuilder.create()` writes them all:

```python
{
    'contract_version': '1.1',     # String: Contract version (semver)
    'type': str,                   # String: Output type (snake_case)
    'source': str,                 # String: Data source identifier
    'source_type': str,            # String: Source category
    'meta': dict,                  # Dict: `warnings` and `errors` lists, and trust metadata (v1.1, below)
}
```

#### Field Definitions

**`contract_version`** (required)
- **Type**: String (semantic version)
- **Format**: `"MAJOR.MINOR"` (e.g., `"1.1"`, `"2.0"`)
- **Purpose**: Identifies which contract version the output conforms to
- **Example**: `"1.1"`. An answer that says `"1.0"` promises no `meta`; build none
  ([CONTRACT_VERSIONS.md](CONTRACT_VERSIONS.md))

**`type`** (required)
- **Type**: String
- **Format**: `snake_case` (lowercase with underscores)
- **Purpose**: Identifies the output schema variant
- **Examples**: `"ast_query"`, `"mysql_server"`, `"environment"`, `"file_structure"`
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
- **Paths are spelled as the user named the target**: `reveal metrics src` and
  `reveal metrics src` both report `"source": "src"`, never the resolved
  `/home/<user>/.../src`, and an absolute input stays absolute. Separators are `/` on
  every OS. The URI router, `ResourceAdapter.compose` (for a composed sibling's
  `source`) and the subcommand emitter apply this once, through
  `reveal.utils.results.echo_source`; an adapter that emits other paths it found spells
  them with `reveal.utils.path_utils.as_spelled`. Paths inside a result are either
  relative to `source` (`imports://` files) or spelled from the cwd like `source` itself
  (`ast://`, `markdown://`'s `path`, suggested `next_commands`), so a consumer can always
  resolve them from where it ran reveal. Kept on purpose: `pack://`'s per-file
  `path` is a drill-back anchor, and `imports` warnings name the absolute scan root
  that climbed. The contract harness
  (`tests/test_output_contract_compliance.py`, invariant `abs_path`) runs every
  registered adapter and subcommand on a relative path and fails on any absolute one.

**`source_type`** (required)
- **Type**: String
- **Values**:
  - `"file"` - one file
  - `"directory"` - a directory
  - `"repository"` - a whole git repository, in `git --view ownership` and a `--bucket` timeline (its other answers say `directory`)
  - `"database"` - a database
  - `"table"` - one table or view of a database (`sqlite DB/TABLE`)
  - `"stdin"` - a list read from standard input (`reveal --stdin`, with `--validate-schema` too, and `reveal check --stdin`)
  - `"runtime"` - state that is no file: the environment, a comparison, reveal's own help
  - `"network"` - a remote resource
  - `"unknown"` - a failed answer whose source is not an existing file or directory
- **Purpose**: Categorizes the source for filtering/processing
- **The list can grow** in a minor release, as payload keys can: treat a value you do not know as some other kind of source.
  The hosting-operations nouns have values of their own (`nginx_config`, `cpanel_account`, ...), which are outside the freeze
  with those nouns.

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

**Every answer of reveal's own nouns is v1.1 and carries `meta`**, a failed one too, with explicit
`warnings` and `errors` arrays (all but `reveal reveal:// --check`, reveal's check of itself, which has none and is outside the
freeze). `ResultBuilder` builds v1.1 unless its caller names `'1.0'`. Parse
quality and confidence fields remain optional and require their own evidence.

**`meta`** (required in v1.1, dict)
- **Purpose**: Parse quality, confidence, warnings, errors
- **Added**: v1.1 (2026-02-06)
- **Backward Compatible**: Yes (v1.0 clients ignore this field)

**Structure:**
```python
'meta': {
    'parse_mode': str,          # How parsing was performed
    'confidence': float,        # 0.0-1.0 overall confidence
    'warnings': [dict],         # Non-fatal issues; always there, empty when there are none
    'errors': [dict]            # Fatal issues (with fallback info); always there
}
```

**Field Details:**

**`meta.parse_mode`** (optional, string)
- **Values**: `"tree_sitter_full"` | `"tree_sitter_partial"` | `"fallback"` | `"regex"` | `"heuristic"`, and for the nouns that
  read Python with its own parser `"python_ast"` | `"python_ast+tree_sitter"` | `"ast+tree_sitter"`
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

**`meta.warnings`** (required, array of dicts)
- **Purpose**: Non-fatal issues encountered on this request (loss, cuts, declines about this input, unread controls),
  so a healthy answer has none. A caveat true of every answer of its kind (what call-graph analysis never resolves,
  that patch pressure is advisory: `results.STANDING_LIMIT_TYPES`) is a `meta.known_limits` sentence instead
  (`results.split_standing_limits`, COMMAND_MODEL "Standing limits"). `type` is the key every reader uses (`outcome_of`, the truncation and sort notes, the renderers' skip lists). `ResultBuilder`, prepared metadata and `note_warning` reject a warning without a nonempty string `type` with `ValueError`; `code` remains optional. `meta.errors` has a separate contract and does not require `type`.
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

**`meta.errors`** (required, array of dicts)
- **Purpose**: Why the answer failed, or which inputs it could not read. An answer with a top-level `error` has at
  least one entry. An answer that is incomplete (exit 3) because a file or a folder could not be read has one too, and
  no `error`.
- **Schema**:
  ```python
  {
      'code': str,         # What failed, one lower-case word from the table below
      'message': str,      # Human-readable error
      'file': str,         # (optional) The one file or folder it is about
      'type': str,         # (optional) The kind of loss, a `meta.warnings` `type`: of the warning it restates, or
                           # `analysis_failed` for the project-wide rules of `check` (`summary.scan_disclosures` says what each lost)
      'unit': str          # (optional) `directories`: the loss is folders that could not be listed, as in that warning
  }
  ```
- **Codes**:

  | `code` | What failed |
  |---|---|
  | `invalid_request` | The request: an unknown option, a path that is not there, a file of the wrong kind (exit 2) |
  | `element_not_found` | A name in the resource, or a `help://` name, that matches nothing (exit 2) |
  | `analysis` | A read or an analysis: an unreadable file or folder, a source, setting or grammar that did not load, git, a sub-scan of a composite answer (exit 3) |
  | `adapter_error` | An exception reveal did not expect (exit 3) |
  | `invalid_adapter_answer`, `invalid_adapter_warning` | An adapter's answer that breaks this contract (exit 3) |

  `reveal health` has an entry for each target it could not check (`unavailable`, `incomplete` or `failed` in its row), the ones that
  make it exit 3.
  Hosting-operations nouns use the same codes and exit 1 on some of them. Not every exit 3 has an entry: syntax reveal
  recovered from and a scan that stopped at its cap are warnings only (`parse_recovered`, `scan_capped`).
- **Examples**:
  ```python
  'errors': [
      {
          'code': 'analysis',
          'file': 'src/locked.py',
          'message': 'PermissionError: Permission denied'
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

**Which version an adapter builds:** v1.1, also when it only extracts simple data. `parse_mode` and `confidence`
are for an adapter whose parsing can vary in quality. See [CONTRACT_VERSIONS.md](CONTRACT_VERSIONS.md).

---

### Adapter-Specific Fields

Adapters MAY include additional fields beyond the contract. These fields:
- MUST NOT conflict with reserved field names
- SHOULD be documented in adapter help (`reveal 'help://<adapter>'`)
- SHOULD follow naming conventions (snake_case for dicts, lowercase for simple types)

Two that are easy to miss: a `markdown` listing asked with `--columns A,B` has a top-level `columns`, the names as asked
(each row holds only those its file has), and an `xlsx` workbook's `sheets[].error` says why that one sheet has no `rows`
and `cols`.

**Example**: MySQL adapter with custom fields
```python
{
    'contract_version': '1.1',
    'type': 'mysql_server',
    'source': 'localhost:3306',
    'source_type': 'database',
    'meta': {'warnings': [], 'errors': []},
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
or `unused_flag`), as it does for the presentation flags (`--max-items`, `--max-snippet-chars`,
`--breadcrumbs`) on every answer. A path read (`reveal.api.analyze` included), `--show-ast`, `--decorator-stats`
and `reveal://` refuse any other option they do not read, exit 2 before anything is read, naming what
reads it; so do two options that each choose the answer (`--files --grep X`), and a directory
`--sort` field the listing does not know. Each entry
has a `type` and `code`, a human-readable `message`, and `fields`: the query keys or flag spellings
concerned. On a declared noun the ledger's warning for a declared control is reachable only through a
wrong declaration, and the test suite fails when it fires (COMMAND_MODEL "Applicability").

These warnings are informational diagnostics and do not make a usable answer fail. An
operation rejected before it could run does not gain an unused-input warning;
parser warnings already authored during preparation remain visible. The JSON
writer does not change execution facts or failure classification. Text dispatches
keep their stderr notes, including recovery hints; equivalent typed commands and
URI queries carry the same structured unused-input facts. A JSON file artifact
written beside a text answer carries these diagnostics too.

MCP provenance queries receive the warnings inside the JSON document instead of
an appended stderr suffix. Other stderr output is unchanged: printed diagnostics
do not become structured warnings.

### Invalid requests (`invalid_request`)

A request a declared noun cannot answer as written exits 2 before any analysis: an unknown URI key,
subcommand flag or filter field (on a noun with a fixed field list), a shared control the noun does not
take, a value outside a control's choices, one setting given twice with different values, two
controls that select different answers, or a control the selected answer does not read
("Ignored inputs"). The message names what was typed and, for an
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
invalid `--range`/`--head`/`--tail`; stderr keeps its text lines.
`reveal.api.analyze` and `reveal.api.element` raise as the noun form below does ("Path reads and
element content"). `reveal.api.query` raises the same message as `UnsupportedOverrideError`
for an unknown typed keyword ("Declared parameter bindings"), followed by the controls as the Python keywords it
takes: a keyword is its flag's words joined by underscores (`code_only=True`, `scan_limit=50`), and a hyphenated
keyword is refused naming that keyword (`'code-only' is code_only=`); `UnreadControlError` for an unread one.
Its noun form, `reveal.api.query('calls', 'src', callers='main')`, runs the subcommand's own dispatch: every
request the subcommand exits 2 on raises `RequestValidationError` with the message above (an unknown keyword
`UnsupportedOverrideError`), a failed analysis raises its cause or `reveal.errors.AnalysisFailedError` (exit 3,
its `result` the JSON document), and every other answer is returned as the JSON document.
Its URI form raises the same way on a declared noun, whose URI the CLI answers by the noun's own route:
`api.query('json://F/absent')` raises the CLI's `Key not found`, a missing path raises `PathNotFoundError`.
A request that does not apply to its target is no failure on either form: `api.query('git://DIR')`
outside a repository, like `api.query('git', 'DIR')`, returns the declined document the CLI exits 0 on
(`applicable: false`; it raised `NotApplicableError`). A scheme the CLI answers by its generic URI
route (a plugin, an undeclared adapter) returns its answer as before.

### Retired spellings (`retired_spelling`)

A spelling the surface program has retired (a flag, subcommand, URI scheme, query parameter
or parameter value, or an MCP tool name) is listed once in `RETIREMENTS` in
`reveal/cli/retirements.py`, with its replacement and a stage. At the `note` stage the command
still answers as before. Its exit code and answer do not change, and the fact is said once per
invocation, in one place. `--format json` stdout carries it as a `meta.warnings` entry, and nothing
is printed on stderr beside it:
`{"type": "retired_spelling", "code": "retired_spelling", "message": ..., "field": "<table key>", "old": ..., "replacement": ..., "stage": "note"}`.
Any other answer prints one stderr line after the answer: `note: <old> is deprecated and works until 2.0; use <replacement>.` At the error stage the same sentence reads `<old> was removed; use <replacement>.` and the request exits 2.
`field` is the table key (`flag:--search`, `param:calls.root`, ...), so two retired spellings are
two entries. `reveal.api.query` returns the same entry in the answer's `meta.warnings` on every declared noun
(earlier versions omitted it on most nouns). The MCP server never writes the note to stderr: a JSON
result carries the same entry, and a text result ends with a `[note: ...]` line. At the `error` stage (every spelling retired by 1.0) the
same text is an error and the exit code is 2: stderr says `error: <text>`, and `--format json` stdout is the
invalid-request document every other refusal of that route answers (one `meta.errors` entry with code `invalid_request`,
the text as its message and as `error`). A command that is not a declared noun (`check`, `health`) answers no
refusal with that document, so its own retired spellings print the stderr line only. A spelling deleted outright rather
than renamed is a `removed` row: it is at the `error` stage from the start and prints
`error: <old> was removed; use <replacement>.` (`python://`), its JSON document typed by the scheme. The
help topics of a removed noun (`help://NOUN`, `help://NOUN/SECTION`, `help://schemas/NOUN`) are the same refusal with
the same text. A `phase7` row is recorded and prints nothing yet.

### Configuration warnings (`config_warning`)

A setting the answer reads that cannot be used is not a warning: it fails the request
(COMMAND_MODEL "Configuration failures"). `REVEAL_CONFIG` naming a file that does not
exist is an invalid request on every noun (exit 2); a config file that exists but cannot be read
or parsed (unreadable, not UTF-8, not YAML/TOML, not a mapping) fails every answer that reads
configuration (exit 3); a value of a read key that fails the schema (`root`, whatever is read; `ignore`, `rules`, `overrides`,
`architecture`, `test_layout`, `health`, `profiles`, `display`), or a `REVEAL_C901_THRESHOLD`/`REVEAL_E501_MAX_LENGTH` that is no integer or is negative, is an
invalid request naming the file or variable and the key (exit 2). So is a selection (`rules.select`,
`rules.disable`, an override's, the named profile's, `REVEAL_RULES_*`) that names no existing rule, on an answer
that runs the configured rules (`check`, `metrics`), and a `rules.<CODE>` setting the rule cannot use, on one that runs
that rule. The answer is the invalid-request
or failed document with that message in `error`; the library raises `ConfigValidationError` (a
`RequestValidationError`) or `ConfigLoadError`. `reveal://config` lists them (`load_failures`,
`invalid_values`) instead of failing.

A configuration problem that leaves the answer's settings known is a `meta.warnings` entry of type
`config_warning` in every JSON answer: the CLI's, `reveal.api.query`'s and MCP's. The
`code` says what happened:

| `code` | When | Extra fields |
|---|---|---|
| `config_load_failed` | a standalone reader's file or settings could not be used: metrics' `.reveal/stats-quality.yaml` (the default quality scoring is used), a rule's settings, which used their defaults | `path` (when one file is meant), `reason`; `rule` for a rule's settings |
| `config_schema_invalid` | a key nothing reads, at any level of the file: misspelled, not a setting (`extends`, `cache`, ...), or `network` outside the user's own config file (it is ignored); or a wrong type in `network` (ignored and its default used) | `path`, `key` (dotted: `rules.disabel`, `overrides.0.ruls`) |
| `config_schema_invalid` | also, on an answer that runs the configured rules: settings for a rule that does not exist, or a selection naming one while some of the project's own rules were not loaded | `path` (the file or variable), `key` (empty for a variable) |
| `config_key_unknown` | a `rules.<CODE>` setting the rule does not have (it is ignored) | `rule`, `key` |
| `config_env_invalid` | a `REVEAL_*` limit, cache or log variable whose value cannot be used (its default is used) | `path` (the variable's name) |

A `path` that is a file is POSIX. Each problem is one entry however many times the config is read in one
invocation, including reads inside pool workers and child processes. The entry never changes
the exit code or the answer's completeness. With `--format json` it is not also printed on stderr; any other answer
prints it once on stderr after the answer, as `warning: <message>`, and an MCP text result ends
with a `[warning: <message>]` line. A plain library call outside any invocation (for example
`RevealConfig.get()`) logs it through the `reveal.config` logger as before.

### Plugin warnings (`plugin_warning`)

Code reveal loads from the user's or project's directories that did not load as written is a
`meta.warnings` entry of type `plugin_warning`, delivered exactly like a `config_warning` (once per
invocation, informational, never on stderr beside a JSON answer):

| `code` | When | Extra fields |
|---|---|---|
| `plugin_load_failed` | an analyzer plugin (`.reveal/analyzers/*_analyzer.py`, `~/.reveal/plugins/`), an adapter plugin (`.reveal/adapters/<name>/`, `~/.reveal/adapters/`) or a rule module (`.reveal/rules/<category>/<CODE>.py`, the user rules directory) raised on import; it is skipped (the traceback is logged at debug level only) | `path`, `kind` (`analyzer`, `adapter` or `rule`), `reason` |
| `rule_class_missing` | a rule module has no rule class named after its file; it is skipped | `path`, `rule` |
| `rule_severity_unknown` | a rule's `severity` is not one reveal knows; it is treated as `medium` | `rule`, `severity` |
| `project_plugins_untrusted` | a project's `.reveal/{adapters,analyzers,rules}` has plugins and the user has not trusted the project (`REVEAL_TRUST_PROJECT_PLUGINS`) | `path`, `kind`, `opt_in` |
| `rules_dir_legacy` | rules are read from the legacy `~/.reveal/rules/` directory | `path`, `replacement` (the directory to move them to) |

Plugins are discovered once per process; every later discovery replays what the first one met, so a
long-lived MCP server reports a broken plugin in every answer, not only the first.

One exception to "informational": on `reveal check`, a rule module that did not load (`plugin_load_failed`
of kind `rule`) means its rule checked no file, so the answer also carries a `check_rules_failed` warning
with code `rule_module_not_loaded` (`files` and `failures` name the module) and is incomplete, exit 3.
Every other noun keeps the `plugin_warning` alone and its exit code.

`reveal check` names the files it could not fully check in `meta.warnings` like every other noun:
`parse_recovered` for a file read only through parser recovery, `analysis_failed` with the
cause for a file its analyzer could not read (a notebook that is not JSON), and `check_rules_failed` for a
file where a rule raised. `summary.files_degraded` and `summary.files_errored` count them, and each one's `files[]` entry
says why (`status` with `detail`, `rule_errors` or both).

### Nothing beside a JSON answer

A `--format json` answer is the whole answer: it carries everything stderr says about it, and an MCP
`reveal_run` JSON result is one content block, the CLI's JSON exactly. A failed request is the one
line kept on stderr beside the JSON: its `Error (...)` line, which the document also carries as `error` and
as a `meta.errors` entry with its `code` (`invalid_request` for a request that names nothing), so a
caller that reads only stderr and the exit code still learns why. A miss's names are in the document as well
(`available_elements`, on the bare-path read as on the URI form); the prose `Hint:` lines that follow the error
line in text are not part of the document. Nothing else is printed on stderr beside a JSON answer. Per-file
failures are in the JSON (`analysis_failed`, `parse_recovered`, a rule's `unavailable` outcome, a
file's `check_rules_failed`), so the per-file lines a text answer prints (`Warning: Failed to analyze
<file>: <cause>`, `AST parse failed ... for <file>`,
`Check rules failed for <file>`, diff's `Skipping <file>@<ref> in directory scan`) are not printed in
JSON mode, by pool workers either. Where a warning
caps its file list, nothing is lost either: see the next section.

### Values JSON has no form for

The document is JSON as RFC 8259 defines it, whatever a scanned file held. YAML front matter and Python's reading of a
`.json` file can give values JSON cannot write: `.nan`, `.inf`, `NaN` and `Infinity` are `null`; a date or time is ISO
text, as a key too; `!!binary` is its base64 text; a `!!set` is a sorted list. The same holds for what a project's own rule puts
in a finding of `reveal check`. An outline's `frontmatter.raw` holds the
text of the file. Python's `reveal.query` and `reveal.analyze` return the values themselves.

### Every failed subject (`failures`)

A warning that names up to five subjects in `files` (or `directories`) and `message` and counts the
rest also carries `failures`: every subject it counts, uncapped, each as
`{"path": ..., "cause": ..., "reason": ...}`. `files` and `message` stay short and unchanged;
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

### A line a list passed over (`input_skipped`)

`reveal --stdin --format json` and `reveal check --stdin --format json` leave out a path that is gone, a directory, no
regular file or a type reveal does not read (a deleted or binary path of `git diff --name-only`). Each is one `meta.warnings`
entry `{"type": "input_skipped", "code": "input_skipped", "message": ...}` naming the path, and does not change the exit
code. A file that is there and cannot be read is an `analysis_failed` entry, and the run exits 3. A list that names paths and
reads none of them, every line passed over, is an invalid request: a top-level `error`, an `invalid_request` in `meta.errors`, and
exit 2. A list with no line is none: `check --stdin` and `--stdin` exit 0, `--validate-schema` exits 2.

`reveal --stdin --validate-schema NAME --format json` passes over a line that is gone, a directory or not Markdown in the same way, with
an `input_skipped` warning.
Its `summary` counts the files it validated: `total`, `valid`, `invalid`, `errors`, `total_issues`, `severity_counts` and `exit_code`.

### An order that is a guess (`slide_order_unresolved`)

The outline of a `.pptx` whose presentation part does not say the order of its slides lists them in the order of their part
names. The `meta.warnings` entry says so, `meta.confidence` is left out, and the exit code is 0. `--typed` and
`reveal ast FILE.pptx` have the entry too, and each text says it.

---

## Outcomes: failed, not applicable, truncated, ok

A result says what happened through two top-level fields and one kind of `meta.warnings`
entry. `reveal.utils.results.outcome_of` is the one definition, and the URI router turns it
into the legacy exit code for adapters, in text and JSON alike.
Declared operations, including direct hotspots requests, use the explicit policy
below. Legacy subcommands print their results through
`cli/routing/subcommand.emit_subcommand_result`, so a failed or cut answer reads
the same in both forms. Their command-specific findings policies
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
  list cut once has no `causes` key. The router also restates the noun's rows-shown counts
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
  `--output json=PATH` written, exit 1. An element lookup that returns `None` fails the
  same way, with the adapter's `available_elements`, but exits 2: a name that matches nothing is
  an invalid request (D6), and MCP reports it as a tool error with that message. A
  positional element on an adapter with no element view is refused before the adapter is built
  (`invalid_request`, exit 2, naming the adapter's `uri_syntax`), as declared nouns
  already refuse one; it used to be dropped and the whole resource answered. Such a
  result has `type` = the scheme,
  `source_type` `unknown` unless the source is an existing file or directory, and one
  `meta.errors` entry whose `code` says what failed: `invalid_request` or `element_not_found` for the request,
  `analysis` for an input, a setting or git that could not be read, and `adapter_error` for an exception reveal did not
  expect. An answer an adapter returns has the same codes: an adapter that sets `error` and names no code gets
  `invalid_request` or `analysis` from its execution facts (`results.note_completeness`), or `analysis` without them.
  Any `OSError` reads as `analysis`, so one from a fault of reveal's own does too. A `NotApplicableError` becomes a `not_applicable` result the same way.
- **Record a raw-list cut; don't print it.** `note_truncation` is the spelling of a raw-list cut
  (`cause`: `limit`, `auto_cap`, `max_items`, `head`, `tail`, `range`). The router records
  its own `--max-items`/`--head` cuts the same way and prints every cut once, after the
  render: `⚠ Truncated <field>: showing N of M — <how to see more>` on stdout for text, on
  stderr for grep. When `field` is an internal key path, pass `label=` to name the list in
  reader terms; the entry keeps `field` and gains `label`, and text prints one note per label
  (the smallest sample) when several fields hold one list. A `--sort` that did not apply, or not as one order,
  is recorded and printed the same way, as a `meta.warnings` entry (`RESULT_CONTROL_WARNINGS` in `utils/results.py`):

  | `type` | Meaning | Order of the rows |
  |---|---|---|
  | `unknown_sort_field` | no result has the field, or none has a value for it (the `message` says which) | source order |
  | `sort_failed` | the field holds only values with no order, such as objects (json, markdown, metrics) | source order |
  | `sort_mixed` | the field holds values of several kinds (json, markdown) | sorted: numbers, then text, then values with no order, then nulls |

  Renderers leave these warnings alone. An adapter that shows a
  composed child's list as its own passes `compose(..., cut_as=(field, hint))`.
- **A cap the adapter applies itself is a cut too.** Count the whole list, then keep the top
  N and record it with the adapter's own flag as the hint (`hint='raise --limit N'`). Cut where
  the knob is read, not inside a shared helper: a helper that returns only the top N has lost
  the total (`identify_hotspots`, `group_patches` did). A total field (`total`,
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
  had walked and listed the 3 newest. A read that fails partway fails the query; it
  doesn't return what it had as the whole answer.
- **A file's own parser failing is a failed outcome too.** An analyzer whose parser fails
  outright (XML, CSV, a notebook) returns `ResultBuilder.create_error`; the file view
  (`reveal <file>`) reports `Error (<path>): <error>` on stderr and the error at the top
  of its existing JSON document. Producer execution facts now map invalid document
  resources to exit 2 and required parser/read failures to exit 3, through the shared
  execution/output finalizer. A tree-sitter parse that *recovered* around errors is not a failure: it
  sets `_has_errors`, prints the parse-recovered note, and exits 0.
- **Problems inside an answer are not a failure.** Per-file parse failures in a result that
  was still produced go in `meta.errors` (v1.1). An error on one item of a list stays on that
  item. Neither changes the outcome.
- **Total loss is a failure; partial loss is not (COMMAND_MODEL "Total loss").** When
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

Every noun, its URI form, `reveal check` and the Python API's `query()` answer with one exit
code from one rule set:

| Code | Meaning |
|---|---|
| `0` | The requested work completed, and no findings gate you enabled matched. |
| `1` | The work completed and a findings gate matched (`--fail-on`; `check` gates by default). |
| `2` | Invalid invocation: an unknown or removed spelling, a bad value, two controls that select different answers, a missing resource. Nothing is analyzed. |
| `3` | Required analysis, or output you asked for, failed or is incomplete. |

### The rules every answer follows

- **Empty is complete.** No matches, an empty directory, a language a noun does not read and an
  answer that declines as not applicable are exit `0`; the answer says which.
- **Cuts are not loss.** `--limit`, `--max-items`, `--fields` and the default text caps change
  what is printed, never the exit code, and each cut says how much it left out.
- **Loss is never a clean zero.** A file or directory that could not be read or parsed makes
  the answer incomplete (exit `3`), and what was read is still returned beside an
  `analysis_incomplete` or `analysis_failed` warning. If nothing could be analyzed, the answer
  fails with `error: Required analysis failed: no required input could be analyzed` (exit `3`).
- **Incomplete beats findings.** A gate can only exit `1` on a complete answer.
- **`--fail-on none` silences findings only.** A required failure still exits `3`.
- **Refusals come first.** An invalid request exits `2` before any file is read; with
  `--format json` it prints an `invalid_request` document (see [Invalid requests](#invalid-requests-invalid_request)).
  A noun or spelling removed at 1.0 exits `2` naming its replacement (`reveal help://adapters`
  lists the current nouns).
- **Other transports follow the CLI.** The Python API raises `RequestValidationError` (a
  `ValueError`) where the CLI exits `2`. On MCP, an invalid request or a failed answer is a tool
  error (`is_error`), and an incomplete answer is a normal result carrying its warnings.

### Findings gates

| Noun | `--fail-on` | Default | What exits `1` |
|---|---|---|---|
| `check` | `none`, `findings`, `low`, `medium`, `high` | `high` | a finding at or above the severity |
| `imports` | `none`, `findings` | `none` | a row in `--circular`, `--unused` or `--violations`; another view refuses `findings` (exit `2`) |
| `metrics` | `none`, `findings` | `none` | `--view hotspots` with `summary.has_findings` true: an analysed file below quality 70, or a function above complexity 20; another view refuses `findings` (exit `2`) |
| `sqlite` | `none`, `findings` | `findings` on `--view health` | a failed integrity check or a foreign-key violation |
| every other noun | `none` | `none` | nothing: these answers are inventories |

### Where an answer records what it read

Completeness is in the JSON, so a script need not infer it from the exit code alone:

| Answer | Fields |
|---|---|
| Any walk that lost a directory | `analysis_incomplete` warning: `count` with `unit: directories`, up to five `directories` and `causes`, and `unknown_directory_events` when the system named no directory. None of these estimates the files that were missed. |
| Any walk that ignore rules emptied | `scope_hidden` warning (below). It is not loss: the outcome is unchanged. |
| `ast` filters, `--view dict-heatmap`, `--view dict-schemas`, `--reveal-type`; `markdown` searches, listings, links, backlinks, aggregates and lint | `analysis`: `candidate_files` = `analyzed_files` + `failed_files`, and `discovery_failures` (directory events). Type evidence adds `recovered_files` and `unsupported_files`. Counted before filters and pages. |
| `calls` | `meta.parse_mode: tree_sitter_partial` under loss, and `meta.confidence` left out whenever a directory was lost. |
| `imports` | `meta.has_cycles` is `null` (not determined) when any scanned file failed and no cycle was seen, and when every scanned file is in a language whose cycles are not searched (Go, Swift; `meta.known_limits` says so); `meta.files_failed_outside_target_count` counts failures outside a narrower target, which leave that target's answer complete. `--external` and `--unused` read only the files under the path, so they carry neither field and every count in their `meta` is of those files. |
| `surface`, `contracts` | `unparsed_files` and `recovered_files` make the scan incomplete. `surface` gives no `meta.confidence`: its old fixed estimates were never measured. |
| `overview --against REF` | `analysis.complete`, its basis and each side's imports and complexity state; a file only partly parsed but identical at both refs is listed in `analysis.complexity_excluded` instead. |
| `claude` | per source: `meta.transcript_analysis` and `meta.transcript_selection` (a session), `meta.session_catalog` (a listing), `meta.session_content` (a search or file tracking), `meta.chain_analysis`, `meta.history_analysis`, `meta.installation_analysis` (settings, config), `meta.info_analysis`, `meta.workspace_analysis` (plans, agents, hooks, memory). |

A policy exclusion that leaves a walk nothing to analyze is disclosed as `scope_hidden`, so an
ignored tree does not read as a clean zero. Every noun that walks a directory adds one when its
walk kept no file but hid entries by `.gitignore`, `--exclude` or `REVEAL_IGNORE`; `diff` adds one
per side, with `field` naming it. `count` with `unit: entries` counts what was hidden the way the
directory view's footer does (a pruned directory once), `hidden` maps each cause to its count,
`causes` lists them, and `suggestion` is `--respect-gitignore off` when gitignore is one. A walk
that kept any file reports nothing.

### Noun notes

- **`claude`:** a missing file or `--key` that names nothing exits `2`; a key present as `null`,
  `false` or `0` is answered as itself. Records that fail to parse, repaired text and lost
  transcripts exit `3` with what was read; a session search skips a transcript whose bytes
  cannot match, and counts it `source-absent`.
- **`json`:** empty values, `null`, no matches and cuts are `0`; a bad selector, a missing file
  or a directory is `2`; a file that cannot be read or parsed is `3`.
- **`sqlite`:** a missing file, a file that is not a SQLite database and a missing table are
  `2`; a database that cannot be read (permissions, a lock, corruption) is `3`.
- **`xlsx`:** a missing file, a file that is not a workbook and a sheet, range or query name
  that names nothing are `2`; an unreadable workbook or sheet, and an answer missing a part it
  is built from, are `3`.
- **`overview`:** an invalid ref or a target outside a Git repository is `2`; a Git failure
  during the comparison is `3`.
- **File reads:** a ZIP that is not an Office file, or one missing its main part, is an invalid
  resource (`2`); malformed XML, CSV or notebook content and an unreadable Office part are `3`.

### Output files (`--output`)

Supported requests write every `--output FORMAT=PATH` you give, a JSON file beside JSON stdout
included; when every write succeeds, a JSON file equals the stdout document. A format the
request cannot write is refused before analysis (`2`). A write that fails is reported once on
stderr and in `meta.output_errors`, exits `3` over findings and `--exit-zero`, and leaves the
printed answer and the other files intact. Closing stdout early alone keeps exit `0`.
`reveal check` writes text, grep and JSON files from one analysis: a typed
`--limit` caps the files with issues in each, `--max-items` the findings of text and JSON. `check --stdin` keeps its per-file stdout stream; its JSON file is
one document (`files[]`, `summary`), its text and grep files hold the stream in input order, and
it takes file paths only (a URI line exits `2`). Its document holds each refused line in `meta.errors` (`invalid_request`).

### For adapter authors

The owner API is `ExecutionFacts`, `AnalysisCompleteness`, `FailureCause`,
`merge_execution_facts()` and `execution_exit_code()` in `utils.results`. A producer states its
completeness and adverse findings explicitly and merges child facts before mapping a code; do
not infer them from a child's exit code, an arbitrary warning or a nonempty list. `NOT_STARTED`
records rejected or unattempted work without claiming any analysis succeeded.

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
message, as an `api.query` keyword does; it is never dropped. Noun constructors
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
adopter's `get_structure(self)` takes no keywords, and one raises `TypeError`; canonical construction owns declared
controls, and the structure boundary bypasses signature-name forwarding for that
class. Subclasses declare adoption themselves, preserving unadopted custom plugin
`from_uri` behavior. Check and element dispatch retain their existing contracts.

For adopted `api.query` structure calls, the shared binder validates the original URI
query before applying explicit typed keyword overrides by canonical declaration name, so an
override cannot hide an invalid URI value.
Unknown API keys raise `reveal.errors.UnsupportedOverrideError`, a `RequestValidationError` that is also a
`TypeError` (so existing `except TypeError` callers still catch it), with the same "unsupported control ...;
supported controls: ..." message the CLI prints; this holds on every declared noun, including pack
and patches, which used to ignore the key or raise Python's unexpected-keyword `TypeError`.
False, zero and empty values participate, and
None follows the declaration's default policy. Typed values validate once without
URI serialization or decoding. Fresh bound parameters preserve normalization and
non-consuming validation; actual reads establish use. Raw analysis leaves presentation
controls such as Surface's top unconsumed. Contracts preserves its existing read of
presentation impls during result assembly and records `implementations_limit`; its implementation
arrays stay complete. Existing API resource splitting/decoding and host-request
scope remain unchanged. A known typed keyword binds as its URI query key does on every declared
noun and meets the same checks, the unread-control refusal included; pack and patches
used to drop it or raise Python's unexpected-keyword `TypeError`. The noun's own
request checks run too, as on the CLI: `api.query('patches', 'P', view='pressure', test_paths=('nope',))` raises the CLI's
`Test path not found` as a `RequestValidationError`. On a declared
noun's URI a second positional argument is refused as the CLI refuses a positional element, before the adapter is built,
naming the URI form. Plugins and undeclared adapters keep forwarding keywords and the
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
- `error`: at the top level, only for a failed result (see [Outcomes](#outcomes-failed-not-applicable-truncated-ok)); in a row, that row's own failure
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
"file_structure"

# ❌ Incorrect
"ast-query"        # No hyphens
"AstQuery"         # No camelCase
"AST_QUERY"        # No uppercase
```

### Payload Field Names

A declared noun's payload keys are part of what 1.0 freezes: a later minor may add keys, and renaming or
removing one waits for 2.0. So a key is named for what it holds in the current vocabulary:

- no leading underscore: an answer's standing limits and the kind of analysis they qualify are `meta.known_limits`
  and `meta.analysis_kind` (`utils.results.note_known_limits`), never a payload `_meta` beside the envelope's `meta`;
- not a word the same noun retired as an option spelling (a count of the rows shown is `shown`, not `top`; pack's
  ref is `against`, not `since`), and the reserved `query` dict names each control by its current name.

The words under a row's `kind` freeze with the keys, so the second rule holds for them too: an `--inputs` row is `input`, not
`dep` for the retired `--deps`. A `kind` is lower case (`return`, `write`, `read/cond`), also where the text prints capitals, and so
is the `keyword` of a `--view flow` or `--scope` row (`if`, `except`). An element view names itself in `meta.view` and the lines
it covers in `meta.line_start` and `meta.line_end`.

In `meta`, `warnings`, `errors`, `known_limits`, `parse_mode`, `confidence`, `capability_tier` (how well each language is
checked), `parse_recovered` (true for a file read through syntax errors), `budget` (what `--max-items` cut) and, in an element
view, `view`, `mode`, `line_start` and `line_end` keep their names and meaning: they are part of the freeze. Its other keys
describe one noun's scan and can change in a minor release (STABILITY.md).

`tests/test_payload_key_names_back2991.py` checks the top-level payload, `meta` and `query` of every noun's answers, and
every `kind` value of those answers, of file reads and of element views.

### Line Number Fields

A row of a list (a file outline's `structure`, a finding, a row of `ast` or `calls`) starts at `line`:
- `line` (int) - First line (1-indexed)
- `line_end` (int) - Last line (1-indexed, inclusive); left out where the reader gives no end, as for an import or a `.yaml` key

```python
# ✅ Correct
{
    'name': 'my_function',
    'line': 42,
    'line_end': 56
}

# ❌ Incorrect
{
    'name': 'my_function',
    'line_start': 42,   # The key of an answer that holds the text itself
    'end': 56           # Not a key of any row
}
```

An answer that holds the source text itself says which lines it is with `line_start` and `line_end`: an element read
(`reveal FILE NAME`), a `--code` block, front matter, and the `meta` of an element view. So do these rows:
those of `--view flow` and `--scope`, the loops of `--view effects --in-loops`, the frames of `--varflow VAR --cross-calls`,
and those of `metrics` `issues.*[]`.

A `.csv` or `.tsv` outline's `schema` and `sample_rows` have no `line`: they describe the data. As an element, in `--typed` and
`ast`, a column is at the header's line. An `.xml` outline's `namespaces` are counts over the whole file and have no `line` either.

**The type of a value** in a data file is one of JSON Schema's seven words: `object`, `array`, `string`, `integer`, `number`,
`boolean`, `null` (`value_type` of `reveal json`; the outlines of `.csv`, `.ini` and `.xml`). Two of them have one word more,
for a value that is not there: `unknown`, a `.csv` column with no values, and `empty`, an `.ini` key with no value. (A blank
`.xml` element has no `text_type`.)

---

## Validation Rules

### V023: Output Contract Compliance

Adapters MUST comply with the Output Contract specification.

**Checks**:
1. ✅ Required fields present (`contract_version`, `type`, `source`, `source_type`)
2. ✅ Type field uses snake_case format
3. ✅ A row of `get_structure` starts at `line` (not `line_start`), and ends at `line_end` where it has an end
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
~50 "target does not match" lines for rules aimed at other targets); JSON carries every rule. An
unavailable rule makes the run incomplete (exit 3), as in the `reveal://` self-check: it applies there and
could not look, so the findings are not all there are.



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
    'contract_version': '1.1',
    'type': 'ast_query',
    'source': 'src/main.py',
    'source_type': 'file',
    'meta': {'warnings': [], 'errors': []},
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

For adapter/analyzer authors whose answers do not follow the contract yet:

### Step 1: Add Required Fields
```python
from reveal.utils.results import ResultBuilder

def get_structure(self, **kwargs):
    return ResultBuilder.create(             # adds 'contract_version' and 'meta'
        result_type='my_adapter_type',       # ← 'type'
        source=self.source_path,             # ← 'source'
        source_type='file',                  # ← 'source_type'
        data={},                             # ← the rest of the output
    )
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
    'line_start': 42,
    'line_count': 10
}

# After
{
    'name': 'foo',
    'line': 42,
    'line_end': 51      # 42 + 10 - 1
}
```

### Step 4: Add Validation Tests
```python
def test_output_contract_compliance(self):
    """Verify adapter output conforms to the contract."""
    adapter = MyAdapter('test.py')
    result = adapter.get_structure()

    # Required fields
    assert 'contract_version' in result
    assert 'type' in result
    assert 'source' in result
    assert 'source_type' in result
    assert {'warnings', 'errors'} <= set(result['meta'])

    # Type naming
    assert re.match(r'^[a-z][a-z0-9_]*$', result['type'])

    # Source type
    assert result['source_type'] in ['file', 'directory', 'repository', 'database', 'table', 'stdin', 'runtime', 'network']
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
    'contract_version': '1.1',
    'type': 'file_structure',
    'source': 'src/main.py',
    'source_type': 'file',
    'meta': {'warnings': [], 'errors': []}
}
```

### Full-Featured Output

```python
{
    'contract_version': '1.1',
    'type': 'ast_query',
    'source': 'src/api/',
    'source_type': 'directory',
    'meta': {
        'parse_mode': 'tree_sitter_full',
        'confidence': 1.0,
        'warnings': [],
        'errors': []
    },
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
            'line': 42,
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

Element results (`help://ast`, `reveal 'reveal://<file>' <element>`) carry the envelope too: the router fills in `contract_version`, `type` (the adapter's `ELEMENT_RESULT_TYPE`, else `<scheme>_element`), `source`, `source_type` and `meta` around the adapter's own fields, which win; a `meta` the adapter gives gains the `warnings` or `errors` list it lacks. The directory and `--files` views answer `directory_tree` / `file_list`.

---

## FAQ

**Q: Why 5 required fields? Isn't that too rigid?**

A: 5 fields is the minimum needed for:
- Version tracking (`contract_version`)
- Schema identification (`type`)
- Data provenance (`source`)
- Source categorization (`source_type`)
- Telling a complete answer from one that lost something (`meta.warnings`, `meta.errors`)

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

Every `diff://` pair (`reveal diff LEFT RIGHT`) uses complete 0,
an absent side or an element neither side has 2, and required read/analysis/output
loss 3: plain paths, `file://` and git sides, directories and element views alike.
Python callers retain `FileNotFoundError` compatibility for an absent side.
