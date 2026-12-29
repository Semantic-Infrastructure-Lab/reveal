"""Renderer for ast:// code query adapter."""


import re
import shlex
import sys
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple, cast

from reveal.reveal_types import ASTElement
from reveal.utils import print_json_result
from reveal.utils.formatting import lines_label

# Maps bare shorthand names users commonly try to the correct filter syntax
_FILTER_SHORTHANDS = {
    'functions': '--kind function',
    'function': '--kind function',
    'classes': '--kind class',
    'class': '--kind class',
    'methods': '--kind method',
    'imports': '--kind import',
}

# All keys that ast:// actually understands (the echo prints the canonical fields kind and nesting_depth)
_KNOWN_FILTER_KEYS = {'type', 'kind', 'method', 'name', 'complexity', 'size', 'lines', 'depth', 'nesting_depth', 'decorator', 'calls', 'callee_of', 'callers', 'has_annotations', 'param_type', 'return_type', 'reveal_type'}
# The keys the hint teaches: legacy spellings are refused with their own text, so the list names their replacements
# (type is kind; calls/callee_of are the calls noun; depth is nesting_depth) and never the old words (BACK-2654).
_TAUGHT_FILTER_KEYS = sorted((_KNOWN_FILTER_KEYS - {'type', 'calls', 'callee_of', 'depth'}) | {'kind'})
# Caveats true of every answer they appear on (any complexity filter, any row in a below-tier1 language): text prints
# them as one pointer line, request-specific warnings stay in the warning block (BACK-2599, BACK-2613 Q9).
_STANDING_RULE_TYPES = frozenset({'complexity_is_unweighted', 'degraded_language_conformance'})


_TYPED_FILES: ContextVar[Optional[str]] = ContextVar('ast_typed_files', default=None)


@contextmanager
def files_asked_as(option: Optional[str]) -> Iterator[None]:
    """While a path read answers its query, the ``file`` term's echo is the option that asked for it (``--ext py``)."""
    token = _TYPED_FILES.set(option)
    try:
        yield
    finally:
        _TYPED_FILES.reset(token)


def _echoed(query: Dict[str, Any]) -> str:
    """The ``Filter:`` line's terms."""
    from ...adapters.ast.params import echo_query
    option = _TYPED_FILES.get()
    terms = [option if option and field == 'file' else echo_query({field: condition}) for field, condition in query.items()]
    return ' AND '.join(terms) or 'none'


def _render_meta_warnings(data: Dict[str, Any]) -> None:
    """Print data's meta.warnings. BACK-1266: ast:// gained an
    'unfiltered_ranking' warning (BACK-1258) that only ever reached JSON —
    the text renderer never called this, the exact 'JSON honest, text drops
    caveats' defect BACK-1261/1262 fixed everywhere else that same session."""
    from reveal.utils.warning_render import render_meta_warnings
    render_meta_warnings(data, skip_types=_STANDING_RULE_TYPES)


def _print_rule_pointer(data: Dict[str, Any]) -> None:
    """The standing caveats as the one Rules pointer line; their full text stays in JSON meta.warnings (BACK-2599)."""
    from reveal.utils.warning_render import rule_text_lines
    for line in rule_text_lines(data, fields=(), standing_types=_STANDING_RULE_TYPES):
        print(line)


