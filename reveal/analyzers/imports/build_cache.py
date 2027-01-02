"""Resolved import graph cache, shared by analysis consumers."""
import hashlib
from collections import OrderedDict
from pathlib import Path
from typing import Any, Dict, List, NamedTuple, Optional, Sequence, Tuple

from ...core import disk_cache
from ...reveal_types import PathFailure
from ...utils.exclusions import scope_cache_key
from ...utils.gitignore import gitignore_enabled
from ...utils.request_cache import in_host_request, register_request_cache, register_validated_cache
from .base import get_all_extensions, get_package_manifests, marker_ancestry
from .file_index import resolution_fingerprint
from .outside_inputs import unchanged
from .types import ImportAnalysis

# Disk-cache namespace for the resolved import graph of one scan root (BACK-834): the build
# behind imports://<path>, pack --architecture, pack --focus and, since BACK-2156, the I002
# rule (which builds its project root through service.analyze). Keyed on path + mtime_ns +
# size per source and indexed target file, the root, the file cap and the parsed extensions.
_ADAPTER_IMPORT_GRAPH_NAMESPACE = "adapter_import_graph"

def _candidate_set_fingerprint(candidates: List[Path],
                               file_index: Optional[Dict[str, List[Path]]] = None, *, root: Path,
                               traversal_failures: Sequence[PathFailure] = ()) -> Optional[str]:
    """Shared root/source/target fingerprint; preserve the private source-only call shape."""
    return resolution_fingerprint(candidates, {} if file_index is None else file_index, excluded_root=disk_cache.cache_root(),
                                  root=root, traversal_failures=traversal_failures, context=_context_manifests(root))


def _context_manifests(root: Path) -> List[Path]:
    """The package manifests at and above ``root`` (BACK-2559): the package model reads the ones above
    the scan root too (a crate's workspace root), and the walk's index cannot see those."""
    start = root if root.is_dir() else root.parent
    return [directory / name for name in sorted(get_package_manifests())
            for directory in marker_ancestry(start, name)]


def _files_up_to(root: Path, ancestor: Path) -> List[Path]:
    """The files directly in each directory above ``root`` up to ``ancestor``: where the
    configuration a resolver reads outside the walk lives (tsconfig, composer, Gemfile)."""
    found: List[Path] = []
    for directory in root.parents:
        try:
            found.extend(path for path in directory.iterdir() if path.is_file())
        except OSError:
            found.append(directory / '.unreadable')  # stat fails: nothing is cached
        if directory == ancestor:
            break
    return found


def _graph_cache_key(candidates: List[Path], file_index: Dict[str, List[Path]], root: Path,
                     traversal_failures: Sequence[PathFailure], cap: Optional[int],
                     parsed: Optional[frozenset] = None, *, resolve_root: Optional[Path] = None) -> Optional[str]:
    """The whole-graph cache key: the resolution fingerprint of the scan root, plus the build's
    identity (the file cap the walk ran under, the extensions it parsed: every supported one unless
    a caller narrowed them, ``parse_extensions``). None: not cacheable."""
    if resolve_root is None:
        fingerprint = _candidate_set_fingerprint(candidates, file_index, root=root,
                                                 traversal_failures=traversal_failures)
    else:
        # A subtree resolved from an ancestor (BACK-3098) also reads configuration on the way up to it.
        fingerprint = resolution_fingerprint(
            candidates, file_index, excluded_root=disk_cache.cache_root(), root=resolve_root,
            traversal_failures=traversal_failures,
            context=_context_manifests(root) + _files_up_to(root, resolve_root))
    if fingerprint is None:
        return None
    exts = parsed if parsed is not None else get_all_extensions()
    identity = f'{fingerprint}|cap={cap}|exts={",".join(sorted(exts))}'
    return hashlib.sha256(identity.encode('utf-8')).hexdigest()


def _context_manifest_stamp(root: Path) -> Optional[Tuple[Tuple[str, int, int], ...]]:
    """Stat stamp of package manifests above *root* (``_tree_stamp`` only walks inside *root*)."""
    entries: List[Tuple[str, int, int]] = []
    for path in _context_manifests(root):
        try:
            st = path.stat()
        except OSError:
            return None
        entries.append((str(path), st.st_mtime_ns, st.st_size))
    return tuple(entries)


def _scope_memo_key(scope: Any, *, focused: bool = False) -> Optional[Tuple[Any, ...]]:
    """Scope identity for skipping discovery on a validated host-request memo hit (BACK-2579)."""
    manifests = _context_manifest_stamp(scope.root)
    if manifests is None:
        return None
    focus_tag = str(scope.focus) if focused and scope.focus is not None else None
    above: Tuple[Tuple[str, int, int], ...] = ()
    if scope.resolve_root is not None:
        try:
            above = tuple((str(path), path.stat().st_mtime_ns, path.stat().st_size)
                          for path in _files_up_to(scope.root, scope.resolve_root))
        except OSError:
            return None
    return (scope.cap, scope.extensions, scope_cache_key(), gitignore_enabled(), manifests, focus_tag,
            str(scope.resolve_root), above)


class _MemoEntry(NamedTuple):
    variant: Tuple[str, Any, bool]
    analysis: ImportAnalysis
    scope_key: Optional[Tuple[Any, ...]] = None
    files: Any = None


