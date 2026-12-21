"""Element extraction display."""

from ..reveal_types import StructureItem
import difflib
import shlex
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Dict, Optional, Sequence, Tuple, cast

from reveal.base import FileAnalyzer
from reveal.element_resolve import (
    TYPE_TIER, Resolution, ambiguity_note, ambiguity_summary, describe_candidates, resolve_bare_name, resolve_path,
    resolve_scope_qualified,
)
from reveal.treesitter import ELEMENT_TYPE_MAP, ALL_ELEMENT_NODE_TYPES
from reveal.utils import safe_json_dumps, get_file_type_from_analyzer, print_breadcrumbs
from reveal.utils.invocation_log import json_answer_running, record_warning
from reveal.utils.json_utils import attach_provenance, json_answer
from reveal.utils.formatting import lines_label
from reveal.utils.path_utils import to_posix
from reveal.utils.results import ResultBuilder, note_truncation, outcome_of, slice_items, truncations_of
from ..utils.path_utils import failure_of

if TYPE_CHECKING:
    from reveal.analyzers.markdown import MarkdownAnalyzer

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



def _single_quoted(text: str) -> str:
    """*text* as one shell word in single quotes, as the hints always wrote a search pattern (an embedded quote closes,
    escapes and reopens), so a pattern with a quote or a space still pastes (BACK-2978)."""
    return "'" + text.replace("'", "'\\''") + "'"

def _parse_element_syntax(element: str):
    """Parse element syntax to determine extraction type.

    Args:
        element: Element string to parse

    Returns:
        Dict with 'type' and parsed values:
        - ordinal: {'type': 'ordinal', 'ordinal': int, 'element_type': str or None}
        - line: {'type': 'line', 'start_line': int, 'end_line': int or None}
        - hierarchical: {'type': 'hierarchical'}
        - name: {'type': 'name'} (default)
    """
    import re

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
        return {
            'type': 'line',
            'start_line': int(line_match.group(1)),
            'end_line': int(line_match.group(2)) if line_match.group(2) else None
        }

    # Check for bare integer (treat as line reference — editor/grep convention)
    if re.match(r'^\d+$', element):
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


def _is_markdown(analyzer) -> bool:
    from ..analyzers.markdown import MarkdownAnalyzer  # noqa: I006 — circular avoidance
    return isinstance(analyzer, MarkdownAnalyzer)


def _extract_by_syntax(analyzer, element: str, syntax: dict):
    """Extract element based on parsed syntax.

    Args:
        analyzer: File analyzer instance
        element: Original element string
        syntax: Parsed syntax dict from _parse_element_syntax

    Returns:
        Element dict or None if not found
    """
    syntax_type = syntax['type']

    # A markdown heading such as `## 2026` or `## Phase:1` reads as a line
    # number or an ordinal; an exact heading of that name wins (an explicit
    # `:N` is always a line).
    if (syntax_type == 'ordinal' or (syntax_type == 'line' and not element.startswith(':'))) \
            and _is_markdown(analyzer) and analyzer.has_heading_named(element):
        return analyzer.extract_element('section', element)

    if syntax_type == 'ordinal':
        return _extract_ordinal_element(analyzer, syntax['ordinal'], syntax['element_type'])

    elif syntax_type == 'line':
        if syntax['end_line']:
            return _extract_line_range(analyzer, syntax['start_line'], syntax['end_line'])
        else:
            # Bare integer (not an explicit ":N") on an analyzer whose own
            # get_element() gives numeric args a different meaning (e.g. CSV
            # row lookup) — prefer that over line-number semantics.
            if not element.startswith(':') and hasattr(analyzer, 'get_element'):
                result = analyzer.get_element(element)
                if result is not None:
                    return result

            result = _extract_element_at_line(analyzer, syntax['start_line'])
            if result is not None:
                return result
            # Line not inside any named element (e.g., imports, module-level code).
            # Fall back to a context window so bare integers always show something useful.
            target = syntax['start_line']
            context = 10
            window = _extract_line_range(analyzer, max(1, target - context), target + context)
            # A line past EOF is an error, not a window onto the file's start.
            if window is not None and target > window['line_end']:
                return None
            return window

    elif syntax_type == 'hierarchical':
        from ..treesitter import TreeSitterAnalyzer
        if isinstance(analyzer, TreeSitterAnalyzer) and analyzer.tree:
            result = _extract_hierarchical_element(analyzer, element)
            if result:
                return result
        # Not a member path after all: a dotted name the analyzer knows as-is
        # (a markdown heading `setup.py`, a JSON key `a.b`).
        result = _extract_by_name(analyzer, element)
        if result is None and not isinstance(analyzer, TreeSitterAnalyzer):
            result = _extract_dotted_via_get_element(analyzer, element)
        return result

    else:  # name-based extraction
        return _extract_by_name(analyzer, element)


