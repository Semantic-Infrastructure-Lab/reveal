"""JSX component references: the relationships a call expression does not record.

A component used as ``<Button/>`` or passed as a value is not a call, so the callers
index takes these from here as ``jsx_reference`` relationships, each owned by the
definition whose body holds the use.
"""

import re
from typing import Any, Dict, List

from ...core import iter_tree


def _is_name_leaf(kind: str) -> bool:
    return (kind.endswith('identifier') and kind != 'type_identifier') or kind in ('name', 'constant')


def _same_node(a, b) -> bool:
    return (a is not None and b is not None
            and a.start_byte == b.start_byte
            and a.end_byte == b.end_byte)


# Declarations of a variable, parameter or field (a name being bound, not used):
# the identifier sits in one of these parents' name/declarator/pattern/left field.
_BINDING_PARENT = re.compile(
    r'variable|parameter|param|field_declaration|field_definition|property_declaration'
    r'|property_signature|let_declaration|short_var_declaration|var_spec|const_spec'
    r'|init_declarator|catch_clause|for_in|assignment')
_BINDING_FIELDS = ('name', 'declarator', 'pattern', 'left')
_FUNCTION_VALUE = re.compile(r'function|lambda|closure|arrow')
_MEMBER_BINDING = re.compile(r'parameter|param|field|property')


def _binding_kind(node):
    """How the node binds its name: 'function' for a variable bound to a
    function literal (`const f = () => {}`), 'member' for a parameter, field or
    property, 'variable' for any other variable, None when it is a use."""
    parent = node.parent
    if parent is None:
        return None
    parent_kind = parent.type
    if parent_kind.endswith('_pattern') and parent_kind != 'type_pattern':
        return 'variable'
    if not _BINDING_PARENT.search(parent_kind):
        return None
    if not any(_same_node(parent.child_by_field_name(f), node) for f in _BINDING_FIELDS):
        return None
    if _MEMBER_BINDING.search(parent_kind):
        return 'member'
    value = parent.child_by_field_name('value')
    return 'function' if value is not None and _FUNCTION_VALUE.search(value.type) else 'variable'


def _smallest_containing(elements: List[Dict[str, Any]], line: int):
    """The innermost function/method element whose line range holds *line* (what a call
    site in an unnamed callback is credited to: ``it(...)``, ``beforeEach``, ...)."""
    matches = [e for e in elements
               if e.get('category') in ('functions', 'methods')
               and e['line'] <= line < e['line'] + max(e['line_count'], 1)]
    return min(matches, key=lambda e: e['line_count']) if matches else None


_COMPONENT_WRAPPER = re.compile(r'(?:React\.)?(?:memo|forwardRef)')


def _is_binding_name(analyzer, function_node) -> bool:
    """Whether a function value takes the name of the variable it is assigned to.

    BACK-1832: `const keys = list.map((k) => <Key/>)` outlines `keys` as a function, but a
    callback to an ordinary call computes a value and owns nothing, so its JSX belongs to
    the scope above. Only the component wrappers (memo, forwardRef) pass their function's name on.
    """
    arguments = function_node.parent
    if arguments is None or arguments.type != 'arguments':
        return True
    call = arguments.parent
    callee = call.child_by_field_name('function') if call is not None else None
    return callee is not None and bool(_COMPONENT_WRAPPER.fullmatch(analyzer._get_node_text(callee)))


def _jsx_owner(analyzer, node, by_name, value_names, elements):
    """(owner element or None, line of the innermost deferred scope or None) for one JSX use."""
    from ...core.nav_calls import is_deferred_scope
    parent = node.parent
    deferred_line = None
    while parent is not None:
        kind = parent.type
        if kind in ('class_declaration', 'class', 'abstract_class_declaration'):
            # Class field initializers retain their source owner; they are not module callers.
            return {'name': analyzer._get_node_name(parent) or '<class>',
                    'line': parent.start_point.row + 1}, deferred_line
        if is_deferred_scope(parent):
            name = value_names.get((parent.start_byte, parent.end_byte)) \
                if _is_binding_name(analyzer, parent) else None
            name = name or analyzer._get_node_name(parent)
            line = parent.start_point.row + 1
            deferred_line = deferred_line or line
            matches = [e for e in by_name.get(name, []) if e['line'] <= line < e['line'] + max(e['line_count'], 1)]
            if matches:
                return min(matches, key=lambda e: e['line_count']), deferred_line
        parent = parent.parent
    if deferred_line:
        # BACK-1829: an unnamed callback (test blocks, hooks) has no name to match, so use the
        # rule call sites use: the smallest containing element by line range.
        return _smallest_containing(elements, node.start_point.row + 1), deferred_line
    return None, deferred_line


def _owner_tables(analyzer, elements):
    """(elements by name, function-value names by byte span): what `_jsx_owner` resolves against."""
    by_name: Dict[str, List[Dict[str, Any]]] = {}
    for element in elements:
        if element.get('category') in ('functions', 'methods'):
            by_name.setdefault(element['name'], []).append(element)
    values = analyzer._iter_function_values() if hasattr(analyzer, '_iter_function_values') else ()
    value_names = {(node.start_byte, node.end_byte): name for name, node in values}
    return by_name, value_names


def _owner_fields(owner, deferred_line):
    return {'owner': owner['name'] if owner else '<anonymous>' if deferred_line else '<module>',
            'owner_line': owner['line'] if owner else deferred_line or 1}


def jsx_component_references(analyzer, elements):
    """Typed component uses attributed through the analyzer's existing function owners."""
    from ...core.nav_calls import jsx_reference_hit
    tree = analyzer.tree
    if tree is None:
        return []
    by_name, value_names = _owner_tables(analyzer, elements)
    references = []
    for node in iter_tree(tree.root_node):
        reference = jsx_reference_hit(node, analyzer._get_node_text)
        if reference is None:
            continue
        owner, deferred_line = _jsx_owner(analyzer, node, by_name, value_names, elements)
        references.append({**reference, **_owner_fields(owner, deferred_line)})
    return references


