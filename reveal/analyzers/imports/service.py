"""Import analysis service: scope/files and resolution before adapter presentation.

Discovery stays in the shared file-index walker. This module owns graph assembly
and extractor resolution dispatch, rather than loading a resource adapter in the
analysis layer. The public analyze operation owns extraction/cache orchestration over that resolver.
The project-wide fallback cascade depends:// answers from is ``resolution.py``.
"""
import time
from contextlib import contextmanager
from copy import copy
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, Iterator, List, Optional, Tuple

from .base import get_extractor, get_all_extensions, scanned_rule_traits, has_type_only_imports
from . import build_cache, extraction as file_extraction, outside_inputs, resolution
from .file_index import under_directory
from ...core import disk_cache
from ...utils.exclusions import scope_cache_key
from ...utils.gitignore import gitignore_enabled
from .inputs import (ScanScope, ImportFileSet, ResolutionContext, discover, resolve_primary as resolve_primary,
                     resolve_targets, mark_structural)
from .types import LAZY_EXCLUDE, LAZY_INCLUDE, LAZY_MODES, LAZY_ONLY, ImportAnalysis, ImportGraph, ImportStatement
from ...registry import file_extension, language_for_extension, get_code_extensions


DEFAULT_FILE_CAP = 20000


def path_scope(root: Path, *, cap: Optional[int] = DEFAULT_FILE_CAP,
               focus: Optional[Path] = None, focus_only: bool = False) -> ScanScope:
    """The standard multi-language build scope, including unsupported-code coverage."""
    return ScanScope(root, frozenset(get_all_extensions()), get_code_extensions(), cap, focus,
                     focus_only=focus_only and focus is not None)


def subtree_scope(target: Path, *, resolve_root: Optional[Path] = None) -> ScanScope:
    """``path_scope`` for an answer about the files under ``target``, with module paths
    resolved from its project root (or ``resolve_root``), so a package directory keeps its own
    absolute imports (BACK-3098). Unlike ``project_scope`` nothing outside ``target`` is walked,
    so the file cap is spent on ``target`` alone."""
    scope = path_scope(target)
    if not target.is_dir():
        return scope
    # The climb alone, not ``choose_scan_root``: that names a root to walk, and nothing above is.
    root = resolve_root or resolution.resolve_project_root(target) or target
    return scope if root == target else replace(scope, resolve_root=root)


def project_scope(target: Path) -> ScanScope:
    """The scope for the imports of the files at ``target``, resolved as imports:// resolves them:
    the project root the shared climb chooses (``resolution.choose_scan_root``), so a tsconfig
    ``paths`` alias or a sibling package above ``target`` counts, and, when that root is above
    ``target``, a focused build (BACK-2565) that resolves only ``target``'s files. For a consumer
    that reads only those files' own imports (calls' callee resolution, BACK-2553). ``analyze``
    serves it from a cached whole-root build of the same tree when there is one."""
    root = resolution.choose_scan_root(target).root
    return path_scope(root, focus=None if root == target else target, focus_only=True)


@dataclass(frozen=True)
class ImportBuild:
    """One analysis plus fresh discovery and optional, uncached structure observations."""
    analysis: ImportAnalysis
    files: ImportFileSet
    structures: List[Dict[str, Any]] = field(default_factory=list)


def _scope_candidates(scope: ScanScope, files: ImportFileSet) -> List[Path]:
    candidates = list(files.candidates)
    focus = scope.focus
    if focus is not None and focus.is_file() and focus not in candidates and (
            file_extension(focus) in scope.extensions or file_extension(focus).lower() in scope.lowercase_extensions):
        candidates.append(focus)
    return candidates


