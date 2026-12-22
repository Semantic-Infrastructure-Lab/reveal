---
title: Overview Adapter Guide
category: guide
---

# Overview Adapter Guide

Start with `overview` to learn a project's shape: recognized code files and
languages, major components, import relationships, entrypoint candidates and
cycles. Text and JSON present the same compact map, with coverage and visible
cuts. Follow its drill-down commands to investigate a specific question.

## Quick Start

```bash
reveal overview
reveal overview ./src
reveal overview . --limit 10
reveal overview . --limit 0
reveal overview . --imports off
reveal overview . --exclude 'dist/*' --exclude '*.min.js'
reveal overview . --format json
```

## Controls

These controls describe the ordinary map; comparison controls are listed below.

| Parameter | Purpose |
|-----------|---------|
| `--limit N` | Nonnegative whole-number presentation limit, default 5. Bounds each graph section and each cycle's member and witness lists. `--limit 0` is uncapped. Whole-valued `3.0` and `3e0` normalize; fractions, booleans and negatives reject. The legacy `--top N` exits 2 naming `--limit N`. |
| `--imports on\|off` | `off` is an explicit scope-only map, with graph analysis marked not requested. The legacy `--no-imports` exits 2 naming `--imports off`. |
| `exclude` | Comma-separated globs narrowing the configured census and graph scope. An excluded file can remain resolvable as an import target. |
| `respect_gitignore` | True by default. False or `--respect-gitignore off` includes ignored candidates subject to other scope exclusions; tracked files remain eligible. |
| `--all` | Expand map rows, overriding `--limit`. It does not request quality or history analysis. The legacy `--verbose` exits 2 naming `--all`. |

`no_git` and `tests` were dashboard controls and now reject with a correction, and the
list of supported controls in a refusal leaves them out.
Use `reveal git PATH --view history` for history and metrics/AST queries for assessment rankings.
They do not change the map's import counting rules.

## Reading the Map

`scope` counts the recognized code files your scope settings keep, with
language counts and capabilities. This is not an inventory of every repository
file: unknown extensions, documentation and data are outside that census.
Exclusion disclosures count hidden **entries**; a pruned directory is one entry,
not a measured count of its descendants. Traversal failures leave the missing
population unknown. Unmeasured skipped-file counters are not reported as zero.

`map` contains bounded `fan_in`, `entrypoints`, `components` and `cycles` records.
Each has `rows`, `total`, `returned` and `omitted`; cycle member and witness lists
carry their own bounds. Components rank by covered file count, then path.
Each component row keeps its coupling and bridge facts. A cohesion reveal declines to
compute stays `null` with its reason, rather than becoming a numeric score.