def _extract_dotted_via_get_element(analyzer, element: str):
    """`section.key` on an analyzer whose own get_element() resolves it (INI).

    Only a renderable record is taken (a source span or a flat `data` dict);
    anything else (XML's tag/matches shape) is left as not found.
    """
    getter = getattr(analyzer, 'get_element', None)
    if getter is None:
        return None
    result = getter(element)
    if isinstance(result, dict) and ('source' in result or 'data' in result):
        return result
    return None


def _extract_by_name(analyzer, element: str):
    """Extract element by name using tree-sitter or grep.

    Args:
        analyzer: File analyzer instance
        element: Element name to find

    Returns:
        Element dict or None if not found
    """
    from ..treesitter import TreeSitterAnalyzer

    # Try tree-sitter first if available
    is_treesitter = isinstance(analyzer, TreeSitterAnalyzer) and analyzer.tree
    if is_treesitter:
        result = _try_treesitter_extraction(analyzer, element)
        if result:
            return result

    # Fallback to the analyzer's own extract_element (markdown sections, ...)
    result = _try_grep_extraction(analyzer, element)
    if result:
        return result
    # Last: anything the outline lists by this name. After the analyzer's own
    # extractor, never before it -- a markdown heading's outline item spans
    # only the heading line, while its section extractor returns the section.
    # Every analyzer, not just tree-sitter ones (BACK-1411: INI sections,
    # JSONL records and notebook cells were listed but "not found").
    return _extract_listed_item(analyzer, element)


# Bare-name tiers for display extraction, first tier with a match wins (see
# element_resolve.resolve_bare_name). Types before functions, so `reveal
# A.java Foo` is the class, not its constructor; structs after functions, so
# C's `stat` is the function, not `struct stat`.
_DISPLAY_NAME_TIERS = (
    TYPE_TIER,
    ELEMENT_TYPE_MAP['function'],
    ELEMENT_TYPE_MAP['struct'],
    ('section',), ('server',), ('location',), ('upstream',),
)


def _element_from_resolution(analyzer, resolution: Resolution, element: str):
    """Element dict for a resolved node, carrying every candidate when the name
    was ambiguous (BACK-1400) so each surface can say so."""
    result = {'name': element, **analyzer.element_span(resolution.node)}
    if resolution.ambiguous:
        result['candidates'] = describe_candidates(analyzer, resolution, element)
    return result


def _try_treesitter_extraction(analyzer, element: str):
    """Try extracting element using tree-sitter.

    Args:
        analyzer: TreeSitterAnalyzer instance
        element: Element name to find

    Returns:
        Element dict or None if not found
    """
    # Named node kinds, then JS-family `const f = (...) => {}` values and
    # test-callback labels (element_resolve._unnamed_kind_matches).
    resolution = (resolve_bare_name(analyzer, element, _DISPLAY_NAME_TIERS)
                  or resolve_scope_qualified(analyzer, element))
    if resolution is None:
        return None
    return _element_from_resolution(analyzer, resolution, element)


def listed_item_line(item) -> Optional[int]:
    """The first line of an outline item, or None when it has no location.

    An item without a positive line (JSONL's record-count summary at line 0,
    a properties file's '(no section)') is outline metadata, not an
    addressable span -- neither advertised as extractable nor extracted.
    """
    line = item.get('line', item.get('line_start'))
    return line if isinstance(line, int) and line > 0 else None


def _extract_listed_item(analyzer, element: str):
    """Last resort: an item the outline lists under this exact name.

    BACK-1400: the outline is the addressing contract -- if `reveal file`
    lists it, `reveal file NAME` must return it. Analyzer-specific categories
    have no node kind in the tiers above (Go `interfaces`, a `type_spec`'s
    sibling-named `interface_type`), so `reveal fifo.go Queue` answered "not
    found" for an interface printed one command earlier.
    """
    structure = _get_analyzer_structure(analyzer)
    if not structure:
        return None
    matches = [
        (category, item)
        for category, items in structure.items()
        if category != 'imports' and isinstance(items, list)
        for item in items
        if isinstance(item, dict) and item.get('name') == element and listed_item_line(item)
    ]
    if not matches:
        return None
    matches.sort(key=lambda m: listed_item_line(m[1]) or 0)
    category, item = matches[0]
    result = _build_element_from_item(analyzer, cast(StructureItem, item), category, 1)
    if len(matches) > 1:
        candidates = []
        for _, m_item in matches:
            start = m_item.get('line', m_item.get('line_start', 1))
            end = m_item.get('line_end', start)
            candidates.append({
                'name': m_item['name'], 'line_start': start, 'line_end': end,
                'address': f':{start}-{end}', 'selected': m_item is item,
            })
        result['candidates'] = candidates
    return result


