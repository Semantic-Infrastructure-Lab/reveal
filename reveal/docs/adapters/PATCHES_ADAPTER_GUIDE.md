---
title: Patches Adapter Guide
category: guide
---

# Patches Adapter Guide

`reveal patches` scans Python and recognized JavaScript/TypeScript tests for mock and
monkeypatch pressure. It is a
review tool for finding test setup that repeatedly replaces the same production
target, reaches into private helpers, or concentrates many patches in one test.

It does not decide that a patch is bad. Patching clocks, network clients,
certificate probes, subprocesses, or filesystem boundaries can be the right test
shape. The useful signal is repetition and where that repetition overlaps with
production boundary fan-out.

## Quick Start

```bash
reveal patches tests
reveal patches tests --view target --limit 20
reveal patches tests --view test --min 3
reveal patches tests --private
reveal patches tests --target ssl
```

Use JSON when another tool or agent will rank, filter, or store the result:

```bash
reveal patches tests --view target --limit 20 --format json
```

## Default Test Selection

Default scans use the selected project's shared test/support policy: conventional
paths plus `test_layout.additional_paths`. Raw scans stay within the supplied target;
narrowing a directory or choosing a file retains its project-relative role. A direct
production-named Python file is not automatically a test. When no project is found,
the scan-root-name fallback is disclosed. No test runner is executed.