# BACK-1054 (the BACK-2109 pattern): inside a host request (MCP, reveal.api) the resolved graph of
# a scan root is kept across requests while the tree stamp of that root is unchanged
# (register_validated_cache), so a repeated per-file ?importers= answers without a rebuild when
# the disk cache is off or cold. Keyed by the root alone, as resolved; the value holds at most
# _GRAPH_MEMO_VARIANTS builds, each under the cache key it was built for (which already carries
# the source set, targets and file cap) and the --exclude/gitignore scope the walk ran under,
# which the tree stamp cannot see. A build with a gitignore-off scope lives for its request only
# (the BACK-2118 rule). &scope, &tests and &lazy are applied at presentation: never a variant.
# BACK-2579: each entry also carries its validated scope_key and ImportFileSet so a warm
# host-request hit skips the whole-root discovery walk and stat fingerprint.
_GRAPH_MEMO: 'OrderedDict[str, List[_MemoEntry]]' = OrderedDict()
_GRAPH_MEMO_ROOTS = 4
_GRAPH_MEMO_VARIANTS = 2


def _focused_graph_key(key: str, focus: Optional[Path]) -> str:
    """The key of a focused build (BACK-2565) of the tree ``key`` names: it resolved only the files
    at ``focus``, so it is never served to a request that needs the whole graph."""
    return hashlib.sha256(f'{key}|resolved_at={focus}'.encode('utf-8')).hexdigest()


def _evict_graph_root(root: str) -> None:
    _GRAPH_MEMO.pop(root, None)


def _drop_request_local_graphs() -> None:
    for root, builds in tuple(_GRAPH_MEMO.items()):
        kept = [build for build in builds if build.variant[2]]
        if kept:
            _GRAPH_MEMO[root] = kept
        else:
            del _GRAPH_MEMO[root]


register_request_cache(__name__ + '.graph_request_local', _drop_request_local_graphs)
register_validated_cache(__name__ + '.graph', _GRAPH_MEMO, _evict_graph_root)


def _find_scope_entry(entries: Sequence[_MemoEntry], scope_key: Tuple[Any, ...],
                      focus_file: Optional[Path] = None) -> Optional[_MemoEntry]:
    for entry in entries:
        if entry.files is None or entry.scope_key != scope_key:
            continue
        if focus_file is not None and focus_file not in entry.files.candidates:
            continue
        return entry
    return None


def _recall_by_scope(scope: Any) -> Optional[Tuple[ImportAnalysis, Any]]:
    """Recall a validated host-request build before running ``discover(scope)`` (BACK-2579)."""
    if not in_host_request():
        return None
    root_key = str(scope.root)
    entries = _GRAPH_MEMO.get(root_key)
    whole_key = _scope_memo_key(scope, focused=False) if entries else None
    if not entries or whole_key is None:
        return None
    focus_file = scope.focus if scope.focus is not None and scope.focus.is_file() else None
    hit = _find_scope_entry(entries, whole_key, focus_file)
    if hit is None and scope.focus_only and scope.focus is not None:
        focused_key = _scope_memo_key(scope, focused=True)
        hit = _find_scope_entry(entries, focused_key) if focused_key is not None else None
    if hit is None or not unchanged(hit.analysis.graph):
        return None
    _GRAPH_MEMO.move_to_end(root_key)
    return hit.analysis, hit.files


def _recall_graph(root: Path, variant: Tuple[str, Any, bool]) -> Optional[ImportAnalysis]:
    """The build this host request may reuse for *root* and *key*; None outside a request."""
    if not in_host_request():
        return None
    for entry in _GRAPH_MEMO.get(str(root), []):
        if entry.variant == variant:
            _GRAPH_MEMO.move_to_end(str(root))
            return entry.analysis
    return None


def _remember_graph(root: Path, variant: Tuple[str, Any, bool], analysis: ImportAnalysis,
                    *, scope_key: Optional[Tuple[Any, ...]] = None, files: Any = None) -> None:
    """Keep a cacheable build for the rest of this host request and the next ones (validated)."""
    if not in_host_request() or not analysis.cacheable:
        return
    builds = [build for build in _GRAPH_MEMO.get(str(root), []) if build.variant != variant]
    entry = _MemoEntry(variant, analysis, scope_key, files)
    _GRAPH_MEMO[str(root)] = [*builds, entry][-_GRAPH_MEMO_VARIANTS:]
    _GRAPH_MEMO.move_to_end(str(root))
    if len(_GRAPH_MEMO) > _GRAPH_MEMO_ROOTS:
        _GRAPH_MEMO.popitem(last=False)


def _cached_graph(root: Path, key: Optional[str], variant: Tuple[str, Any, bool],
                  *, scope_key: Optional[Tuple[Any, ...]] = None, files: Any = None) -> Optional[ImportAnalysis]:
    """The stored build for *key*: the host-request memo first, then the disk layer (a disk hit
    joins the memo). A record from before the cascade (no ``resolution``) is a miss, and so is one
    whose build read something outside the root that has changed since (BACK-3167)."""
    if key is None:
        return None
    cached = _recall_graph(root, variant)
    if cached is None:
        cached = disk_cache.get(_ADAPTER_IMPORT_GRAPH_NAMESPACE, key)
    if not isinstance(cached, ImportAnalysis) or cached.resolution is None or not unchanged(cached.graph):
        return None
    _remember_graph(root, variant, cached, scope_key=scope_key, files=files)
    return cached