def analyze(scope: ScanScope, *, on_file_processed: Optional[Callable[[Path], None]] = None,
            structure_reader: Optional[file_extraction.StructureReader] = None) -> ImportBuild:
    """Discover, extract and resolve one explicit build scope through the existing resolver.

    Callbacks disable graph reuse. A structure_reader must be picklable (normally a
    module-level function) when extraction uses a process pool; on_file_processed runs
    only in the parent, after each file, in discovery order. Structures live only on
    this returned build, never in the shared analysis cache.
    """
    cacheable_call = structure_reader is None and on_file_processed is None
    if cacheable_call:
        recalled = build_cache._recall_by_scope(scope)
        if recalled is not None:
            return ImportBuild(*recalled)
    files = discover(scope)
    candidates = _scope_candidates(scope, files)
    key = build_cache._graph_cache_key(candidates, files.index, scope.root, files.traversal_failures,
                                       scope.cap, scope.extensions,
                                       resolve_root=scope.resolve_root) if cacheable_call else None
    cached, key, variant, scope_key = _stored_build(scope, key, files)
    if cached is not None:
        return ImportBuild(cached, files)
    built = _extract_and_resolve(scope, files, candidates, structure_reader, on_file_processed)
    analysis = built.analysis
    resolved = analysis.resolution
    if key is not None and not resolved.traversal_failures:
        if analysis.cacheable:
            disk_cache.put(build_cache._ADAPTER_IMPORT_GRAPH_NAMESPACE, key, analysis)
        build_cache._remember_graph(scope.root, variant, analysis, scope_key=scope_key, files=files)
    return built


def _stored_build(scope: ScanScope, key: Optional[str], files: Optional[ImportFileSet] = None
                  ) -> Tuple[Optional[ImportAnalysis], Optional[str], Tuple[str, Any, bool], Optional[Tuple[Any, ...]]]:
    """The stored build that answers ``scope``, and the key, variant and scope_key a new build of it is
    stored under. A whole-root build of the same tree answers a focused request too (it resolved
    every file); a focused build is stored under its own key (BACK-2565), never served to a
    request that needs the whole graph."""
    variant = (key or '', scope_cache_key(), gitignore_enabled())
    can_scope_memo = files is not None and not files.traversal_failures
    whole_scope_key = build_cache._scope_memo_key(scope, focused=False) if can_scope_memo else None
    cached = build_cache._cached_graph(scope.root, key, variant, scope_key=whole_scope_key, files=files)
    if cached is not None:
        return cached, key, variant, whole_scope_key
    if scope.focus_only and key is not None:
        key = build_cache._focused_graph_key(key, scope.focus)
        variant = (key, *variant[1:])
        focused_scope_key = build_cache._scope_memo_key(scope, focused=True) if can_scope_memo else None
        cached = build_cache._cached_graph(scope.root, key, variant, scope_key=focused_scope_key, files=files)
        return cached, key, variant, focused_scope_key
    return cached, key, variant, whole_scope_key


def _extract_and_resolve(scope: ScanScope, files: ImportFileSet, candidates: List[Path],
                         structure_reader: Optional[file_extraction.StructureReader],
                         on_file_processed: Optional[Callable[[Path], None]]) -> ImportBuild:
    """The uncached build: project inputs, deterministic per-file extraction, then resolution."""
    started_ns = time.time_ns()
    focus = scope.focus
    analysis = ImportAnalysis()
    structures: List[Dict[str, Any]] = []
    resolver = resolution.ProjectResolver(cap=scope.cap, focus=focus, focus_only=scope.focus_only)
    resolver.result.scan_root = scope.root
    resolver.record_discovery(files)
    parse_corpus = [fp for fp in candidates if file_extension(fp) in scope.extensions]
    above = build_cache._files_up_to(scope.root, scope.resolve_root) if scope.resolve_root else []
    index = _with_manifests(files.index, above, parse_corpus)
    inputs = resolver.prepare(parse_corpus, scope.resolution_root, walked_root=scope.root, above=above)
    entries: Dict[Path, resolution.FileEntry] = {}
    extracted = _focused_candidates(candidates, focus) if scope.focus_only and focus is not None else candidates
    _process_extracted_files(analysis, structures, extracted, structure_reader, on_file_processed,
                             scope.extensions, scope.lowercase_extensions, inputs, entries)
    resolved = resolver.resolve_entries(scope.resolution_root, [fp for fp in parse_corpus if fp in entries],
                                        index, entries, inputs, walked_root=scope.root)
    if resolved.graph is not None:
        resolved.graph.outside_inputs = outside_inputs.read_by(
            resolved.graph, scope.root, scope.resolution_root, resolver.resolves, started_ns)
    analysis.graph = resolved.graph
    analysis.resolution = resolved
    analysis.resolved_at = focus if scope.focus_only else None
    return ImportBuild(analysis, files, structures)


