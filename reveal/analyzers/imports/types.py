"""Core types for import analysis.

Shared types used by both the import analysis framework and language extractors.
Extracted to a separate module to avoid circular imports.
"""

from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Dict, Iterator, List, Optional, Set, Tuple
import os
from collections import defaultdict, deque

from .unused import unused_entries
from ...core.node_taxonomy import LOCAL_SCOPE
from ...reveal_types import PathFailure
if TYPE_CHECKING:
    from ...utils.path_utils import TestLayout

# BACK-2077: which edges a graph view keeps, by the scope of the imports behind each edge.
# 'include' keeps every edge, 'exclude' the load-time ones (an edge with at least one import
# that is not function-level), 'only' the rest; exclude and only partition the edges.
LAZY_INCLUDE, LAZY_EXCLUDE, LAZY_ONLY = 'include', 'exclude', 'only'
LAZY_MODES = (LAZY_INCLUDE, LAZY_EXCLUDE, LAZY_ONLY)

# The ImportGraph.edge_via tags (resolution.VIAS) whose edges never close a cycle: a Swift
# `import Foo` names the whole module and a Zeitwerk edge a naming rule, not a file the
# importer loads. An edge with any other tag behind it still counts.
VIA_NOT_CYCLES = frozenset({'module', 'convention'})

# A path's (mtime in ns, size); None for one that is not there.
Stat = Optional[Tuple[int, int]]


@dataclass
class ImportStatement:
    """Single import statement in source file.

    Represents one import (e.g., 'import os' or 'from sys import path').
    """
    file_path: Path
    line_number: int
    module_name: str  # 'os', 'sys.path', './utils'
    imported_names: List[str]  # ['path', 'environ'] or ['*'] or []
    is_relative: bool  # True for './', '../', etc.
    import_type: str  # 'import', 'from_import', 'star_import'
    alias: Optional[str] = None  # 'np' in 'import numpy as np'
    is_type_checking: bool = False  # True if inside 'if TYPE_CHECKING:' block
    # BACK-2076: where the import sits, from node_taxonomy.edge_scope(): 'module' (file,
    # class or namespace body; runs when the file loads) or 'local' (a function or lambda
    # body). Positional, not a runtime claim. None: the extractor does not record it, or the
    # position confers no scope (Python, PHP, JavaScript/TypeScript/TSX, Rust, Lua, Zig,
    # GDScript and Scala record it; Ruby a bounded subset; the other languages do not yet).
    scope: Optional[str] = None
    # BACK-2076: True for a loader call (JS/TS `import()` and `require()`), False for a
    # declaration (Python `import`, ES `import`/`export ... from`, PHP namespace `use`).
    # PHP require/include are loader expressions too. None: not recorded.
    dynamic: Optional[bool] = None
    source_line: str = ""  # Full source line (for noqa comment detection)
    level: int = 0  # Relative import level: 0=absolute, 1='.', 2='..', etc.
    skip_unused: bool = False  # True when unused-detection is unreliable for this
                               # import (e.g. C/C++ #include, namespace/require imports)
    alt_names: Tuple[str, ...] = ()  # Other spellings the one bound name may take; a use
                               # of any counts (Go: the name is the target's `package`
                               # clause, which the import path only suggests -- BACK-1397)
    resolved_path: Optional[Path] = None  # Set by ImportsAdapter._resolve_dependencies
                               # once resolve_import() finds a real in-tree file for
                               # this statement. None means "did not resolve" — may
                               # still be a real external/stdlib package, never a
                               # positive local-file claim (BACK-1193).
    intra_verdict: Optional[bool] = None  # Set by the resolution pass for a statement with no edge
                               # (BACK-2550): the extractor's is_intra_project_import verdict, asked
                               # with the inputs resolution used (the importing file's directory,
                               # the scan's declared namespaces and package model). True: in-tree
                               # but unresolved; False: external; None: cannot tell. The
                               # per-import 'classification' reads this, never recomputes it.
    type_only: bool = False  # True for an import the compiler drops because it names only types
                                # (TypeScript `import type`, `import { type X }`, `export type`,
                                # `import('x').T`): an edge in every count, never a cycle's (BACK-3095).
    through_constant: bool = False  # The target path was built from a project constant
                               # (PHP define(), BACK-565): the edge's via is 'constant'.
    computed: bool = False  # The target is an expression whose value is not known (PHP
                               # `require $dir . '/x.php'`): module_name is its source text, and
                               # it never resolves (BACK-3198).


