"""Which TypeScript imports name only types, so the compiler drops them and nothing is loaded (BACK-3078, BACK-3095)."""

import re

from ...core import node_children as _children

_TYPE_CONTEXT_KINDS = frozenset({
    'type_query', 'type_annotation', 'type_alias_declaration', 'interface_declaration', 'type_arguments',
})


def in_type_position(node) -> bool:
    """True when an ``import()`` call is part of a written type, not an expression that runs."""
    while node is not None:
        if node.type in _TYPE_CONTEXT_KINDS:
            return True
        node = node.parent
    return False


# The parser reads `export type * from` with the keyword blanked (core/ts_import_type_args.py), so the
# node has none; its text is the file's own.
_TYPE_STAR_EXPORT = re.compile(r'export\s+type\s*\*')


def _has_type_keyword(node) -> bool:
    """True when ``type`` stands before the names of an import, an export or one of their specifiers
    (a name spelled ``type`` is an identifier)."""
    return any(child.type == 'type' for child in _children(node))


def names_only_types(node, clause_kind: str) -> bool:
    """True for an import or re-export the compiler drops: ``import type ...``, ``export type ...``, or a
    clause of nothing but ``type`` specifiers. ``import {} from`` still loads the file."""
    if _has_type_keyword(node):
        return True
    clause = next((child for child in _children(node) if child.type == clause_kind), None)
    if clause is None:
        return False
    if clause_kind == 'import_clause':
        named = [child for child in _children(clause) if child.is_named]
        if len(named) != 1 or named[0].type != 'named_imports':
            return False
        clause = named[0]
    specifiers = [child for child in _children(clause) if child.type in ('import_specifier', 'export_specifier')]
    return bool(specifiers) and all(_has_type_keyword(spec) for spec in specifiers)


def exports_only_types(node, text: str) -> bool:
    """``names_only_types`` for a re-export; *text* is the statement as the file spells it."""
    return names_only_types(node, 'export_clause') or _TYPE_STAR_EXPORT.match(text) is not None
