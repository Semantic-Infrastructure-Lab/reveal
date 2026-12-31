"""What an element address names: a name, ``Class.method``, a line or an ordinal.

The element read and the element views share it, so one address is one definition in both (BACK-3138, BACK-3147).
"""

import re
from typing import Any, Dict, List, Optional, Tuple

from ..errors import NavRequestValidationError
from .outline_items import _element_nodes, _get_analyzer_structure, _node_for_item

# Dominant category priority by file type
_DOMINANT_CATEGORY_PRIORITY = [
    'functions', 'classes', 'structs',  # Code
    'headings', 'sections',              # Markdown
    'queries', 'mutations', 'types',     # GraphQL
    'messages', 'services',              # Protobuf
    'resources', 'variables',            # Terraform
    'keys', 'tables',                    # Config
    'cells',                             # Jupyter
    'records',                           # JSONL (not its one-row summary)
    'schema',                            # CSV columns
]

# Map element type names to category names
_TYPE_TO_CATEGORY = {
    'function': 'functions',
    'class': 'classes',
    'struct': 'structs',
    'section': 'headings',
    'heading': 'headings',
    'query': 'queries',
    'mutation': 'mutations',
    'type': 'types',
    'interface': 'interfaces',
    'enum': 'enums',
    'message': 'messages',
    'service': 'services',
    'rpc': 'rpcs',
    'resource': 'resources',
    'variable': 'variables',
    'output': 'outputs',
    'module': 'modules',
    'import': 'imports',
    'test': 'tests',
    'union': 'unions',
    'cell': 'cells',
    'key': 'keys',
    'table': 'tables',
    'server': 'servers',
    'location': 'locations',
    'upstream': 'upstreams',
}


_HIERARCHICAL_PATH = (
    r'^[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*'
    r'\.(?:#?[A-Za-z_]\w*[?!]?|~[A-Za-z_]\w*|operator(?:\(\)|\[\]|[^\w\s.()\[\]]+))$'
)


def _parse_element_syntax(element: str):
    """Parse element syntax to determine extraction type.

    Args:
        element: Element string to parse

    Raises:
        NavRequestValidationError: a ``:LINE`` address with a line 0; lines are numbered from 1 (BACK-3408)

    Returns:
        Dict with 'type' and parsed values:
        - ordinal: {'type': 'ordinal', 'ordinal': int, 'element_type': str or None}
        - line: {'type': 'line', 'start_line': int, 'end_line': int or None}
        - hierarchical: {'type': 'hierarchical'}
        - name: {'type': 'name'} (default)
    """
    # Check for @N ordinal extraction syntax (e.g., "@3" or "function:3")
    ordinal_match = re.match(r'^@(\d+)$', element)
    typed_ordinal_match = re.match(r'^(\w+):(\d+)$', element)
    if ordinal_match or typed_ordinal_match:
        if ordinal_match:
            return {
                'type': 'ordinal',
                'ordinal': int(ordinal_match.group(1)),
                'element_type': None
            }
        else:
            assert typed_ordinal_match is not None
            return {
                'type': 'ordinal',
                'ordinal': int(typed_ordinal_match.group(2)),
                'element_type': typed_ordinal_match.group(1)
            }

    # Check for :LINE extraction syntax (e.g., ":73" or ":73-91")
    line_match = re.match(r'^:(\d+)(?:-(\d+))?$', element)
    if line_match:
        if 0 in (int(line) for line in line_match.groups() if line):
            raise NavRequestValidationError(f'{element} names no line: lines are numbered from 1. Give :N or :START-END.')
        return {
            'type': 'line',
            'start_line': int(line_match.group(1)),
            'end_line': int(line_match.group(2)) if line_match.group(2) else None
        }

    # Check for bare integer (treat as line reference — editor/grep convention). A bare 0 is a name (`## 0`).
    if re.match(r'^0*[1-9]\d*$', element):
        return {
            'type': 'line',
            'start_line': int(element),
            'end_line': None
        }

    # Check for hierarchical extraction (Class.method, Outer.Inner.method)
    # Require identifier(.identifier)+: every part a bare identifier (no spaces),
    # not version strings like [0.50.0] or v1.2.3, and not headings like "rr.php sentinel locking".
    # The last part may also be a C++ destructor or operator (`Vec.~Vec`,
    # `Vec.operator+`, `Vec.operator()`; no overloadable operator contains '.'),
    # a JS/TS private member (`Svc.#normalize`) or a Ruby/Elixir predicate or bang
    # method (`User.valid?`, `Repo.insert!`).
    if '.' in element and re.match(_HIERARCHICAL_PATH, element):
        return {'type': 'hierarchical'}

    # Default: name-based extraction
    return {'type': 'name'}