def _with_manifests(index: Dict[str, List[Path]], above: List[Path], files: List[Path]) -> Dict[str, List[Path]]:
    """*index* plus the package manifests among *above* that a language of *files* finds by name
    (Dart's ``pubspec.yaml``), for a subtree resolved from its project (BACK-3098)."""
    if not above:
        return index
    extractors = {type(e): e for e in map(get_extractor, {file_extension(f): f for f in files}.values())}
    names = {getattr(getattr(e, 'spec', None), 'package_manifest_filename', None) for e in extractors.values()}
    widened = copy(index)
    for path in above:
        if path.name in names:
            widened[path.name] = [*widened.get(path.name, []), path]
    return widened


def _focused_candidates(candidates: List[Path], focus: Path) -> List[Path]:
    """What a focused build extracts, in walk order: every file at the focus, and outside it only
    a file whose language indexes declarations other files resolve through (C#/JVM namespaces,
    PHP packages, Swift modules, Ruby constants: ``resolution.indexes_project_declarations``)."""
    indexed: Dict[Tuple[type, int], bool] = {}

    def project_indexed(path: Path) -> bool:
        extractor = get_extractor(path)
        if extractor is None:
            return False
        kind = type(extractor), id(getattr(extractor, 'spec', None))
        if kind not in indexed:
            indexed[kind] = resolution.indexes_project_declarations(extractor)
        return indexed[kind]

    at_focus = under_directory(focus)
    return [fp for fp in candidates if at_focus(fp) or project_indexed(fp)]


def _process_extracted_files(
    analysis: ImportAnalysis,
    collected: List[Dict[str, Any]],
    candidates: List[Path],
    structure_reader: Optional[file_extraction.StructureReader],
    on_file_processed: Optional[Callable[[Path], None]],
    supported_exts: frozenset,
    code_exts: frozenset,
    inputs: Optional[resolution.ResolutionInputs] = None,
    entries: Optional[Dict[Path, resolution.FileEntry]] = None,
) -> List[ImportStatement]:
    """Run per-file extraction (parallel on large repos, else serial),
    consumed in candidate order so assembly is deterministic. Populates the analysis
    artifact and optional structure list and returns the collected import statements; with the cascade's
    *inputs*, each extracted file's ``FileEntry`` lands in *entries*.
    """
    files: List[Path] = []
    all_imports: List[ImportStatement] = []
    structures: List[Dict[str, Any]] = []
    unextractable: Dict[str, int] = {}
    failed_files: List[Path] = []
    lost_files: List[Path] = []
    structure_failures: List[Tuple[str, str]] = []

    for fp, imports, symbols, structure, extraction, structure_failure in file_extraction.recording_entries(
            file_extraction.extract_files(candidates, structure_reader, inputs), entries):
        if extraction is not None and extraction.worker_lost:
            # Lost before its extractor ran, so "no import extractor" is unknown for
            # it: failed either way, never silently unsupported (BACK-1752).
            if file_extension(fp) in supported_exts:
                files.append(fp)
                analysis.extractions[fp] = extraction
            failed_files.append(fp)
            lost_files.append(fp)
        elif file_extension(fp) in supported_exts:
            files.append(fp)
            if imports is not None:
                analysis.symbols_by_file[fp] = symbols
                all_imports.extend(imports)
            if extraction is not None:
                analysis.extractions[fp] = extraction
                if extraction.parse_failed:
                    failed_files.append(fp)
        else:
            ext = file_extension(fp).lower()
            if ext in code_exts:
                unextractable[ext] = unextractable.get(ext, 0) + 1
        if structure_reader is not None and structure:
            structures.append(structure)
        if structure_failure:
            structure_failures.append((str(fp), structure_failure))
        if on_file_processed:
            on_file_processed(fp)

    analysis.scanned_files = set(files)
    analysis.unsupported_extensions = unextractable
    collected.extend(structures)
    analysis.files_failed = failed_files
    analysis.files_lost = lost_files
    analysis.structure_failures = structure_failures
    return all_imports


