"""What a graph build read outside the folder it walked, so that a stored graph can be checked against it (BACK-3167).

A cache key holds the files of the walk, and the package manifests above it. A build also reads what those files name: a
config a tsconfig ``extends``, the file ``../lib/l`` names. They are known only once the build has run, so they are kept
on the graph with the stat each had, and every cache that keeps a graph asks ``unchanged`` before it answers from it.
"""
import os
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, Optional, Set, Tuple

from .base import get_extractor
from .types import ImportGraph, Stat


def _stat(path: str) -> Stat:
    """mtime and size, None for a path that is not there: a file that appears changes an answer too."""
    try:
        info = os.stat(path)
    except (OSError, ValueError):
        return None
    return info.st_mtime_ns, info.st_size


def unchanged(graph: Optional[ImportGraph]) -> bool:
    """Whether everything the build of *graph* read outside its walk is as it was."""
    inputs = graph.outside_inputs if graph is not None else {}
    return inputs is not None and all(_stat(path) == seen for path, seen in inputs.items())


def read_by(graph: ImportGraph, walked_root: Path, scan_root: Path, resolves: Callable[[Path], bool],
            started_ns: int) -> Optional[Dict[str, Stat]]:
    """Each outside path the build of *graph* depended on, with its stat now. None when one changed since *started_ns*,
    when the build began: the build may have read it before or after that, so its graph is not kept."""
    root = os.path.abspath(walked_root)
    inside = root if root.endswith(os.sep) else root + os.sep
    found: Dict[str, Stat] = {}
    for path, with_folder in _named_paths(graph, scan_root, walked_root, resolves):
        spelled = os.path.abspath(path)
        if spelled == root or spelled.startswith(inside) or spelled in found:
            continue
        found[spelled] = _stat(spelled)
        if with_folder:  # a file that appears beside the one named can take the import over
            folder = os.path.dirname(spelled)
            found.setdefault(folder, _stat(folder))
    return None if any(seen is not None and seen[0] >= started_ns for seen in found.values()) else found


def _named_paths(graph: ImportGraph, scan_root: Path, walked_root: Path,
                 resolves: Callable[[Path], bool]) -> Iterator[Tuple[Path, bool]]:
    """The targets of the graph's edges, the places its statements name and the configs its files are resolved by, in
    the walk or not, each with whether the folder it is in counts too."""
    for target in graph.reverse_deps:
        yield target, True
    search_paths = [scan_root]
    beyond = [] if scan_root == walked_root else search_paths
    configured: Set[Tuple[Any, Path]] = set()
    for file_path, statements in graph.files.items():
        extractor = get_extractor(file_path)
        if extractor is None or not resolves(file_path):
            continue
        folder = file_path.parent
        if (type(extractor), folder) not in configured:
            configured.add((type(extractor), folder))
            for config in extractor.configuration_files(folder, search_paths):
                yield config, False
        written = [stmt for stmt in statements if not stmt.computed]
        for place in extractor.named_places(written, folder, search_paths, beyond):
            yield place, True