def render_ast_structure(data: Dict[str, Any], output_format: str) -> None:
    """Render AST query results.

    Args:
        data: AST query results from adapter
        output_format: Output format (text, json, grep)
    """
    if output_format == 'json':
        print_json_result(data)
        return

    # reveal_type mode: variable type-evidence view
    if data.get('type') == 'ast_reveal_type':
        _render_reveal_type(data, output_format)
        return

    # dict-heatmap / dict-schemas modes: untyped-dict ranking and clustering
    if data.get('type') == 'ast_dict_heatmap':
        _render_dict_heatmap(data, output_format)
        return
    if data.get('type') == 'ast_dict_schemas':
        _render_dict_schemas(data, output_format)
        return

    # Text/grep format
    raw_query = data.get('query')
    if isinstance(raw_query, dict):
        query = _echoed(raw_query)
    else:
        query = raw_query or 'none'
    total_files = data.get('total_files', 0)
    total_results = data.get('total_results', 0)
    results = data.get('results', [])

    if output_format == 'grep':
        # grep format: file:line:name
        for result in results:
            file_path = result.get('file', '')
            line = result.get('line', 0)
            print(f"{file_path}:{line}:{_row_name(result)}")
        return

    # Text format
    # len(results), not displayed_results: the router's --max-items/--head cut the
    # list after the adapter counted it. How to see the rest is the router's
    # truncation line (BACK-1059).
    displayed_results = len(results)

    _print_rule_pointer(data)
    print(f"AST Query: {data.get('path', '.')}")
    if query != 'none':
        print(f"Filter: {query}")
    print(f"Files scanned: {total_files}")
    if displayed_results < total_results:
        print(f"Results: {displayed_results} of {total_results}")
    else:
        print(f"Results: {total_results}")
    print()

    if not results:
        print("No matches found.")
        # Detect common shorthand filters and suggest corrections
        _suggest_filter_correction(query)
        # For single-file name searches, check if the term exists as a variable/constant
        _suggest_reveal_type_if_variable(query, data.get('path', ''))
        _render_meta_warnings(data)
        return

    # show=calls → call graph view
    show_mode = data.get('show_mode')
    if show_mode == 'calls':
        _render_call_graph(data)
        _render_meta_warnings(data)
        return

    _render_rows(results)
    _render_meta_warnings(data)


def _file_runs(results: List[Dict[str, Any]]) -> Optional[List[Tuple[str, List[Dict[str, Any]]]]]:
    """The rows as consecutive per-file runs in the answer's order, or None when a file's rows are not consecutive
    (rows sorted across files)."""
    runs: List[Tuple[str, List[Dict[str, Any]]]] = []
    for result in results:
        file_path = result.get('file', '')
        if runs and runs[-1][0] == file_path:
            runs[-1][1].append(result)
        elif any(seen == file_path for seen, _ in runs):
            return None
        else:
            runs.append((file_path, [result]))
    return runs


def _render_rows(results: List[Dict[str, Any]]) -> None:
    """Rows in the answer's order (B9): grouped under a File heading while each file's rows are consecutive; rows
    sorted across files print one per line with their file, never regrouped against the sort."""
    runs = _file_runs(results)
    if runs is None:
        for elem in results:
            _render_ast_element(cast(ASTElement, elem), with_file=True)
        print()
        return
    for file_path, elements in runs:
        print(f"File: {file_path}")
        for elem in elements:
            _render_ast_element(cast(ASTElement, elem))
        print()


def _row_name(elem: Dict[str, Any]) -> str:
    """The name a row prints: a member's address (``Outer.Inner.deep``, BACK-2719), else its own name.

    A shadowed free function's ``qualified_name`` is a ``:START-END`` address (BACK-2913), which names no one: the
    row prints the function's own name, and the line beside it is the address that reads it back (BACK-3215).
    """
    qualified = elem.get('qualified_name')
    if qualified and not str(qualified).startswith(':'):
        return str(qualified)
    return str(elem.get('name', ''))


def _render_ast_element(elem: ASTElement, *, with_file: bool = False) -> None:
    """Render a single AST element line; *with_file* names its file on the line (rows sorted across files)."""
    name = _row_name(cast(Dict[str, Any], elem))
    line = elem.get('line', 0)
    line_count = elem.get('line_count', 0)
    complexity = elem.get('complexity')
    where = f"{elem.get('file', '')}:{line}" if with_file else f":{line:>4}"
    if complexity:
        print(f"  {where}  {name} [{lines_label(line_count)}, complexity: {complexity}]")
    else:
        print(f"  {where}  {name} [{lines_label(line_count)}]")

    calls = elem.get('calls', [])
    called_by = elem.get('called_by', [])
    if calls:
        print(f"           calls:     {', '.join(calls)}")
    if called_by:
        print(f"           called by: {', '.join(called_by)}")