def _build_namespace_index(
    files_and_extractors: List[Tuple[Path, Any]]
) -> Dict[str, List[Path]]:
    """namespace -> [declaring files], for languages where a qualified
    import names a namespace rather than one type (C#, BACK-544).

    Built only from extractors whose spec opts in
    (``resolve_namespaces``), so this is a no-op scan for trees with no
    such language present.
    """
    namespace_index: Dict[str, List[Path]] = {}
    for file_path, extractor in files_and_extractors:
        if not getattr(getattr(extractor, 'spec', None), 'resolve_namespaces', False):
            continue
        for ns in getattr(extractor, 'extract_namespaces')(file_path):
            namespace_index.setdefault(ns, []).append(file_path)
    return namespace_index


def resolve_graph(scope: ScanScope, files: ImportFileSet, analysis: ImportAnalysis) -> ImportAnalysis:
    """Resolve each file's imports to dependency edges (language-specific)."""
    if analysis.graph is None:
        raise ValueError('Import analysis requires an extracted graph before resolution')
    analysis.graph.traversal_failures = list(files.traversal_failures)
    target_path, file_index = scope.root, files.index
    # BACK-554: the namespace index (below) must be built from every
    # scanned file (`analysis.scanned_files`), not just `analysis.graph.files`
    # (files that themselves emitted >=1 import statement). A C# leaf
    # file with zero local `using` directives — the common shape for a
    # file that relies purely on a project-wide C# 10 `global using`, or
    # simply a class that imports nothing — never appears in
    # `analysis.graph.files` (ImportGraph.from_imports only registers files
    # present in the imports list), so its own `namespace X.Y` was
    # silently invisible to the namespace fan-out that resolves edges
    # *to* it: every C# file with no local usings was structurally
    # unreachable via `using`-of-a-namespace, regardless of how many
    # other files declared `using X.Y;`.
    files_and_extractors = [
        (fp, get_extractor(fp)) for fp in analysis.scanned_files
    ]
    namespace_index = _build_namespace_index(files_and_extractors)

    for file_path, extractor in files_and_extractors:
        # BACK-554: file_path may be a zero-import file (present now that
        # files_and_extractors is sourced from analysis.scanned_files, not
        # analysis.graph.files) — nothing to resolve *from*, but it still
        # needed to enter the namespace_index above so edges *to* it work.
        imports = analysis.graph.files.get(file_path, [])
        if not extractor:
            continue

        base_path = file_path.parent
        # Pass project root as an extra search path so absolute intra-project
        # imports resolve (e.g., `from db.session import X` from `api/routes.py`
        # finds `db/session.py` under the project root, not just under `api/`).
        # BACK-621: always include target_path even when it equals base_path
        # — GDScript's `project_relative_prefix` (`res://`) resolver never
        # falls back to base_path (project-root-relative, not file-relative),
        # so skipping target_path here left a root-level importer's `res://`
        # imports unresolvable with no search path at all. Harmless duplicate
        # root for every other resolver, which already tries base_path first.
        extra_paths = [target_path] if target_path.is_dir() else []
        # BACK-491/487/488: every generic (spec-based) extractor shares the
        # `resolve_import(..., file_index=...)` signature and benefits from the
        # prebuilt basename index — C/C++ include full-suffix matching and the
        # Java/PHP/Ruby/Swift/Kotlin dotted-name lookup alike. Bespoke
        # extractors (python/js/go/rust) have no `spec` and keep the 3-arg
        # signature, so gate the index-passing on spec presence.
        for stmt in imports:
            # TYPE_CHECKING imports never run, so they are no edge in any view. A
            # function-body (deferred/lazy) import (scope 'local', BACK-2076; a class
            # body, decorated or not, is 'module') is an edge, tagged with its scope
            # (BACK-2077): it runs only after every top-level import finished, so it
            # is the standard way to *break* a load-time cycle, and the cycle views
            # (imports:// ?circular, I002, which resolves here too, BACK-1723) leave it
            # out through ImportGraph.edge_view (BACK-445: registry.py's lazy
            # `from .analyzers.nginx import ...` exists "to avoid circular import").
            if stmt.is_type_checking:
                continue

            # BACK-1723: every file the statement loads, not only the primary
            # one -- `from pkg import b` (b a submodule) runs pkg/b.py at
            # startup, so it is a cycle edge; depends:// already used targets.
            # Skip self-references (e.g., logging.py importing stdlib logging
            # should not create logging.py → logging.py dependency)
            targets = [t for t in resolve_targets(
                stmt, extractor, ResolutionContext(base_path, tuple(extra_paths), file_index))
                if t != file_path]
            if targets:
                for resolved in targets:
                    analysis.graph.add_dependency(file_path, resolved, stmt.scope, type_only=stmt.type_only)
                    mark_structural(analysis.graph, extractor, file_path, resolved)
                analysis.graph.resolved_paths[stmt.module_name] = targets[0]
                # BACK-1193: carry the resolution onto the statement itself
                # (not just the module-name-keyed graph index) so per-import
                # consumers like deps:// can classify on resolution truth
                # instead of re-guessing from the raw module string.
                stmt.resolved_path = targets[0]
                continue

            # BACK-544: the single-file dotted match above only catches a
            # namespace that coincidentally names one matching file. The
            # common case — a namespace declared across several files —
            # needs the namespace index instead, fanning out to every
            # declaring file (skipping the importing file itself).
            if namespace_index and getattr(getattr(extractor, 'spec', None), 'resolve_namespaces', False):
                for target in getattr(extractor, 'resolve_namespace_targets')(stmt, namespace_index):
                    if target != file_path:
                        analysis.graph.add_dependency(file_path, target, stmt.scope, type_only=stmt.type_only)
                        mark_structural(analysis.graph, extractor, file_path, target)
                        stmt.resolved_path = target  # BACK-1193: any in-tree target proves intra-project

    return analysis