def _try_grep_extraction(analyzer, element: str):
    """Try extracting element using an analyzer's own extract_element().

    Args:
        analyzer: File analyzer instance
        element: Element name to find

    Returns:
        Element dict or None if not found
    """
    # Selector/tag-based analyzers (BACK-481: HTML) match a single target
    # string — a CSS selector, id, or tag — rather than the base
    # `(element_type, name)` pair. They expose `extract_by_selector()`;
    # capability-check for it and hand the raw target straight through.
    #
    # This used to be a probe — `extract_element(element, '')`, target in the
    # *type* slot, empty name — which markdown's `extract_element` answered
    # with an empty-pattern = match-all result, shadowing the correct
    # `extract_element('section', element)` loop below and dumping the whole
    # file instead of the requested `--section`. Dispatching on an honest
    # capability instead of a swapped-argument shape removes that footgun.
    extract_by_selector = getattr(analyzer, 'extract_by_selector', None)
    if extract_by_selector is not None:
        result = extract_by_selector(element)
        if result:
            return result

    for element_type in ['function', 'class', 'struct', 'section', 'server', 'location', 'upstream', 'record']:
        result = analyzer.extract_element(element_type, element)
        if result:
            return result
    return None


def _addressable_categories(analyzer) -> list:
    """The structure categories whose names extract: functions, classes, structs, and each
    declaration category whose kinds resolve by name. A fixed list left out structs, enums
    and namespaces, so a C file's hint named its functions only (BACK-1648)."""
    from reveal.core.node_taxonomy import TYPE_DECL_NODES
    declared = [category for category, kinds in getattr(type(analyzer), 'DECLARATION_CATEGORIES', {}).items()
                if all(kind in TYPE_DECL_NODES for kind in kinds)]
    return ['functions', 'classes', 'methods', 'structs', *declared, 'headings']


def _available_names(analyzer) -> list:
    """Distinct element names from the analyzer's structure, in outline order."""
    structure = analyzer.get_structure()
    if not structure or not isinstance(structure, dict):
        return []
    names: list = []
    for category in _addressable_categories(analyzer):
        items = structure.get(category, [])
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            name = item.get('name')
            # An overload set or same-named methods list once: the name is the address.
            if name and name not in names:
                names.append(name)
    return names


def _available_names_lines(analyzer) -> list:
    """The miss's line naming the available element names from the analyzer's structure."""
    try:
        available = _available_names(analyzer)
    except Exception as e:  # boundary-ok: broad-except -- display hint only; the failure is said as a warning line of the miss
        return [f"Warning: could not list available names: {e}"]
    if not available:
        return []
    max_names = 10
    suffix = f" (and {len(available) - max_names} more)" if len(available) > max_names else ""
    return [f"Available: {', '.join(available[:max_names])}{suffix}"]


def _parse_recovery_lines(analyzer) -> list:
    """The miss's line saying the parse recovered around errors: a name the recovered parse lost reads as absent, so
    the miss says the outline is incomplete, as the bare read does (BACK-3059)."""
    try:
        recovered = parse_recovered(analyzer.get_structure())
    except Exception as e:  # boundary-ok: broad-except -- display hint only; the failure is said as a warning line of the miss
        return [f"Warning: could not tell whether the parse recovered: {e}"]
    return [MISS_PARSE_RECOVERY_NOTICE] if recovered else []


def _did_you_mean_lines(analyzer, element: str) -> list:
    """The miss's line suggesting the closest element names for a mistyped or partial one: names that contain it
    (``load`` finds ``load_config``) first, then near spellings."""
    try:
        names = _available_names(analyzer)
        needle = element.lower()
        contained = [n for n in names if len(needle) >= 3 and needle in str(n).lower()]
        close = contained[:3]
        for n in difflib.get_close_matches(element, names, n=3, cutoff=0.6):
            if n not in close and len(close) < 3:
                close.append(n)
    except Exception as e:  # boundary-ok: broad-except -- display hint only; the failure is said as a warning line of the miss
        return [f"Warning: could not suggest similar names: {e}"]
    return [f"Did you mean: {', '.join(close)}?"] if close else []


def _count_lines(path) -> Optional[int]:
    """Number of lines in a file, or None when it cannot be read as text."""
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return sum(1 for _ in f)
    except (OSError, UnicodeDecodeError, TypeError):
        return None


def parse_recovered(structure) -> bool:
    """The parse went through with errors (`_has_errors`) rather than failing outright."""
    return (isinstance(structure, dict) and bool(structure.get('_has_errors'))
            and outcome_of(structure) != 'failed')


MISS_PARSE_RECOVERY_NOTICE = ("⚠️  Parse recovered from syntax tree-sitter could not read: the element may be in the "
                              "part the outline lost (a grammar gap or a real syntax error).")


