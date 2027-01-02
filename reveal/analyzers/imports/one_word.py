"""Which in-tree file a one-word import loads, by the language's own rule (BACK-3196).

A qualified name (`kong.tools.cjson`) spells the end of a path, so the path can be matched. One word spells nothing:
`require "cjson"` is a C module although `kong/tools/cjson.lua` is the tree's only file of the name. Each rule here
says where such a file must sit; a file anywhere else is not what the language loads.
"""

from pathlib import Path
from typing import Callable, Dict, FrozenSet, List, Optional, Sequence

from .types import ImportStatement

ANY_FILE = 'any_file'            # the tree's only file of the name; later stages check what it declares
LOAD_PATH = 'load_path'          # Ruby, Lua: a file directly in a load path folder
MODULE_FOLDER = 'module_folder'  # Swift: the name is a module, whose sources sit under a folder of its name
DECLARED_ONLY = 'declared_only'  # C#, GDScript: the name is a namespace or class, found by declaration, never by path

Lookup = Callable[[str], List[Path]]  # a file name -> every in-tree file of that name


def _is_load_folder(folder: Path, roots: FrozenSet[Path], names: FrozenSet[str]) -> bool:
    """Whether *folder* is a search root, or has a load path name (``lib``; ``app/*`` for a folder in ``app``). A
    ``lib`` inside another such folder (``spec/lib``) holds that folder's own files and is not one."""
    if folder in roots:
        return True
    parent = folder.parent
    return (folder.name in names and (parent in roots or parent.name not in names)) or f'{parent.name}/*' in names


def on_load_path(module: str, lookup: Lookup, search_paths: Optional[Sequence[Path]], names: FrozenSet[str],
                 extensions: FrozenSet[str], index_files: FrozenSet[str]) -> Optional[Path]:
    """The file ``module`` names in a load path folder; None when none holds it or several do. In one folder
    ``x.lua`` comes before ``x/init.lua``, as in Lua's own search (BACK-711)."""
    roots = frozenset(Path(path).resolve() for path in search_paths or ())
    found: Dict[Path, Path] = {}
    folders = [candidate.resolve() for name in index_files for candidate in lookup(name) if candidate.parent.name == module]
    files = [candidate.resolve() for extension in extensions for candidate in lookup(module + extension)]
    for target, folder in [*((f, f.parent.parent) for f in folders), *((f, f.parent) for f in files)]:
        if _is_load_folder(folder, roots, names):
            found[folder] = target
    return next(iter(found.values())) if len(found) == 1 else None


def in_module_folder(module: str, lookup: Lookup, search_paths: Optional[Sequence[Path]],
                     extensions: FrozenSet[str]) -> Optional[Path]:
    """The one ``Foo.swift`` under a folder named ``Foo`` inside the search roots (Xcode's layout for a target)."""
    roots = [Path(path).resolve() for path in search_paths or ()]
    found = {candidate.resolve() for extension in extensions for candidate in lookup(module + extension)}
    found = {path for path in found
             if any(path.is_relative_to(root) and module in path.relative_to(root).parts[:-1] for root in roots)}
    return found.pop() if len(found) == 1 else None


def beside_importer(stmt: ImportStatement, base_path: Path, extensions: FrozenSet[str]) -> Optional[bool]:
    """True when a one-word import with no edge names a file beside the importer: a Lua script run from its own
    folder loads it, and no file says whether this one is, so it is disclosed as unresolved. None otherwise."""
    if not stmt.module_name.isidentifier():
        return None
    names = {stmt.module_name + extension for extension in extensions} - {stmt.file_path.name}
    return True if any((base_path / name).is_file() for name in names) else None
