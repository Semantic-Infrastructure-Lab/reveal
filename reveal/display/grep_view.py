"""``reveal FILE --format grep``: the file view's rows, each ``path:line:text``, and nothing else on stdout (BACK-2281, BACK-3554).

What text says around its rows goes to stderr, where ``display.structure`` prints the notices it has for every view. Here are
the rows, and a word for what has none.
"""
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from reveal.utils.grep_rows import grep_row
from reveal.utils.path_utils import shown_path

from .formatting import (
    _format_code_blocks,
    _format_html_elements,
    _format_links,
    _format_markdown_headings,
    _format_related,
    _format_standard_items,
)
from .outline_items import should_skip_category

_ROWS: Dict[str, Callable[[List[Dict[str, Any]], Path], None]] = {
    'links': lambda items, path: _format_links(items, path, 'grep'),
    'code_blocks': lambda items, path: _format_code_blocks(items, path, 'grep'),
    'related': lambda items, path: _format_related(items, path, 'grep'),
    'scripts': lambda items, path: _format_html_elements(items, path, 'grep', 'scripts'),
    'styles': lambda items, path: _format_html_elements(items, path, 'grep', 'styles'),
    'semantic': lambda items, path: _format_html_elements(items, path, 'grep', 'semantic'),
}


def _with_inner_rows(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Each row, followed by the rows of its ``children``."""
    return [row for item in items for row in (item, *_with_inner_rows(item.get('children') or []))]


def print_structure_rows(structure: Dict[str, Any], path: Path, heading_depth: Optional[int] = None) -> None:
    """The rows of each list of *structure* (``FileAnalyzer.located_structure``). A table of keys and values has no line, so
    it has no row."""
    _say_what_has_no_row(structure, path)
    for category, items in structure.items():
        if should_skip_category(category, items) or not isinstance(items, list):
            continue
        if category == 'headings':
            _format_markdown_headings(items, path, 'grep', depth_override=heading_depth)
        elif category in _ROWS:
            _ROWS[category](items, path)
        else:
            _format_standard_items(_with_inner_rows(items), path, 'grep')


def _say_what_has_no_row(structure: Dict[str, Any], path: Path) -> None:
    """On stderr: what the view says that is at no line, where a reader could take its absence for an empty file."""
    if isinstance(structure.get('message'), str):
        print(structure['message'], file=sys.stderr)
    if structure.get('type') == 'html' and isinstance(structure.get('document', structure.get('metadata')), dict):
        print(f"Note: what this view says of {shown_path(path)} is at no line, so --format grep prints no row for it; --links, "
              "--semantic all, --scripts all and --styles all print rows.", file=sys.stderr)


def print_typed_rows(typed: Any, path: Path, category: Optional[str], matches: Callable[[Any, str], bool],
                     warning: Optional[Dict[str, Any]]) -> None:
    """``--typed``: a row for each element, or each of *category* (``--filter``, which *matches* reads), one that holds others before them."""
    def rows(elements: List[Any]) -> int:
        printed = 0
        for element in elements:
            if element.category == 'summary' and not element.line:  # the count of a .jsonl's records: a heading over the rows
                continue
            if not category or matches(element, category.lower()):
                print(grep_row(shown_path(path), element.line, element.path))
                printed += 1
            printed += rows(element.children)
        return printed

    if not rows(typed.roots):
        print(f"No elements matching filter '{category}'" if category and typed.elements else 'No structure available', file=sys.stderr)
    if warning:
        print(f"⚠ {warning['code']}: {warning['message']}", file=sys.stderr)
