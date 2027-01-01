"""Shared import graph projections, independent of query parsing and resource adapters."""
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import caveats, resolution, service
from .base import extension_detects_unused, get_extractor
from .types import ImportAnalysis, ImportGraph, LAZY_INCLUDE, LAZY_EXCLUDE
from ...conventions import conventions_for_path, same_package_families
from ...registry import file_extension, language_for_extension
from ...utils.exclusions import active_exclusions
from ...utils.path_utils import TestLayout, request_hidden_cause, to_posix, to_relative_display

SPRING_BOOT = 'Spring Boot'
_AUTOLOAD_REGIMES: Tuple[Tuple[str, str, str], ...] = (
    # (manifest filename, content substring to require (empty = presence-only), framework label)
    ('Gemfile', "gem 'rails'", 'Ruby on Rails'),
    ('Gemfile', 'gem "rails"', 'Ruby on Rails'),
    ('manage.py', '', 'Django'),
    ('artisan', '', 'Laravel'),
    ('pom.xml', 'org.springframework.boot', SPRING_BOOT),
    ('build.gradle', 'org.springframework.boot', SPRING_BOOT),
    ('build.gradle.kts', 'org.springframework.boot', SPRING_BOOT),
)


# Deep enough for a Java package directory (src/main/java/com/example/app/web/api) to reach its module's manifest.
_AUTOLOAD_REGIME_MAX_WALK_UP = 12


COHESION_DECLINED_REASON = 'same-package visibility'
COHESION_DECLINED_RULE = (
    'cohesion n/a (' + COHESION_DECLINED_REASON + '): a component with more than half its files in ' + ', '.join(same_package_families())
    + ' is not scored, because files of one package or module use each other without an import, so internal imports '
    'would read ~0 whatever the structure; other languages keep their number')


def _unused_not_checked(scanned_files) -> Dict[str, int]:
    tally: Dict[str, int] = {}
    for fp in scanned_files:
        if not extension_detects_unused(file_extension(fp)):
            ext = file_extension(fp).lower()
            tally[ext] = tally.get(ext, 0) + 1
    return dict(sorted(tally.items()))


def detect_autoload_regime(path: Path) -> Optional[Dict[str, str]]:
    """Return {'framework': ..., 'evidence': ...} if `path` -- or an ancestor,
    up to _AUTOLOAD_REGIME_MAX_WALK_UP levels up -- looks like a
    convention-autoloading project's root; None otherwise. See
    _AUTOLOAD_REGIMES for what's covered.

    Walks upward because a real invocation typically targets a subdirectory
    (`imports://app/models`, `architecture://src/entities`), not the project
    root where Gemfile/manage.py/artisan actually live -- checking only the
    exact queried path would silently miss the common case (confirmed: the
    due-diligence recipe this was filed against runs adapters against
    subdirectories routinely). Crossing into an unrelated enclosing project
    is possible but low-cost (an extra, still-true disclosure line) compared
    to the silent miss this fixes.
    """
    try:
        base = (path if path.is_dir() else path.parent).resolve()
    except OSError:
        return None
    seen_frameworks: Dict[str, str] = {}  # framework -> the manifest that names it
    current = base
    for _ in range(_AUTOLOAD_REGIME_MAX_WALK_UP):
        for filename, needle, framework in _AUTOLOAD_REGIMES:
            if framework in seen_frameworks:
                continue
            candidate = current / filename
            if not candidate.is_file():
                continue
            if not needle:
                seen_frameworks[framework] = filename
                continue
            try:
                if needle in candidate.read_text(errors='ignore', encoding='utf-8'):
                    seen_frameworks[framework] = filename
            except OSError:
                continue
        if seen_frameworks:
            break
        parent = current.parent
        if parent == current:
            break
        current = parent
    if not seen_frameworks:
        return None
    framework = sorted(seen_frameworks)[0]
    evidence = f"{seen_frameworks[framework]} ({framework.split()[-1].lower()} marker)"
    return {'framework': framework, 'evidence': evidence}


def _component_cohesion(internal: int, total: int, files) -> Optional[float]:
    """internal / (internal + outgoing), or None where the component's language makes it meaningless."""
    if _cohesion_declined(files):
        return None
    return internal / total if total > 0 else 0.0


