"""Calls inside property accessors, each with its property as the caller (BACK-3142).

C#, Kotlin, Swift and PHP write code in a property that no listed function holds, so a call there had no caller. As
with a JS/TS class field (BACK-2230), the property is the scope: one caller per property, however many of its
accessors call. JS, TS and Dart accessors are listed functions already.
"""

from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from ...core import get_tree, node_children
from ...core.nav_calls import range_calls
from ...core.node_taxonomy import DEF_NODES

# The node that holds an accessor's code, per language family.
_ACCESSORS = {
    'csharp': frozenset({'accessor_declaration', 'arrow_expression_clause', 'destructor_declaration'}),
    'kotlin': frozenset({'getter', 'setter'}),
    'swift': frozenset({'computed_property', 'willset_didset_block', 'deinit_declaration'}),
    'php': frozenset({'property_hook'}),
}
# The declaration an accessor belongs to, and what one without a name of its own is called.
_OWNERS = {
    'property_declaration': '', 'event_declaration': '', 'indexer_declaration': 'this[]', 'destructor_declaration': '~',
    'subscript_declaration': 'subscript', 'deinit_declaration': 'deinit', 'protocol_property_declaration': '',
}
_NAME_KINDS = frozenset({'identifier', 'simple_identifier', 'name'})


def has_accessor_scopes(language: Optional[str]) -> bool:
    return language in _ACCESSORS


def _owner(node: Any) -> Optional[Any]:
    """The property an accessor belongs to. Kotlin's grammar can leave get()/set() beside it, on the lines below."""
    if node.type in _OWNERS:
        return node
    parent = node.parent
    if node.type in ('getter', 'setter') and parent is not None and parent.type != 'property_declaration':
        before = [n for n in node_children(parent) if n.type == 'property_declaration' and n.end_byte <= node.start_byte]
        return before[-1] if before else None
    while parent is not None and parent.type not in _OWNERS:
        if parent.type in DEF_NODES:  # `int M() => f();`: the arrow is a listed method's body
            return None
        parent = parent.parent
    return parent


def _in_function(node: Any) -> bool:
    """Whether a function holds the property (a local one, or an object expression's): its walk reports these calls."""
    parent = node.parent
    while parent is not None:
        if parent.type in DEF_NODES:
            return True
        parent = parent.parent
    return False


def _name(owner: Any, text: Callable[[Any], str]) -> str:
    fixed = _OWNERS[owner.type]
    if fixed and fixed != '~':
        return fixed
    named = owner.child_by_field_name('name')
    stack = [named] if named is not None else [
        c for c in node_children(owner)
        if c.type in _NAME_KINDS or c.type in ('variable_declaration', 'pattern', 'property_element', 'variable_name')]
    while stack:
        node = stack.pop(0)
        if node.type in _NAME_KINDS:
            return fixed + text(node)
        stack = list(node_children(node)) + stack
    return '<property>'


def accessor_call_sites(language: str, analyzer: Any, text: Callable[[Any], str]) -> List[Dict[str, Any]]:
    """One record per property whose accessors call something: its name, its line and the call sites."""
    tree = getattr(analyzer, 'tree', None) or get_tree(language, analyzer.content, filename=str(Path(str(analyzer.path))))
    found: Dict[int, Dict[str, Any]] = {}
    stack = [tree.root_node]
    while stack:
        node = stack.pop()
        if node.type not in _ACCESSORS[language]:
            stack.extend(reversed(node_children(node)))
            continue
        owner = _owner(node)
        if owner is None or _in_function(owner):
            stack.extend(reversed(node_children(node)))
            continue
        sites = range_calls(node, node.start_point.row + 1, node.end_point.row + 1, text)
        if sites:
            record = found.setdefault(owner.start_byte, {'name': _name(owner, text), 'line': owner.start_point.row + 1,
                                                         'sites': [], 'callable': False})
            record['sites'].extend(sites)
    return list(found.values())