def _render_call_graph(data: Dict[str, Any]) -> None:
    """Render compact call graph view (show=calls)."""
    results = data.get('results', [])

    # Only show functions and methods — imports, classes, etc. have no call data
    callable_results = [
        e for e in results
        if e.get('category') in ('functions', 'methods')
    ]

    if not callable_results:
        print("No functions or methods found.")
        return

    # Group by file
    by_file: Dict[str, List[Dict[str, Any]]] = {}
    for elem in callable_results:
        fp = elem.get('file', '')
        by_file.setdefault(fp, []).append(elem)

    for file_path, elements in sorted(by_file.items()):
        print(f"Call Graph: {file_path}")
        print()
        for elem in elements:
            name = _row_name(elem)
            calls = elem.get('calls', [])
            called_by = elem.get('called_by', [])
            print(f"{name}")
            if calls:
                print(f"  └─calls──▶ {', '.join(calls)}")
            if called_by:
                print(f"  ◀─called─  {', '.join(called_by)}")
            if not calls and not called_by:
                print(f"  (no calls or callers within this file)")
            print()
        print()


def _print_capability_warnings(data: Dict[str, Any], output_format: str = 'text') -> None:
    """Preserve capability text and disclose hint census loss outside grep data."""
    from reveal.utils.warning_render import meta_warning_lines
    warnings = (data.get('meta') or {}).get('warnings') or []
    if output_format != 'grep':
        for warning in warnings:
            if str(warning.get('code', '')).startswith('W-CAP'):
                print()
                print(f"  ⚠ {warning['code']}: {warning['message']}")
    directory_warnings = [warning for warning in warnings
                          if warning.get('type') == 'analysis_incomplete'
                          and warning.get('unit') in ('directories', 'files')]
    for line in meta_warning_lines({'meta': {'warnings': directory_warnings}}):
        print(line, file=sys.stderr if output_format == 'grep' else sys.stdout)


def _has_warning_code(data: Dict[str, Any], code: str) -> bool:
    return any(warning.get('code') == code
               for warning in (data.get('meta') or {}).get('warnings') or [])


def _dict_source_incomplete(data: Dict[str, Any]) -> bool:
    """Distinguish analytical source loss from advisory language-hint loss."""
    from reveal.analyzers._python_dict_usage import DICT_SOURCE_WARNING_CODE
    return _has_warning_code(data, DICT_SOURCE_WARNING_CODE)


def _render_dict_heatmap(data: Dict[str, Any], output_format: str) -> None:
    """Render show=dict-heatmap bare-dict param ranking."""
    from reveal.adapters.ast.nav_dict_heatmap import render_dict_heatmap
    path = data.get('path', '.')
    results = data.get('results', [])
    unsupported_language = data.get('unsupported_language', '')

    if output_format == 'json':
        print_json_result(data)
        return

    if output_format == 'grep':
        for item in results:
            fields = ('file', 'line', 'function', 'param', 'key_count', 'source')
            print(':'.join(str(item.get(f, '')) for f in fields))
        _print_capability_warnings(data, output_format)
        return

    print(render_dict_heatmap(results, path, unsupported_language,
                              source_incomplete=_dict_source_incomplete(data)))
    _print_capability_warnings(data)


def _render_dict_schemas(data: Dict[str, Any], output_format: str) -> None:
    """Render show=dict-schemas implicit-schema clusters."""
    from reveal.adapters.ast.nav_dict_heatmap import render_dict_schemas
    results = data.get('results', [])

    if output_format == 'json':
        print_json_result(data)
        return

    if output_format == 'grep':
        for schema in results:
            for consumer in schema.get('consumers', []):
                fields = [str(consumer.get(f, '')) for f in ('file', 'line', 'function', 'param')]
                print(':'.join(fields + [schema.get('suggested_name', '')]))
        _print_capability_warnings(data, output_format)
        return

    print(render_dict_schemas(results, data.get('path', '.'), data.get('unsupported_language', ''),
                              source_incomplete=_dict_source_incomplete(data)))
    _print_capability_warnings(data)