_LAZY_PHRASES = {
    LAZY_INCLUDE: 'function-level (lazy) imports included',
    LAZY_EXCLUDE: 'function-level (lazy) imports excluded',
    LAZY_ONLY: 'only function-level (lazy) imports',
}


@dataclass(frozen=True)
class ResolvedAt:
    """Where an imports:// answer was resolved and which rows it shows (BACK-1054), for its rule.

    ``root`` is the scan root as displayed (relative to the requested path), ``root_source``
    one of ``resolution.ROOT_SOURCES``, ``scope`` the request's ``&scope`` (``root``: rows under
    the requested path, edges from anywhere under the root; ``path``: the requested path is the
    root), ``tests`` its ``&tests``. ``gated`` names the languages a recall oracle scores; edges
    from any other language are named as not gated. ``cycles`` marks a cycle view, which leaves
    module and convention edges out. ``outside_root`` counts the edges whose target lies outside
    the scan root, which no count includes (BACK-2251). ``package_wildcards`` maps each in-tree
    package a wildcard import names to its importer count, ``wildcard_statements`` and
    ``wildcard_importers`` count those statements and their distinct files, and ``requested_packages`` names the packages the requested file declares
    (BACK-2506): no count includes a wildcard importer.
    """
    root: str
    root_source: str
    scope: str
    tests: str
    gated: frozenset
    cycles: bool = False
    outside_root: int = 0
    package_wildcards: Tuple[Tuple[str, int], ...] = ()
    wildcard_statements: int = 0
    wildcard_importers: int = 0
    requested_packages: Tuple[str, ...] = ()


_VIA_ORDER = ('direct', 'constant', 'namespace', 'member', 'module', 'convention')


def _outside_root_note(count: int) -> str:
    """The sentence naming the edges no count includes because their target lies outside the scan root."""
    return f' {count} edge(s) resolve outside the scan root, not counted.' if count else ''


def _ungated_note(languages: Iterable[str], edges: int) -> str:
    """The sentence naming the scanned languages no recall oracle gates (BACK-2703)."""
    languages = sorted(languages)
    if not languages:
        return ''
    return f' Not gated by default recall checks: {", ".join(languages)}, {edges} edge(s); treat those counts as unmeasured.'


def _unclassified_note(count: int, languages: Iterable[str]) -> str:
    """The sentence naming the edges whose import scope is unknown, and what each --lazy view does with them."""
    if not count:
        return ''
    return (f' Import scope is unknown for {count} edge(s) in {", ".join(languages)}: '
            'retained by --lazy include and --lazy exclude, and omitted by --lazy only.')


def test_scope_note(scope: Optional[Dict[str, Any]]) -> str:
    """The sentence naming the basis the test-path policy used (``edge_rule.test_scope``), which the rule text ends with."""
    return f" Test paths: {scope['basis']}; anchor {scope['anchor']}." if scope else ''


