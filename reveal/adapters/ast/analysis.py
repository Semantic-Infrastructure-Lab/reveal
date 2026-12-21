"""File analysis and structure extraction for AST adapter."""


import logging
import os
import sys
import threading
from pathlib import Path
from typing import Callable, Dict, Iterator, List, Any, NamedTuple, Optional, Sequence, Set, Tuple, cast

from ...complexity import fallback_complexity
from ...core.definition_names import element_label
from ...reveal_types import StructureItem, WarningEntry, PathFailure
from ...utils.path_utils import (
    HiddenTally,
    _walk_code_files,
    hidden_entries_warning,
    tally_files_by_language,
    to_posix,
    traversal_failed_warning as traversal_failed_warning,
    failure_of,
    failure_records,
    analysis_skipped_warning as analysis_skipped_warning,
)
from ...utils.invocation_log import json_answer_running
from ...utils.results import PARSE_RECOVERED, outcome_of
from ...utils.causes import failure_cause
from ...utils.parallel import chunked, pool_worker_count, run_jobs

logger = logging.getLogger(__name__)



def _warn_failed(file_path: str, failure: str) -> None:
    """The per-file stderr line; the disclosure that reaches a result is the caller's
    (StructureList.skipped, ImportAnalysis.structure_failures). Beside a JSON answer it is not
    printed: the JSON names the file (or, for a noun that does not read it, rightly leaves it out)."""
    if not json_answer_running():
        print(f"Warning: Failed to analyze {file_path}: {failure}", file=sys.stderr)


class WalkCensus(NamedTuple):
    """The files one directory walk kept, counted by language, and the entries it hid by cause (BACK-3002): what an
    answer about *directory* weights its confidence by, without walking the tree again."""
    directory: str
    per_language: Dict[str, int]
    hidden: Dict[str, int]


class StructureList(List[Dict[str, Any]]):
    """The structures ``collect_structures`` found, plus ``skipped``: ``(file, cause)``
    for every file whose analysis failed. A plain list read as "these are all the
    files", which a file missing for a failure also satisfies (BACK-1856).

    ``hidden`` counts what the walk left out by actionable cause and ``walked`` the code files
    it kept, so a walk that ``.gitignore``/``--exclude`` emptied is not a clean zero (BACK-2848)."""

    def __init__(self, *args: Any) -> None:
        super().__init__(*args)
        self.skipped: List[Tuple[str, str]] = []
        self.traversal_failures: List[PathFailure] = []
        self.hidden = HiddenTally()
        self.walked = 0
        self.scanned = 0
        self.directory: Optional[str] = None  # what a directory scan walked, and the code files it kept
        self.files: Sequence[Path] = ()

    def census(self) -> Optional[WalkCensus]:
        """The walk's language count; None for a scan that walked no directory."""
        if self.directory is None:
            return None
        counts = {language: found['count'] for language, found in tally_files_by_language(self.files).items()}
        return WalkCensus(self.directory, counts, dict(self.hidden))

    def adopt_walk(self, other: 'StructureList') -> None:
        """Take *other*'s walk facts (failures, hidden entries, kept files), not its structures."""
        self.skipped.extend(other.skipped)
        self.traversal_failures.extend(other.traversal_failures)
        self.hidden.update(other.hidden)
        self.walked += other.walked
        self.scanned += other.scanned

    def hidden_warning(self) -> Optional[WarningEntry]:
        """The shared ``scope_hidden`` warning when the walk kept no code file but hid some."""
        return hidden_entries_warning(self.hidden, self.walked)


def parse_recovered_warning(structures: Sequence[Dict[str, Any]]) -> Optional[WarningEntry]:
    """One ``parse_recovered`` meta warning for files whose syntax tree-sitter recovered
    from (BACK-1847): their elements are what survived, so the list may be incomplete.
    None when every file parsed cleanly."""
    return recovered_files_warning(recovered_files(structures))


def recovered_files(structures: Sequence[Dict[str, Any]]) -> Tuple[str, ...]:
    """The '/'-spelled paths of the *structures* whose parse tree-sitter recovered (``parse_recovered``,
    BACK-1847), sorted: what an answer built from them carries to its ``parse_recovered`` warning."""
    return tuple(sorted(to_posix(s['file']) for s in structures if s.get('parse_recovered')))


def recovered_files_warning(paths: Sequence[str]) -> Optional[WarningEntry]:
    """The ``parse_recovered`` warning naming *paths* (up to five, then a count). None when empty."""
    paths = sorted(to_posix(f) for f in paths)
    if not paths:
        return None
    shown = paths[:5]
    more = f" and {len(paths) - len(shown)} more" if len(paths) > len(shown) else ''
    return {
        'type': PARSE_RECOVERED,
        'count': len(paths),
        'files': shown,
        'failures': failure_records([(f, None) for f in paths], cause=PARSE_RECOVERED),
        'message': f"{len(paths)} file(s) contain syntax tree-sitter could not read; their "
                   f"elements may be incomplete or wrong: {', '.join(shown)}{more}",
    }