def _render_reveal_type(data: Dict[str, Any], output_format: str) -> None:
    """Render reveal_type=<var> evidence view."""
    from reveal.adapters.ast.nav_reveal_type import TYPE_SOURCE_WARNING_CODE, render_type_evidence
    var_name = data.get('var_name', '?')
    path = data.get('path', '.')
    results = data.get('results', [])

    if output_format == 'grep':
        for ev in results:
            print(f"{ev.get('file', '')}:{ev.get('line', 0)}:{var_name}")
        _print_capability_warnings(data, output_format)
        return

    source_incomplete = _has_warning_code(data, TYPE_SOURCE_WARNING_CODE)
    print(render_type_evidence(var_name, results, path, source_incomplete=source_incomplete))
    print()
    consequence = 'displayed in the analyzed portion' if source_incomplete else 'found'
    print(f"  {len(results)} occurrence(s) {consequence}")
    print()
    print(f"  → Trace reads/writes: reveal file.py <function> --varflow {var_name}")
    print(f"  → Find functions:     reveal ast {shlex.quote(path)} --where param_type={var_name}")
    _print_capability_warnings(data)


def _suggest_reveal_type_if_variable(query: str, path: str) -> None:
    """When a name search on a single file finds nothing, check if the term exists in the file."""
    # Other predicates can exclude a real named element; zero is not name absence.
    if not query or query == 'none' or not path or ' AND ' in query:
        return
    file_path = Path(path)
    if not file_path.is_file():
        return
    match = re.search(r'\bname[~=!]+=?\s*(\S+)', query)
    if not match:
        return
    term = match.group(1).lstrip('^').rstrip('$')
    # Skip complex regex patterns (pipes, quantifiers, brackets)
    if re.search(r'[|+*?\\[\]{}()]', term):
        return
    try:
        content = file_path.read_text(errors='replace', encoding='utf-8')
    except OSError:
        return
    if term not in content:
        return
    print()
    suffix = file_path.suffix.lower()
    if suffix in ('.py', '.pyi'):
        print(f"Hint: '{term}' exists in this file but is not a named code element (function/class/struct).")
        print(f"  For variables and constants: reveal ast {shlex.quote(path)} --reveal-type {term}")
    else:
        print(f"Hint: '{term}' exists in this file but is not a named element.")
        print(f"  For text search: reveal {path} --grep '{term}'")


def _suggest_filter_correction(query: str) -> None:
    """Emit hints when the query contains known shorthands or unrecognized filter keys."""
    if not query or query == 'none':
        return
    # format_query produces "key op value" parts joined by " AND "
    # Extract the leading identifier from each part to get the field names used.
    # A key given twice prints twice (type!=method AND type==function, BACK-2307); hint it once.
    parts = [p.strip() for p in query.split(' AND ')]
    fields = list(dict.fromkeys(m.group(1) for p in parts for m in [re.match(r'^!?(\w+)', p)] if m))

    for field in fields:
        correction = _FILTER_SHORTHANDS.get(field.lower())
        if correction:
            print()
            print(f"Hint: '{field}' is not a valid filter. Did you mean '{correction}'?")
            print(f"  reveal ast PATH {correction}")
            return

    # Check for unknown keys not in any known set
    unknown = [f for f in fields if f.lower() not in _KNOWN_FILTER_KEYS and f.lower() not in _FILTER_SHORTHANDS]
    if unknown:
        valid = ', '.join(_TAUGHT_FILTER_KEYS)
        print()
        for key in unknown:
            print(f"Hint: '{key}' is not a recognized filter key.")
        print(f"  Valid keys: {valid}")
        print(f"  Run `reveal help://ast` for filter reference.")
