"""Addressing a definition as the file's outline lists it: the outline's items, the definition
nodes behind them, and the lookup of a printed name (BACK-1400, BACK-3072)."""

import sys
from typing import Any, Dict, Optional, Tuple

from ..core.definition_names import element_label
from ..element_resolve import Resolution
from ..treesitter import ALL_ELEMENT_NODE_TYPES


def _node_key(node) -> Tuple[str, int, int]:
    """A node's identity across accesses (the binding builds a new object per access, BACK-1880)."""
    return (node.type, node.start_byte, node.end_byte)


def _element_nodes(analyzer):
    """Indexed extraction candidates, excluding references and unnamed wrappers, then the
    functions bound to a name (`const f = () => ...`, Lua `local f = function`), which no named
    kind lists, so a line or ordinal finds them as it finds a declaration (BACK-2841)."""
    seen = set()
    for node_type in ALL_ELEMENT_NODE_TYPES:
        for node in analyzer._find_definitions(node_type):
            # An unnamed node is not an element a line can name: a function expression, or a kind
            # that also wraps non-functions (Zig imports/variables). A line inside one reads its
            # enclosing named unit; a function bound to a name comes below. A PHP anonymous class is
            # the exception: it is anonymous by kind and reads as element@N (BACK-1945).
            if node_type != 'anonymous_class' and not analyzer._get_node_name(node):
                continue
            seen.add(_node_key(node))
            yield node
    for _name, node in getattr(analyzer, '_function_value_nodes', list)():
        if _node_key(node) not in seen:
            seen.add(_node_key(node))
            yield node


def _bound_names(analyzer) -> Dict[Tuple[str, int, int], str]:
    """The name each function value is bound to, by node key."""
    return {_node_key(value): bound for bound, value in getattr(analyzer, '_function_value_nodes', list)()}


def _element_name(analyzer, node, bound_names: Optional[Dict[Tuple[str, int, int], str]] = None) -> Optional[str]:
    """An element node's name: its own, or for a function value the name it is bound to.
    Pass `bound_names` (`_bound_names`) when naming many nodes of one file."""
    name = analyzer._get_node_name(node)
    if name:
        return str(name)
    return (bound_names if bound_names is not None else _bound_names(analyzer)).get(_node_key(node))


def listed_item_line(item) -> Optional[int]:
    """The first line of an outline item, or None when it has no location.

    An item without a positive line (JSONL's record-count summary at line 0,
    a properties file's '(no section)') is outline metadata, not an
    addressable span -- neither advertised as extractable nor extracted.
    """
    line = item.get('line', item.get('line_start'))
    return line if isinstance(line, int) and line > 0 else None


def _listed_matches(analyzer, element: str) -> list:
    """``(category, item)`` of every outline item listed as *element*, by its own name or by the
    ``Owner.name`` label ``ast`` prints (BACK-3072), in line order."""
    structure = _get_analyzer_structure(analyzer) or {}
    matches = [
        (category, item)
        for category, items in structure.items()
        if category != 'imports' and isinstance(items, list)
        for item in items
        if isinstance(item, dict) and listed_item_line(item)
        and element in (item.get('name'), element_label(item))
    ]
    return sorted(matches, key=lambda m: listed_item_line(m[1]) or 0)


def _listed_candidates(matches: list, selected) -> list:
    candidates = []
    for _, item in matches:
        start = item.get('line', item.get('line_start', 1))
        end = item.get('line_end', start)
        candidates.append({
            'name': element_label(item), 'line_start': start, 'line_end': end,
            'address': f':{start}-{end}', 'selected': item is selected,
        })
    return candidates


def resolve_listed_label(analyzer, element: str) -> Optional[Resolution]:
    """The definition nodes the outline lists as *element*, for the element views."""
    nodes = [node for _, item in _listed_matches(analyzer, element)
             for node in [_node_for_item(analyzer, item, listed_item_line(item))] if node is not None]
    return Resolution(nodes[0], nodes) if nodes else None


def _get_analyzer_structure(analyzer):
    """Get structure from analyzer, return None on failure."""
    try:
        structure = analyzer.get_structure()
        return structure if structure else None
    except Exception as e:  # boundary-ok: broad-except -- an analyzer is arbitrary per-language code; the failure is printed as a warning on stderr
        print(f"Warning: could not get structure for {getattr(analyzer, 'path', '<unknown>')}: {e}",
              file=sys.stderr)
        return None


def _names_match(element_name: Optional[str], outline_name: str) -> bool:
    """The outline lists `M.run`'s value as `run`; the binding name may carry its owner."""
    if not element_name:
        return False
    return element_name == outline_name or element_name.endswith('.' + outline_name)


def _node_for_item(analyzer, item, line_start):
    name = item.get('name')
    bound_names = _bound_names(analyzer)
    for node in _element_nodes(analyzer):
        if analyzer.element_span(node)['decl_line'] == line_start and (
                not name or _names_match(_element_name(analyzer, node, bound_names), name)):
            return node
    return None


def should_skip_category(category: str, items: Any) -> bool:
    """Whether an outline leaves *category* out: it is empty, or holds facts about the file that the view prints in its own way."""
    # HTML: type, document, head, body, stats, template
    # CSV: columns (use schema instead), column_count, row_count, delimiter
    return not items or category in ('type', 'document', 'head', 'body', 'stats', 'template',
                                     'columns', 'column_count', 'row_count', 'delimiter')