def _departing_test_scope_note(scope: Optional[Dict[str, Any]]) -> str:
    """The test-path basis when it departs from a selected project's default: no project boundary (the scan-root
    fallback: the scan root's own name counts as a test path, BACK-2391) or a declared test_layout (additional paths, or
    the whole scope by '.'). A fact of this request, so it stays in the text beside the rule pointer, as patches and
    surface keep it (BACK-2599)."""
    return test_scope_note(scope) if scope and (scope.get('include_anchor_name') or 'additional_paths' in scope) else ''


def _ungated_scanned(at: ResolvedAt, scanned: Iterable[Path]) -> set:
    """The languages of the scanned files that no recall oracle scores (BACK-2703)."""
    languages = {language_for_extension(file_extension(Path(f))) or Path(f).suffix for f in scanned}
    return languages - set(at.gated)


def _resolution_fields(graph: ImportGraph, at: ResolvedAt, scanned: Iterable[Path] = (),
                       rows: Optional[str] = None) -> Tuple[Dict[str, Any], str]:
    """The rule fields and text an answer resolved through the cascade adds: its root, scope and
    tests choice, how many counted edges each cascade stage found, and the ungated languages: those of the counted
    edges and of every *scanned* file, so a file that resolved no edge is not read as a measured zero (BACK-2703).
    *rows* says what a scan-root answer's rows are when they are not files under the requested path (an importers
    view lists importers from anywhere under the scan root, BACK-2778)."""
    via: Dict[str, int] = {}
    ungated: Dict[str, int] = {}
    for src, targets in graph.dependencies.items():
        language = language_for_extension(file_extension(src)) or src.suffix
        for dst in targets:
            tags = graph.edge_via.get((src, dst)) or {'direct'}
            first = next(tag for tag in _VIA_ORDER if tag in tags)
            via[first] = via.get(first, 0) + 1
            if language not in at.gated:
                ungated[language] = ungated.get(language, 0) + 1
    ungated = {**dict.fromkeys(_ungated_scanned(at, scanned), 0), **ungated}
    via = {tag: via[tag] for tag in _VIA_ORDER if tag in via}
    fields = {'root': at.root, 'root_source': at.root_source, 'scope_param': at.scope, 'tests_param': at.tests,
              'via': via, 'ungated_languages': sorted(ungated), 'ungated_edges': sum(ungated.values()),
              'outside_root_edges': at.outside_root}
    if at.scope != 'root':
        rows = 'the requested path is the scan root'
    elif rows is None:
        rows = 'rows are files under the requested path'
    text = f' Resolved at the scan root {at.root} ({at.root_source.replace("_", " ")}); {rows}'
    if via:
        text += '; edges by stage: ' + ', '.join(f'{tag} {n}' for tag, n in via.items())
    if at.cycles:
        text += '; module and convention edges never close a cycle'
    text += '.' + _outside_root_note(at.outside_root)
    text += _package_wildcard_disclosure(at, fields)
    text += _ungated_note(ungated, sum(ungated.values()))
    return fields, text


_WILDCARD_PACKAGES_SHOWN = 5
_PACKAGE_WILDCARD_RULE = ('a wildcard import whose prefix is a package some scanned file declares; '
                          'never expanded into edges (BACK-1711)')


def _package_wildcard_disclosure(at: ResolvedAt, fields: Dict[str, Any]) -> str:
    """What an answer left out by not expanding in-tree package wildcards (BACK-2506): sets
    ``fields['package_wildcards']`` and returns the sentence, or does nothing when there were none.
    Packages are listed by importer count, the first few by name."""
    if not at.package_wildcards:
        return ''
    packages = dict(at.package_wildcards)
    requested = {pkg: packages[pkg] for pkg in at.requested_packages if pkg in packages}
    fields['package_wildcards'] = {'statements': at.wildcard_statements, 'importers': at.wildcard_importers, 'packages': packages,
                 'requested_file': requested, 'rule': _PACKAGE_WILDCARD_RULE}
    return _wildcard_note(fields['package_wildcards'])


