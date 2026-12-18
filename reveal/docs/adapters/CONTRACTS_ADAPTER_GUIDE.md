---
title: Contracts Adapter Guide
category: guide
---

# Contracts Adapter Guide

`reveal contracts` finds contracts and architectural seams across a codebase: the
places one part of the system agrees to a shape with another. It answers
"what are the extension points and boundaries here?" across eleven languages,
each with its own native contract mechanism.

## Quick Start

```bash
reveal contracts ./src
reveal contracts .
reveal contracts . --format json
reveal contracts . --abstract-only
reveal contracts . --implementations off
reveal contracts . --implementations-limit 0
reveal contracts . --output json=contracts.json

reveal contracts src
reveal contracts . --abstract-only
reveal contracts . --implementations off
```

## Query Parameters

| Parameter | Values | Purpose |
|-----------|--------|---------|
| `abstract_only` | `true`, `false` (default) | Show only ABCs/Protocols/interfaces/traits — skip TypedDicts, dataclasses, path-heuristic bases. |
| `implementations` | `on` (default), `off` | Show which classes/types implement each contract; `true`/`false` are accepted too. |
| `implementations_limit` | whole number >= 0, default `5` | Implementers listed per contract in text output; `0` lists all. JSON always carries every implementer. |
| `limit` | whole number >= 0, default all | Contracts of each kind to show, in text and JSON (`--limit 20`); `0` is all. `total_contracts` and the group headings keep the uncut count, and the cut is a `truncated` entry in `meta.warnings`. |
| `exclude` | pattern, repeatable (comma-separated, `.gitignore` syntax) | The walk's scope, the same as `--exclude PATTERN`: matching files and directories are not scanned, combined with `REVEAL_IGNORE` and config `ignore`; a file target needs no pruning and answers as without it; an empty pattern exits 2. |

`--implementations-limit N` accepts `3.0` as the whole number 3; negative values, fractions,
scientific notation and booleans exit 2. Earlier spellings of these options exit 2 naming the
current one. Omitting the path checks the current directory. (The `contracts://` resource form
was removed: it exits 2 naming the `reveal contracts` command.)

### Python API controls

`reveal.api.query` takes the same options as keywords:

```python
from reveal import api

report = api.query("contracts", "./src", abstract_only=True, implementations=False, implementations_limit=0)
```

`False` and zero count as given; `None` leaves an option at its default. An invalid value raises
`ValueError` before scanning, and an unknown keyword raises an error that is both a `ValueError`
and a `TypeError`, naming the options there are.

`implementations_limit` cuts only the text view (a cut says how many were left out); JSON
keeps every implementer and records the cap as `impls_cap`. Zero shows every implementer.
`implementations=False` leaves implementations out of the analysis altogether.

Direct adapter calls pass the options in the constructor's `params=` and then call
`get_structure()`; keywords on `get_structure()` itself (`get_structure(abstract_only=True)`)
raise `TypeError`.

## Per-Language Contract Shapes

| Language | Contract form | Implementers |
|----------|---------------|--------------|
| Python | `ABC`/`ABCMeta`, `Protocol`, `TypedDict`, `@dataclass`, Pydantic `BaseModel` | Declared via inheritance |
| TypeScript/JS, Java, C#, PHP, Swift, Kotlin | `interface`, abstract classes, type aliases | Declared via `extends`/`implements` |
| Ruby | `module` (mixin) | Classes that `include`/`extend`/subclass it |
| Go | `interface` | *Computed structurally* — a struct implements an interface when it has a method of every name and signature the interface declares (embedded interfaces resolved transitively); marker/empty interfaces are excluded from matching since everything trivially satisfies them |
| Rust | `trait` | Declared via `impl Trait for Type` |
| C++ | Abstract class (≥1 pure virtual method) | Declared via inheritance |

A repo with more than one supported language present returns results nested
under `by_language` instead of the flat `abcs`/`protocols`/... shape — the
flat shape is preserved exactly for the common single-language case.

## Reading The Output

`total_contracts` retains each scanner's contract count. For Rust it counts local
traits, so implementing types can appear with `total_contracts=0` when the trait
is declared elsewhere. Text uses the actual returned groups to decide whether
the inventory is empty, preserving those implementation rows and the count.