`test_scope` records the basis, anchor, candidate suite roots and scanned-file count.
Supported Python and JS/TS files selected by the policy can have nonstandard names.
Configured selectors are literal files or subtrees; see the
[configuration guide](../guides/CONFIGURATION_GUIDE.md#project-test-and-support-paths).

## Query Parameters

| Parameter | Values | Purpose |
|-----------|--------|---------|
| `view` | `target` (default), `test`, `file`, `pressure` | `target`, `test` and `file` choose whether repeated patches are grouped by patched target, test function, or file; `pressure` is the report below. |
| `limit` | integer (default `20`) | Maximum groups returned (each hotspot list in the pressure view); `0` is all. |
| `min` | integer (default `1`) | Minimum patch count required for a group. |
| `target` | string or glob | Keep only patch targets matching the substring or glob. |
| `private` | `true`, `false` | Keep only patches of private/internal targets. |
| `suppress` | `on` (default), `off` | When on, hides `sys.stdout`, `sys.stderr`, `sys.stdin`, `builtins.print`, and `builtins.input` from grouped output. These are always infrastructure noise. Raw scan totals always include them. |
| `exclude` | pattern, repeatable (comma-separated, `.gitignore` syntax) | The the walk's scope, the same as `--exclude PATTERN`: matching files and directories are not scanned, combined with `REVEAL_IGNORE` and config `ignore`; a file target needs no pruning and answers as without it; an empty pattern exits 2. |

## Detected Forms

The scanner uses Python AST parsing and detects common test patching styles:

```python
@patch("pkg.module.call")
def test_case(mock_call):
    ...

with patch("pkg.module.call"):
    ...

with mock.patch("pkg.module.call"):
    ...

with patch.object(adapter, "_load_state"):
    ...

monkeypatch.setattr("pkg.module.call", fake_call)
monkeypatch.setattr(adapter, "_load_state", fake_loader)
patch.dict(os.environ, {"FEATURE": "1"})
```

The scan also detects `patch.multiple(target, **kwargs)` (one target per patched attribute),
`monkeypatch.setitem(mapping, key, value)` / `delitem(mapping, key)`, `monkeypatch.delattr(obj, "attr")` and
`monkeypatch.setenv(name, value)` / `delenv(name)`.

TypeScript/JavaScript files selected by the default project test/support policy, or recognized test files
(`.test.ts`/`.spec.ts`/`__tests__/`) in explicit suites, are scanned with tree-sitter and detect
`jest.mock`/`vi.mock`, `jest.spyOn`/`vi.spyOn`, `jest.fn`/`vi.fn`, and `jest.replaceProperty`/`vi.replaceProperty`.
All of these forms are measured against an independent ground-truth oracle (100% recall on both languages); see
[VALIDATION.md](../../../VALIDATION.md).

Dynamic targets are retained with lower confidence instead of being silently
dropped.

## Reading The Output

`patch_count` is the number of patch uses in the group.

`test_count` is the number of test functions containing those patches.

`private_patch_count` highlights patches of names such as `_load_state`.

`max_patches_in_test` helps find single tests with heavy setup.

`examples` gives file, test, line, raw target, and patch kind so the next command
can jump straight to the test.

Each group also carries `key`, `group_by`, `score` (the ranking key), `patch_kinds`
(kind to count) and `test_files`. The top level carries `total_uses`/`total_targets`
(raw scan totals, unaffected by `target`/`private` filters; the text header prints
them too), `displayed_groups`, `query` (the effective parameters) and `uses[]`, every
observation with its `target_module`/`target_symbol`/`target_qualname`,
`is_private_target` and `confidence` (1.0 for a literal string target, lower when the
target is read from an object, a dict or a dynamic expression).

## Good Review Questions

- Is this target a real runtime boundary, or is test setup replacing decision
  logic that could be exercised directly?
- Are many tests patching the same private helper?
- Would a small fake collaborator make repeated setup clearer?
- Is this patch protecting the test from network, filesystem, clock, or process
  state?
- Does a patch-heavy test cover too much behavior at once?

## Combined Workflow

Use `--view pressure` (it replaced the retired `testability://`) when you want patch pressure joined with
source boundary profiles, so a patch-heavy production function that also mixes business decisions with network
clients, persistence, sleeps, environment, filesystem state or global state shows up as a review target. The goal
is not to say "mocking is bad": mocking external boundaries is often correct. The report ranks places where
repeated patching and boundary fan-out overlap. The path bounds source analysis; default test discovery
also considers conventional sibling suites and declared project paths. Explicit
`--test-paths` overrides this default selection:

```bash
reveal patches src --view pressure --test-paths tests
reveal patches src --view pressure --test-paths tests --limit 20
reveal patches src --view pressure --test-paths tests --format json
reveal patches src --view pressure --limit 20 --where 'patches>=3' --where 'categories>=3' --test-paths tests integration_tests --include-unresolved
```

The pressure view answers type `patches_pressure`. Its own parameters are `test-paths`, `limit`
(maximum groups per hotspot list, default 20), `where` and `include_unresolved`; `where` takes
only `patches>=N` (target groups with N or more patches, default 3) and `categories>=N`
(boundary profiles with N or more categories, default 3), repeated terms ANDed; thresholds clamp to one.
`min`, `target`, `private` and `suppress` belong to the default scan. A parameter given to the view
that does not read it exits 2 naming the ones that view reads, and `--all` lifts the pressure
view's `limit`. The earlier spellings of the grouping, the cap, the two minimums, `--tests PATHS` and
`--no-suppress` are refused (exit 2) naming their replacements; `--tests` is now the shared `include|exclude`
test policy of the other nouns, and the test roots are `--test-paths`.

### Reading The Pressure Report

Read the output as a ranked review queue:

- a high repeated patch count means tests often replace the same target
- private target patches can mean tests are reaching through internals
- boundary categories show runtime effects in related production functions
- suggestions are advisory, not automatic refactor instructions

Each production function's categories come from its own calls, classified by the same per-language taxonomy as
`--view effects`:

- `network_client` -- HTTP calls
- `persistence` -- database, cache and session calls
- `filesystem` -- file I/O
- `event_telemetry` -- logging calls
- `clock_sleep` -- sleeps (not clock reads)
- `env_config` -- environment reads
- `process_global` -- process exits (`sys.exit`, PHP `exit`/`die`)
- `mutation` -- in-place collection writes (`append`, `update`, `pop`, ...)

Good interpretation:

```text
This target is patched 25 times because it is a genuine external certificate
boundary. A fake checker might reduce repeated setup, but patching is normal.
```

Good interpretation:

```text
This private helper is patched repeatedly and the related function touches
persistence, clock_sleep, and mutation boundaries. Extracting the pure
decision step may make tests simpler.
```

Bad interpretation:

```text
There are mocks, therefore the design is wrong.
```

Follow-up commands for a patch-heavy production function:

```bash
reveal src/module.py function_name --view boundary
reveal src/module.py function_name --view effects
reveal ast src --where 'complexity>10' --sort=-complexity --limit 20
reveal calls src --callees function_name
reveal calls src --callers function_name
reveal surface src
```

### Test Roots And Scope

Explicit test roots are checked before analysis: every requested path must exist (exit 2, `Test path not found`).
Paths are relative to the working directory, and CLI path arguments stay literal. An existing empty explicit tests
directory is valid. Omitting `--test-paths` uses one selected project test/support policy over the target (its parent
for a file), conventional sibling candidates for directory targets, and literal declared additional paths. The raw
patches view stays within its target. Narrowed targets retain the selected project's file roles. Markerless targets
use a disclosed scan-root fallback.

`test_scope` records policy basis, anchor, candidate suite roots and scanned-file count. Candidate roots include
optional missing declarations, so `tests` and `suite_roots` do not prove presence or runner collection. Existing
sibling suites outside the selected anchor use conventional names without loading their config. Explicit
`--test-paths` bypasses default policy selection, trusts all Python files and retains JS/TS recognized test-name
rules. Source boundary profiles remain a separate population and include test functions when they lie under the
source target. Configured selectors follow the
[shared declaration contract](../guides/CONFIGURATION_GUIDE.md#project-test-and-support-paths).

Healthy default discovery with no scannable tests returns not-applicable (exit 0). Directory or root-stat loss
retains analysis diagnostics instead; useful source profiles survive with an incomplete outcome.

In a URI list, percent-encode each path before joining with commas: `test-paths=tests%2Cextra,integration_tests`
names two roots, the first of which contains a comma. Whole decimal controls such as `3.0` are accepted; fractions,
booleans, exponent spellings and nonfinite values are usage errors. `--limit 0` is every group; a negative limit is a
usage error.

### Pressure JSON And Exit Codes

```bash
reveal patches src --view pressure --test-paths tests --format json
```

The JSON output includes confidence metadata because static target resolution is best-effort. Do not treat the
report as a precise runtime call graph. The raw scan (`reveal patches tests`, type `patches_scan`) reports
`total_uses`, `total_targets` and `displayed_groups` at the top level; the pressure view (type `patches_pressure`)
carries a `summary` object. `summary.total_patch_uses` and `summary.total_boundary_profiles` count observations before
grouping thresholds and display cuts. A pure function with no boundary categories still contributes a profile, so empty
hotspot arrays do not establish that no observations were collected. `--max-items` cuts both hotspot lists; JSON
`--fields` projects the primary answer. Text `--output json=PATH` saves the full answer after cuts, including its
summary and diagnostics.

| Exit | Meaning |
|------|---------|
| `0` | Complete analysis, including genuine zero observations, or omitted-tests not-applicable |
| `2` | Invalid request, including an empty `--test-paths` value or a test root that does not exist |
| `3` | Required evidence loss, malformed analysis, operational failure, or requested output failure |

Known required loss with a surviving patch use or function profile is incomplete; without either it is failed. This
deliberately treats constant-only source plus an entirely failed test scan as failed analysis. Clean-file
availability is not inferred from an empty ranking. Advisory warnings alone do not cause failure. Only
`--fail-on none` is supported; it does not suppress analysis or output failure. Generic MCP queries use the same
evidence: useful partial answers remain ordinary results with an incomplete-analysis note, while failed analysis is a
tool error.

The source boundary-profile population is unchanged by test-support policy and can
include test functions when they are under the source target. The report supplies
static review hints, not proof of runtime behavior.

## Limits

- Language support is Python and TypeScript/JavaScript tests (`jest.mock`/`vi.mock` and
  `patch.object`-style calls); TypeScript/JavaScript scanning requires `tree_sitter_language_pack`.
- Static target resolution is best-effort.
- Local file read/parse failures and unavailable grammars are disclosed as
  `analysis_failed` warnings. Recovered syntax is disclosed as `parse_recovered`;
  usable patch observations remain available. Counts cover all recorded files,
  with at most five paths shown per diagnostic. These local diagnostics do not
  establish that every directory was successfully enumerated.
- `patch.object(adapter, "name")` can identify the patched symbol but may not
  always know the concrete production module.
- The adapter reports review signals, not CI-failing policy.
- Actual source and test directory enumeration failures are retained separately from file failures, including events
  with no identified directory. The missing file population is unknown; diagnostic path samples do not count unseen
  files. Dynamic patch targets are preserved but may have lower confidence, and project-specific boundary words may need
  future config.

## See Also

- `reveal help://schemas/patches` - JSON schema
- `reveal patches src --view pressure --test-paths tests` - patch pressure plus boundary fan-out

