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
```

## Query Parameters

| Parameter | Values | Purpose |
|-----------|--------|---------|
| `abstract_only` | `true`, `false` (default) | Show only ABCs/Protocols/interfaces/traits — skip TypedDicts, dataclasses, path-heuristic bases. |
| `implementations` | `on` (default), `off` | Show which classes/types implement each contract; `true`/`false` are accepted too. |
| `implementations_limit` | whole number >= 0, default `5` | Implementers listed per contract in text output; `0` lists all. JSON always carries every implementer. |
| `limit` | whole number >= 0, default all | Contracts of each kind to show, in text and JSON (`--limit 20`); `0` is all. In a folder with several languages it keeps the first N of a kind over all of them, in the order of `languages`. `total_contracts` keeps the uncut count and so do the group headings (`2+` when the cut ran over several languages), and the cut is a `truncated` entry in `meta.warnings`. Without `--limit` the text view shows 25 of each kind in each language; `--max-items N` changes that number. |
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
keeps every implementer and records the cap as `implementations_limit`. Zero shows every implementer.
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

A folder in more than one of these languages gives the contracts of all of them. The JSON
lists them together, each row naming its `language`; the text prints a section per language.

## Reading The Output

`total_contracts` is the number of contracts declared in the scanned files. For Rust it
counts local traits, so a project can list implementing types with `total_contracts=0`
when the trait is declared in another crate; the text output still shows those rows.

Every report lists its contracts under the same top-level keys, whatever languages the folder
holds. Each row names its `language`, and `languages` lists the languages with files `contracts` reads, whether or
not a contract was found in them: `python`, `typescript`, `javascript`, `java`, `kotlin`, `csharp`, `php`, `swift`,
`ruby`, `go`, `rust` or `cpp`. JavaScript files beside TypeScript ones count as `typescript`. One
language's contracts are `jq '.interfaces[] | select(.language == "go")'`:

| Key | What it holds |
|---|---|
| `abstract_classes` | Python ABCs, TypeScript abstract classes |
| `interfaces` | Python Protocols, TypeScript/Java/C#/Go interfaces, Rust traits, Ruby mixin modules, C++ interface classes |
| `typed_dicts` | Python TypedDicts |
| `type_aliases` | TypeScript, Kotlin and Swift type aliases |
| `dataclasses` | Python dataclasses |
| `implementers` | The non-Python types that implement, include or subclass an `interfaces` entry |
| `models` | Python Pydantic BaseModels |
| `path_heuristic` | Python bases recognized by their path |

`meta.capability_tier.by_language` says how well each language in `languages` is checked. A folder mostly in a language
`contracts` does not read has that one there too, as `structure-only`, and `tier` is the weakest of them.

Keys with nothing for the language are empty lists. Older output used the Python words `abcs`,
`protocols`, `typeddicts` and `basemodels`, and put non-Python implementers under `dataclasses`.

Each entry carries `implementations` (when `implementations=true`) — the
concrete types satisfying that contract, capped at 5 in text output (`--implementations-limit N` widens it, `--implementations-limit 0` lists all) with a
"… and N more" tail.

`path_heuristic` (Python only) catches classes in files named like
`base.py`/`interface.py`/`protocol.py`/etc. that have abstract-looking
methods but no `ABC`/`Protocol` base — a heuristic net for contracts that
don't use the formal markers.

## Analysis Evidence

A file that parses only with error recovery still contributes the contracts reveal could
extract, and is named in `recovered_files` and a `parse_recovered` warning. A supported file
that could not be read or analyzed is left out of `coverage.analyzed_files` and named, with its
cause, in the warnings and `meta.errors`. An empty inventory, or a language reveal does not
scan for contracts (listed under `unsupported_language`), is a complete answer.

A directory that cannot be listed makes the answer incomplete: the warning names the directory
and its cause, the contracts that were found are still shown, and `meta.confidence` is left
out because the number of files missed is unknown. When nothing could be analyzed at all, the
answer fails instead: a top-level `error`, and a `meta.errors` entry with no `file` that says
whether the scan or the language census was lost. Every entry's `code` is `analysis`. The text output prints each warning once; over MCP, a partial
answer keeps its rows and warning, and a failed one is a tool error.

Exit codes: 0 when the work completed, 2 for an invalid option or a missing path, 3 when
required analysis or a requested output failed or is incomplete (a recovered parse, an
unreadable file or directory), with the surviving contracts and warnings still printed.
Contracts has no findings gate: `--fail-on none` is accepted and is the default, and it
never hides a failure. `--fail-on` is not accepted with `--stdin`.

`--output json=PATH` writes the complete result alongside text or JSON stdout. The file
matches the JSON document; a failed write exits 3 and still prints the answer. Text
implementer caps never shrink the JSON arrays.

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
- `meta.confidence` is a fixed `0.7`, left out when a directory could not be read: treat
  results as an inventory to review, not a compliance-grade contract registry.

## See Also

- `reveal help://schemas/contracts` - JSON schema
- `reveal ast <path>` - full structure for any contract's implementers
- `reveal calls <dir>/ --callers <method>` - who calls into a specific implementation
