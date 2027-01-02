"""Structure display for file analysis results."""

import sys
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, cast

from reveal.base import FileAnalyzer
from reveal.defaults import DisplayDefaults
from reveal.utils import get_file_type_from_analyzer, print_breadcrumbs
from reveal.utils.json_utils import print_json_result
from reveal.utils.formatting import lines_label
from reveal.utils.grep_rows import grep_row
from reveal.utils.path_utils import is_minified_content, is_minified_filename, shown_path, to_posix
from reveal.utils.results import note_truncation, outcome_of, truncations_of

from .coverage import format_coverage_warning, is_empty_code_outline, outline_coverage
from .element import parse_recovered
from .outline_envelope import analyzer_block, outline_meta, split_envelope
from .outline_items import listed_item_line, should_skip_category
from .grep_view import print_structure_rows, print_typed_rows
from .metadata import _print_file_header
from .office_rows import with_row_labels
from .outline import build_hierarchy, build_heading_hierarchy, render_outline
from .formatting import (
    _format_frontmatter,
    _format_links,
    _format_code_blocks,
    _format_related,
    _format_html_metadata,
    _format_html_overview,
    _format_html_elements,
    _format_standard_items,
    _format_csv_schema,
    _format_csv_sample_rows,
    _format_xml_children,
    _format_markdown_headings,
    _build_analyzer_kwargs,
    print_result_control_notes,
)


# Map structure categories to extraction element types
# Comprehensive mapping for all analyzers (GraphQL, HCL, Protobuf, etc.)
CATEGORY_TO_ELEMENT_TYPE = {
    # Core code elements
    'functions': 'function',
    'classes': 'class',
    'structs': 'struct',
    'imports': 'import',
    'tests': 'test',
    # Markdown/docs
    'headings': 'section',
    'sections': 'section',
    # Nginx
    'servers': 'server',
    'locations': 'location',
    'upstreams': 'upstream',
    # Config files
    'keys': 'key',
    'tables': 'section',  # TOML tables
    # GraphQL
    'queries': 'query',
    'mutations': 'mutation',
    'types': 'type',
    'interfaces': 'interface',
    'enums': 'enum',
    # Protobuf/gRPC
    'messages': 'message',
    'services': 'service',
    'rpcs': 'rpc',
    # Terraform/HCL
    'resources': 'resource',
    'variables': 'variable',
    'outputs': 'output',
    'modules': 'module',
    # Zig/Rust
    'unions': 'union',
    # Jupyter
    'cells': 'cell',
    # JSONL
    'records': 'record',
}


# Helper functions for typed structure rendering

def _matches_category_filter(el, filter_value: str) -> bool:
    """Check if element matches the category filter.

    Args:
        el: Element to check (PythonElement or base Element)
        filter_value: Filter string (lowercased)

    Returns:
        True if element matches filter
    """
    from reveal.elements import PythonElement

    if isinstance(el, PythonElement):
        # Check display_category (property, staticmethod, method, etc.)
        if el.display_category.lower() == filter_value:
            return True
        # Also check raw category for class, function, import
        if el.category.lower() == filter_value:
            return True
    else:
        if el.category.lower() == filter_value:
            return True
    return False


def _filter_element_tree(elements, filter_value: str):
    """Recursively filter elements and their children.

    Args:
        elements: List of elements to filter
        filter_value: Filter string (lowercased)

    Returns:
        Filtered list of elements
    """
    result = []
    for el in elements:
        if _matches_category_filter(el, filter_value):
            result.append(el)
        else:
            # Check children for matches
            filtered_children = _filter_element_tree(el.children, filter_value)
            if filtered_children:
                # Include this element as container for matching children
                result.append(el)
    return result


def _count_filtered_matches(elements, filter_value: str) -> int:
    """Count total elements matching filter recursively.

    Args:
        elements: List of elements to count
        filter_value: Filter string (lowercased)

    Returns:
        Count of matching elements
    """
    count = 0
    for el in elements:
        if _matches_category_filter(el, filter_value):
            count += 1
        count += _count_filtered_matches(el.children, filter_value)
    return count


def _format_element_parts(el) -> List[str]:
    """Format element display parts (name, signature, type, etc.).

    Args:
        el: Element to format

    Returns:
        List of formatted parts to join
    """
    from reveal.elements import PythonElement

    parts = []

    # For PythonElement, use enhanced display
    if isinstance(el, PythonElement):
        # Decorator prefix (e.g., @property, @classmethod)
        if el.decorator_prefix and el.category == "function":
            parts.append(el.decorator_prefix)

        # Name with optional signature
        if el.compact_signature and el.category == "function":
            parts.append(f"{el.name}{el.compact_signature}")
        else:
            parts.append(el.name)

        # Return type
        if el.return_type:
            parts.append(f"→ {el.return_type}")

        # Category (semantic: method, property, classmethod, etc.)
        parts.append(f"({el.display_category})")
    else:
        # Base element: simple format
        parts.append(el.name)
        parts.append(f"({el.category})")

    # Line range
    if el.line != el.line_end:
        parts.append(f"[{el.line}-{el.line_end}]")
    else:
        parts.append(f"[{el.line}]")

    # Line count for multi-line elements
    line_count = el.line_end - el.line + 1
    if line_count > 10:
        parts.append(f"{line_count} lines")

    # Quality warnings for functions
    if isinstance(el, PythonElement) and el.category == "function":
        depth = getattr(el, "depth", 0)
        if isinstance(depth, int) and depth > 4:
            parts.append(f"⚠ depth:{depth}")

    return parts


