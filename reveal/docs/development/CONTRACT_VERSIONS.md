---
title: "Output Contract Version Policy"
type: reference
help_topic: contract-versions
help_description: "Output contract version policy for adapter authors"
help_category: dev_guides
beth_topics:
  - reveal
  - contract-version
  - adapter-authoring
  - output-contract
---

# Output Contract Version Policy

Reveal adapters return results conforming to the **Output Contract** — a stable
shape (`contract_version`, `type`, `source`, `source_type`, plus adapter-specific
data) that AI agents and downstream tools can rely on.

This document explains what each version means, which one an adapter passes, and how
to add fields without breaking consumers.

---

## Versions in use

| Version | Meaning | Fields |
|---------|---------|--------|
| `'1.1'` | The current contract, `CONTRACT_VERSION`. Reveal's own nouns answer it. | `contract_version`, `type`, `source`, `source_type`, `meta` with a `warnings` and an `errors` list, plus data. |
| `'1.0'` | The first contract. `ResultBuilder.create()` builds it only for a caller that names it and gives no trust metadata. | `contract_version`, `type`, `source`, `source_type`, plus data. `meta` is not promised. |

`ResultBuilder.create()` and `create_error()` build the current contract unless told otherwise. Do not
name `'1.0'`: a script that reads `.meta.warnings[]` must work on every answer.

**An adapter outside reveal that names no version** answered `'1.0'` with no `meta` up to reveal 0.136. It now
answers the current contract, with `meta.warnings` and `meta.errors`, and a `meta=` it passes gains the lists it
lacks. One that names a version, or writes the envelope itself, answers what it did. An element answer
(`get_element`) that is a plain dict with no `contract_version` gets the whole envelope from the router, `meta` included.

---

## What the builder fills in

`ResultBuilder.create()` always writes `meta` with both lists, empty when nothing was given.
`parse_mode` and `confidence` are in it only when the adapter passes them.

---

## Adding a new field

Adding **new optional fields** to either version is backwards-compatible —
existing consumers ignore unknown keys.

Adding **required fields**, renaming, or removing fields is a breaking change
and requires:
1. A version bump (`'1.1'` → `'1.2'`).
2. Updates to `_CONTRACT_FIELDS` in `reveal/utils/results.py`.
3. A migration window where adapters return both old and new shapes.

A **version bump is also required** if the *meaning* of a field changes
(e.g. `source` going from absolute to relative path).

`contract_version` versions the envelope (`contract_version`, `type`, `source`,
`source_type`, `meta`) for every adapter at once. Two kinds of change do not bump it:

- **A conformance fix.** An adapter whose field broke the envelope's own definition is
  corrected to match it. The contract's meaning is unchanged; the adapter had been
  violating it. Example: an element diff answered `"type": "modified"`, a verdict in the
  field that names the result type; it now answers `"type": "diff_element"` with the
  verdict in `change` (BACK-1637). Bumping would tell every consumer of every adapter
  that the envelope changed when it did not.
- **An adapter's own payload.** Fields beside the envelope (`change`, `results`, `hits`)
  are described by that adapter's schema (`reveal 'help://schemas/<adapter>'`), not by
  `contract_version`.

Both still change what a script sees. Record them under **Changed** in CHANGELOG.md with
the old shape, the new one and what a script should read instead, and update the
adapter's schema in the same commit.

---

## `meta` field reference

With `contract_version='1.1'`:

```python
{
    'contract_version': '1.1',
    'type': 'ast_query',
    'source': 'src/',
    'source_type': 'directory',
    'meta': {
        'parse_mode': 'tree_sitter_full',  # see values below
        'confidence': 0.95,                 # 0.0–1.0
        'warnings': [],                     # list of {code, message, file}
        'errors': [],                       # list of {code, message, file, fallback}
    },
    # adapter-specific data fields below...
}
```

### `parse_mode` values

| Value | Meaning |
|-------|---------|
| `tree_sitter_full` | Complete tree-sitter parse, no errors. |
| `tree_sitter_partial` | Tree-sitter parsed but some nodes are `ERROR` nodes. |
| `fallback` | Tree-sitter failed; used regex/heuristic fallback. |
| `regex` | Pure regex extraction (no AST). |
| `heuristic` | Pattern-based, no formal parse. |

### `confidence` bands

| Score | Meaning |
|-------|---------|
| `1.0` | Perfect parse, no uncertainty. |
| `0.95–0.99` | High confidence (typical for tree-sitter on valid code). |
| `0.80–0.94` | Good confidence (some heuristic decisions, e.g. call graph). |
| `0.50–0.79` | Partial results (parse errors, fallback used). |
| `< 0.50` | Low confidence — agent should treat result skeptically. |

### Adapter-owned `meta` keys

`metrics://` (formerly `stats://` and `hotspots`) adds `meta.issue_count`: the counting rule
(`file-local rules only`), the field it fills (`local_check_issues`), the rule count, a
stable `rule_set_id`, the rule codes, and `undeclared` (plugin rules left out for declaring
no scope). It is an optional key, so it needs no `contract_version` change (BACK-1884).

### `warnings` and `errors`

Both are lists of dicts:
- `warnings`: non-fatal issues. Format: `{'type': 'encoding_uncertain', 'code': 'W001', 'message': '...', 'file': '...'}` (`type` names the kind and is required; `code` is an optional catalog id)
- `errors`: fatal failures where a fallback was used. Format includes a `fallback` key.

---

## Adapter implementation pattern

```python
from reveal.reveal_types import CONTRACT_VERSION
from reveal.utils.results import ResultBuilder

return ResultBuilder.create(
    result_type='calls_callers',
    source=self.path,
    contract_version=CONTRACT_VERSION,
    parse_mode='tree_sitter_full',
    confidence=0.85,  # call graph misses dynamic dispatch
    data={'callees': [...]},
)
```

Import `CONTRACT_VERSION` from `reveal.reveal_types` rather than hardcoding
`'1.1'` — it's the single source of truth for the current contract version
(BACK-910).

For approximate analysis (call graphs, type narrowing, side-effect classification),
set `confidence` honestly — agents use this to decide whether to act on the result
or ask the user to verify.
