---
title: patches:// Adapter Guide
category: guide
---

# patches:// Adapter Guide

`patches://` scans Python and recognized JavaScript/TypeScript tests for mock and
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

Use `?view=pressure` (was `testability://`) when you want patch pressure joined with
source boundary profiles. The path bounds source analysis; default test discovery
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
(boundary profiles with N or more categories, default 3), repeated terms ANDed. `min`,
`target`, `private` and `suppress` belong to the default scan. A parameter given to the view
that does not read it exits 2 naming the ones that view reads, and `--all` lifts the pressure
view's `limit`. The earlier spellings of the grouping, the cap, the two minimums and
`--no-suppress` still answer until 1.0 with a replaced-by note.
`testability://` and `reveal testability` still answer, with a replaced-by note, until the
cut release.

The source boundary-profile population is unchanged by test-support policy and can
include test functions when they are under the source target. The report supplies
static review hints, not proof of runtime behavior. Candidate test roots can include
optional missing declarations. Existing outside-anchor sibling suites use disclosed
conventions only. Explicit suites trust all Python files but retain JS/TS test-name
recognition; an existing empty explicit suite remains valid.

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

## See Also

- `reveal help://testability` - combined workflow guide
- `reveal help://schemas/patches` - JSON schema
- `reveal patches src --view pressure --test-paths tests` - patch pressure plus boundary fan-out