def extraction_error_text(analyzer, element: str, syntax: dict) -> str:
    """What a miss says on stderr, by extraction type: its error line, then any hints, did-you-mean and the available
    names (the path read's refusal text, ``file_handler``; BACK-2325).

    Args:
        analyzer: File analyzer instance
        element: Element string that failed
        syntax: Parsed syntax dict
    """
    syntax_type = syntax['type']
    shown = to_posix(analyzer.path)
    lines: list = []

    if syntax_type == 'ordinal':
        element_type = syntax['element_type']
        ordinal = syntax['ordinal']
        if element_type:
            lines.append(f"Error: No {element_type} #{ordinal} found in {shown}")
        else:
            lines.append(f"Error: No element #{ordinal} found in {shown}")

    elif syntax_type == 'line':
        target_line = syntax['start_line']
        end_line = syntax['end_line']
        total = _count_lines(analyzer.path)
        span = f"{target_line}-{end_line}" if end_line else str(target_line)
        if total is not None and target_line > total:
            lines.append(f"Error: Line {span} is past the end of {shown} ({total} lines)")
        elif end_line:
            lines.append(f"Error: Invalid line range {span} in {shown}")
        else:
            lines.append(f"Error: No element found at line {target_line} in {shown}")

    elif syntax_type == 'hierarchical':
        parent, child = element.rsplit('.', 1)
        lines.append(f"Error: Element '{element}' not found in {shown}")
        lines.append(f"Hint: Looking for '{child}' within '{parent}'")

    else:
        lines.append(f"Error: Element '{element}' not found in {shown}")
        if '|' in element:
            lines.append(
                "Hint: '|' pattern matches headings only. "
                f"For table or body content, use: reveal {shlex.quote(shown)} --grep {_single_quoted(element.split('|')[0].strip())}")
        elif _is_markdown(analyzer):
            lines.append(
                "Hint: a section name matches a heading exactly or as a substring, ignoring case. "
                f"List the headings: reveal {shlex.quote(shown)}   "
                f"Search the text: reveal {shlex.quote(shown)} --grep {_single_quoted(element)}")
        elif isinstance(getattr(analyzer, 'EXTRACT_BY_NAME_HINT', None), str):
            lines.append(f"{analyzer.EXTRACT_BY_NAME_HINT} For content search, use: reveal {shlex.quote(shown)} --grep {_single_quoted(element)}")
        else:
            lines.append(f"Hint: Code extraction matches exact names. For content search, use: reveal {shlex.quote(shown)} --grep {_single_quoted(element)}")
        lines.extend(_did_you_mean_lines(analyzer, element))
        lines.extend(_available_names_lines(analyzer))
    if syntax_type != 'line':
        lines.extend(_parse_recovery_lines(analyzer))
    return ''.join(f'{line}\n' for line in lines)


def _handle_extraction_error(analyzer, element: str, syntax: dict):
    """Print what a miss says (``extraction_error_text``) on stderr."""
    print(extraction_error_text(analyzer, element, syntax), end='', file=sys.stderr)


def extract_element(analyzer: FileAnalyzer, element: str, output_format: str, config=None,
                    section_outline: bool = False, depth: Optional[int] = None,
                    cut: Optional[tuple] = None, *, emit=None):
    """Extract a specific element.

    Args:
        analyzer: File analyzer
        element: Element name to extract (supports "Class.method" hierarchy, ":LINE" syntax)
        output_format: Output format
        config: Optional RevealConfig instance
        section_outline: Markdown only (`--outline`): list the headings inside
            the section instead of its text (BACK-1625)
        depth: Heading depth for section_outline (`--depth`)
        cut: (head, tail, range_) from --head/--tail/--range, applied to the
            extracted source lines (see cut_element)
        emit: Optional transport callback, as ``show_structure``'s: called with the extracted result and the
            printer that prints it, or, when nothing matched, with None and what the miss says on stderr
            (``extraction_error_text``); the caller answers it (the path read's element Answer, BACK-2325). Without
            it the result is printed, and a miss is printed and exits 2.
    """
    # Parse element syntax to determine extraction strategy
    syntax = _parse_element_syntax(element)

    # Route to appropriate extraction handler
    if section_outline:
        result = cast('MarkdownAnalyzer', analyzer).section_headings(element)
    else:
        result = _extract_by_syntax(analyzer, element, syntax)

    # Handle extraction failure
    if not result:
        text = extraction_error_text(analyzer, element, syntax)
        if emit is not None:
            emit(None, text)
            return
        print(text, end='', file=sys.stderr)
        # D6 / plan rule 9: a named element that matches nothing exits 2 (BACK-2492).
        sys.exit(2)

    if not section_outline:
        cut = cut or (None, None, None)
        if any(cut):
            cut_element(result, *cut)
        elif _is_markdown(analyzer) and syntax['type'] in ('name', 'hierarchical'):
            collapse_large_section(analyzer, result)

    def printer() -> None:
        # Output result in requested format
        if section_outline:
            _output_section_outline(analyzer, result, element, output_format, depth)
            return
        _output_result(analyzer, result, element, output_format, config)
        from .formatting import print_result_control_notes  # noqa: I006 — circular avoidance
        print_result_control_notes(result, output_format)

    if emit is not None:
        emit(result, printer)
    else:
        printer()


