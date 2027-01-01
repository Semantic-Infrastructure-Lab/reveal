"""Owner-registered caches whose evidence is valid for one serialized host request.

Owners register only caches with reproduced edit-staleness. Grammar and disk
caches have independent invalidation policies and do not belong here. Hosts
hold their request lock across both reset and evaluation.

Two lifetimes:

* ``register_request_cache`` -- cheap to rebuild: reset at every request.
* ``register_validated_cache`` -- expensive per-root indexes (BACK-1825). An entry
  survives a request only while a stat fingerprint of its tree (path, mtime, size of
  every walked file) is unchanged, so a repeated call on an unchanged project does not
  rebuild a D005/T006/M102/I002 index, and an edit still drops it.
"""
import hashlib
import os
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, MutableMapping, Optional, Tuple, TypeVar, Union

_Root = TypeVar('_Root', str, Path)
_RESETTERS: Dict[str, Tuple[Callable[[], None], bool]] = {}
_VALIDATED: Dict[str, Tuple[MutableMapping[Any, Any], Callable[[Any], None]]] = {}
_STAMPS: Dict[Tuple[str, Union[str, Path]], str] = {}
# Serializes host requests (MCP tools, reveal.api) across threads; re-entrant, so a request
# made inside another one joins it instead of resetting the caches it is using.
_REQUEST_LOCK = threading.RLock()
_request_depth = 0
_request_thread: Optional[int] = None


def register_request_cache(name: str, reset: Callable[[], None], *, last: bool = False) -> None:
    """Give a cache owner one explicit place to declare its request lifetime.

    *last*: a walk of a tree fills it, so it is reset after the trees are stamped, when a request begins and when it ends."""
    _RESETTERS[name] = (reset, last)


def _reset_registered(last: bool) -> None:
    for reset, is_last in tuple(_RESETTERS.values()):
        if is_last == last:
            reset()


def register_validated_cache(name: str, cache: MutableMapping[_Root, Any],
                             evict: Callable[[_Root], None]) -> None:
    """Declare a ``{root: index}`` cache that lives while its root's tree is unchanged.

    Root keys may be strings or Paths; mappings, stamps and eviction retain their
    original keys. Only fingerprinting and request-local walk dedup use Path(root).
    *evict(root)* must drop this registration's evidence for that raw key, including
    skip reasons, so a rebuild re-records them.
    """
    _VALIDATED[name] = (cache, evict)


def _tree_stamp(root: Path, started_ns: Optional[int] = None) -> Optional[str]:
    """Fingerprint of the files a walk of *root* reaches; None when it cannot be trusted.

    None means: the root is gone, or (with *started_ns*) a file changed at or after the
    request began, so an index built during the request may predate that edit.
    """
    from .path_utils import EVIDENCE, _walk_code_files
    if not root.is_dir():
        return None
    hasher = hashlib.sha256()
    enumeration_errors: List[OSError] = []
    try:
        # EVIDENCE is the widest walk the owners use (it ignores --exclude).
        for path in sorted(_walk_code_files(root, purpose=EVIDENCE, on_error=enumeration_errors.append)):
            st = os.stat(path)
            if started_ns is not None and st.st_mtime_ns >= started_ns:
                return None
            hasher.update(f'{path}\0{st.st_mtime_ns}\0{st.st_size}\n'.encode('utf-8', 'surrogateescape'))
    except OSError:
        return None
    return None if enumeration_errors else hasher.hexdigest()


def reset_request_caches() -> None:
    """Reset imported owners; a new owner first imported during a request is cold.

    A validated entry is kept only when its recorded stamp equals the tree's current
    stamp; an entry with no stamp (built outside a request) is dropped.
    """
    _reset_registered(last=False)
    seen: Dict[Path, Optional[str]] = {}
    for name, (cache, evict) in tuple(_VALIDATED.items()):
        for root in tuple(cache):
            recorded = _STAMPS.get((name, root))
            path = Path(root)
            if recorded is not None and path not in seen:  # an unstamped entry is dropped without walking its tree
                seen[path] = _tree_stamp(path)
            if recorded is None or recorded != seen[path]:
                evict(root)
                _STAMPS.pop((name, root), None)
        for key in [k for k in _STAMPS if k[0] == name and k[1] not in cache]:
            del _STAMPS[key]
    _reset_registered(last=True)


def drop_unstamped_validated() -> None:
    """Drop every validated entry no request stamped: one built outside a host request (a CLI ``main()``, a direct
    library call), which nothing revalidates, so the next invocation in this process must not read it (BACK-2523).
    A stamped entry stays for the next host request to revalidate; the plain request caches are not touched."""
    for name, (cache, evict) in tuple(_VALIDATED.items()):
        for root in tuple(cache):
            if (name, root) not in _STAMPS:
                evict(root)


def seal_request_caches(started_ns: int) -> None:
    """Record the stamp of every validated entry built during the request that began at
    *started_ns*. Entries whose tree changed since the request began stay unstamped, so
    the next request rebuilds them."""
    seen: Dict[Path, Optional[str]] = {}
    for name, (cache, _evict) in tuple(_VALIDATED.items()):
        for root in tuple(cache):
            if (name, root) in _STAMPS:
                continue
            path = Path(root)
            if path not in seen:
                seen[path] = _tree_stamp(path, started_ns)
            stamp = seen[path]
            if stamp is not None:
                _STAMPS[(name, root)] = stamp


def request_started_ns() -> int:
    return time.time_ns()


@contextmanager
def host_request() -> Iterator[None]:
    """One serialized host request: reset owner-registered caches on entry, seal on exit.

    The one owner of the request lifetime for every long-lived host (MCP tools and
    ``reveal.api``, BACK-2093). Held under ``_REQUEST_LOCK``; a nested request (a tool that
    calls ``reveal.api``) neither resets nor seals, so the outer request's evidence stays.
    """
    global _request_depth, _request_thread
    with _REQUEST_LOCK:
        outer = _request_depth == 0
        started_ns = 0
        if outer:
            reset_request_caches()
            started_ns = request_started_ns()
            _request_thread = threading.get_ident()
        _request_depth += 1
        try:
            yield
        finally:
            _request_depth -= 1
            if outer:
                _request_thread = None
                seal_request_caches(started_ns)
                _reset_registered(last=True)


def in_host_request() -> bool:
    """Whether this thread is inside ``host_request()``.

    A validated cache that is filled lazily reads and stores only here: outside a request
    nothing revalidated its entries on entry or will seal them on exit (a CLI run, a direct
    library call). Another thread's request does not count, and neither does a worker
    thread a request starts: both read False, so they neither read nor store.
    """
    return _request_depth > 0 and _request_thread == threading.get_ident()