def _wildcard_note(wildcards: Dict[str, Any]) -> str:
    """The sentence of the ``package_wildcards`` facts: packages by importer count, the first few by name."""
    packages = wildcards['packages']
    shown = ', '.join(f'{pkg} ({n})' for pkg, n in list(packages.items())[:_WILDCARD_PACKAGES_SHOWN])
    rest = len(packages) - _WILDCARD_PACKAGES_SHOWN
    if rest > 0:
        shown += f' and {rest} more'
    text = (f' {wildcards["statements"]} in-tree package wildcard import(s) in {wildcards["importers"]} file(s) name a '
            f'package, not a file, and are not counted: importers, fan-in and cycles are lower bounds for '
            f'files in package(s) {shown} (wildcard importer files each).')
    for pkg, n in wildcards['requested_file'].items():
        text += f' This file\'s package {pkg} is wildcard-imported by {n} file(s) that no count here includes.'
    return text


def edge_rule_disclosures(rule: Optional[Dict[str, Any]]) -> List[str]:
    """The request-specific sentences of a counting rule, from its structured fields: edges of unknown import scope,
    edges outside the scan root, uncounted package wildcards, ungated languages and a test-path basis with no project
    boundary or a declared test_layout. A text answer that points at the rule (``edge_rule_fields``) keeps these visible (BACK-2599 note #1,
    BACK-2685); the rule's text states them too."""
    if not rule:
        return []
    notes = [_unclassified_note(rule.get('unclassified_edges', 0), rule.get('unclassified_languages', ())),
             _outside_root_note(rule.get('outside_root_edges', 0)),
             _wildcard_note(rule['package_wildcards']) if rule.get('package_wildcards') else '',
             _ungated_note(rule.get('ungated_languages', ()), rule.get('ungated_edges', 0)),
             _departing_test_scope_note(rule.get('test_scope'))]
    return [note.strip() for note in notes if note]


def _where_phrase(scope: str) -> str:
    return 'files under the scanned path' if scope == 'scanned_path' else 'files under the scan root'


def _tests_phrase(tests_counted: bool) -> str:
    return ', tests included' if tests_counted else ', importers under a test path not counted'


def _type_only_clause(graph: ImportGraph, at: Optional[ResolvedAt]) -> List[str]:
    """What the answer does with TypeScript type-only imports; nothing when no file could hold one."""
    if not has_type_only_imports(graph.files):
        return []
    return [f"TypeScript type-only imports {'excluded' if at is not None and at.cycles else 'included'}"]


def edge_rule(graph: ImportGraph, lazy: str, *, lazy_default: bool, subject: str,
              scope: str, tests_counted: bool = True, hint: Optional[str] = None,
              resolved_at: Optional[ResolvedAt] = None, counted: Optional[ImportGraph] = None,
              scanned: Iterable[Path] = (), rows: Optional[str] = None) -> Dict[str, Any]:
    """The counting rule of an edge-derived answer, for its JSON and its text (BACK-2077).

    ``lazy`` is the LAZY_MODES value the answer used and ``lazy_default`` whether the
    request left it to the view's default. ``subject`` names what is counted, ``scope``
    which files an edge may join ('scanned_path' or 'scan_root'). ``hint`` replaces the
    default pointer at the other ``--lazy`` values. Edges lacking qualified import scope
    are named and counted separately: include/exclude retain them and only omits them. ``resolved_at``
    (imports://) adds where the answer was resolved and its stage and gating counts over
    ``counted``, the view the answer counts (the graph itself when not given), and over the *scanned* files, whose
    languages are disclosed as ungated even when none resolved an edge (BACK-2703). *rows*: ``_resolution_fields``.
    """
    unclassified = graph.unclassified_edges()
    languages = sorted({language_for_extension(file_extension(src)) or src.suffix
                        for src, _target in unclassified})
    where = _where_phrase(scope)
    tests = _tests_phrase(tests_counted)
    source = 'default' if lazy_default else f'--lazy {lazy}'
    if hint is None:
        hint = _RULE_HINT.get()
    if hint is None:
        hint = 'other views: ' + ', '.join(f'--lazy {mode}' for mode in LAZY_MODES if mode != lazy)
    type_checking, _markers = scanned_rule_traits(graph.files)
    clauses = [f'{subject} {where}{tests}']
    if type_checking:
        clauses.append('TYPE_CHECKING imports excluded')
    clauses += _type_only_clause(graph, resolved_at)
    clauses.append(f'{_LAZY_PHRASES[lazy]} ({source})')
    text = f"Rule: {'; '.join(clauses)}; {hint}."
    text += _unclassified_note(len(unclassified), languages)
    rule = {
        'subject': subject,
        'lazy': lazy,
        'lazy_default': lazy_default,
        'lazy_source': source,
        'type_checking': 'excluded',
        'tests': 'included' if tests_counted else 'importers_not_counted',
        'scope': scope,
        'unclassified_edges': len(unclassified),
        'unclassified_languages': languages,
    }
    # A command composing imports answers (inside composed_rules) takes no &scope, &tests or &root
    # and keeps the rule it printed before: the resolution fields are imports://'s own.
    if resolved_at is not None and _RULE_HINT.get() is None:
        fields, more = _resolution_fields(graph if counted is None else counted, resolved_at, scanned, rows)
        rule.update(fields)
        text += more
    rule['text'] = text
    return rule