def element_document(analyzer, result) -> dict:
    """The JSON document an element read prints (``--format json``; a section outline's too): the element envelope."""
    document: dict = json_answer(dict(ResultBuilder.element(result, analyzer.path)))
    return document


# A markdown section this long that has subsections is shown as its own body plus the
# subsection outline. Sections are short (median 20 lines, p90 52 in the 2026-10-01
# census); the ones past this are an H1 that is the whole document.
COLLAPSE_MIN_LINES = 150


def collapse_large_section(analyzer, result: dict) -> None:
    """A large section with subsections: its own body, then its subsection outline (BACK-1626).

    `reveal doc.md "Title"` on an H1 returned the whole document (60-132 KB, which Claude
    Code saved to a file and previewed at 2 KB). The text under the heading itself is the
    part that is the section; the subsections are navigated. A heading with no text of its
    own shows the outline alone. The cut is disclosed as the one truncation on `source`
    with the line range that returns everything; an explicit --head/--tail/--range skips
    this, since the caller already chose the lines, and so does a `:N-M` line request. A multi-section result is not collapsed.
    """
    if 'sections' in result:
        return
    start, end = result['line_start'], result['line_end']
    if end - start + 1 < COLLAPSE_MIN_LINES:
        return
    headings = [h for h in analyzer._extract_headings() if start < h['line'] <= end]
    if not headings:
        return
    lines = result['source'].split('\n')
    body = lines[:headings[0]['line'] - start]
    while body and not body[-1].strip():
        body.pop()
    if len(body) == 1:
        body = []   # the heading line alone: the outline below is the answer
    result.update(source='\n'.join(body), headings=headings, collapsed=True,
                  line_end=start + max(len(body), 1) - 1)
    note_truncation(result, 'source', len(body), len(lines), 'collapse',
                    hint=f'own body and subsection outline; whole section: '
                         f'reveal {shlex.quote(to_posix(analyzer.path))} :{start}-{end}')


def cut_element(result: dict, head: Optional[int] = None, tail: Optional[int] = None,
                range_: Optional[tuple] = None) -> None:
    """Cut an extracted element's source for --head/--tail/--range, in place (BACK-1626).

    The flags were accepted and dropped here, so `reveal doc.md "Title" --head 30`
    printed the whole document. An element's lines are the list the flags count, as a
    file's functions are for its outline: `--head 30` is its first 30 lines, `--range
    10-20` its 10th to 20th. A multi-section result is cut as one run of lines. The cut
    is disclosed with the one truncation marker, on the `source` field. A range past the
    end keeps the element's span and shows 0 of its lines, as a file's lists do.
    """
    if not (head or tail or range_):
        return
    cause = 'head' if head else 'tail' if tail else 'range'
    parts = result.get('sections') or ([result] if 'source' in result else [])
    lines = [(i, part['line_start'] + n, text)
             for i, part in enumerate(parts) for n, text in enumerate(part['source'].split('\n'))]
    if not lines:
        return
    kept = slice_items(lines, head, tail, range_)
    if kept:
        owners = sorted({owner for owner, _, _ in kept})
        for i in owners:
            mine = [(number, text) for owner, number, text in kept if owner == i]
            parts[i].update(line_start=mine[0][0], line_end=mine[-1][0],
                            source='\n'.join(text for _, text in mine))
        if result.get('sections'):
            result['sections'] = [parts[i] for i in owners]
            result['line_start'] = parts[owners[0]]['line_start']
            result['line_end'] = parts[owners[-1]]['line_end']
    else:
        for part in parts:
            part['source'] = ''
    note_truncation(result, 'source', len(kept), len(lines), cause,
                    hint=f'counted in lines; drop --{cause} for the whole element')


def _output_section_outline(analyzer, result, element: str, output_format: str,
                            depth: Optional[int]) -> None:
    """`reveal doc.md "Section" --outline`: the headings inside that section, the
    way `reveal doc.md` lists the whole file's, so a large section can be
    surveyed before its text is read."""
    from .formatting import _format_markdown_headings  # noqa: I006 — circular avoidance

    if output_format == 'json':
        print(safe_json_dumps(attach_provenance(element_document(analyzer, result))))
        return
    spans = ', '.join(f"{s['line_start']}-{s['line_end']}" for s in result.get('sections', [result]))
    print(f"{to_posix(analyzer.path)}:{spans} | {element}\n")
    print(f"Headings ({len(result['headings'])}):")
    _format_markdown_headings(result['headings'], Path(analyzer.path), output_format,
                              depth_override=depth)
    print(f"\n      reveal {shlex.quote(to_posix(analyzer.path))} {shlex.quote(element)}  # Extract the full section")