def _render_typed_element(el, indent=0):
    """Render a single typed element and its children recursively.

    Args:
        el: Element to render
        indent: Indentation level
    """
    prefix = "  " * indent
    parts = _format_element_parts(el)
    print(f"{prefix}{' '.join(parts)}")

    for child in el.children:
        _render_typed_element(child, indent + 1)


def _print_typed_header(typed, category_filter=None, match_count=None):
    """Print header for typed structure output.

    Args:
        typed: TypedStructure instance
        category_filter: Optional category filter string
        match_count: Optional count of filtered matches
    """
    if category_filter:
        # Filtered view
        if typed.reveal_type:
            print(f"Type: {typed.reveal_type.name}")
        print(f"Filter: {category_filter}")
        print(f"Matches: {match_count}")
        print()
    else:
        # Full view
        if typed.reveal_type:
            print(f"Type: {typed.reveal_type.name}")
        print(f"Elements: {len(typed)} ({typed.stats.get('roots', 0)} roots)")
        print()


def typed_structure_document(analyzer: FileAnalyzer, structure: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
    """The JSON document ``reveal FILE --typed --format json`` prints (the full typed structure with its containment
    tree), before the invocation's warnings are attached. ``meta`` and ``error`` say how the file read as the plain outline's do."""
    from reveal.structure import TypedStructure
    from reveal.capabilities import python_only_file_warning
    from ..utils.results import ResultBuilder
    from ..reveal_types import CONTRACT_VERSION

    file_path = str(analyzer.path)
    typed = TypedStructure.from_analyzer_output(structure, file_path)  # auto-detects type from extension
    warning = python_only_file_warning("typed-elements", Path(file_path))  # BACK-1283
    meta, error = _how_it_read(analyzer, structure, file_path)
    result = {
        "file": to_posix(analyzer.path),
        "stats": typed.stats,
        "tree": typed.to_tree().get("roots", []),
    }
    if warning:
        result["warnings"] = [warning]
        meta['warnings'].append(warning)
    if error:
        result['error'] = error
    return dict(ResultBuilder.create(
        'typed_structure', analyzer.path, data=result,
        source_type='file', contract_version=CONTRACT_VERSION, meta=meta))


def _render_typed_structure_output(
    analyzer: FileAnalyzer,
    structure: Dict[str, List[Dict[str, Any]]],
    output_format: str = "text",
    category_filter: Optional[str] = None,
    config=None,
) -> None:
    """Print the typed view: the elements of *structure* as a containment tree ('text'), its document ('json') or its rows
    ('grep'). *category_filter* (--filter) selects by display_category (property, staticmethod, ...). Text and grep say how
    the file read as the outline does."""
    if output_format == "json":
        print_json_result(typed_structure_document(analyzer, structure))
        return

    from reveal.structure import TypedStructure

    file_path = str(analyzer.path)

    # Convert to TypedStructure (auto-detects type from extension)
    typed = TypedStructure.from_analyzer_output(structure, file_path)

    from reveal.capabilities import python_only_file_warning
    warning = python_only_file_warning("typed-elements", Path(file_path))  # BACK-1283

    # Text output: show hierarchical structure with containment
    is_fallback = getattr(analyzer, "is_fallback", False)
    fallback_lang = cast(Optional[str], getattr(analyzer, "fallback_language", None))
    if output_format == 'grep':
        print_typed_rows(typed, analyzer.path, category_filter, _matches_category_filter, warning)
        with redirect_stdout(sys.stderr):
            _print_coverage_warning(analyzer, structure)
        return
    _print_file_header(Path(file_path), is_fallback, fallback_lang)

    if not typed.elements:
        print("No structure available")
        print(f"  Hint: reveal \"{shown_path(file_path)}\" --grep 'pattern'  |  reveal \"{shown_path(file_path)}\" --show-ast")
        _print_coverage_warning(analyzer, structure)
        return

    # Apply category filter if specified
    if category_filter:
        filter_lower = category_filter.lower()

        # Filter roots using extracted helper
        filtered_roots = _filter_element_tree(typed.roots, filter_lower)
        if not filtered_roots:
            print(f"No elements matching filter '{category_filter}'")
            _print_coverage_warning(analyzer, structure)
            return

        # Count matches using extracted helper
        match_count = _count_filtered_matches(typed.roots, filter_lower)

        # Print header with filter info
        _print_typed_header(typed, category_filter, match_count)
    else:
        filtered_roots = typed.roots
        # Print header without filter
        _print_typed_header(typed)

    # Render tree structure using extracted helper
    for root in filtered_roots:
        _render_typed_element(root)

    _print_coverage_warning(analyzer, structure)
    if warning:
        print()
        print(f"  ⚠ {warning['code']}: {warning['message']}")

    # Navigation hints
    print()
    file_type = get_file_type_from_analyzer(analyzer)
    print_breadcrumbs("typed", file_path, file_type=file_type, config=config)


def _get_element_name(item: Dict[str, Any]) -> Optional[str]:
    """Extract element name from item dict.

    Tries common name fields: name, text, title
    """
    return item.get('name') or item.get('text') or item.get('title')


def _extract_element_names(items: List[Dict[str, Any]]) -> List[str]:
    """Extract all element names from items list.

    Located items only (BACK-1411): a line-less summary item such as JSONL's
    '📊 Summary: N records' was the advertised example, and it failed.
    """
    names = []
    for item in items:
        name = _get_element_name(item)
        if name and listed_item_line(item):
            names.append(name)
    return names


def _build_extraction_examples(extractable: Dict[str, List[str]], file_path: str) -> List[str]:
    """Build example extraction commands for agents.

    Returns:
        List of example commands like: reveal file.py function_name
    """
    examples: List[str] = []
    if not extractable:
        return examples

    # Pick first available element for example
    for etype, names in extractable.items():
        if names:
            name = names[0]
            # Quote names with spaces or special characters
            if ' ' in name or '"' in name or "'" in name:
                name = f'"{name}"'
            examples.append(f"reveal {to_posix(file_path)} {name}")
            break

    return examples


def _build_extractable_meta(structure: Dict[str, List[Dict[str, Any]]], file_path: str) -> Dict[str, Any]:
    """Build meta.extractable info for agent discoverability.

    Maps structure categories to extractable element types and names.
    Agents can use this to know what they can extract from the file.

    Args:
        structure: The file structure dict with categories like 'functions', 'classes', etc.
        file_path: Path to the file (for generating example commands)

    Returns:
        Dict with 'types' (available element types) and 'elements' (extractable by type)
    """
    extractable = {}
    types_available = []

    for category, items in structure.items():
        if not items or not isinstance(items, list):
            continue

        element_type = CATEGORY_TO_ELEMENT_TYPE.get(category)
        if not element_type:
            continue

        # Extract element names
        names = _extract_element_names(items)

        if names:
            if element_type not in types_available:
                types_available.append(element_type)
            extractable[element_type] = names

    # Build example commands for agents
    examples = _build_extraction_examples(extractable, file_path)

    return {
        'types': types_available,
        'elements': extractable,
        'examples': examples,
    }


def _enrich_structure(structure: Dict[str, Any], file_path: Optional[str]) -> Dict[str, Any]:
    """The structure as JSON shows it: each item carries its 'file' (for --stdin), when *file_path* gives it."""
    where = {} if file_path is None else {'file': file_path}
    enriched_structure: Dict[str, Any] = {}
    for category, items in structure.items():
        if category == '_has_errors':  # published as meta.parse_recovered (BACK-1729)
            continue
        if category in ('_imports_failed', '_dropped_function_values'):  # published as a meta warning (BACK-1852, 2229)
            continue
        # Special handling for frontmatter and stats (single dict, not a list)
        if category in ('frontmatter', 'stats'):
            if isinstance(items, dict):
                enriched_structure[category] = {**items, **where}
            else:
                enriched_structure[category] = items
            continue

        # Handle non-list items (scalar values like column_count, row_count, delimiter)
        if not isinstance(items, list):
            enriched_structure[category] = items
            continue

        # Handle list of scalars (like columns in CSV - list of strings)
        if items and not isinstance(items[0], dict):
            enriched_structure[category] = items
            continue

        enriched_structure[category] = [{**item, **where} for item in items]
    return enriched_structure


def _render_json_output(analyzer: FileAnalyzer, structure: Dict[str, List[Dict[str, Any]]]) -> None:
    """Render structure as JSON output (standard format)."""
    print_json_result(structure_document(analyzer, structure))


# What a language's outline never lists, stated beside every outline of that language (BACK-1414).
_DECLARED_ONLY = ("The outline lists definitions only: methods and functions declared without a body (pure-virtual "
                  "`= 0`, header prototypes such as `int size() const;`) are not shown, so a header can declare "
                  "more than it lists. Read the file or use --grep NAME for its API.")
_HEADER_SUFFIXES = ('.h', '.hh', '.hpp', '.hxx', '.h++')  # where the declarations are the API: text says so
_OUTLINE_LIMITS: Dict[str, List[str]] = {'CAnalyzer': [_DECLARED_ONLY], 'CppAnalyzer': [_DECLARED_ONLY]}


def _how_it_read(analyzer: FileAnalyzer, structure: Any, file_path: str) -> Tuple[Dict[str, Any], Any]:
    """``(meta, error)`` of a document of *structure*, the plain one's and ``--typed``'s: what can be extracted, the analyzer's
    warnings and errors, whether the parse recovered, what the outline leaves out; and the failure, None when it read."""
    content, own_meta = split_envelope(structure)
    readable = getattr(type(analyzer), 'READS_BY_NAME', None)  # an office document's other rows have no text to read
    rows = content if readable is None else {category: content[category] for category in readable if category in content}
    # The cuts are among the analyzer's own warnings (note_truncation writes there).
    meta = outline_meta(own_meta, _build_extractable_meta(rows, file_path), _imports_failed_warnings(structure))
    # BACK-979: an empty structure is ambiguous — a genuinely structure-less
    # file looks identical to one where tree-sitter's grammar fetch failed
    # (offline/air-gapped host). Surface the distinction explicitly so
    # scripts/agents consuming JSON don't need to scrape stderr.
    error = None
    parse_error = getattr(analyzer, 'parse_error', None)
    if not structure and parse_error:
        error = {
            'type': 'parse_infrastructure_failure',
            'message': parse_error,
            'hint': 'Tree-sitter grammar fetch/parse failed — see INSTALL.md#network-requirements',
        }
    elif outcome_of(structure) == 'failed':  # the analyzer's own parser failed (BACK-1590)
        error = structure['error']
    if parse_recovered(structure):
        meta['parse_recovered'] = True
    coverage = outline_coverage(structure, analyzer.lines)
    if coverage:
        meta['coverage'] = coverage
    limits = _OUTLINE_LIMITS.get(analyzer.__class__.__name__)
    if limits and structure:
        meta['known_limits'] = list(limits)
    return meta, error


def structure_document(analyzer: FileAnalyzer, structure: Dict[str, List[Dict[str, Any]]],
                       at_path: Optional[str] = None) -> Dict[str, Any]:
    """The JSON document ``reveal FILE --format json`` prints for *structure* (the envelope: ``type``,
    ``contract_version``, ``source``, ``meta``, ``structure``, ``error``, ``relationships``), before the invocation's
    warnings are attached: built, never printed, so the Python API can return the CLI's own document (BACK-2325).
    *at_path* is the file's name when the analyzer read a copy of it, a git blob (BACK-3544): the answer that holds the
    outline names the file once, and a row without ``file`` is how ``diff`` knows a side that is one file."""
    file_path = at_path or to_posix(analyzer.path)
    content, _ = split_envelope(structure)
    result: Dict[str, Any] = {
        'file': file_path,
        'analyzer': analyzer_block(analyzer),
        'structure': _enrich_structure(content, None if at_path else file_path)
    }
    meta, error = _how_it_read(analyzer, structure, file_path)
    if error:
        result['error'] = error
    relationships = analyzer._extract_relationships(structure)
    if relationships:
        result['relationships'] = relationships
    from ..utils.results import ResultBuilder
    from ..reveal_types import CONTRACT_VERSION
    return dict(ResultBuilder.create('file_structure', at_path or analyzer.path, data=result,
                                     source_type='file', contract_version=CONTRACT_VERSION, meta=meta))


_CATEGORY_FORMATTERS = {
    'frontmatter': lambda items, path, fmt: _format_frontmatter(cast(Dict[str, Any], items)),
    'links': lambda items, path, fmt: _format_links(items, path, fmt),
    'code_blocks': lambda items, path, fmt: _format_code_blocks(items, path, fmt),
    'related': lambda items, path, fmt: _format_related(items, path, fmt),
    'metadata': lambda items, path, fmt: _format_html_metadata(cast(Dict[str, Any], items), path, fmt),
    'scripts': lambda items, path, fmt: _format_html_elements(items, path, fmt, 'scripts'),
    'styles': lambda items, path, fmt: _format_html_elements(items, path, fmt, 'styles'),
    'semantic': lambda items, path, fmt: _format_html_elements(items, path, fmt, 'semantic'),
    'schema': lambda items, path, fmt: _format_csv_schema(items),
    'sample_rows': lambda items, path, fmt: _format_csv_sample_rows(items),
    'children': lambda items, path, fmt: _format_xml_children(items),
}


def _render_single_category(category: str, items: Any, path: Path, output_format: str,
                             heading_depth: Optional[int] = None,
                             total: Optional[int] = None) -> None:
    """Render a single category of a text view."""
    # Handle dict-type metadata specially (HTML metadata as dict, not list)
    if category == 'metadata' and isinstance(items, dict):
        print("Metadata:")
        _format_html_metadata(items, path, output_format)
        print()
        return

    # Handle nginx directive dicts (main_directives, directives, events_directives)
    if isinstance(items, dict) and category in ('directives', 'events_directives', 'main_directives'):
        label_map = {
            'directives': 'Http directives',
            'events_directives': 'Events directives',
            'main_directives': 'Main directives',
        }
        label = label_map.get(category, category.capitalize())
        print(f"{label} ({len(items)}):")
        for key, value in items.items():
            display_val = value if len(str(value)) <= 80 else str(value)[:77] + '...'
            print(f"  {key}: {display_val}")
        print()
        return

    if not isinstance(items, list):
        return

    count = len(items)

    if total is not None:
        print(f"{category.capitalize()} ({count} of {total} shown):")
    else:
        print(f"{category.capitalize()} ({count}):")

    if category == 'headings':
        _format_markdown_headings(items, path, output_format, depth_override=heading_depth)
    else:
        formatter = _CATEGORY_FORMATTERS.get(category, _format_standard_items)
        formatter(items, path, output_format)

    print()


def _render_text_categories(structure: Dict[str, List[Dict[str, Any]]],
                            path: Path, output_format: str, heading_depth: Optional[int] = None) -> None:
    """Render each category in text format; a cut one's header says so (its note_truncation)."""
    totals = {w['field']: w['total'] for w in truncations_of(structure)}
    summary = cast(Dict[str, Any], structure)
    if summary.get('type') == 'html' and 'document' in summary:
        _format_html_overview(summary, path)
    if summary.get('type') == 'csv_structure' and summary.get('message'):
        # A header-only or empty CSV has no schema rows to list; its explanation
        # was dropped, so the file printed nothing (BACK-1416).
        if summary.get('columns'):
            print(f"Columns ({len(summary['columns'])}): {', '.join(map(str, summary['columns']))}")
        print(f"{summary['message']}\n")
    for category, items in structure.items():
        if should_skip_category(category, items):
            continue
        _render_single_category(category, items, path, output_format, heading_depth=heading_depth,
                                total=totals.get(category))


def _build_outline_hierarchy(structure: Dict[str, List[Dict[str, Any]]]):
    """Build hierarchy for outline mode based on structure type.

    Args:
        structure: Structure dict from analyzer

    Returns:
        Hierarchy suitable for render_outline()
    """
    # Check if this is markdown with headings
    if 'headings' in structure and structure.get('headings'):
        # Markdown outline: use level-based hierarchy
        return build_heading_hierarchy(structure['headings'])

    # Check if this is TOML with sections (level-based like markdown)
    if 'sections' in structure and structure.get('sections'):
        sections = structure['sections']
        # Check if sections have 'level' field (TOML outline mode)
        if sections and 'level' in sections[0]:
            # TOML outline: use level-based hierarchy like markdown
            return build_heading_hierarchy(sections)
        else:
            # Regular TOML: use line-range based hierarchy
            return build_hierarchy(structure)

    # Code outline: use line-range based hierarchy
    return build_hierarchy(structure)


MINIFIED_CAP_HINT = ("this file looks minified/bundled, so its listing is capped low; "
                     "use --all for everything, or --max-items N")

PARSE_RECOVERY_NOTICE = ("⚠️  Parse recovered from syntax tree-sitter could not read: this outline may be "
                         "incomplete or wrong (a grammar gap or a real syntax error).")


def _imports_failed_warnings(structure: Any) -> List[Dict[str, Any]]:
    """The imports extractor raised, so the outline's imports are missing, not absent
    (BACK-1852): one ``imports_failed`` warning carrying the cause."""
    cause = structure.get('_imports_failed') if isinstance(structure, dict) else None
    if not cause:
        return []
    return [{'type': 'imports_failed', 'message': f"imports could not be extracted ({cause}) -- "
             "the outline's imports list is empty because of the failure, not because the file has none"}]


def _print_coverage_warning(analyzer: FileAnalyzer, structure: Dict[str, List[Dict[str, Any]]]) -> None:
    """Say so when the outline is not the whole story: the parse recovered around
    errors (BACK-1084's `_has_errors`, already disclosed by `check`), or it covers
    only a small part of a code file (BACK-1113). A parse that failed outright says
    so as its error instead (BACK-1590): nothing was recovered."""
    said = cast(Dict[str, Any], structure.get('meta') or {}).get('warnings') or []
    if parse_recovered(structure):
        print()
        # An analyzer that knows what it could not read says that, not the tree-sitter notice.
        own = [w['message'] for w in said if w.get('type') == 'unbalanced_braces']
        print(f"⚠️  {own[0]}." if own else PARSE_RECOVERY_NOTICE)
    for warning in said:
        if warning.get('type') == 'slide_order_unresolved':
            print(f"\n⚠️  {warning['message']}")
    for warning in _imports_failed_warnings(structure):
        print()
        print(f"⚠️  {warning['message']}")
    for limit in (_OUTLINE_LIMITS.get(analyzer.__class__.__name__, ()) if Path(str(analyzer.path)).suffix.lower() in _HEADER_SUFFIXES else ()):
        print()
        print(f"Note: {limit}")
    coverage = outline_coverage(structure, analyzer.lines)
    if coverage:
        print()
        for line in format_coverage_warning(coverage, analyzer.path):
            print(line)


def _shown_whole(analyzer: FileAnalyzer) -> bool:
    """Whether a file with no structure is short enough to show; one that did not parse, or is empty, has a word said of it instead."""
    return not getattr(analyzer, 'parse_error', None) and 0 < len(analyzer.lines) <= 50


def _print_structureless_body(analyzer: FileAnalyzer, path: Path,
                              no_raw_fallback: bool = False) -> None:
    """The body of the default and outline views for a file with no structure.

    A parse or grammar-fetch failure says so instead of dumping the file (BACK-979); an
    empty file says it is empty (formatting no lines numbered a line 1 under a "0 lines"
    header, BACK-1416); a short file is shown, a long one gets a hint. no_raw_fallback:
    see _handle_standard_output.
    """
    parse_error = getattr(analyzer, 'parse_error', None)
    if parse_error:
        print(f"⚠️  Parse failed: {parse_error}")
        print("   See INSTALL.md#network-requirements")
        return
    line_count = len(analyzer.lines)
    if not line_count:
        print("(empty file)")
    elif no_raw_fallback:
        print(f"(no extractable structure — {lines_label(line_count)})")
    elif _shown_whole(analyzer):
        print()
        print(analyzer.format_with_lines(analyzer.content, 1))
    else:
        print(f"No structure available ({lines_label(line_count)})")
        # Plain text (BACK-3027) has no syntax tree to show: offer a line range instead.
        second = ':1-50' if getattr(analyzer, 'type_name', '') == 'Text' else '--show-ast'
        print(f"  Hint: reveal \"{shown_path(path)}\" --grep 'pattern'  |  reveal \"{shown_path(path)}\" {second}")


def _print_grep_rows(analyzer: FileAnalyzer, structure: Dict[str, List[Dict[str, Any]]], heading_depth: Optional[int] = None) -> None:
    """The file view under ``--format grep``: its rows on stdout (BACK-2281), and on stderr what text says around them (BACK-3554).
    A short file with no structure is shown, as text shows it: a row for each of its lines."""
    path = analyzer.path
    bare = not structure or is_empty_code_outline(structure)
    if not bare:
        print_structure_rows(structure, path, heading_depth=heading_depth)
    elif _shown_whole(analyzer):
        for number, line in enumerate(analyzer.lines, 1):
            print(grep_row(shown_path(path), number, line))
    with redirect_stdout(sys.stderr):
        if bare and not _shown_whole(analyzer):
            _print_structureless_body(analyzer, path)
        if structure:
            _print_coverage_warning(analyzer, structure)


def _handle_outline_mode(analyzer: FileAnalyzer, structure: Dict[str, List[Dict[str, Any]]],
                         path: Path, is_fallback: bool, fallback_lang: str, config=None) -> None:
    """Handle outline mode rendering.

    Args:
        analyzer: File analyzer instance
        structure: Structure dict from analyzer
        path: File path
        is_fallback: Whether using fallback analyzer
        fallback_lang: Fallback language if applicable
    """
    _print_file_header(path, is_fallback, fallback_lang)

    if not structure or is_empty_code_outline(structure):
        _print_structureless_body(analyzer, path)
        if structure:
            _print_coverage_warning(analyzer, structure)
        return

    hierarchy = _build_outline_hierarchy(structure)
    render_outline(hierarchy, path)
    _print_coverage_warning(analyzer, structure)

    # Navigation hints
    print()
    file_type = get_file_type_from_analyzer(analyzer)
    print_breadcrumbs("typed", str(path), file_type=file_type, config=config)


def _handle_standard_output(analyzer: FileAnalyzer, structure: Dict[str, List[Dict[str, Any]]],
                            output_format: str, is_fallback: bool, fallback_lang: str, config=None,
                            heading_depth: Optional[int] = None,
                            no_raw_fallback: bool = False) -> None:
    """Handle standard JSON or text output.

    Args:
        analyzer: File analyzer instance
        structure: Structure dict from analyzer
        output_format: 'json' or 'text'
        is_fallback: Whether using fallback analyzer
        fallback_lang: Fallback language if applicable
        heading_depth: Explicit --depth override for markdown heading collapse (BACK-387)
        no_raw_fallback: Suppress the <=50-line raw-source dump for a
            structure-less file (BACK-1183) -- callers that must stay
            strictly structural (pack --content, on a confidentiality-
            sensitive target) pass this instead of risking a small file's
            full content leaking into packed output.
    """
    path = analyzer.path

    # Handle JSON output (standard format)
    if output_format == 'json':
        _render_json_output(analyzer, structure)
        return

    # Handle typed JSON output (uses Type-First Architecture)
    if output_format == 'typed':
        from ..utils.invocation_log import answer_is_json
        answer_is_json(True)  # the typed view is a JSON document: the note is in its meta.warnings
        _render_typed_structure_output(analyzer, structure, "json")
        return

    if output_format == 'grep':
        _print_grep_rows(analyzer, structure, heading_depth)
        return

    # Handle empty structure
    if not structure or is_empty_code_outline(structure):
        _print_file_header(path, is_fallback, fallback_lang)
        _print_structureless_body(analyzer, path, no_raw_fallback)
        if structure:
            _print_coverage_warning(analyzer, structure)
        return

    # Text output: show header, categories, and navigation hints
    _print_file_header(path, is_fallback, fallback_lang)
    _render_text_categories(structure, path, output_format, heading_depth=heading_depth)
    _print_coverage_warning(analyzer, structure)

    # Navigation hints
    if output_format == 'text':
        file_type = get_file_type_from_analyzer(analyzer)
        print_breadcrumbs('structure', path, file_type=file_type, config=config,
                         structure=structure)


def _default_file_item_cap(analyzer: FileAnalyzer, args, output_format: str) -> Optional[int]:
    """Per-category cap for a bare-file text view when neither --all nor --max-items
    is given (BACK-1424); None means no default cap. JSON/typed output is a data
    contract and is never capped implicitly."""
    if args is None or output_format != 'text' or getattr(args, 'all', False):
        return None
    if getattr(args, 'typed', False):
        return None
    if is_minified_filename(analyzer.path.name) or is_minified_content(analyzer.content):
        return DisplayDefaults.MINIFIED_FILE_MAX_ITEMS
    return DisplayDefaults.FILE_MAX_ITEMS


def _apply_file_budget_constraints(structure: Dict[str, Any], args=None,
                                   default_cap: Optional[int] = None,
                                   looks_minified: bool = False) -> Dict[str, Any]:
    """Apply --max-items/--max-snippet-chars, or the text view's default cap, to a file's lists.

    Mirrors cli/routing/uri.py::_apply_budget_constraints, but a file's structure has
    several list categories (functions, classes, imports, ...), each capped on its own
    (BACK-1203). Each cut is a ``note_truncation`` entry, like --head's (BACK-1564): it was
    a private ``_budget`` key that JSON showed as ``structure._budget`` and text as its own
    "Truncated:" line, so ``--head 3 --max-items 2`` disclosed "3 of 8" and "2 of 3" for a
    list of 2 of 8.
    """
    if not isinstance(structure, dict) or args is None:
        return structure

    max_items = getattr(args, 'max_items', None)
    max_snippet_chars = getattr(args, 'max_snippet_chars', None)
    cause, hint = 'max_items', None
    if max_items is None and default_cap is not None:
        max_items, cause = default_cap, 'display_cap'
        hint = MINIFIED_CAP_HINT if looks_minified else None
    if max_items is None and max_snippet_chars is None:
        return structure

    from reveal.utils.query import apply_budget_limits

    for category, items in list(structure.items()):
        if not isinstance(items, list) or not items or not isinstance(items[0], dict):
            continue
        structure[category] = apply_budget_limits(
            items, max_items=max_items, truncate_strings=max_snippet_chars)['items']
        note_truncation(structure, category, len(structure[category]), len(items), cause, hint)

    return structure


def _list_sizes(structure: Any) -> Dict[str, int]:
    return {k: len(v) for k, v in structure.items() if isinstance(v, list)} if isinstance(structure, dict) else {}


def _reject_empty_range(analyzer: FileAnalyzer, structure: Dict[str, Any], sliced: List[str],
                        totals: Dict[str, int], range_: Optional[tuple]) -> None:
    """A --range past every list is a request that matched nothing, not an empty file (BACK-2547).

    --range counts outline items (headings, functions), which agents read as lines:
    'reveal README.md --range 40-60' on 10 headings printed an empty outline at exit 0.
    Exit 2 (an invalid navigation request, main()) naming what the range counted, and the line-range spelling.
    """
    if not range_ or not any(totals.get(field) for field in sliced):
        return  # nothing to select from: an empty file is not a missed range
    if any(structure.get(field) for field in sliced):
        return
    start, end = range_
    spelled = f"{start}-{end}" if end is not None else f"{start}-"
    counts = ', '.join(f"{totals[field]} {field}" for field in sliced if totals.get(field))
    from ..errors import NavRequestValidationError
    raise NavRequestValidationError(
        f"--range {spelled} selects no item: {analyzer.path.name} has {counts}. --range counts outline "
        f"items, not lines; for lines {spelled} use: reveal {to_posix(analyzer.path)} :{spelled}")


def _apply_head_tail_range(analyzer: FileAnalyzer, structure: Any, args) -> None:
    """Cut a file's lists for --head/--tail/--range here, once, not in each analyzer (BACK-1548).

    The cut is a ``note_truncation`` entry: JSON carries it in ``meta.warnings`` and text
    prints it after the body. An analyzer names the lists the flags mean (csv: its sample
    rows, not its columns) with ``SLICE_FIELDS``, and its no-flag sample with ``DEFAULT_HEAD``.
    """
    head = getattr(args, 'head', None) if args else None
    tail = getattr(args, 'tail', None) if args else None
    range_ = getattr(args, 'range', None) if args else None
    totals = _list_sizes(structure) if range_ else {}
    sliced = analyzer.cut_structure(structure, head, tail, range_)
    _reject_empty_range(analyzer, structure, sliced, totals, range_)
    if (head or tail or range_) and not sliced:
        flag = '--head' if head else '--tail' if tail else '--range'
        print(f"Note: {flag} has no effect on {analyzer.path.name} -- its structure has no "
              f"list to slice.", file=sys.stderr)


def show_structure(analyzer: FileAnalyzer, output_format: str, args=None, config=None, *, emit=None) -> Any:
    """Show file structure, and return it so the caller can act on its outcome.

    Refactored to reduce complexity from 42 → ~18 by extracting mode handlers.

    Args:
        analyzer: File analyzer instance
        output_format: Output format ('text', 'json', 'typed')
        args: Optional command-line arguments
        config: Optional RevealConfig instance
        emit: Optional transport callback receiving structure and pre-cut execution facts
    """
    # Build kwargs and get structure
    kwargs = _build_analyzer_kwargs(analyzer, args)

    # Add outline flag for markdown analyzer (Issue #3)
    if args and hasattr(args, 'outline'):
        kwargs['outline'] = args.outline

    if args and getattr(args, 'typed', False):
        structure = analyzer.typed_structure(**kwargs)
    elif output_format == 'grep':
        structure = analyzer.located_structure(**kwargs)
    else:
        structure = analyzer.get_structure(**kwargs)
    facts = analyzer.structure_execution_facts(structure) if emit is not None else None
    _apply_head_tail_range(analyzer, structure, args)
    default_cap = _default_file_item_cap(analyzer, args, output_format)
    structure = _apply_file_budget_constraints(
        structure, args, default_cap=default_cap,
        looks_minified=default_cap == DisplayDefaults.MINIFIED_FILE_MAX_ITEMS)

    # --frontmatter is a silent no-op in text mode (data is extracted but not
    # rendered) — hint instead of leaving the user to discover this by reading
    # docs. See BACK-894.
    if (args and getattr(args, 'frontmatter', False) and output_format == 'text'
            and not getattr(args, 'outline', False) and not getattr(args, 'typed', False)):
        print(
            "Note: --frontmatter needs --format json to show parsed YAML data "
            "(text mode shows structure only). Querying across files? Use "
            "reveal markdown <dir> --columns FIELDS, or --view aggregate --field FIELD.",
            file=sys.stderr,
        )

    # Emit --domain not-found message (BACK-130)
    if isinstance(structure, dict) and structure.get('_domain_not_found'):
        domain = structure.get('_domain_filter', '?')
        total = structure.get('_total_server_blocks', 0)
        print(
            f"No server block found for '{domain}' in {total} server block(s) searched.",
            file=sys.stderr,
        )

    if emit is not None:
        emit(structure, facts)
    else:
        _render_file_structure(analyzer, structure, output_format, args, config)
        print_result_control_notes(structure, output_format)
    return structure


def _prints_related_flat(structure, args) -> bool:
    return bool(args and getattr(args, 'related_flat', False) and 'related' in structure)


def file_structure_document(analyzer: FileAnalyzer, structure, args=None) -> Optional[Dict[str, Any]]:
    """The JSON document ``reveal FILE --format json`` prints for *structure* with *args*' view, before the
    invocation's warnings are attached: the typed structure for ``--typed``, else the standard envelope (an outline has
    no JSON shape of its own, BACK-1322); None for ``--related-flat``, which prints paths, not a document. The renderer
    prints it and the Python API returns it (BACK-2325)."""
    if _prints_related_flat(structure, args):
        return None
    if args and getattr(args, 'typed', False):
        return typed_structure_document(analyzer, structure)
    return structure_document(analyzer, structure)


def _render_file_structure(analyzer: FileAnalyzer, structure, output_format, args=None, config=None) -> None:
    """Render the existing file shapes, also used inside the shared execution finalizer."""
    # Handle --related-flat: output just paths, no decoration; grep's rows name every path already, those of --related-depth too
    if output_format != 'grep' and _prints_related_flat(structure, args):
        from .formatting import _format_related_flat
        paths = _format_related_flat(structure['related'])
        for p in paths:
            print(shown_path(p))
        return
    if output_format == 'json':
        document = file_structure_document(analyzer, structure, args)
        print_json_result(document)
        return

    _render_structure_view(analyzer, structure, output_format, args, config)


def _render_structure_view(analyzer: FileAnalyzer, structure: Dict[str, Any], output_format: str,
                           args=None, config=None) -> None:
    """Render a file's structure as the typed, outline or standard (JSON/text) view."""
    path = analyzer.path
    is_fallback = getattr(analyzer, 'is_fallback', False)
    fallback_lang = cast(Optional[str], getattr(analyzer, 'fallback_language', None))
    if output_format != 'json':
        structure = with_row_labels(structure, getattr(analyzer, 'SHAPE_WORD', 'shapes'))

    # Handle --typed flag (new Type-First Architecture)
    if args and getattr(args, 'typed', False):
        json_format = output_format if output_format in ('json', 'grep') else 'text'
        category_filter = getattr(args, 'filter', None)
        _render_typed_structure_output(analyzer, structure, json_format, category_filter, config=config)
        return

    # Handle outline mode. --format json has no separate outline shape: the
    # standard structure JSON already carries names, lines and nesting, so fall
    # through to it rather than silently printing text (BACK-1322).
    outline = bool(args and getattr(args, 'outline', False))
    if outline and output_format not in ('json', 'grep'):
        _handle_outline_mode(analyzer, structure, path, is_fallback, fallback_lang, config=config)  # type: ignore[arg-type]
        return

    # Handle standard output (JSON or text)
    # Grep's rows are flat, so --outline only says that every heading is listed (none is six levels below another).
    heading_depth = 6 if outline else getattr(args, 'depth', None) if args else None
    no_raw_fallback = bool(getattr(args, 'no_raw_fallback', False)) if args else False
    _handle_standard_output(analyzer, structure, output_format, is_fallback, fallback_lang, config=config,  # type: ignore[arg-type]
                            heading_depth=heading_depth, no_raw_fallback=no_raw_fallback)