def _counting_view(rule: Dict[str, Any]) -> Tuple[Any, Any, Any]:
    """What makes two rules count different edges (the subject only names what is counted)."""
    return rule['lazy'], rule['tests'], rule['scope']


def fold_edge_rules(rules: Dict[str, Optional[Dict[str, Any]]], headline: str) -> Dict[str, Any]:
    """The rule fields of one answer made of several edge-derived sections (BACK-2087).

    ``rules`` maps each section to the ``edge_rule`` its formatter returned. ``headline`` is
    the section whose rule the answer leads with; a section that counts different edges
    (another ``&lazy`` view, tests not counted) keeps its own rule under ``edge_rule_sections``,
    so no number is read under a rule it was not counted by. An answer with no headline rule
    counted no edge and returns nothing.
    """
    head = rules.get(headline)
    if not head:
        return {}
    sections = {name: rule for name, rule in rules.items()
                if name != headline and rule and _counting_view(rule) != _counting_view(head)}
    return {'edge_rule': head, **({'edge_rule_sections': sections} if sections else {})}


def composed_rule_hint(noun: str) -> str:
    """The ``hint`` of a rule printed by a command that takes no ``--lazy`` itself (the default
    hint would point at a parameter that command rejects)."""
    return f'{noun} takes no --lazy; the same counts by view: reveal imports PATH --lazy include|exclude|only'


_RULE_HINT: ContextVar[Optional[str]] = ContextVar('edge_rule_hint', default=None)


@contextmanager
def composed_rules(noun: str) -> Iterator[None]:
    """Rules built inside this block point at ``reveal imports``' views, not at a ``--lazy`` that
    ``noun`` rejects: for a command that composes imports answers (BACK-2087). The scope ends with
    the block, so no later request reads it."""
    token = _RULE_HINT.set(composed_rule_hint(noun))
    try:
        yield
    finally:
        _RULE_HINT.reset(token)


def architecture_edge_rules(fan_in: Dict[str, Any], entrypoints: Dict[str, Any],
                            components: Dict[str, Any], circular: Dict[str, Any]) -> Dict[str, Any]:
    """``fold_edge_rules`` for the four imports answers architecture, overview and the
    architecture comparison are made of; fan-in leads, because its rule is the default one."""
    return fold_edge_rules({'fan_in': fan_in.get('edge_rule'), 'entrypoints': entrypoints.get('edge_rule'),
                            'components': components.get('edge_rule'), 'cycles': circular.get('edge_rule')},
                           'fan_in')


def edge_rule_fields(result: Dict[str, Any], prefix: str = '') -> Tuple[str, ...]:
    """The JSON paths of an answer's counting-rule sentences (``edge_rule.text``, then each section's), which a text
    answer names in its one ``Rules:`` pointer (``utils.warning_render.rule_text_lines``, BACK-2599/BACK-2685).
    *prefix*: where the answer nests its rules (overview: ``map.rules.``)."""
    if not result.get('edge_rule'):
        return ()
    sections = result.get('edge_rule_sections') or {}
    return (f'{prefix}edge_rule.text', *(f'{prefix}edge_rule_sections.{name}.text' for name in sections))