def _extract_hierarchical_element(analyzer, element: str):
    """Extract an element using hierarchical syntax (Class.method, Outer.Inner.method).

    Args:
        analyzer: TreeSitterAnalyzer instance
        element: Hierarchical element name like "MyClass.my_method"

    Returns:
        Element dict with name, line_start, line_end, source (and candidates
        when several definitions match) or None if not found
    """
    resolution = resolve_path(analyzer, element)
    if resolution is None:
        return None
    return _element_from_resolution(analyzer, resolution, element)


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


def _extract_element_at_line(analyzer, target_line: int):
    """Find the element containing the target line.

    Searches through the file structure to find an element (function, class, etc.)
    that contains the specified line number. For markdown files, finds the section
    containing the target line.

    Args:
        analyzer: File analyzer instance
        target_line: Line number to find element for (1-indexed)

    Returns:
        Element dict with name, line_start, line_end, source, or None
    """
    from ..treesitter import TreeSitterAnalyzer

    # Check for markdown files - find section containing line
    from ..analyzers.markdown import MarkdownAnalyzer
    if isinstance(analyzer, MarkdownAnalyzer):
        return _extract_markdown_section_at_line(analyzer, target_line)

    if not isinstance(analyzer, TreeSitterAnalyzer) or not analyzer.tree:
        return None

    best_match, best_span = None, None
    for node in _element_nodes(analyzer):
        # The element's own span (decorators, Dart bodies), not the bare
        # node's, so a decorator line finds its definition (BACK-1597).
        span = analyzer.element_span(node)
        if not (span['line_start'] <= target_line <= span['line_end']):
            continue
        if best_span is None or (
            span['line_end'] - span['line_start'] < best_span['line_end'] - best_span['line_start']
        ):
            best_match, best_span = node, span

    if best_match is None or best_span is None:
        return None

    name = _element_name(analyzer, best_match) or f"element@{target_line}"
    return {'name': name, **best_span}


def _extract_markdown_section_at_line(analyzer, target_line: int):
    """Find the markdown section containing the target line.

    Searches through headings to find the section that contains the target line.

    Args:
        analyzer: MarkdownAnalyzer instance
        target_line: Line number to find section for (1-indexed)

    Returns:
        Dict with name, line_start, line_end, source, or None
    """
    # The analyzer's heading index: ATX and setext, never a `# comment` in a code fence
    headings: list[dict[str, int | str]] = [
        {'line': line, 'level': level, 'name': title}
        for line, level, title in analyzer._heading_index()
    ]

    # A line past the end is not "in" the last section (BACK-1625).
    if not headings or target_line > len(analyzer.lines):
        return None

    # Find the heading that contains the target line
    # (last heading whose line <= target_line)
    containing_heading = None
    for h in headings:
        if cast(int, h['line']) <= target_line:
            containing_heading = h
        else:
            break

    if not containing_heading:
        return None

    # The analyzer's one section record, so a read by line names the same span and
    # heading path as a read by name (BACK-2838).
    section = analyzer._section(cast(int, containing_heading['line']),
                                cast(int, containing_heading['level']))
    return {'name': containing_heading['name'], **section}


def _extract_line_range(analyzer, start_line: int, end_line: int):
    """Extract a specific line range from the file.

    Args:
        analyzer: File analyzer instance
        start_line: Start line (1-indexed, inclusive)
        end_line: End line (1-indexed, inclusive)

    Returns:
        Element dict with name, line_start, line_end, source
    """
    try:
        with open(analyzer.path, 'r', encoding='utf-8') as f:
            lines = f.readlines()

        # Validate range; clamp end_line to actual file length
        if start_line < 1 or start_line > len(lines) or start_line > end_line:
            return None
        end_line = min(end_line, len(lines))

        # Extract lines (convert to 0-indexed)
        extracted = lines[start_line - 1:end_line]
        source = ''.join(extracted).rstrip('\n')

        return {
            'name': f'lines:{start_line}-{end_line}',
            'line_start': start_line,
            'line_end': end_line,
            'source': source,
        }
    except (OSError, ValueError) as e:  # unreadable or not UTF-8
        print(f"Warning: could not extract lines {start_line}-{end_line} from {to_posix(analyzer.path)}: {failure_of(e).cause}",
              file=sys.stderr)
        return None


def _extract_ordinal_element(analyzer, ordinal: int, element_type: Optional[str] = None):
    """Extract the Nth element of a given type (or dominant category).

    Args:
        analyzer: File analyzer instance
        ordinal: 1-indexed position (e.g., 3 for "3rd function")
        element_type: Optional element type (e.g., "function", "class").
                      If None, uses the file's dominant category.

    Returns:
        Element dict with name, line_start, line_end, source, or None
    """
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

    # Extract item at ordinal position
    item = items[ordinal - 1]
    return _build_element_from_item(analyzer, item, category, ordinal)