def _cohesion_fields(cohesion: Optional[float]) -> Dict[str, Any]:
    """The row's cohesion, rounded, or its decline: ``cohesion: None`` and ``cohesion_reason``."""
    if cohesion is None:
        return {'cohesion': None, 'cohesion_reason': COHESION_DECLINED_REASON}
    return {'cohesion': round(cohesion, 3)}


def _cohesion_declined(files) -> bool:
    """Whether a component's files are mostly (strictly more than half) in a same-package-visibility language."""
    same = sum(1 for f in files if conventions_for_path(str(f)).same_package_visibility)
    return 2 * same > len(files)


def _component_members(dir_files: Dict[Path, set]) -> Dict[Path, Path]:
    """The one node-to-component map: resolved graph node -> the component directory (as spelled in
    ``dir_files``) it belongs to. A file belongs to its parent's component; a directory node, the target a
    package-granularity import resolves to (Go's ``import "mod/pkg/b"`` is an edge to ``pkg/b``, BACK-553),
    belongs to the component of that same directory, so the edge counts as incoming there (BACK-2289).

    Keys are resolved (BACK-1246): some resolvers return absolute targets while the scanned files keep the
    invocation's spelling, and an unresolved comparison zeroed internal/cohesion for those languages.
    """
    members: Dict[Path, Path] = {}
    links: List[Tuple[Path, Path]] = []
    for directory in sorted(dir_files):
        members[directory.resolve()] = directory
        for f in sorted(dir_files[directory]):
            if f.is_symlink():
                links.append((f, directory))
            else:
                members[f.resolve()] = directory
    # A link and the file it points to resolve to one node. The file's own folder owns it; a link claims only a
    # target that is not itself scanned. Written last-wins over a set, the owner changed from run to run (BACK-3446).
    for f, directory in links:
        members.setdefault(f.resolve(), directory)
    return members


def _component_edges(graph: ImportGraph, dir_files: Dict[Path, set]) -> Tuple[Dict[Path, Dict[str, int]], Dict[Path, Dict[Path, int]]]:
    """Each edge of ``graph`` counted once through ``_component_members``: internal when both ends belong
    to one component, else outgoing at the importer's component (and a bridge count for the importer) and
    incoming at the target's. An end outside every component (outside the path, or never scanned)
    counts only at the other end."""
    from collections import defaultdict
    member_of = _component_members(dir_files)
    resolved: Dict[Path, Path] = {}

    def owner(node: Path) -> Optional[Path]:
        if node not in resolved:
            resolved[node] = node.resolve()
        return member_of.get(resolved[node])

    counts: Dict[Path, Dict[str, int]] = defaultdict(lambda: {'internal': 0, 'outgoing': 0, 'incoming': 0})
    bridges: Dict[Path, Dict[Path, int]] = defaultdict(lambda: defaultdict(int))
    for src, deps in graph.dependencies.items():
        src_component = owner(src)
        for dep in deps:
            dep_component = owner(dep)
            if src_component is not None and src_component == dep_component:
                counts[src_component]['internal'] += 1
                continue
            if src_component is not None:
                counts[src_component]['outgoing'] += 1
                bridges[src_component][src] += 1
            if dep_component is not None:
                counts[dep_component]['incoming'] += 1
    return counts, bridges