def check_rules_failed_warning(paths: Sequence[str], consequence: str) -> Optional[WarningEntry]:
    """The ``check_rules_failed`` warning naming *paths* (up to five, then a count): files where a check
    rule raised, so its findings are missing. *consequence* says what that means for the answer. None
    when empty."""
    paths = sorted(to_posix(f) for f in paths)
    if not paths:
        return None
    shown = paths[:5]
    more = f" and {len(paths) - len(shown)} more" if len(paths) > len(shown) else ''
    return cast(WarningEntry, {
        'type': 'check_rules_failed',
        'count': len(paths),
        'files': shown,
        'failures': failure_records([(f, None) for f in paths], cause='check_rules_failed'),
        'message': f"{len(paths)} file(s) had check rules that could not run; {consequence}: "
                   f"{', '.join(shown)}{more}",
    })


def dropped_values_summary(structures: Sequence[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The declarations bound to a call that no file's rule listed as a function (BACK-2229), counted over
    *structures*: ``count``, up to five ``files``, and the callees, an import of the file apart from the rest.
    ``names`` (every declared name, for the absence check; not in the warning) is private. None when nothing was
    left out."""
    files: List[str] = []
    imported: Dict[str, int] = {}
    other: Dict[str, int] = {}
    names: List[str] = []
    count = 0
    for file_struct in structures:
        records = file_struct.get('function_values_dropped')
        if not records:
            continue
        files.append(to_posix(file_struct['file']))
        for record in records:
            count += 1
            names.append(record['name'])
            tally = imported if record['imported'] else other
            tally[record['callee']] = tally.get(record['callee'], 0) + 1
    if not count:
        return None
    def top(tally: Dict[str, int]) -> Dict[str, int]:
        return dict(sorted(tally.items(), key=lambda kv: (-kv[1], kv[0]))[:10])
    return {'count': count, 'file_count': len(files), 'files': sorted(files)[:5],
            'imported_callees': top(imported), 'other_callees': top(other), 'names': sorted(set(names))}


def function_values_dropped_warning(summary: Optional[Dict[str, Any]]) -> Optional[WarningEntry]:
    """One ``function_values_dropped`` meta warning from a ``dropped_values_summary``: not a loss of evidence,
    a statement of what the function-value rule left out, so a name that is missing may be one of them."""
    if not summary:
        return None
    named = ', '.join(f"{name} x{n}" for name, n in summary['imported_callees'].items())
    detail = f"; imported callees: {named}" if named else ''
    shown = ', '.join(summary['files'])
    more = f" and {summary['file_count'] - len(summary['files'])} more" if summary['file_count'] > len(summary['files']) else ''
    return cast(WarningEntry, {
        'type': 'function_values_dropped',
        'count': summary['count'],
        'files': summary['files'],
        'imported_callees': summary['imported_callees'],
        'other_callees': summary['other_callees'],
        'message': f"{summary['count']} declaration(s) bound to a call were not treated as functions in "
                   f"{summary['file_count']} file(s) ({shown}{more}){detail}; a function they define is missing "
                   f"from this answer (`const NAME = callee(fn)` is listed only when the file calls NAME)",
    })


def try_add_file_structure(file_path: str, structures: StructureList, outline: bool = False,
                           needle: Optional[str] = None, *, warn: bool = True,
                           count_scanned: bool = True) -> None:
    """Keep usable structure and attribute required loss in ``structures.skipped``.

    Args:
        file_path: Path to file to analyze
        structures: List to append structure to
        warn: Print the per-file stderr line for a failure. False for a scan the user
            did not ask for (the calls widening hint, BACK-2649); ``skipped`` still records it.
        count_scanned: Increment ``structures.scanned`` for analyzed files (BACK-2894).
            False when re-expanding an already-counted outline entry.
    """
    _record_outcome(structures, file_path, *analyze_file_outcome(file_path, outline, needle),
                    warn=warn, count_scanned=count_scanned)


def _record_outcome(structures: StructureList, file_path: str, structure: Optional[Dict[str, Any]],
                    failure: Optional[str], *, warn: bool, count_scanned: bool = True) -> None:
    """File one ``analyze_file_outcome`` answer in *structures* (``try_add_file_structure``)."""
    from ...registry import get_analyzer
    if failure:
        if warn:
            _warn_failed(file_path, failure)
        structures.skipped.append((file_path, failure))
    if structure:
        structures.append(structure)
        if count_scanned:
            structures.scanned += 1
    elif count_scanned and failure is None and get_analyzer(file_path) is not None:
        structures.scanned += 1


# A directory scan starts in this process, and hands the rest to a pool once it has parsed this many files
# and at least _POOL_MIN_REMAINING are left (BACK-3067). Counting parses, not files, keeps a warm scan, whose
# structures come from the disk cache, from paying for a pool it does not need. 100 is where spawn and
# forkserver (macOS, Windows, Python 3.14) break even; fork does at fewer.
_POOL_AFTER_PARSES = 24
_POOL_MIN_REMAINING = 100
_POOL_MAX_WORKERS = 8
_parses = threading.local()  # .count: files analyze_file_outcome parsed on this thread


# Facts of one file its scan adds to the structure, read while the file's parse is still in memory
# (calls: its import aliases). Module-level, so a pool worker can run it.
Annotator = Callable[[str], Dict[str, Any]]
_Outcome = Tuple[Optional[Dict[str, Any]], Optional[str]]


def _annotated_outcome(path: str, outline: bool, needle: Optional[str], annotate: Optional[Annotator]) -> _Outcome:
    structure, failure = analyze_file_outcome(path, outline, needle)
    if structure and annotate is not None:
        structure.update(annotate(path))
    return structure, failure


def _outcomes_of(job: Tuple[Sequence[str], bool, Optional[str], Optional[Annotator]]) -> List[_Outcome]:
    """``_annotated_outcome`` over one chunk of paths: the pool's unit of work."""
    paths, outline, needle, annotate = job
    return [_annotated_outcome(path, outline, needle, annotate) for path in paths]


def _file_outcomes(paths: Sequence[str], outline: bool, needle: Optional[str], annotate: Optional[Annotator] = None
                   ) -> Iterator[Tuple[str, Optional[Dict[str, Any]], Optional[str]]]:
    """``(path, structure, failure)`` per path, in order, whichever process read the file. A file lost
    with its pool worker is a failure naming the cause (``causes.EnvironmentalCause``), never a missing row."""
    workers = pool_worker_count(min(_POOL_MAX_WORKERS, os.cpu_count() or 1))
    parsed_before = getattr(_parses, 'count', 0)
    done = 0
    for path in paths:
        if (workers > 1 and len(paths) - done >= _POOL_MIN_REMAINING
                and getattr(_parses, 'count', 0) - parsed_before >= _POOL_AFTER_PARSES):
            break
        yield (path, *_annotated_outcome(path, outline, needle, annotate))
        done += 1
    jobs = [(chunk, outline, needle, annotate) for chunk in chunked(paths[done:], workers)]
    if not jobs:
        return
    for (chunk, *_), outcomes, error in run_jobs(_outcomes_of, jobs, workers, 'structure extraction'):
        if error is not None:
            outcomes = [(None, failure_cause(error))] * len(chunk)
        for path, outcome in zip(chunk, outcomes):
            yield (path, *outcome)


def collect_structures(path: str, outline: bool = False, needle: Optional[str] = None, *,
                       warn: bool = True, annotate: Optional[Annotator] = None) -> StructureList:
    """Collect structure data from file(s).

    Args:
        path: File or directory path
        warn: Print a stderr line per file that fails (``try_add_file_structure``)
        annotate: Adds its facts to each structure of a directory scan (``Annotator``)

    Returns:
        StructureList of structure dicts with file metadata; ``.skipped`` names the
        files whose analysis failed
    """
    structures = StructureList()
    path_obj = Path(path)

    if path_obj.is_file():
        structures.walked = 1
        try_add_file_structure(str(path_obj), structures, outline, needle, warn=warn)
    elif path_obj.is_dir():
        # The shared walk (BACK-1223): well-known non-project dirs, what git ignores
        # (BACK-1386; --no-gitignore turns that off), REVEAL_IGNORE and --exclude. Its own
        # os.walk also skipped *.egg-info, which holds packaging metadata, no code files.
        def on_error(error: OSError) -> None:
            structures.traversal_failures.append(failure_of(error))

        files = [fp for fp in _walk_code_files(path_obj, on_error=on_error, on_hidden=structures.hidden)
                 if is_code_file(fp)]
        paths = [str(fp) for fp in files]
        structures.walked = len(paths)
        structures.directory, structures.files = os.path.abspath(path), files
        for file_path, structure, failure in _file_outcomes(paths, outline, needle, annotate):
            _record_outcome(structures, file_path, structure, failure, warn=warn)

    return structures


def is_code_file(path: Path) -> bool:
    """Check if file is a code file we can analyze.

    Args:
        path: File path to check

    Returns:
        True if file has a code extension
    """
    # Derived from the analyzer registry — extensions whose CATEGORY == 'code'
    # plus all TREESITTER_EXTENSION_MAP keys (always programming languages).
    # Data/doc/config formats (.md, .json, .yaml, .toml, .csv, etc.) are
    # intentionally excluded — ast:// is for code structure, not data.
    from ...registry import file_extension, get_code_extensions
    # BACK-1257: the shared walker applies --exclude to every walk; a single file
    # handed in directly (not walked) still needs the check at the yield site. This is the one for ast://, and via collect_structures for
    # calls:// and hotspots://'s function list.
    from ...utils.exclusions import path_is_excluded
    if path_is_excluded(path):
        return False
    return file_extension(path).lower() in get_code_extensions()


def _add_function_metrics(element: Dict[str, Any], category: str, item: StructureItem, line: int,
                          line_count: int, analyzer) -> None:
    """Complexity, depth and call-graph fields of a function-like element, in place."""
    # Add complexity for functions/methods (and 'tests' — currently only Zig's
    # TestDecl blocks, which now carry 'calls' too; see zig.py/BACK-660 follow-on).
    if category not in ('functions', 'methods', 'tests'):
        return
    # Use complexity from item if available (tree-sitter calculated)
    # Otherwise calculate with heuristic
    element['complexity'] = item.get('complexity') or fallback_complexity(
        {'line': line, 'line_end': line + line_count - 1 if line_count else line,
         'line_count': line_count},
        getattr(analyzer, 'content', ''))
    element['depth'] = item.get('depth', 0)
    # Propagate call graph fields (Phase 1 data from tree-sitter)
    calls = item.get('calls', [])
    element['calls'] = calls
    element['called_by'] = item.get('called_by', [])


def create_element_dict(
    file_path: str,
    category: str,
    item: StructureItem,
    analyzer,
    metrics: bool = True,
) -> Dict[str, Any]:
    """Create element dict from analyzer item.

    Args:
        file_path: Source file path
        category: Element category (functions, classes, etc.)
        item: Item dict from analyzer
        analyzer: Analyzer instance for complexity calculation
        metrics: False for an outline item (BACK-1867), which carries no complexity, depth
            or calls: leave those fields out rather than computing a fallback.

    Returns:
        Element dict with standardized fields
    """
    # Format analyzers (TOML, ...) key their first line 'line_start'; reading only
    # 'line' put every TOML section at line 0 (BACK-1416).
    line = item.get('line') or item.get('line_start') or 0
    # Calculate line_count - functions have it, classes need computation
    line_count = item.get('line_count')
    if not line_count and item.get('line_end'):
        line_count = item.get('line_end', 0) - line + 1
    else:
        line_count = line_count or 0

    # For imports, use 'content' as the name since they don't have a 'name' field
    name = item.get('name', '')
    if category == 'imports' and not name and 'content' in item:
        name = item['content']

    element = {
        'file': file_path,
        'category': category,
        'name': name,
        'line': line,
        'line_count': line_count,
        'signature': item.get('signature', ''),
        'parameters': item.get('parameters'),
        'decorators': item.get('decorators', []),
        'bases': item.get('bases', []),
    }
    # A method is a function element with an owner (its class/struct/impl): what
    # ?type=method selects (BACK-2213). An owned function in a namespace or a function
    # body carries method: False and is not one (BACK-2283). An owned row's
    # qualified_name is the address `reveal FILE Owner.name` reads, as the outline labels it (BACK-2719).
    if item.get('owner'):
        element['owner'] = cast(Dict[str, Any], item)['owner']
        element['qualified_name'] = element_label(element)
        if item.get('method') is False:
            element['method'] = False
    # Propagate optional flags from the analyzer (e.g. TypeScript abstract classes).
    if item.get('is_abstract'):
        element['is_abstract'] = True
    # BACK-1286: implicit-invocation markers read by calls://?uncalled.
    for flag in ('is_test_callback', 'accessor', 'trait_impl'):
        if item.get(flag):
            element[flag] = cast(Dict[str, Any], item)[flag]

    if metrics:
        _add_function_metrics(element, category, item, line, line_count, analyzer)

    return element



_MODULE_CALL_FAMILIES = frozenset({'python', 'js', 'php', 'ruby'})
# Families whose anonymous functions no listed scope owns count as the module's (Ruby blocks never were skipped).
_ANONYMOUS_SCOPE_FAMILIES = frozenset({'js', 'python', 'php'})


def _in_function_decorator(node: Any, get_text: Callable) -> bool:
    """Whether *node* sits in the decorator of a Python function: those calls are the decorated function's
    (BACK-731), so the module does not report them too (BACK-2782). A class decorator stays the module's."""
    while node is not None:
        if node.type == 'decorator':
            decorated = node.parent
            definition = decorated.child_by_field_name('definition') if decorated is not None else None
            return definition is not None and definition.type == 'function_definition'
        node = node.parent
    return False


def module_call_sites(file_path: str, analyzer, elements: Sequence[Dict[str, Any]] = ()) -> List[Dict[str, Any]]:
    """Script/block calls through the shared call collector; definitions keep their scopes.

    JS/TS, Python, PHP: an anonymous callback no listed function, method or class contains
    (``app.get('/', (req) => ...)``, ``setTimeout(() => ...)``, ``register(lambda: ...)``) is not a scope anyone
    reports, so its calls are the module's (BACK-2191, BACK-2232)."""
    from ...conventions import family_for_path
    from ...registry import file_extension, language_for_extension
    from ...core import get_tree
    from ...core.nav_calls import range_calls, DEFERRED_SCOPE_KINDS
    if family_for_path(file_path) not in _MODULE_CALL_FAMILIES:
        return []
    language = language_for_extension(file_extension(Path(file_path)))
    if language is None:
        return []
    tree = getattr(analyzer, 'tree', None) or get_tree(language, analyzer.content, filename=file_path)
    root = tree.root_node
    content = analyzer.content.encode('utf-8')
    def text(node):
        return content[node.start_byte:node.end_byte].decode('utf-8', errors='replace')
    implicit = analyzer._implicit_call_nodes(root) if hasattr(analyzer, '_implicit_call_nodes') else ()
    # Python's root node is 'module'; only children are excluded by range_calls.
    owned = _listed_scope_test(elements) if family_for_path(file_path) in _ANONYMOUS_SCOPE_FAMILIES else None
    return range_calls(root, 1, root.end_point.row + 1, text,
                       implicit_nodes=implicit, skip_kinds=DEFERRED_SCOPE_KINDS, include_jsx=True, owned_scope=owned,
                       skip_function_decorators=(language == 'python'))


_CLASS_FIELD_KINDS = frozenset({'public_field_definition', 'field_definition'})
_FUNCTION_VALUE_KINDS = frozenset({'arrow_function', 'function_expression', 'function', 'generator_function'})
# A field initialised by one of these holds an object, never a function: it is a call source (its
# initializer runs calls) but no call target (`static max = new OffsetPair(...)` is not what
# `Math.max(a, b)` calls, BACK-2581). Any other initializer (`debounce(fn)`) may return one.
_OBJECT_VALUE_KINDS = frozenset({'new_expression', 'object', 'array'})


def class_field_call_sites(file_path: str, analyzer) -> List[Dict[str, Any]]:
    """JS/TS: one record per class field whose initializer calls something (BACK-2230).

    A field holding a function is already listed as a method; any other field (``x = helper()``,
    ``_save = debounce(async () => ...)``) is a scope no one lists, so its calls had no caller."""
    from ...conventions import family_for_path
    from ...registry import file_extension, language_for_extension
    from ...core import get_tree, node_children
    from ...core.nav_calls import range_calls
    if family_for_path(file_path) != 'js':
        return []
    language = language_for_extension(file_extension(Path(file_path)))
    if language is None:
        return []
    tree = getattr(analyzer, 'tree', None) or get_tree(language, analyzer.content, filename=file_path)
    content = analyzer.content.encode('utf-8')
    def text(node):
        return content[node.start_byte:node.end_byte].decode('utf-8', errors='replace')
    out: List[Dict[str, Any]] = []
    stack = [tree.root_node]
    while stack:
        node = stack.pop()
        if node.type in _CLASS_FIELD_KINDS:
            value = node.child_by_field_name('value')
            name = node.child_by_field_name('name') or node.child_by_field_name('property')
            if value is not None and name is not None and value.type not in _FUNCTION_VALUE_KINDS:
                start = node.start_point.row + 1
                sites = range_calls(node, start, node.end_point.row + 1, text)
                if sites:
                    out.append({'name': text(name), 'line': start, 'sites': sites,
                                'callable': value.type not in _OBJECT_VALUE_KINDS})
            continue
        stack.extend(node_children(node))
    return out


def _listed_scope_test(elements: Sequence[Dict[str, Any]]):
    """Whether a deferred scope starts inside a listed function, method or class (its calls are that element's)."""
    spans = [(e['line'], e['line'] + max(e.get('line_count', 1), 1)) for e in elements
             if e.get('category') in ('functions', 'methods', 'classes') and 'line' in e]
    def owned(node) -> bool:
        line = node.start_point.row + 1
        return any(start <= line < end for start, end in spans)
    return owned


_SELF_QUALIFIERS = frozenset({'self', 'this', 'cls', 'super', 'Self'})
# A bare name leaf directly inside one of these is a parameter (Python `def f(json)` has no field on it,
# which `references._binding_kind` requires).
_PARAMETER_LIST_KINDS = frozenset({'parameters', 'lambda_parameters', 'formal_parameters', 'parameter_list'})


def _qualified_spans(elements: Sequence[Dict[str, Any]]) -> List[Tuple[int, int, Set[str]]]:
    """(first line, last line, call qualifiers) per element whose calls go through a qualifier."""
    spans = []
    for elem in elements:
        qualifiers = {c.split('.', 1)[0] for c in elem.get('calls') or [] if isinstance(c, str) and '.' in c}
        start, count = elem.get('line'), elem.get('line_count')
        if qualifiers - _SELF_QUALIFIERS and isinstance(start, int) and isinstance(count, int) and count > 0:
            spans.append((start, start + count - 1, qualifiers - _SELF_QUALIFIERS))
    return spans


def _declared_names(root: Any, content: bytes, wanted: Set[str],
                    min_line: int = 1, max_line: Optional[int] = None) -> List[Tuple[int, str]]:
    """(line, name) for every name leaf in ``wanted`` that declares the name: a parameter or a variable.

    Carries parent downward and filters by byte-encoded ``wanted`` + line span before calling
    ``_binding_kind``, avoiding upward ``.parent`` climbs and redundant decodes (BACK-2916)."""
    from ...core.treesitter_compat import node_children
    from ..calls.references import _binding_kind, _is_name_leaf
    wanted_bytes = {name.encode('utf-8') for name in wanted}
    declared: List[Tuple[int, str]] = []
    stack: List[Tuple[Any, Any]] = [(root, None)]
    while stack:
        node, parent = stack.pop()
        if node.end_point.row + 1 < min_line or (max_line is not None and node.start_point.row + 1 > max_line):
            continue
        children = node_children(node)
        if not children:
            if _is_name_leaf(node.type):
                raw = content[node.start_byte:node.end_byte]
                if raw in wanted_bytes:
                    if (parent is not None and parent.type in _PARAMETER_LIST_KINDS) or _binding_kind(node) is not None:
                        declared.append((node.start_point.row + 1, raw.decode('utf-8', errors='replace')))
        else:
            for child in reversed(children):
                stack.append((child, node))
    return declared


def shadowed_qualifiers(file_path: str, analyzer, elements: Sequence[Dict[str, Any]]) -> Dict[str, List[str]]:
    """Per element (keyed by its line), the call qualifiers it declares itself: a parameter or local
    variable ``src`` makes ``src.MapType()`` a method call on that value, whatever an import of ``src`` binds
    (BACK-2580: Go ``func f(src *types.Type)`` beside ``import "cmd/internal/src"``, Rust ``let iter`` beside
    ``use std::iter``). A declaration is a name leaf calls' reference scan classifies as binding
    (``references._binding_kind``), or a bare name in a parameter list, anywhere in the element's lines."""
    from ...registry import file_extension, language_for_extension
    from ...core import get_tree
    spans = _qualified_spans(elements)
    language = language_for_extension(file_extension(Path(file_path))) if spans else None
    if language is None:
        return {}
    tree = getattr(analyzer, 'tree', None) or get_tree(language, analyzer.content, filename=file_path)
    declared = _declared_names(
        tree.root_node, analyzer.content.encode('utf-8'),
        set().union(*(q for _, _, q in spans)),
        min_line=min(s for s, _, _ in spans),
        max_line=max(e for _, e, _ in spans),
    )
    shadows: Dict[str, List[str]] = {}
    for start, end, qualifiers in spans:
        names = sorted({name for line, name in declared if start <= line <= end and name in qualifiers})
        if names:
            shadows[str(start)] = names
    return shadows


def _with_shadows(elem: Dict[str, Any], shadowed: Dict[str, List[str]]) -> Dict[str, Any]:
    """The element plus the call qualifiers it declares itself, when it has any (BACK-2580)."""
    names = shadowed.get(str(elem.get('line')))
    return {**elem, 'shadows': names} if names else elem


def _site_call_lines(sites: List[Dict[str, Any]]) -> Dict[str, List[int]]:
    """callee -> the sorted lines of a scope's calls to it (a JSX use is no call): the ``call_lines`` a
    ``<module>`` or class-field source carries, in the shape the walk gives a function (BACK-2781)."""
    lines: Dict[str, Set[int]] = {}
    for site in sites:
        if site.get('relationship') != 'jsx_reference':
            lines.setdefault(site['callee'], set()).add(site['line'])
    return {callee: sorted(found) for callee, found in lines.items()}


def _class_field_sources(file_struct: Dict[str, Any]):
    """One caller per class field whose initializer calls something (BACK-2230)."""
    for field in file_struct.get('class_field_call_sites', []):
        yield {'category': 'class_fields', 'name': field['name'], 'line': field['line'], 'caller_kind': 'class_field',
               'calls': list(dict.fromkeys(s['callee'] for s in field['sites'])), 'call_sites': field['sites'],
               'call_lines': _site_call_lines(field['sites']), 'callable': field.get('callable', True)}


def _walk_call_lines(file_struct: Dict[str, Any], elem: Dict[str, Any]) -> Dict[str, List[int]]:
    """callee -> the lines of *elem*'s calls to it, as the call walk recorded them (BACK-2714)."""
    by_name = file_struct.get('function_call_lines', {}).get(str(elem.get('line')), {})
    lines: Dict[str, List[int]] = by_name.get(elem.get('name'), {})
    return lines


def _element_source(file_struct: Dict[str, Any], elem: Dict[str, Any], refs: List[Dict[str, Any]]) -> Dict[str, Any]:
    """One listed element as a call source: its call lines (the walk's, for every callee, a rendered
    name included), and the JSX names it renders when it renders any."""
    call_lines = _walk_call_lines(file_struct, elem)
    source = {**elem, 'call_lines': call_lines} if call_lines else elem
    references = [r for r in refs if r['owner'] == elem.get('name') and r['owner_line'] == elem.get('line')]
    if references:
        return {**source, 'calls': list(dict.fromkeys([*elem.get('calls', []), *(r['callee'] for r in references)])),
                'references': references, 'reference_only_calls': [r['callee'] for r in references if r['callee'] not in elem.get('calls', [])]}
    return source


def call_sources(file_struct: Dict[str, Any]):
    """Call/reference projection shared by callers, callees and trace. An element that calls
    carries ``call_lines`` (callee -> lines of its calls, BACK-2714)."""
    refs = file_struct.get('jsx_references', [])
    shadowed = file_struct.get('shadowed_qualifiers', {})
    for elem in file_struct.get('elements', []):
        yield _element_source(file_struct, _with_shadows(elem, shadowed), refs)
    yield from _class_field_sources(file_struct)
    sites = [s for s in file_struct.get('module_call_sites', []) if s.get('relationship') != 'jsx_reference']
    references = [r for r in refs if r['owner'] == '<module>']
    if sites or references:
        # A module's scope starts at line 1, the definition line every record names (BACK-2714, BACK-2781);
        # its calls' lines are call_lines.
        yield {'category': 'modules', 'name': '<module>', 'line': 1,
               'caller_kind': 'module', 'calls': list(dict.fromkeys(s['callee'] for s in [*sites, *references])),
               'call_sites': [*sites, *references], 'call_lines': _site_call_lines(sites), 'references': references,
               'reference_only_calls': [r['callee'] for r in references if r['callee'] not in {s['callee'] for s in sites}]}


def analyze_file(file_path: str) -> Optional[Dict[str, Any]]:
    """Analyze a single file and extract structure.

    Required loss is warned on stderr; surviving observations are retained. A
    caller that needs the failure alongside them uses ``analyze_file_outcome``.

    Args:
        file_path: Path to file

    Returns:
        Dict with file structure, or None if analysis fails
    """
    structure, failure = analyze_file_outcome(file_path)
    if failure:
        _warn_failed(file_path, failure)
    return structure


def _release_buffers(analyzer) -> None:
    """Free large per-file buffers held by the analyzer so directory scans (ast://, overview)
    don't accumulate memory proportional to all files."""
    analyzer.lines = []
    analyzer.content = ''
    if hasattr(analyzer, '_content_bytes'):
        analyzer._content_bytes = None


def _flatten_structure(file_path: str, structure: Dict[str, Any], analyzer, outline: bool) -> Dict[str, Any]:
    """A file's structure as the ``{'file', 'elements', ...}`` dict the ast:// and calls://
    adapters share. Only the file's own facts: where a call lands across files is calls://'s answer
    (BACK-2566)."""
    result: Dict[str, Any] = {'file': file_path, 'elements': []}
    if structure.get('_has_errors'):
        result['parse_recovered'] = True  # BACK-1847: the tree has syntax it could not read
    if structure.get('_dropped_function_values'):
        result['function_values_dropped'] = structure['_dropped_function_values']  # BACK-2229

    for category, items in structure.items():
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            result['elements'].append(create_element_dict(
                file_path, category, cast(StructureItem, item), analyzer, metrics=not outline))
    _disambiguate_shadowed_addresses(result['elements'])
    return result


def _disambiguate_shadowed_addresses(elements: List[Dict[str, Any]]) -> None:
    """When an unowned element shares its bare name with another element in the same file (e.g. top-level
    ``def format`` beside ``Formatter.format``), its bare name is ambiguous on element read; give it the
    unique ``:START-END`` address as ``qualified_name`` (BACK-2913)."""
    counts: Dict[str, int] = {}
    for elem in elements:
        if elem.get('category') == 'imports':
            continue
        name = elem.get('name')
        if name:
            counts[name] = counts.get(name, 0) + 1
    for elem in elements:
        if elem.get('category') == 'imports' or elem.get('qualified_name'):
            continue
        name = elem.get('name')
        line = elem.get('line')
        line_count = elem.get('line_count')
        if name and counts.get(name, 0) > 1 and line and line_count:
            elem['qualified_name'] = f':{line}-{line + line_count - 1}'


def _call_site_layer_complete(layer: Dict[str, Any], family: Optional[str]) -> bool:
    """A stored layer is whole: JS carries its JSX extras in the same entry or the layer is a miss."""
    if not isinstance(layer.get('module_call_sites'), list):
        return False
    if not isinstance(layer.get('shadowed_qualifiers'), dict):
        return False  # stored before locals shadowing an import were recorded (BACK-2580)
    if family == 'js' and not isinstance(layer.get('class_field_call_sites'), list):
        return False
    if family == 'js' and not all('callable' in f for f in layer['class_field_call_sites']):
        return False  # stored before fields recorded whether they hold a function (BACK-2581)
    # A layer stored while JSX call lines had their own owner also holds ``jsx_call_sites``: nothing reads
    # it since the walk owns every call line (BACK-2714), so it neither completes nor spoils the layer.
    return family != 'js' or isinstance(layer.get('jsx_references'), list)


def _add_call_sites(result: Dict[str, Any], file_path: str, analyzer) -> None:
    """Module-level and JSX call sites, for the adapters that read them (full scans only).

    The sites are file-local (content, language, grammar), so the structure entry that already
    persists this file's structure carries them too (BACK-1890): a hit parses nothing. Only a
    collection that finished without a recorded parse failure is stored."""
    from ...conventions import family_for_path
    # BACK-2714: each function's call lines, from the walk that built (or the entry that cached) the
    # structure, in every language; call_sources gives them to callers records.
    if hasattr(analyzer, 'function_call_lines'):
        result['function_call_lines'] = analyzer.function_call_lines()
    family = family_for_path(file_path)
    # Every language: only four have module-level sites, but all have shadowed qualifiers (BACK-3063).
    persist = hasattr(analyzer, 'load_call_site_layer')
    form = analyzer.call_site_form() if persist else ''
    if persist:
        layer = analyzer.load_call_site_layer(form)
        if layer is not None and _call_site_layer_complete(layer, family):
            result['module_call_sites'] = layer['module_call_sites']
            result['shadowed_qualifiers'] = layer['shadowed_qualifiers']
            if family == 'js':
                result['jsx_references'] = layer['jsx_references']
                result['class_field_call_sites'] = layer['class_field_call_sites']
            return
    result['module_call_sites'] = module_call_sites(file_path, analyzer, result['elements'])
    result['shadowed_qualifiers'] = shadowed_qualifiers(file_path, analyzer, result['elements'])
    if family == 'js':
        result['class_field_call_sites'] = class_field_call_sites(file_path, analyzer)
        from ..calls.references import jsx_component_references
        result['jsx_references'] = jsx_component_references(analyzer, result['elements'])
    if persist:
        stored = {'module_call_sites': result['module_call_sites'],
                  'shadowed_qualifiers': result['shadowed_qualifiers']}
        if family == 'js':
            stored.update(jsx_references=result['jsx_references'], class_field_call_sites=result['class_field_call_sites'])
        analyzer.store_call_site_layer(form, stored)


def _parser_failure(analyzer) -> Optional[str]:
    error = getattr(analyzer, 'parse_error', None)
    if error is None:
        return None
    return f"ParseError: {error or 'required parser failed without a message'}"


def _required_metadata_failures(structure: Dict[str, Any]) -> List[str]:
    if 'meta' not in structure:
        return []
    meta = structure['meta']
    if not isinstance(meta, dict) or not isinstance(meta.get('errors', []), list):
        return ['AnalysisError: malformed required analyzer metadata']
    failures = []
    for entry in meta.get('errors', []):
        if not isinstance(entry, dict) or not isinstance(entry.get('message'), str) or not entry['message'].strip():
            failures.append('AnalysisError: malformed required analyzer diagnostic')
        else:
            failures.append(f"AnalysisError: {entry['message']}")
    return failures


def _required_categories(analyzer) -> set[str]:
    from ...structure import _CATEGORY_MAP
    return set(_CATEGORY_MAP) | set(getattr(analyzer, 'DECLARATION_CATEGORIES', {}))


def _prepare_required_structure(structure: Any, analyzer) -> Tuple[Dict[str, Any], List[str]]:
    """Keep valid consumed records; metadata is not another element schema."""
    if not isinstance(structure, dict):
        return {}, [f'AnalysisError: analyzer returned {type(structure).__name__}, expected a structure mapping']
    prepared = dict(structure)
    failures = _required_metadata_failures(structure)
    for category in sorted(_required_categories(analyzer).intersection(structure)):
        items = structure[category]
        if not isinstance(items, list):
            prepared[category] = []
            failures.append(f'AnalysisError: required {category} collection is malformed')
            continue
        valid = [item for item in items if isinstance(item, dict)]
        if len(valid) != len(items):
            failures.append(f'AnalysisError: required {category} collection contains malformed records')
            prepared[category] = valid
    return prepared, failures


def _has_usable_observations(result: Dict[str, Any], analyzer) -> bool:
    categories = _required_categories(analyzer)
    named = any(item['category'] in categories and isinstance(item.get('name'), str) and item['name']
                for item in result['elements'])
    calls = any(isinstance(site.get('callee'), str) and site['callee']
                for site in result.get('module_call_sites', []))
    return named or calls


def _complete_structure(result: Dict[str, Any], file_path: str, analyzer,
                        outline: bool, needle: Optional[str]) -> Optional[str]:
    """Finish required projections without losing already extracted observations."""
    from ...core.treesitter_parse import GrammarUnavailable
    if outline:
        if needle is not None:
            result['name_in_text'] = needle in getattr(analyzer, 'content', '')
        return None
    try:
        _add_call_sites(result, file_path, analyzer)
    except GrammarUnavailable as exc:
        return _parser_failure(analyzer) or f'GrammarUnavailable: {exc}'
    return None


def _script_only_structure(file_path: str, analyzer) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """A file that lists no element can still call: a script of ``app.get(...)`` / ``setTimeout(...)`` lines holds
    module calls only (BACK-2191). Its structure is the module call sites, or nothing when it has none."""
    result: Dict[str, Any] = {'file': file_path, 'elements': []}
    failure = _complete_structure(result, file_path, analyzer, False, None)
    return (result if result.get('module_call_sites') else None), failure


def _analyzer_outcome(file_path: str, analyzer, outline: bool,
                      needle: Optional[str]) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    structure = analyzer.get_outline() if outline else analyzer.get_structure()
    if outcome_of(structure) == 'failed':
        return None, str(structure['error'])
    structure, failures = _prepare_required_structure(structure, analyzer)
    parse_failure = _parser_failure(analyzer)
    if parse_failure is not None:
        failures.append(parse_failure)
    if not structure:
        if failures:
            return None, '; '.join(failures)
        # Empty outlines may omit imports that the existing full scan counts.
        return analyze_file_outcome(file_path) if outline else _script_only_structure(file_path, analyzer)
    result = _flatten_structure(file_path, structure, analyzer, outline)
    completion_failure = _complete_structure(result, file_path, analyzer, outline, needle)
    if completion_failure is not None:
        failures.append(completion_failure)
    parse_failure = _parser_failure(analyzer)
    if parse_failure is not None and parse_failure not in failures:
        failures.append(parse_failure)
    failure = '; '.join(failures) or None
    return (result if failure is None or _has_usable_observations(result, analyzer) else None), failure


def analyze_file_outcome(file_path: str, outline: bool = False,
                         needle: Optional[str] = None) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """``(structure, failure)`` for one file, including returned required failures.

    A failure is attributed as ``"ErrorType: message"``. Usable observations may
    coexist with it; None without a failure means unsupported or clean empty work.

    ``outline=True`` (BACK-1867) builds the cheap form: elements located by name, line and
    decorators, with no metrics, calls, imports or call sites. It is only for
    deciding which files a query touches; ``needle`` records whether that text occurs in the
    file (``name_in_text``), for the imports an outline leaves out."""
    from ...registry import get_analyzer

    try:
        analyzer_class = get_analyzer(file_path)
        if not analyzer_class:
            return None, None

        analyzer = analyzer_class(file_path)
        try:
            return _analyzer_outcome(file_path, analyzer, outline, needle)
        finally:
            if getattr(analyzer, '_tree_parsed', False):
                _parses.count = getattr(_parses, 'count', 0) + 1
            _release_buffers(analyzer)

    except Exception as e:  # boundary-ok: broad-except -- any analyzer, any file: one file that cannot be analyzed must not end a directory scan; the failure is returned to the caller, which records the file (StructureList.skipped, ImportAnalysis.structure_failures) so its result can disclose the omission (BACK-1856)
        return None, failure_cause(e)