def _get_analyzer_structure(analyzer):
    """Get structure from analyzer, return None on failure."""
    try:
        structure = analyzer.get_structure()
        return structure if structure else None
    except Exception as e:  # boundary-ok: broad-except -- an analyzer is arbitrary per-language code; the failure is printed as a warning on stderr
        print(f"Warning: could not get structure for {getattr(analyzer, 'path', '<unknown>')}: {e}",
              file=sys.stderr)
        return None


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


def _build_element_from_item(analyzer, item: StructureItem, category: str, ordinal: int):
    """Build element dict from structure item.

    Args:
        analyzer: File analyzer instance
        item: Structure item dict
        category: Category name
        ordinal: Ordinal position

    Returns:
        Element dict with name, line_start, line_end, source
    """
    from ..treesitter import TreeSitterAnalyzer

    # Extract metadata
    name = item.get('name') or item.get('text') or item.get('title') or f'{category}@{ordinal}'
    line_start = item.get('line', item.get('line_start', 1))
    line_end = item.get('line_end', line_start)

    # The same span every other extraction route returns (rule 9: the read is the
    # whole unit, so its first line, last line and text agree).
    if isinstance(analyzer, TreeSitterAnalyzer) and analyzer.tree:
        span = _span_for_item(analyzer, item, line_start)
        if span is not None:
            return {'name': name, **span}
    source = _read_lines(analyzer.path, line_start, line_end)

    return {
        'name': name,
        'line_start': line_start,
        'line_end': line_end,
        'source': source or '',
    }


def _names_match(element_name: Optional[str], outline_name: str) -> bool:
    """The outline lists `M.run`'s value as `run`; the binding name may carry its owner."""
    if not element_name:
        return False
    return element_name == outline_name or element_name.endswith('.' + outline_name)


def _span_for_item(analyzer, item, line_start):
    """The element span (`element_span`) of the structure item the outline lists at
    `line_start`, or None. The outline names the declaration line, so it is matched
    on `decl_line`: the span itself may start earlier, at the comment above."""
    name = item.get('name')
    bound_names = _bound_names(analyzer)
    for node in _element_nodes(analyzer):
        span = analyzer.element_span(node)
        if span['decl_line'] == line_start and (
                not name or _names_match(_element_name(analyzer, node, bound_names), name)):
            return span
    return None


def _read_lines(path, start_line, end_line):
    """Read lines from a file."""
    try:
        with open(path, 'r', encoding='utf-8') as f:
            lines = f.readlines()
        if start_line < 1 or end_line > len(lines):
            return None
        return ''.join(lines[start_line - 1:end_line]).rstrip('\n')
    except (OSError, ValueError) as e:  # unreadable or not UTF-8
        print(f"Warning: could not read lines {start_line}-{end_line} from {to_posix(path)}: {failure_of(e).cause}", file=sys.stderr)
        return None


def _next_element_line(analyzer, after_line: int) -> Optional[int]:
    """First line of the nearest outline item that starts after `after_line`.

    The "Nearby" breadcrumb points here so the suggested `:N` lands on a real
    element -- not on blank space between elements or past the end of the file.
    None when nothing follows (the last element of the file).
    """
    try:
        structure = _get_analyzer_structure(analyzer)
        if not structure:
            return None
        starts = [
            line
            for category, items in structure.items()
            if category != 'imports' and isinstance(items, list)
            for item in items
            if isinstance(item, dict)
            for line in [listed_item_line(item)]
            if line and line > after_line
        ]
    except Exception as e:  # boundary-ok: broad-except -- display hint only; the failure is printed as a warning on stderr
        print(f"Warning: could not find the next element: {e}", file=sys.stderr)
        return None
    return min(starts) if starts else None


def _output_sections(analyzer, path, name: str, sections, output_format: str, config=None):
    """Render several non-contiguous sections, each numbered from its own start line."""
    for i, section in enumerate(sections):
        start, end, source = section['line_start'], section['line_end'], section['source']
        if output_format == 'grep':
            for offset, line in enumerate(source.split('\n')):
                print(f"{to_posix(path)}:{start + offset}:{line}")
            continue
        if i:
            print()
        print(f"{to_posix(path)}:{start}-{end} | {_header_label(section, section.get('heading') or name)}\n")
        print(analyzer.format_with_lines(source, start))
    if output_format != 'grep':
        line_count = sum(s['line_end'] - s['line_start'] + 1 for s in sections)
        file_type = get_file_type_from_analyzer(analyzer)
        print_breadcrumbs('element', path, file_type=file_type, config=config,
                          element_name=name, line_count=line_count,
                          line_start=sections[0]['line_start'],
                          next_line=_next_element_line(analyzer, sections[-1]['line_end']))


def _header_label(record: dict, default: str) -> str:
    """What an extracted span's header names: a markdown section's place in the
    outline (``Guide::Upgrade::Notes``, BACK-2838), else *default*."""
    return record.get('heading_path') or default