`abcs`/`protocols`/`typeddicts`/`dataclasses`/`basemodels`/`path_heuristic`
are Python's categories; non-Python scanners reuse these same field names so
render/JSON consumers don't need per-language branching (see the per-scanner
docstrings in `reveal/adapters/contracts.py` for exactly which field each
language's contract/implementer pair maps to).

Each entry carries `implementations` (when `implementations=true`) — the
concrete types satisfying that contract, capped at 5 in text output (`--implementations-limit N` widens it, `--implementations-limit 0` lists all) with a
"… and N more" tail.

`path_heuristic` (Python only) catches classes in files named like
`base.py`/`interface.py`/`protocol.py`/etc. that have abstract-looking
methods but no `ABC`/`Protocol` base — a heuristic net for contracts that
don't use the formal markers.

## Analysis Evidence

Recovered parses retain their extracted contracts and remain analyzed inputs.
When recovery occurs, `recovered_files` and a `parse_recovered` warning identify
those files. Failed supported inputs reduce `coverage.analyzed_files` once per
distinct file; warnings and `meta.errors` retain the consuming scanner's exact
failure cause. A separate shared analysis failure does not invalidate a successful
native contract scan. Healthy empty and disclosed unsupported inventories remain nonfatal.

Required scanner and independent coverage-census directory-enumeration failures
retain separate attributed warnings, including when activation finds no supported
scanner. Shared and native scanner
observations remain available. With validated requested contract or implementation
rows, analysis is incomplete; without usable rows, or with malformed required
rows, it fails. The fixed numeric confidence is omitted for directory loss because
the missing population is unknown. Coverage counts remain observations and do not
estimate files in an unreadable subtree.

These facts are established before implementer caps, fields and artifacts. Failed
CLI text retains directory diagnostics once, and MCP reports failed analysis as
an error under its existing failure policy. Useful partial MCP results retain the
rows and warning. Clean zero, unsupported scope and preexisting parse-only policy
remain unchanged. Census-only loss qualifies coverage counts and language claims;
it does not establish missing contract rows or failed parsing. If source and census
walks both fail, each population retains its warning and source-failure diagnostics
keep their existing precedence.

Direct `reveal contracts` requests exit 0 for complete work,
2 for invalid parameters or missing resources, and 3 for required analysis or
requested output that failed or remained incomplete. Recovery and failed
supported inputs therefore exit 3 while retaining surviving contracts and
diagnostics. Empty results and disclosed unsupported-language coverage remain
complete. `--fail-on none` is supported and is the default; it does not suppress
required failures. Contracts has no findings gate.

`--output json=PATH` writes the complete result alongside text or JSON stdout.
The JSON file matches the primary JSON document; a failed requested write exits 3
and preserves the primary answer. Text implementer caps never shrink the JSON arrays.
Legacy stdin and mixed URI batches retain their existing exit policy and reject `--fail-on` until separately qualified.

## Good Review Questions

- Are there more implementers than expected for a contract meant to be
  narrow?
- Is a contract with zero implementers dead, or about to be used?
- For Go, does the structural-match set line up with what the team actually
  intends to implement (structural typing can produce accidental matches)?
- Does a `path_heuristic` hit indicate a contract that should be formalized
  with `ABC`/`Protocol`?

## Limits

- Static analysis only — dynamically registered contracts (e.g. duck-typed
  protocols enforced only at runtime) are not detected.
- Go's structural matching is best-effort: it compares method names and the
  syntactic text of parameter and return types, so type aliases, generics and
  cross-package promoted methods can be missed (see `nav_contracts_go.py`).
- `meta.confidence` is a fixed `0.7` (`null` when discovery or coverage
  failed, with an `E_CONTRACTS_DISCOVERY`/`E_CONTRACTS_COVERAGE` error): treat results as an inventory to review, not a compliance-grade
  contract registry.

## See Also

- `reveal help://schemas/contracts` - JSON schema
- `reveal ast <path>` - full structure for any contract's implementers
- `reveal calls <dir>/ --callers <method>` - who calls into a specific implementation