@dataclass
class ImportExtraction:
    """Complete per-file analysis artifact, persisted without selecting diagnostic fields."""
    imports: List[ImportStatement] = field(default_factory=list)
    parse_failed: bool = False
    # The file was never parsed: its pool worker died (BACK-1753). Also sets parse_failed
    # so every consumer that treats a failed file as incomplete keeps doing so.
    worker_lost: bool = False
    # The failure came from the environment, not the content: the file could not be read. The
    # OSError's type name (``PermissionError``), for the disclosure (BACK-2099). A later run can
    # succeed with the same mtime and size (chmod moves only ctime), so no stat-keyed cache may
    # keep it (BACK-2083).
    read_error: Optional[str] = None
    diagnostics: Dict[str, Any] = field(default_factory=dict)
    # The failure came from reveal's own machinery, not the content: the analyzer lookup raised,
    # or tree-sitter built no tree because the grammar could not be loaded (the language pack's
    # fetch or cache lock failed). Its one-line reason. Also not keyed by stat (BACK-2136).
    transient_error: Optional[str] = None

    @property
    def environmental(self) -> bool:
        return self.read_error is not None

    @property
    def cacheable(self) -> bool:
        """Whether this record is the file's answer for its stat key (BACK-2083, BACK-2136)."""
        return not (self.environmental or self.transient_error or self.worker_lost)


@dataclass
class ImportAnalysis:
    """Complete graph build artifact, before request-specific presentation."""
    graph: Optional['ImportGraph'] = None
    symbols_by_file: Dict[Path, Set[str]] = field(default_factory=dict)
    scanned_files: Set[Path] = field(default_factory=set)
    unsupported_extensions: Dict[str, int] = field(default_factory=dict)
    files_failed: List[Path] = field(default_factory=list)
    # The subset of files_failed lost to a dead pool worker rather than parsed with errors
    # (BACK-1753); includes code files with no import extractor (BACK-1752).
    files_lost: List[Path] = field(default_factory=list)
    # (file, "ErrorType: message") for files whose structure analysis raised under
    # collect_structures=True: absent from the structures, disclosed (BACK-1856).
    structure_failures: List[Tuple[str, str]] = field(default_factory=list)
    diagnostics: Dict[str, Any] = field(default_factory=dict)
    extractions: Dict[Path, ImportExtraction] = field(default_factory=dict)
    # The cascade's record (resolution.ProjectResolution: edge statements, honest-decline and
    # autoload counters) when the graph was resolved through it (imports://, BACK-1054).
    resolution: Any = None
    # Set by a focused build (ScanScope.focus_only, BACK-2565): only files at this path had their
    # imports resolved, and only they (plus declaration-indexed files outside it) were extracted.
    # None: every scanned file was.
    resolved_at: Optional[Path] = None

    @property
    def cacheable(self) -> bool:
        """Whether the build is the tree's answer: no file lost to a dead worker, none
        that failed for an environmental reason (BACK-2083), and nothing outside the walk
        changed under it (BACK-3167)."""
        settled = self.graph is None or self.graph.outside_inputs is not None
        return settled and not self.files_lost and all(e.cacheable for e in self.extractions.values())