def disclose_ambiguity(path: str, element: str, candidates: Sequence[dict]) -> None:
    """Tell the reader `element` matched several definitions (BACK-1400). A JSON answer carries it as one
    ``ambiguous_element`` entry of ``meta.warnings`` with every candidate and its address (BACK-2826: an element
    view's JSON lacked it and ``api.element`` printed it on the caller's stderr); any other answer prints
    ``ambiguity_note`` on stderr, so stdout stays the view or source alone."""
    if json_answer_running():
        record_warning({'type': 'navigation_warning', 'code': 'ambiguous_element',
                        'message': f"{ambiguity_summary(element, candidates)}; candidates gives the address of each.",
                        'candidates': [dict(c) for c in candidates]})
        return
    for line in ambiguity_note(path, element, candidates):
        print(line, file=sys.stderr)


def _output_result(analyzer, result, element: str, output_format: str, config=None):
    """Output extraction result in the requested format.

    Args:
        analyzer: File analyzer instance
        result: Extraction result dict
        element: Original element query string
        output_format: Output format (json, grep, or human)
        config: Optional RevealConfig instance
    """
    if output_format == 'json':
        print(safe_json_dumps(attach_provenance(element_document(analyzer, result))))
        return

    path = analyzer.path

    # get_element()-style results (e.g. CSV row lookup via BACK-666) are a flat
    # data dict, not an extracted code span -- no 'source'/'line_start' to render.
    if 'source' not in result and 'data' in result:
        row_number = result.get('row_number')
        label = f"row {row_number}" if row_number is not None else element
        print(f"{to_posix(path)} | {label}\n")
        for key, value in result['data'].items():
            print(f"  {key}: {value}")
        return

    line_start = result.get('line_start', 1)
    line_end = result.get('line_end', line_start)
    name = result.get('name', element)
    match_count = result.get('match_count')

    # BACK-1400: an ambiguous name used to return the first definition
    # silently. stderr keeps stdout the unchanged extracted source.
    if result.get('candidates'):
        disclose_ambiguity(path, element, result['candidates'])
    for term, candidates in result.get('term_candidates', {}).items():
        disclose_ambiguity(path, term, candidates)

    # Match count prefix for multi-section results
    if match_count and match_count > 1 and output_format not in ('json', 'grep'):
        shown = 'cut below' if truncations_of(result) else 'showing all'
        print(f"# {match_count} sections matched \"{name}\" — {shown}\n")

    sections = result.get('sections')
    if sections:
        _output_sections(analyzer, path, name, sections, output_format, config)
        return

    print(f"{to_posix(path)}:{line_start}-{line_end} | {_header_label(result, name)}\n")
    _print_element_body(analyzer, result, name, output_format, config)


def _print_collapsed_body(analyzer, result, source: str, line_start: int, output_format: str) -> None:
    """A collapsed section (collapse_large_section): its own body, then the subsection outline."""
    from .formatting import _format_markdown_headings  # noqa: I006 — circular avoidance

    path = analyzer.path
    if output_format == 'grep':
        for i, line in enumerate(source.split('\n') if source else []):
            print(f"{to_posix(path)}:{line_start + i}:{line}")
        return
    if source:
        print(analyzer.format_with_lines(source, line_start))
        print()
    print(f"Subsections ({len(result['headings'])}):")
    _format_markdown_headings(result['headings'], Path(path), output_format)


def _print_element_body(analyzer, result, name: str, output_format: str, config=None):
    """The extracted source with line numbers, then its label-only note and breadcrumbs.

    A --range past the element's end leaves no lines (BACK-1626): nothing is printed
    under the header, and the truncation note says 0 of N.
    """
    path = analyzer.path
    line_start = result.get('line_start', 1)
    line_end = result.get('line_end', line_start)
    source = result.get('source', '')
    if result.get('collapsed'):
        _print_collapsed_body(analyzer, result, source, line_start, output_format)
        return
    if not source and truncations_of(result):
        return

    # Source with line numbers
    if output_format == 'grep':
        for i, line in enumerate(source.split('\n')):
            line_num = line_start + i
            print(f"{to_posix(path)}:{line_num}:{line}")
        return
    formatted = analyzer.format_with_lines(source, line_start)
    print(formatted)

    # A heading with no body of its own: point at where the content is
    line_count = line_end - line_start + 1
    next_section = result.get('next_section')
    if next_section and result.get('label_only') and output_format not in ('json', 'grep'):
        print(f"\n⚠ Short result ({lines_label(line_count)}) — this section is a label only.",
              file=sys.stderr)
        print(f"   Next section: {next_section['name']} (line {next_section['line']})",
              file=sys.stderr)

    # Navigation hints
    file_type = get_file_type_from_analyzer(analyzer)
    print_breadcrumbs('element', path, file_type=file_type, config=config,
                     element_name=name, line_count=line_count, line_start=line_start,
                     next_line=_next_element_line(analyzer, line_end))