@dataclass(frozen=True)
class ImportView:
    """Domain rows/counts for one artifact and explicit presentation scope.

    Graphs are shared read-only. Request choices select views without entering build keys.
    The adapter owns URI validation, envelopes and display-path conversion.
    """
    analysis: ImportAnalysis
    target: Optional[Path]
    scan: Optional[resolution.ScanRoot]
    cap: Optional[int]
    lazy: Optional[str] = None
    tests: str = 'include'
    scope: str = 'path'
    top: Optional[int] = None
    test_layout: Optional[TestLayout] = None
    # The answer is about the files under the path alone (--external, --unused; BACK-2440): a focused build
    # may have read no others, so every count is of those files, whichever build answered.
    path_only: bool = False
    # This request's walk, which a ``path_only`` answer counts the path's unread code files from: a build's own
    # count covers whatever it read, so it would differ between a focused build and a cached whole one.
    walked: Tuple[Path, ...] = ()

    def __post_init__(self) -> None:
        if self.test_layout is None:
            target = self.target or Path('.').resolve()
            scan = self.scan
            layout = TestLayout.for_path(target, fallback_root=scan.root if scan else target,
                                         root_override=scan.override_used if scan else None)
            from ...config import RevealConfig
            object.__setattr__(self, 'test_layout', RevealConfig.get(layout.anchor).apply_test_layout(layout))

    def is_test(self, path: Path) -> bool:
        assert self.test_layout is not None
        return self.test_layout.is_test(path)

    def _lazy_mode(self, default: str) -> Tuple[str, bool]:
        return (default, True) if self.lazy is None else (self.lazy, False)

    def _tests_excluded(self) -> bool:
        return self.tests == 'exclude'

    def _scope_is_root(self) -> bool:
        return self.scope == 'root'


    def _graph(self) -> ImportGraph:
        if self.analysis.graph is None:
            raise ValueError('Import analysis requires a built graph before presentation')
        return self.analysis.graph

    def _edges(self, default: str, keep: Optional[Path] = None) -> ImportGraph:
        """The graph view an edge-derived answer counts: &lazy, else the view's default, then
        &scan-root containment (BACK-2251: an edge to a file outside the scan root is not counted), then
        &tests=exclude (importers under a test path dropped, ``path_utils.is_test_path``), then ``--exclude``:
        an excluded file is listed nowhere (BACK-2704), except *keep*, the file the request names."""
        view = self._graph().edge_view(self._lazy_mode(default)[0])
        if self.scan is not None:
            view = view.within_root(self.scan.root)
        excluded = self._excluded()
        view = view.without_targets(lambda target: target != keep and excluded(target))
        assert self.test_layout is not None
        return view.without_test_importers(self.test_layout) if self._tests_excluded() else view

    def counted_files(self) -> set:
        """The scanned files this answer's facts cover: all of them, or the path's own (``path_only``)."""
        files = self.analysis.scanned_files
        return {f for f in files if self._in_scope(f)} if self.path_only else files

    def _unsupported(self) -> Dict[str, int]:
        """Code files no extractor reads, by extension, among the files the answer counts."""
        if not self.path_only:
            return self.analysis.unsupported_extensions
        read = self.analysis.scanned_files | set(self.analysis.files_lost)
        counts: Dict[str, int] = {}
        for path in self.walked:
            if path not in read and self._in_scope(path):
                ext = file_extension(path).lower()
                counts[ext] = counts.get(ext, 0) + 1
        return counts

    def _excluded(self) -> Callable[[Path], bool]:
        """Whether ``--exclude`` hides a file from the report (BACK-2704)."""
        if self.scan is None or not active_exclusions()[1]:
            return lambda _path: False
        cause = request_hidden_cause(self.scan.root)
        return lambda path: cause(path) == 'exclude'

    def outside_root_edge_count(self) -> int:
        """The edges the answer left out because their target is outside the scan root (BACK-2251)."""
        return self._graph().outside_root_edges(self.scan.root) if self.scan is not None else 0

    def _base_dir(self) -> Path:
        target = self.target or Path('.').resolve()
        return target if target.is_dir() else target.parent

    def _in_scope(self, path: Path) -> bool:
        """Whether ``path`` is a row of this answer: every file under the scan root when the requested
        path is the scan root, else the requested file or files under the requested directory."""
        target = self.target
        if target is None or self.scan is None:
            return True
        if self.scan.source == 'path' or self.scan.root == target:
            return resolution.path_is_under(path, self.scan.root)
        return path == target or (target.is_dir() and resolution.path_is_under(path, target))

    def _resolved_at(self, cycles: bool = False) -> service.ResolvedAt:
        scan = self.scan or resolution.ScanRoot(self.target or Path('.').resolve(), 'path')
        wildcards, statements, importers = self._package_wildcards()
        return service.ResolvedAt(
            root=to_posix(os.path.relpath(scan.root, self._base_dir())), root_source=scan.source,
            scope=self.scope, tests=self.tests,
            gated=resolution.IMPORT_RECALL_GATED, cycles=cycles,
            outside_root=self._graph().outside_root_edges(scan.root),
            package_wildcards=wildcards, wildcard_statements=statements, wildcard_importers=importers,
            requested_packages=self._requested_packages() if wildcards else ())

    def _package_wildcards(self) -> Tuple[Tuple[Tuple[str, int], ...], int, int]:
        """The in-tree package wildcards the cascade recorded (BACK-2506): (package, importer files)
        most-imported first, the statement count and the distinct importer files. Importers under a
        test path are dropped when the answer drops test importers."""
        recorded = getattr(self.analysis.resolution, 'package_wildcards', None) or {}
        counted: Dict[str, Dict[Path, int]] = {}
        for package, importers in recorded.items():
            kept = {path: n for path, n in importers.items() if not (self._tests_excluded() and self.is_test(path))}
            if kept:
                counted[package] = kept
        ranked = tuple(sorted(((pkg, len(files)) for pkg, files in counted.items()), key=lambda row: (-row[1], row[0])))
        distinct = {path for files in counted.values() for path in files}
        return ranked, sum(sum(files.values()) for files in counted.values()), len(distinct)

    def _requested_packages(self) -> Tuple[str, ...]:
        """The packages the requested file declares, when the request names one file."""
        target = self.target
        if target is None or not target.is_file():
            return ()
        declared = getattr(get_extractor(target), 'extract_namespaces', None)
        return tuple(declared(target)) if declared is not None else ()

    def _edge_rule(self, default: str, subject: str, *, tests_counted: bool = True,
                   cycles: bool = False, rows: Optional[str] = None) -> Dict[str, Any]:
        """The rule (JSON and text) of an answer counted on ``self._edges(default)``; *rows*: ``service.edge_rule``."""
        lazy, lazy_default = self._lazy_mode(default)
        rule = service.edge_rule(
            self._graph(), lazy, lazy_default=lazy_default, subject=subject,
            scope='scan_root' if self._scope_is_root() else 'scanned_path',
            tests_counted=tests_counted and not self._tests_excluded(),
            resolved_at=self._resolved_at(cycles), counted=self._edges(default),
            scanned=self.analysis.scanned_files, rows=rows)
        assert self.test_layout is not None
        rule['test_scope'] = self.test_scope()
        rule['text'] += service.test_scope_note(rule['test_scope'])
        return rule

    def test_scope(self) -> Dict[str, Any]:
        """Current immutable policy and observed scanned-source counts, before row cuts."""
        assert self.test_layout is not None
        result = self.test_layout.as_dict(self._base_dir())
        if self.test_layout.declaration is not None:
            files = self.counted_files()
            result['observed'] = {'scanned_files': len(files),
                                  'test_support_matches': sum(self.is_test(path) for path in files),
                                  'population': 'analysis.scanned_files',
                                  'bounded_by': self.cap}
        return result

    def _row_files(self, graph: ImportGraph) -> set:
        """The files an answer has rows for: every scanned file and every edge target (which may
        live outside the parse corpus), whichever view, so a row never vanishes with &lazy or
        &tests; under scope=root only those under the requested path. Never an excluded file (BACK-2704)."""
        files = self.analysis.scanned_files | set(graph.files.keys()) | set(self._graph().reverse_deps.keys())
        excluded = self._excluded()
        return {f for f in files if self._in_scope(f) and not excluded(f)}

    def _cycle_groups(self, graph: ImportGraph) -> List[List[Path]]:
        """Cycle groups of ``graph`` that hold a row of this answer (all of each group is shown)."""
        return [group for group in graph.find_cycle_groups() if any(self._in_scope(f) for f in group)]

    def _failures(self, failures: str) -> Tuple[List[Path], List[Path], Dict[str, int]]:
        """The failed and lost files an answer counts, and the outside-count field when it narrows them
        to the path (``get_metadata``'s ``failures='target'``)."""
        failed, lost = self.analysis.files_failed, self.analysis.files_lost
        if failures != 'target':
            return failed, lost, {}
        outside = {} if self.path_only else {
            'files_failed_outside_target_count': sum(1 for f in failed if not self._in_scope(f))}
        return ([f for f in failed if self._in_scope(f)], [f for f in lost if self._in_scope(f)], outside)

    def get_metadata(self, failures: str = 'scan') -> Dict[str, Any]:
        """Get metadata about import analysis.

        ``failures`` says which failed files the counts cover. ``'scan'`` (the default) is every file
        the scan could not read: a view that reads the whole graph (fan-in, cycles, importers) can miss
        an outside importer. ``'target'`` is for a view that lists only the imports of the files under
        the path: a failure outside the path cannot change it, so it is counted apart in
        ``files_failed_outside_target_count`` and does not make the answer incomplete (BACK-2438). It
        can hide a cycle, so with any failed file and no cycle seen ``has_cycles`` is None (BACK-2439).
        A ``path_only`` answer has neither: both need files it does not read (BACK-2440).
        """
        if not self.analysis.graph:
            return {'status': 'not_analyzed'}
        failed, lost, outside = self._failures(failures)

        in_scope = [imports for f, imports in self.analysis.graph.files.items() if self._in_scope(f)]
        counted = self.counted_files()
        return {
            'total_imports': sum(len(imports) for imports in in_scope),
            'total_files': len(in_scope),
            # Files actually scanned with a working extractor — distinct from
            # total_files (files that happen to have >=1 import statement).
            # A file with a supported language but zero imports (common in
            # older procedural PHP/Ruby, found via real WordPress source
            # during the BACK-431 feature-breadth pass) legitimately has
            # total_files == 0 despite being fully, correctly analyzed; the
            # text renderer needs this count to tell "clean" from "unchecked."
            'scanned_files': sum(1 for f in self.analysis.scanned_files if self._in_scope(f)),
            **self._cycle_facts(failures),
            'analyzer': 'imports',
            # Recognized code files whose language has no import extractor yet.
            'unsupported_extensions': dict(sorted(self._unsupported().items())),
            # BACK-1398: scanned files whose language has an import extractor but
            # no unused-import detection -- their 0 unused is "not checked".
            'unused_not_checked_extensions': _unused_not_checked(counted),
            # Files with a supported language that tree-sitter could not parse
            # (BACK-982) -- included in scanned_files but their imports/symbols
            # are incomplete, not confirmed-empty; has_cycles can under-report
            # when a cycle runs through one of these. Sorted+capped for stable,
            # bounded JSON/text output; the count alone (below) is exact.
            'extraction_diagnostics': {
                to_relative_display(fp, self.target): artifact.diagnostics
                for fp, artifact in self.analysis.extractions.items()
                if artifact.diagnostics and (not self.path_only or fp in counted)
            },
            # files_failed is every file whose imports may be incomplete; files_lost is
            # the subset a dead pool worker took down before it was parsed (BACK-1753).
            'files_failed_count': len(failed),
            'files_failed': sorted(str(fp) for fp in failed)[:50],
            'files_lost_count': len(lost),
            'files_lost': sorted(str(fp) for fp in lost)[:50],
            **outside,
            # BACK-1245: None on every corpus except a detected convention-
            # autoloading framework (Rails/Django/Laravel/Spring) -- see
            # detect_autoload_regime()/autoload_regime_warning() above.
            'autoload_regime': detect_autoload_regime(self.target) if self.target else None,
            # BACK-1054: the one file cap the walk ran under (&max_files) and what it kept.
            'scan_budget': self._scan_budget_dict(),
        }

    def _cycle_facts(self, failures: str) -> Dict[str, Any]:
        """``has_cycles`` and the edges it counts; nothing for a ``path_only`` answer."""
        if self.path_only:
            return {}
        cycles: Optional[bool] = len(self._cycle_groups(self._edges(LAZY_EXCLUDE))) > 0
        if failures == 'target' and not cycles and self.analysis.files_failed:
            # A cycle that was seen is real, but a failed file anywhere in the scan, outside the path
            # too, can hide one, so "no cycle" cannot be claimed (BACK-2439).
            cycles = None
        searched, unsearched = caveats.cycle_search_languages(
            language_for_extension(suffix) or suffix for suffix in {file_extension(f) for f in self.counted_files()})
        if unsearched and not searched and not cycles:
            cycles = None  # no cycle was looked for (BACK-3199)
        limits = {'known_limits': [caveats.cycles_not_searched(unsearched)]} if unsearched else {}
        # Cycles leave function-level imports out unless &lazy says otherwise (BACK-2077).
        return {'has_cycles': cycles, 'cycles_lazy': self._lazy_mode(LAZY_EXCLUDE)[0], **limits}

    def _scan_budget_dict(self) -> Dict[str, Any]:
        record = self.analysis.resolution
        accounting = record.scan_accounting if record is not None else None
        return {'scope': accounting.scope if accounting else 'source_candidates',
                'limit': self.cap,
                'total': accounting.total if accounting else None,
                'returned': accounting.returned if accounting else None,
                'exact': accounting.exact if accounting else None,
                'capped': bool(record.capped) if record is not None else False}

    def fan_in(self) -> Dict[str, Any]:
        """Rank files by fan-in (number of other files that import them).

        High fan-in = core abstractions (base classes, shared utils).
        Zero fan-in = entry points or dead code.
        """
        if not self.analysis.graph:
            return {'entries': [], 'total': 0}

        top = self.top

        graph = self._edges(LAZY_INCLUDE)
        # Union: all scanned files + files that appear as import targets (may live outside scan
        # root); every edge's target, whichever view, so a row never vanishes with &lazy.
        all_files = self._row_files(graph)
        entries: List[Dict[str, Any]] = sorted(
            [
                {
                    'file': str(f),
                    'fan_in': len(graph.reverse_deps.get(f, set())),
                    'fan_out': len(graph.dependencies.get(f, set())),
                }
                for f in all_files
            ],
            key=lambda e: (-e['fan_in'], -e['fan_out'], e['file']),
        )

        total = len(entries)
        if top and top > 0:  # a negative slice would drop the tail, not cap
            entries = entries[:top]

        return {
            'entries': entries, 'total': total,
            'edge_rule': self._edge_rule(LAZY_INCLUDE, 'fan-in and fan-out count static imports between'),
        }

    def entrypoints(self) -> Dict[str, Any]:
        """Return files with fan-in=0 — nothing imports them.

        These are unambiguously entry points (CLIs, test runners, scripts) or dead code.
        Sorted by fan-out descending: high fan-out = likely real entry point; low = likely dead code.

        BACK-1263: importers under a test root do not count toward fan-in here.
        The heuristic's own definition ("no one imports this" = "execution
        starts here") is falsified by the single most common non-caller
        importer, the test suite: a production entry point imported by its own
        tests (`from myapp.worker import main`) has fan-in > 0 and drops off
        the list, while leaf test files nothing imports flood the top sorted by
        fan-out, looking like a confident answer. Measured on a conventional
        src/ + tests/ layout: both real __main__-guarded entry points excluded,
        3 of the 4 reported were test files. A test importing a module is
        evidence that module is *testable*, not that something calls it.
        """
        if not self.analysis.graph:
            return {'entries': [], 'total_scanned': 0}

        graph = self._edges(LAZY_INCLUDE)

        scanned = self.analysis.scanned_files

        def _importers(f) -> set:
            # A scanned file is also imported by an edge to its directory node (Go package imports,
            # BACK-2498); a directory node or an outside target has only the edges that end at it.
            if f in scanned:
                return resolution.importer_nodes(graph, f)
            return set(graph.reverse_deps.get(f, set()))

        def _non_test_fan_in(f) -> int:
            return sum(1 for importer in _importers(f) if not self.is_test(importer))

        all_files = self._row_files(graph)
        candidates = [f for f in all_files if _non_test_fan_in(f) == 0]
        entries: List[Dict[str, Any]] = sorted(
            [
                {
                    'file': str(f),
                    'fan_out': len(graph.dependencies.get(f, set())),
                    # Kept visible rather than filtered out: a test file with
                    # no importers genuinely has fan-in 0, and dropping it
                    # silently would trade one wrong answer for another.
                    'is_test': self.is_test(f),
                    'test_only_importers': len(_importers(f)),
                }
                for f in candidates
            ],
            # Non-test files first: a production entry point is what the caller
            # asked for, and previously could not appear at all.
            key=lambda e: (e['is_test'], -e['fan_out'], e['file']),
        )

        response: Dict[str, Any] = {
            'entries': entries, 'total_scanned': len(all_files),
            'edge_rule': self._edge_rule(LAZY_INCLUDE, 'fan-in counts static imports between',
                                         tests_counted=False),
        }
        test_share = sum(1 for e in entries if e['is_test'])
        if entries and test_share:
            meta = response.setdefault('metadata', {})
            meta.setdefault('warnings', []).append({
                'type': 'test_files_in_entrypoints',
                'message': (
                    f'{test_share} of {len(entries)} entry points are test files '
                    f'(is_test=true). Nothing imports a leaf test file, so it '
                    f'satisfies the fan-in=0 definition without being a place '
                    f'execution starts.'
                ),
            })
        return response

    def components(self) -> Dict[str, Any]:
        """Score each directory as a component using import graph cohesion.

        Groups scanned files by immediate parent directory; a directory node (a Go package import's target)
        belongs to that directory's component (``_component_members``). For each directory:
        - internal: import edges where both source and target are in this directory
        - outgoing: import edges leaving this directory
        - incoming: import edges arriving from outside this directory
        - cohesion: internal / (internal + outgoing) — fraction of imports that stay local
        - top_bridge: file in this directory with most outgoing cross-boundary edges

        High cohesion = well-encapsulated component.
        Low cohesion = files import heavily outside — may not be a real component.
        """
        from collections import defaultdict

        if not self.analysis.graph:
            return {'components': [], 'total': 0}

        graph = self._edges(LAZY_INCLUDE)
        # Group scanned files by immediate parent — only analyze files within the scan root
        dir_files: dict = defaultdict(set)
        for f in self.analysis.scanned_files:
            if self._in_scope(f):
                dir_files[f.parent].add(f)

        counts, bridges = _component_edges(graph, dir_files)
        components = []
        for directory, file_set in dir_files.items():
            internal, outgoing, incoming = (counts[directory][k] for k in ('internal', 'outgoing', 'incoming'))
            bridge_counts = bridges[directory]
            total_out = internal + outgoing
            cohesion = _component_cohesion(internal, total_out, file_set)
            # BACK-1243: break ties deterministically -- max() over a dict
            # with equal-count keys otherwise depends on hash-seed-salted
            # dict iteration order (PYTHONHASHSEED), varying top_bridge
            # between runs on identical input. Sort by (count, path string)
            # so the highest count wins and ties resolve to the same file
            # every time.
            top_bridge = (
                str(max(bridge_counts.items(), key=lambda kv: (kv[1], str(kv[0])))[0])
                if bridge_counts else None
            )

            component = {
                'component': str(directory),
                'files': len(file_set),
                'internal': internal,
                'outgoing': outgoing,
                'incoming': incoming,
                **_cohesion_fields(cohesion),
                'top_bridge': top_bridge,
            }
            components.append(component)

        # Sort: measured cohesion descending (best-structured first), files descending as tiebreak.
        # A declined component has no number to rank by: it follows every measured one (never sorted as 0.00).
        components.sort(key=lambda c: (c['cohesion'] is None, -(c['cohesion'] or 0.0), -c['files'], c['component']))

        extra = {'cohesion_rule': COHESION_DECLINED_RULE} if any(c['cohesion'] is None for c in components) else {}
        return {
            'components': components, 'total': len(components), **extra,
            'edge_rule': self._edge_rule(LAZY_INCLUDE, 'internal, outgoing and incoming count static imports between'),
        }

    def circular(self) -> Dict[str, Any]:
        """Format circular dependency groups (one entry per SCC, not per simple path)."""
        if not self.analysis.graph:
            return {'cycles': []}

        graph = self._edges(LAZY_EXCLUDE)
        groups = self._cycle_groups(graph)
        cycle_paths = [
            [str(p) for p in graph.find_cycle_path(group)]
            for group in groups
        ]

        return {
            'cycles': [[str(p) for p in group] for group in groups],
            'cycle_paths': cycle_paths, 'count': len(groups),
            'edge_rule': self._edge_rule(LAZY_EXCLUDE, 'cycles use static imports between', cycles=True),
        }