def restamp_file_path(imports: List['ImportStatement'], file_path: Path) -> List['ImportStatement']:
    """Ensure cached ImportStatements carry the caller's requested Path.

    extract_imports() caches are keyed by (absolute path, mtime), so a cache
    hit is valid even when the caller passed a differently-formatted (e.g.
    relative-vs-relative-to-a-different-cwd) Path than whichever call first
    populated the cache. But each ImportStatement.file_path was stamped at
    that first-call's Path — if it doesn't match, callers that key a dict by
    file_path (e.g. ImportGraph.find_unused_imports's symbols_by_file lookup)
    silently miss and treat every import in the file as unused.
    """
    if imports and imports[0].file_path != file_path:
        return [replace(stmt, file_path=file_path) for stmt in imports]
    return imports


def is_under(path: Path, directory: Path) -> bool:
    """Lexical containment, ``path.relative_to(directory)`` without the exception; ``resolution.path_is_under``
    calls this. Compared as strings: ``relative_to`` builds a path per parent, and a graph asks this
    millions of times (BACK-3073). ``normcase`` keeps Windows' case-blind match."""
    inner, outer = os.path.normcase(str(path)), os.path.normcase(str(directory))
    if outer == '.':
        return not path.anchor
    return inner == outer or inner.startswith(outer if outer.endswith(os.sep) else outer + os.sep)