def _definition_at_line(analyzer, target_line: int):
    """The node of the smallest definition whose lines hold *target_line*, or None.

    The element's own span (decorators, Dart bodies) decides, not the bare node's, so a decorator line finds its
    definition (BACK-1597)."""
    holding: List[Tuple[int, int, Any]] = []
    for node in _element_nodes(analyzer):
        span = analyzer.element_span(node)
        if span['line_start'] <= target_line <= span['line_end']:
            holding.append((span['line_end'] - span['line_start'], len(holding), node))
    return min(holding, key=lambda found: found[:2])[2] if holding else None


def addressed_definition(analyzer, element: str) -> Any:
    """The node a line (``:N``) or ordinal (``@N``, ``function:2``) address names in a tree-sitter file, or None.

    The element read and the element views both ask here, so one address is one definition (BACK-3138, BACK-3147)."""
    syntax = _parse_element_syntax(element)
    if syntax['type'] == 'line' and syntax['end_line'] is None:
        return _definition_at_line(analyzer, syntax['start_line'])
    if syntax['type'] != 'ordinal':
        return None
    found = _ordinal_item(analyzer, syntax['ordinal'], syntax['element_type'])
    return _node_for_item(analyzer, found[0], found[0].get('line', found[0].get('line_start', 1))) if found else None


def _ordinal_item(analyzer, ordinal: int, element_type: Optional[str]) -> Optional[Tuple[Dict[str, Any], str]]:
    """(structure item, category) at a 1-based position, or None."""
    if ordinal < 1:
        return None

    # Get structure from analyzer
    structure = _get_analyzer_structure(analyzer)
    if not structure:
        return None

    # Determine target category
    category = _determine_target_category(structure, element_type)
    if not category:
        return None

    # Get and validate items
    items = _get_category_items(structure, category)
    if not items or ordinal > len(items):
        return None

    return items[ordinal - 1], category


def _determine_target_category(structure, element_type: Optional[str] = None):
    """Determine which category to extract from.

    Args:
        structure: File structure dict
        element_type: Optional explicit type (e.g., "function")

    Returns:
        Category name or None
    """
    if element_type:
        # User specified type explicitly
        category = _TYPE_TO_CATEGORY.get(element_type)
        if not category:
            # Try using element_type directly as category
            category = element_type if element_type in structure else None
        return category if (category and category in structure) else None

    # Find dominant category (first non-empty category in priority order)
    for cat in _DOMINANT_CATEGORY_PRIORITY:
        if cat in structure and structure[cat]:
            return cat

    # Fallback: use any category with items, skipping ones that aren't a
    # list of dicts (e.g. CSV's 'columns' is a bare list of strings) — those
    # have no ordinal-extractable shape and would crash downstream.
    for cat in structure:
        items = structure[cat]
        if isinstance(items, list) and items and isinstance(items[0], dict):
            return cat

    return None


def _get_category_items(structure, category: str):
    """Get and sort items from category.

    Args:
        structure: File structure dict
        category: Category name

    Returns:
        Sorted list of items or None
    """
    items = structure.get(category, [])
    if not items or not isinstance(items, list):
        return None

    # Skip non-dict entries (e.g. CSV's 'columns' is a bare list of strings) —
    # they have no 'line'/'line_start' to sort by and no ordinal-extractable shape.
    items = [item for item in items if isinstance(item, dict)]
    # A line-0 entry is a synthetic summary (JSONL's "📊 Summary: N records"),
    # not an element: counting it made @4 return record #3 (BACK-1511).
    items = [item for item in items if item.get('line', item.get('line_start', 1)) != 0]
    if not items:
        return None

    # Sort by line number to ensure consistent ordering
    return sorted(items, key=lambda x: x.get('line', x.get('line_start', 0)))