Entrypoints use the shared static predicate: fan-in zero ignoring test importers,
positive fan-out, excluding test files and Python package initializers. The predicate uses producer
paths before shortening them for display. These
are candidates for investigation; static imports do not establish runtime entry.
Project-local `test_layout.additional_paths` also selects helper files/subtrees for
entrypoint labels and non-test fan-in. The map uses the same test policy as
`imports`, applied before display cuts. A Git comparison (`--against REF`) applies one
policy to both sides and reports which, even when the two trees are identical and
nothing is analyzed. See the
[configuration contract](../guides/CONFIGURATION_GUIDE.md#project-test-and-support-paths).
`entry_point_filter` reports the raw candidate population and active subset.

Counting rules accompany the facts. Fan-in and components count static imports
including function-level imports; entrypoint fan-in ignores test importers.
Cycles use the load-time view. The text prints the headline rule once and, for the
entry-point and cycle sections, only what differs from it; JSON keeps the full rule
per section. Python-only clauses (TYPE_CHECKING imports excluded; `__init__.py` not
an active entry point) appear only when the scan holds Python files. A scan with
TypeScript files says that type-only imports are counted, except in cycles. The rules
state the scope and test policy; use imports queries for other views.

`map_status` distinguishes `complete`, `incomplete`, `failed` and `not_requested` graph
work. `map=null` with `not_requested` status is an intentional scope-only answer.
Scan accounting describes the observed graph: a capped or inexact scan is not
proof of an exhaustive project inventory. Unsupported extensions, hidden inputs,
parse, traversal and worker losses remain visible.

Diagnostic details are capped separately from map rows (`--limit N` caps each map section,
`0` is uncapped): a small sample is kept, with its count and a note of what was cut. Expanding
a map does not make missing analysis complete. Required evidence is captured before
field selection and presentation cuts, so `--fields` cannot erase a failure.

## Investigate the Next Question

```bash
reveal imports . --sort=-fan-in
reveal imports . --components
reveal imports . --entrypoints
reveal imports . --circular
reveal metrics . --view hotspots
reveal ast . --kind function --sort=-complexity --limit 20
reveal check .
reveal git . --view history --limit 10
```

The raw imports entrypoint query includes static fan-in-zero candidates that the
map's active predicate leaves out. Metrics, complexity, checks and history are
separate investigations; ordinary overview does not run those assessments.
For due diligence, use the map to choose scope, gather deeper evidence, then make
a judgment. Absence of a relationship in a bounded map is not proof of absence.

## Output and Outcomes

Ordinary CLI and URI requests use answer type `overview` and the same declared operation.
Completed work exits 0; invalid resources or parameters exit 2; required analysis
or requested output failure exits 3. `--fail-on none` is the sole supported gate.
A map has no adverse-findings verdict.

`--output json=PATH` writes the bounded map beside human or JSON stdout;
successful JSON mirrors equal stdout. A failed artifact write preserves the primary
answer and exits 3. `--limit N` sets how many rows each map section holds, in JSON and
text; `--max-items N` cuts what the text prints of them and says so.

## Compare Against a Git Ref

```bash
reveal overview . --against HEAD
reveal overview ./src --against HEAD --format json
reveal overview . --against HEAD --limit 5
```

Against selects a separate `overview_diff` operation before ordinary map work.
It compares the tracked base at the ref with the live working tree, including
uncommitted changes. The head label is `working tree`. It uses the existing
architecture comparison engine; it does not compare the former quality dashboard.
The Git extra is required: `pip install "reveal-cli[git]"`.

Comparison preserves fan-in/out, cycle, coupling, active-entrypoint and complexity
centroid deltas. Its centroid population is four times `--limit`: the default five
means twenty functions, and `--limit 0` the whole population (the legacy `--top 0`
still means four).

`analysis` states completeness, basis and per-side imports/complexity evidence.
An `identical_tree` proof has no measured snapshots: centroid base/head values
are null, with proved change zero. Analyzed snapshots may legitimately measure
zero. Missing required snapshot evidence, including capped import discovery, gives
unavailable deltas and exit 3;
invalid refs/resources give exit 2. A file whose syntax tree-sitter cannot fully read
is the exception when it is byte-identical at both refs: it hides the same functions on
both sides, so it is left out of the complexity centroid on both, `analysis.complexity_excluded`
names it and a `complexity_population_excluded` warning states the rule. The answer
equals an explicit `--exclude` of that file. The exception covers the complexity centroid only: a byte-identical file whose imports were only partly read still makes the import deltas unavailable (exit 3), because the same import text can resolve to different files at the two refs, which changes other files' fan-in. A recovered file that changed, exists on
one side only, or is beyond the five the warning lists still makes the comparison
unavailable; the error names the files. Existing exclusions and gitignore policy
remain symmetric across the base and live head.

Top, scope exclusions, gitignore, output, provenance and the none-only failure
gate remain supported. The comparison does not read the ordinary-only no_imports,
all and verbose controls: given, even explicitly false, the request exits 2 before
analysis, naming the controls the comparison reads. The global `--all` has no cap to
lift there, so it answers as without it; no_git/tests remain obsolete.
Explicit field selection may omit payload sections while validated execution
facts and failure diagnostics still determine exits and MCP error state.

## Retired Architecture Spelling

`architecture` and `architecture://` were retired aliases of overview; both were removed
and exit 2 naming `reveal overview`. The old risks and next-commands report is removed too. `pack --architecture`
is unrelated and still selects context for `pack`.

## See Also

- `reveal help://schemas/overview` — declared controls and output schema
- [Imports guide](IMPORTS_ADAPTER_GUIDE.md) — graph views and counting rules
- [Metrics guide](METRICS_ADAPTER_GUIDE.md) — metrics and quality assessment