@dataclass
class ImportGraph:
    """Complete import graph for a codebase.

    Provides analysis capabilities:
    - Cycle detection (circular dependencies)
    - Unused import detection
    - Layer violation detection
    """
    files: Dict[Path, List[ImportStatement]] = field(default_factory=dict)
    resolved_paths: Dict[str, Optional[Path]] = field(default_factory=dict)
    dependencies: Dict[Path, Set[Path]] = field(default_factory=lambda: defaultdict(set))
    reverse_deps: Dict[Path, Set[Path]] = field(default_factory=lambda: defaultdict(set))
    # Files with incomplete parses (BACK-982): recovered imports are retained,
    # but missing edges can hide cycles. Carried on the graph (not just logged at
    # build time) so it survives the disk/in-process graph cache and callers
    # can tell a clean "no cycles" apart from "couldn't see everything".
    failed_files: List[Path] = field(default_factory=list)
    # The subset of failed_files lost to a dead pool worker, never parsed (BACK-1753).
    lost_files: List[Path] = field(default_factory=list)
    # BACK-1051: set (a one-line human-readable reason) when the scan that
    # produced this graph was skipped/truncated by a safety ceiling — e.g.
    # I002's REVEAL_I002_MAX_FILES or REVEAL_I002_CYCLE_LIMIT.
    # None means "the scan ran to completion", not "no cap exists". Carried
    # on the graph (like failed_files) so it survives the module-level cache
    # and callers can disclose a silent skip instead of presenting an empty
    # cycle list as a clean "no circular dependencies found".
    scan_skipped_reason: Optional[str] = None
    # Source-candidate accounting, distinct from graph membership and output paging.
    scan_budget: Dict[str, Any] = field(default_factory=dict)
    # Directory enumeration loss affects sources and extension-agnostic resolution targets.
    traversal_failures: List[PathFailure] = field(default_factory=list)
    # BACK-2077: (from_file, to_file) -> the ImportStatement.scope of every import that
    # produced the edge ('module', 'local', or None where the extractor records no scope).
    # Every edge is stored; views (edge_view) filter at presentation.
    edge_scopes: Dict[Tuple[Path, Path], Set[Optional[str]]] = field(default_factory=dict)
    # The subset of failed_files that could not be read (ImportExtraction.read_error), each with
    # the error's type name: a later run can read them with mtime and size unchanged (BACK-2084,
    # BACK-2099). Last, so positional construction keeps its field order.
    unreadable_files: Dict[Path, str] = field(default_factory=dict)
    # BACK-2129: edges the importing file's language declares to be its module layout
    # (LanguageExtractor.is_structural_edge). Kept in dependencies, reverse_deps and every
    # count; only the cycle search leaves them out.
    structural_edges: Set[Tuple[Path, Path]] = field(default_factory=set)
    # Edges with only type-only imports behind them (ImportStatement.type_only). Kept in
    # dependencies, reverse_deps and every count; only the cycle search leaves them out (BACK-3095).
    type_only_edges: Set[Tuple[Path, Path]] = field(default_factory=set)
    # The subset of failed_files whose extraction failed in reveal's machinery, not on the
    # content (ImportExtraction.transient_error), each with its reason (BACK-2136).
    transient_files: Dict[Path, str] = field(default_factory=dict)
    # (from_file, to_file) -> the cascade stages that found the edge (resolution.VIAS); empty
    # for a graph not resolved through the cascade. Edges tagged only VIA_NOT_CYCLES are left
    # out of the cycle search, kept everywhere else.
    edge_via: Dict[Tuple[Path, Path], Set[str]] = field(default_factory=dict)
    # What the build read outside the folder it walked, each with its stat (``outside_inputs``): a stored
    # graph answers only while they are unchanged. None: one changed during the build, so it is not stored.
    outside_inputs: Optional[Dict[str, Stat]] = field(default_factory=dict)

    @property
    def cacheable(self) -> bool:
        """Whether the graph is the tree's answer for its stat key: no file lost to a dead
        worker, none unreadable or failed in the machinery, no directory left unlisted
        (BACK-2084, BACK-2136), nothing outside the walk changed under the build (BACK-3167)."""
        return self.outside_inputs is not None and not (
            self.lost_files or self.unreadable_files or self.transient_files or self.traversal_failures)

    @classmethod
    def from_imports(cls, imports: List[ImportStatement]) -> 'ImportGraph':
        """Build import graph from list of import statements."""
        graph = cls()

        # Group by file
        for stmt in imports:
            if stmt.file_path not in graph.files:
                graph.files[stmt.file_path] = []
            graph.files[stmt.file_path].append(stmt)

        return graph

    def add_dependency(self, from_file: Path, to_file: Path, scope: Optional[str] = None,
                       via: Optional[str] = None, type_only: bool = False) -> None:
        """Add a dependency edge: from_file imports to_file, from an import at ``scope``
        (``ImportStatement.scope``; None when the extractor does not record it), found by the
        cascade stage ``via`` (None outside the cascade). One import that is not ``type_only``
        makes the edge a runtime one, in either order."""
        if not type_only:
            self.type_only_edges.discard((from_file, to_file))
        elif (from_file, to_file) not in self.edge_scopes:
            self.type_only_edges.add((from_file, to_file))
        self.dependencies[from_file].add(to_file)
        self.reverse_deps[to_file].add(from_file)
        self.edge_scopes.setdefault((from_file, to_file), set()).add(scope)
        if via is not None:
            self.edge_via.setdefault((from_file, to_file), set()).add(via)
        self.__dict__.pop('_cycles_by_file', None)
        self.__dict__.pop('_edge_views', None)

    def _cycle_successors(self, node: Path) -> List[Path]:
        """The files ``node`` depends on that can close a cycle, sorted: structural edges
        (``structural_edges``) are the module tree, not a dependency choice (BACK-2129).

        Sorted, not raw set iteration: neighbor order otherwise depends on Python's
        per-process hash randomization (BACK-627).
        """
        return sorted((to for to in self.dependencies.get(node, ())
                       if (node, to) not in self.structural_edges and not self._not_a_cycle_edge(node, to)),
                      key=str)

    def _not_a_cycle_edge(self, from_file: Path, to_file: Path) -> bool:
        """An edge only VIA_NOT_CYCLES stages found (a module or naming-convention edge), or one
        that imports only types."""
        if (from_file, to_file) in self.type_only_edges:
            return True
        via = self.edge_via.get((from_file, to_file))
        return via is not None and bool(via) and via <= VIA_NOT_CYCLES

    def is_lazy_edge(self, from_file: Path, to_file: Path) -> bool:
        """True when every import behind the edge is function-level (scope 'local')."""
        return self.edge_scopes.get((from_file, to_file)) == {LOCAL_SCOPE}

    def unclassified_edges(self) -> List[Tuple[Path, Path]]:
        """Edges with an import whose scope was not recorded and no load-time import: every
        view counts them as load-time, so &lazy cannot separate them."""
        return [edge for edge, scopes in self.edge_scopes.items()
                if None in scopes and not (scopes - {None, LOCAL_SCOPE})]

    def edge_view(self, lazy: str) -> 'ImportGraph':
        """This graph with only the edges ``lazy`` keeps (LAZY_MODES), computed once per mode.

        The view shares files, resolved paths and diagnostics with this graph; only
        dependencies and reverse_deps are filtered, so every graph method (cycles included)
        answers for the view. LAZY_INCLUDE is the graph itself.
        """
        if lazy not in LAZY_MODES:
            raise ValueError(f"lazy must be one of {', '.join(LAZY_MODES)}, got {lazy!r}")
        if lazy == LAZY_INCLUDE:
            return self
        views: Dict[str, 'ImportGraph'] = self.__dict__.setdefault('_edge_views', {})
        view = views.get(lazy)
        if view is None:
            keep_lazy = lazy == LAZY_ONLY
            dependencies: Dict[Path, Set[Path]] = defaultdict(set)
            reverse_deps: Dict[Path, Set[Path]] = defaultdict(set)
            for from_file, to_files in self.dependencies.items():
                for to_file in to_files:
                    if self.is_lazy_edge(from_file, to_file) == keep_lazy:
                        dependencies[from_file].add(to_file)
                        reverse_deps[to_file].add(from_file)
            view = replace(self, dependencies=dependencies, reverse_deps=reverse_deps)
            views[lazy] = view
        return view

    def without_test_importers(self, test_layout: 'TestLayout') -> 'ImportGraph':
        """This graph without the edges whose importer is under a test path
        with one selected lexical context, computed once per effective scope."""
        views: Dict[object, 'ImportGraph'] = self.__dict__.setdefault('_edge_views', {})
        key = ('tests_excluded', test_layout.identity)
        view = views.get(key)
        if view is None:
            dependencies: Dict[Path, Set[Path]] = defaultdict(set)
            reverse_deps: Dict[Path, Set[Path]] = defaultdict(set)
            for from_file, to_files in self.dependencies.items():
                if test_layout.is_test(from_file):
                    continue
                for to_file in to_files:
                    dependencies[from_file].add(to_file)
                    reverse_deps[to_file].add(from_file)
            view = replace(self, dependencies=dependencies, reverse_deps=reverse_deps)
            views[key] = view
        return view

    def within_root(self, root: Path) -> 'ImportGraph':
        """This graph without the edges whose target lies outside ``root``, the scan-root view
        beside ``edge_view`` and ``without_test_importers`` (BACK-2251): an edge to a file the scan
        never covered is a true fact the statement view keeps, but no count may include it. Computed
        once per root."""
        views: Dict[str, 'ImportGraph'] = self.__dict__.setdefault('_edge_views', {})
        key = f'within_root:{root}'
        view = views.get(key)
        if view is None and not self.outside_root_edges(root):
            view = views[key] = self  # nothing to leave out: the answer is the graph itself, as lazy=include is
        if view is None:
            dependencies: Dict[Path, Set[Path]] = defaultdict(set)
            reverse_deps: Dict[Path, Set[Path]] = defaultdict(set)
            for from_file, to_files in self.dependencies.items():
                for to_file in to_files:
                    if is_under(to_file, root):
                        dependencies[from_file].add(to_file)
                        reverse_deps[to_file].add(from_file)
            view = replace(self, dependencies=dependencies, reverse_deps=reverse_deps)
            views[key] = view
        return view

    def without_targets(self, hidden: Callable[[Path], bool]) -> 'ImportGraph':
        """This graph without the edges into a file *hidden* accepts, the report view beside ``within_root``:
        the statements still resolve, and no row or count includes the file (BACK-2704). Not cached: what
        is hidden belongs to the request, not to the graph."""
        dependencies: Dict[Path, Set[Path]] = defaultdict(set)
        reverse_deps: Dict[Path, Set[Path]] = defaultdict(set)
        dropped = False
        for from_file, to_files in self.dependencies.items():
            for to_file in to_files:
                if hidden(to_file):
                    dropped = True
                    continue
                dependencies[from_file].add(to_file)
                reverse_deps[to_file].add(from_file)
        return replace(self, dependencies=dependencies, reverse_deps=reverse_deps) if dropped else self

    def outside_root_edges(self, root: Path) -> int:
        """How many edges ``within_root(root)`` leaves out. Counted once per root."""
        counts: Dict[str, int] = self.__dict__.setdefault('_outside_root', {})
        key = str(root)
        if key not in counts:
            counts[key] = sum(1 for to_files in self.dependencies.values() for to_file in to_files
                              if not is_under(to_file, root))
        return counts[key]

    def find_cycles(self) -> List[List[Path]]:
        """Find all circular dependencies using DFS.

        Returns:
            List of cycles, where each cycle is a list of file paths.
        """
        cycles = []
        visited = set()
        rec_stack = set()
        current_path: List[Path] = []

        # Depth first with its own stack: a chain of imports longer than Python's recursion limit is a project, not an
        # error (BACK-3200). Sorted (see _cycle_successors): since `visited` is a global (once-per-node) marker,
        # traversal order determines *which* cycles are found, not just their order — an unsorted `set` here made
        # cycle counts nondeterministic across runs (BACK-627).
        pending: List[Iterator[Path]] = []

        def enter(node: Path) -> None:
            visited.add(node)
            rec_stack.add(node)
            current_path.append(node)
            pending.append(iter(self._cycle_successors(node)))

        for file_path in self.files:
            if file_path not in visited:
                enter(file_path)
            while pending:
                neighbor = next(pending[-1], None)
                if neighbor is None:
                    pending.pop()
                    rec_stack.remove(current_path.pop())
                elif neighbor in rec_stack:
                    cycles.append(current_path[current_path.index(neighbor):] + [neighbor])
                elif neighbor not in visited:
                    enter(neighbor)

        return cycles

    def cycles_by_file(self) -> Dict[Path, List[List[Path]]]:
        """Cycles from find_cycles() indexed by member file, computed once per graph.

        The cycle search is a property of the whole graph, so per-file callers
        (I002 runs once per file) share one search instead of repeating it
        (BACK-1873). Each file's list keeps find_cycles() order. Not a dataclass
        field, so it never enters the pickled disk-cache entry; add_dependency
        drops it.
        """
        index = self.__dict__.get('_cycles_by_file')
        if index is None:
            index = {}
            for cycle in self.find_cycles():
                for member in set(cycle):
                    index.setdefault(member, []).append(cycle)
            self.__dict__['_cycles_by_file'] = index
        return index

    def find_cycle_groups(self) -> List[List[Path]]:
        """Find circular dependency groups using Tarjan's SCC algorithm.

        Returns one entry per strongly-connected component with >1 member,
        sorted for determinism. This gives the correct count of distinct cycle
        groups: N analyzers all cycling through a shared registry appear as one
        group, not N separate cycles as find_cycles() would report.

        Use this for counting and reporting cycle groups.
        Use find_cycles() when you need per-path cycles for file-level rule checks.
        """
        stack: List[Path] = []
        lowlink: Dict[Path, int] = {}
        index: Dict[Path, int] = {}
        on_stack: Set[Path] = set()
        sccs: List[List[Path]] = []

        pending: List[Tuple[Path, Iterator[Path]]] = []  # the nodes being visited, innermost last (BACK-3200)

        def enter(v: Path) -> None:
            index[v] = lowlink[v] = len(index)
            stack.append(v)
            on_stack.add(v)
            pending.append((v, iter(self._cycle_successors(v))))

        def leave(v: Path) -> None:
            if pending:
                parent = pending[-1][0]
                lowlink[parent] = min(lowlink[parent], lowlink[v])
            if lowlink[v] == index[v]:
                scc: List[Path] = []
                while True:
                    w = stack.pop()
                    on_stack.remove(w)
                    scc.append(w)
                    if w == v:
                        break
                if len(scc) > 1:
                    sccs.append(sorted(scc))

        for root in self.files:
            if root not in index:
                enter(root)
            while pending:
                v, successors = pending[-1]
                w = next(successors, None)
                if w is None:
                    pending.pop()
                    leave(v)
                elif w not in index:
                    enter(w)
                elif w in on_stack:
                    lowlink[v] = min(lowlink[v], index[w])

        return sccs

    def find_cycle_path(self, group: List[Path]) -> List[Path]:
        """Find a representative cycle path within an SCC group.

        Returns a path list [A, B, C, A] showing the *shortest* way the first
        node in the group reaches itself via other group members. Used for
        verbose display. Falls back to the group list if no path is found.

        Implemented as a breadth-first search rather than the natural recursive
        DFS (BACK-496): a DFS that copies its ``visited`` set per branch — with
        no global dead-end marking — enumerates every *simple* path from
        ``start`` before returning, which is exponential in a large dense SCC.
        A real one surfaced the day Java/Swift/Kotlin/PHP/Ruby import edges
        first resolved (BACK-487/488): a 30k-file Java repo produced a
        multi-thousand-node strongly-connected component and the old DFS never
        returned (hash-ordering-dependent, so it looked fine on small graphs and
        some seeds). BFS visits each group node at most once — O(V+E) — and, as
        a bonus, returns the shortest representative cycle, which reads better.
        """
        if len(group) < 2:
            return group
        group_set = set(group)
        start = group[0]

        # BFS outward from `start`; `parent` both marks a node visited and
        # records the edge used to reach it, for path reconstruction. `start`
        # is intentionally never marked visited so we can detect the edge that
        # closes the cycle back onto it.
        parent: Dict[Path, Path] = {}
        queue: deque = deque()
        for neighbor in self._cycle_successors(start):
            if neighbor == start:
                return [start, start]  # self-loop
            if neighbor in group_set and neighbor not in parent:
                parent[neighbor] = start
                queue.append(neighbor)

        while queue:
            node = queue.popleft()
            for neighbor in self._cycle_successors(node):
                if neighbor == start:
                    # Reconstruct start → … → node, then close back to start.
                    path = [node]
                    while path[-1] != start:
                        path.append(parent[path[-1]])
                    path.reverse()
                    return path + [start]
                if neighbor in group_set and neighbor not in parent:
                    parent[neighbor] = node
                    queue.append(neighbor)

        return group

    def find_unused_imports(self, symbols_by_file: Dict[Path, Set[str]]) -> List[Tuple[ImportStatement, List[str]]]:
        """Find imports whose names are never used in the code.

        Args:
            symbols_by_file: Map of file_path -> set of symbols used in that file
                             (should include __all__ exports to handle re-exports)

        Returns:
            `(statement, unused names)` pairs -- a `from x import a, b` with only
            `b` unused reports `b`. The decision is shared with I001
            (analyzers/imports/unused.py), so the two never disagree (BACK-1066).
        """
        unused: List[Tuple[ImportStatement, List[str]]] = []
        for file_path, imports in self.files.items():
            symbols_used = symbols_by_file.get(file_path, set())
            for stmt in imports:
                names = unused_entries(stmt, symbols_used)
                if names:
                    unused.append((stmt, names))
        return unused

    def get_import_count(self) -> int:
        """Get total number of import statements."""
        return sum(len(imports) for imports in self.files.values())

    def get_file_count(self) -> int:
        """Get number of files with imports."""
        return len(self.files)


__all__ = ['ImportStatement', 'ImportExtraction', 'ImportAnalysis', 'ImportGraph',
           'LAZY_INCLUDE', 'LAZY_EXCLUDE', 'LAZY_ONLY', 'LAZY_MODES', 'VIA_NOT_CYCLES']
