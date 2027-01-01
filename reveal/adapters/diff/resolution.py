"""General URI resolution and utilities for diff adapter."""

import inspect
import posixpath
from pathlib import Path
from typing import Dict, Any, Callable, List, Optional, Iterator, Tuple, cast

from .analysis import file_structure, no_analyzer, structure_without_analyzer
from .git import resolve_git_ref, resolve_git_adapter, read_git_text
from ..base import get_adapter_class
from ...analyzers._plain_text import is_plain_text
from ...diff.structure_diff import element_categories, element_label
from ...errors import NotApplicableError, PathNotFoundError, RequestValidationError
from ...registry import get_analyzer
from ...utils.shown_names import noted_name
from ...utils.path_utils import HiddenTally, OnHidden, _walk_code_files, failure_of, to_posix
from reveal.utils.lines import split_lines


class DiffTargetNotFoundError(PathNotFoundError):
    """An absent comparison target: the shared missing path, still a FileNotFoundError for library callers."""


_CODE_KEYS = ('functions', 'classes', 'imports')


def require_comparable(structure: Dict[str, Any], uri: str) -> Dict[str, Any]:
    """Return ``structure`` if diff:// can compare it, else decline (BACK-1689).

    diff:// compares a code structure's element categories (functions, classes, imports,
    interfaces, structs ...; BACK-1732). A code analyzer's structure is untyped (an empty
    file has no keys at all) or carries functions, classes or imports, flat or under
    ``structure``; a directory aggregate is typed 'directory'/'git_directory'. Anything
    else (sqlite, env, JSON, YAML, Markdown, TOML ...) has none of them and would
    compare as "No structural changes detected" whatever differs: a false clean.
    """
    struct = structure.get('structure', structure)
    kind = structure.get('type')
    if kind in (None, 'directory', 'git_directory') or any(k in struct for k in _CODE_KEYS):
        return structure
    raise NotApplicableError(
        f"diff:// compares functions, classes and imports; {uri} ({kind}) has none, "
        f"so a structural diff would not show what differs. "
        f"Diff each side's own output with the shell diff instead.")


def _side_kind(uri: str, structure: Dict[str, Any]) -> Optional[str]:
    """``'folder'`` or ``'file'``; None for a side that is neither (``env://``, a repository's own view)."""
    if is_directory_side(structure):
        return 'folder'
    scheme = uri.split('://', 1)[0] if '://' in uri else 'file'
    return 'file' if scheme in ('file', 'git') and structure.get('type') not in ('git_repository', 'git_ref') else None


def require_one_kind(left: Tuple[str, Dict[str, Any]], right: Tuple[str, Dict[str, Any]]) -> None:
    """Refuse a folder against a file, each side a ``(uri, structure)``: a folder's elements are keyed by their file and a
    file's are not, so one function on both sides read as added and removed (BACK-3578)."""
    kinds = [_side_kind(*side) for side in (left, right)]
    if set(kinds) == {'folder', 'file'}:
        raise RequestValidationError(
            f"diff does not compare a folder against a file: {noted_name(left[0])} is a {kinds[0]}, "
            f"{noted_name(right[0])} is a {kinds[1]}. Name two files, or two folders")


def resolve_uri(uri: str) -> Dict[str, Any]:
    """Resolve a URI to its structure using existing adapters.

    This is the key composition point - we delegate to existing
    adapters instead of reimplementing parsing logic.

    Args:
        uri: URI to resolve (e.g., 'file:app.py', 'env://')

    Returns:
        Structure dict from the adapter

    Raises:
        ValueError: If URI scheme is not supported
    """
    # If it's a plain path, treat as file://
    if '://' not in uri:
        uri = f'file://{uri}'

    scheme, resource = uri.split('://', 1)

    # Handle git scheme: supports two formats
    # 1. git:// adapter format: git://path@REF (uses GitAdapter with pygit2)
    # 2. diff legacy format: git://REF/path (uses git CLI directly)
    if scheme == 'git':
        # Check if it's git:// adapter format (path@REF)
        if '@' in resource:
            # git:// adapter format: git://path@REF
            # Delegate to GitAdapter
            return resolve_git_adapter(resource)
        elif ':' in resource and '/' in resource:
            # Common mistake: git://REF:path instead of git://path@REF
            # Detect and provide helpful error
            parts = resource.split(':', 1)
            raise RequestValidationError(
                f"Git URI format error. Got 'git://{resource}' but git:// URIs must use:\n"
                f"  1. Modern format:  git://path@ref  (e.g., git://app.py@HEAD~1)\n"
                f"  2. Legacy format:  git://ref/path  (e.g., git://HEAD~1/app.py)\n"
                f"Hint: Try 'git://{parts[1]}@{parts[0].split('/')[0]}' or fix the separator"
            )
        elif '/' in resource:
            # diff legacy format: git://REF/path
            # Parse git://REF/path format (e.g., git://HEAD~1/file.py, git://main/src/)
            git_ref, path = resource.split('/', 1)
            return resolve_git_ref(git_ref, path)
        else:
            # Repository overview
            return resolve_git_adapter(resource)

    # For file scheme, handle differently (no adapter class, uses get_analyzer)
    if scheme == 'file':
        # Check if it's a directory
        file_path = Path(resource).resolve()
        if file_path.is_dir():
            return resolve_directory(str(file_path))

        # A side that does not exist is the request's fault whatever its name: 'absent' has no analyzer either, and
        # answered "No analyzer found" as a failed analysis (exit 3, D6; BACK-2214)
        if not file_path.exists():
            raise DiffTargetNotFoundError(f"File not found: {resource}")
        # Single file - use analyzer
        analyzer_class = get_analyzer(resource, allow_fallback=True)
        if not analyzer_class:
            return structure_without_analyzer(resource, is_plain_text(resource))
        try:
            analyzer = analyzer_class(resource)
            return cast(Dict[str, Any], analyzer.get_structure())
        except FileNotFoundError as exc:
            if exc.filename is None or Path(exc.filename).resolve() != file_path:
                raise
            raise DiffTargetNotFoundError(f"File not found: {resource}") from exc

    # Get registered adapter
    adapter_class = get_adapter_class(scheme)
    if not adapter_class:
        raise RequestValidationError(f"Unsupported URI scheme: {scheme}://")

    # Instantiate and get structure
    adapter = instantiate_adapter(adapter_class, scheme, resource)
    return cast(Dict[str, Any], adapter.get_structure())


def resolve_directory(dir_path: str) -> Dict[str, Any]:
    """Resolve a directory to aggregated structure.

    Args:
        dir_path: Path to directory

    Returns:
        Dict with aggregated structures from all files
    """

    directory = Path(dir_path).resolve()
    if not directory.is_dir():
        raise ValueError(f"Not a directory: {dir_path}")

    # Every element category any file has, not only functions/classes/imports (BACK-1732).
    aggregated: Dict[str, list] = {'functions': [], 'classes': [], 'imports': []}
    file_count = 0
    files: list = []
    recovered: list = []
    skipped: Dict[str, str] = {}
    hidden = HiddenTally()
    unlisted: List[OSError] = []

    for file_path in find_analyzable_files(directory, on_hidden=hidden, on_error=unlisted.append):
        rel_path = file_path.relative_to(directory)
        analyzer_class = get_analyzer(str(file_path), allow_fallback=False)
        if analyzer_class:
            try:
                struct, failure = file_structure(analyzer_class, str(file_path))
            except Exception as e:  # boundary-ok: broad-except -- one file the analyzer (arbitrary per-language parser code) or its read cannot handle must not end a whole-tree comparison; recorded in skipped_files, which the answer's analysis_failed warning discloses
                failure = failure_of(e).cause
            if failure is not None:
                skipped[to_posix(rel_path)] = failure
                continue
            file_count += 1
            files.append(to_posix(rel_path))
            if struct.get('_has_errors'):
                recovered.append(to_posix(rel_path))  # syntax tree-sitter could not read (BACK-2680)

            # Add file context to each element
            for category in element_categories(struct):
                for item in struct[category]:
                    if isinstance(item, dict):
                        item['file'] = to_posix(rel_path)
                    aggregated.setdefault(category, []).append(item)

    return {
        **aggregated,
        'type': 'directory',
        'path': str(directory),
        'file_count': file_count,
        # The files analyzed, directory-relative: a tuple, since every list-valued key is an element category.
        # Their text is compared for what no element shows (BACK-2854).
        'files': tuple(files),
        # The files whose syntax tree-sitter recovered from, directory-relative: their elements are what
        # survived, so the comparison discloses them and is incomplete (BACK-2680). A tuple, not a category.
        'recovered_files': tuple(recovered),
        # What .gitignore/--exclude/REVEAL_IGNORE left out, by cause: a side they emptied compares as
        # empty, and the comparison says why (BACK-2848). A dict, so never an element category.
        'hidden_entries': dict(hidden),
        # The directories the walk could not list: what is in them is missing from this side (BACK-3160).
        'unlisted': tuple(failure_of(error) for error in unlisted),
        # A file whose analysis raised or returned a failure, as resolve_git_directory records it (BACK-2680).
        **({'skipped_files': skipped} if skipped else {}),
    }


def instantiate_adapter(adapter_class: type, scheme: str, resource: str):
    """Instantiate adapter with appropriate arguments.

    Different adapters have different constructor signatures:
    - EnvAdapter(): No args
    - FileAnalyzer(path): Single path arg
    - MySQLAdapter(resource): Resource string

    Args:
        adapter_class: The adapter class to instantiate
        scheme: URI scheme
        resource: Resource part of URI

    Returns:
        Instantiated adapter
    """
    # For file scheme, we need to use the file analyzer
    if scheme == 'file':
        analyzer_class = get_analyzer(resource, allow_fallback=True)
        if not analyzer_class:
            raise no_analyzer(resource)
        return analyzer_class(resource)

    # A class that inherits object.__init__ takes no arguments (its signature reads
    # (self, *args, **kwargs), and the resource would be refused with a TypeError)
    if adapter_class.__init__ is object.__init__:  # type: ignore[misc]
        return adapter_class()

    # Try to determine constructor signature
    try:
        sig = inspect.signature(adapter_class.__init__)  # type: ignore[misc]
    except (ValueError, TypeError):
        # No introspectable signature (ValueError: none; TypeError: not a supported
        # callable): try with the resource, then without
        try:
            return adapter_class(resource)
        except TypeError:
            return adapter_class()

    params = list(sig.parameters.keys())

    # Remove 'self' from params
    if 'self' in params:
        params.remove('self')

    # If no parameters (like EnvAdapter), instantiate without args
    if not params:
        return adapter_class()

    # Otherwise, pass the resource string. A constructor's own error is the answer: it ran
    # once, with the arguments its signature asked for (BACK-1059).
    return adapter_class(resource)


def find_analyzable_files(directory: Path, *, on_hidden: Optional[OnHidden] = None,
                          on_error: Optional[Callable[[OSError], None]] = None) -> Iterator[Path]:
    """Yield files in directory that can be analyzed.

    Args:
        directory: Directory path to scan
        on_hidden: Optional ``HiddenTally`` the walk reports each left-out entry to
        on_error: Receives the error of each directory the walk could not list

    Yields:
        File paths that have analyzers (generator — avoids materializing
        the full list into memory before processing begins).
    """
    # The shared walk (BACK-1223): its own os.walk applied .gitignore (BACK-1386) and the
    # skip-dir list (BACK-552) but not REVEAL_IGNORE or --exclude.
    for file_path in _walk_code_files(directory, on_hidden=on_hidden, on_error=on_error):
        if get_analyzer(str(file_path), allow_fallback=False):
            yield file_path


def extract_metadata(structure: Dict[str, Any], uri: str) -> Dict[str, str]:
    """Extract metadata from a structure for the diff result.

    Args:
        structure: Structure dict from adapter
        uri: Original URI

    Returns:
        Metadata dict with uri and type
    """
    return {
        'uri': noted_name(uri),
        'type': structure.get('type', 'unknown')
    }


def _iter_elements(structure: Dict[str, Any]) -> Iterator[Dict[str, Any]]:
    """Yield every element a diff can address: functions, classes and class methods.

    Handles both the nested (``{'structure': {...}}``) and flat structure formats.
    """
    struct = structure.get('structure', structure)
    yield from struct.get('functions', [])
    for cls in struct.get('classes', []):
        yield cls
        yield from cls.get('methods', [])


def find_element(structure: Dict[str, Any], element_name: str) -> Optional[Dict[str, Any]]:
    """Find a specific element within a structure.

    Args:
        structure: Structure dict from adapter
        element_name: Name of element to find: ``f``, or ``Class.method`` for a method

    Returns:
        Element dict or None if not found. An owner-qualified match wins; a bare method
        name matches the first method of that name.
    """
    elements = [e for e in _iter_elements(structure) if e.get('name')]
    for element in elements:
        if element_label(element) == element_name:
            return element
    for element in elements:
        if element['name'] == element_name:
            return element
    return None


def element_names(structure: Dict[str, Any]) -> list:
    """Names of the elements ``find_element`` can find in a structure, in order, once each."""
    return list(dict.fromkeys(element_label(e) for e in _iter_elements(structure) if e.get('name')))


def read_source_text(uri: str) -> Optional[str]:
    """Return the whole source text of the resource ``uri`` names.

    Only single-file resources (plain path, ``file://``, ``git://``) carry
    source; directories and other adapters return None, meaning "not comparable".
    """
    scheme, _, resource = uri.partition('://') if '://' in uri else ('file', '', uri)
    if scheme == 'git':
        return read_git_text(resource)
    if scheme == 'file':
        try:
            return Path(resource).read_text(encoding='utf-8', errors='replace')
        except OSError:
            return None
    return None


def element_source_uri(uri: str, structure: Dict[str, Any], element: Dict[str, Any]) -> Optional[str]:
    """The URI of the one file that holds ``element`` of the side ``uri`` resolved to ``structure``.

    A file side is ``uri`` itself. A directory side (a plain directory, a ``git://REF/dir`` tree) has
    no text of its own: each element records the file it came from, relative to the directory, and
    a method its class's file. Reading the directory URI instead answered every directory pair
    "unchanged; body not compared" although the bodies differed (BACK-2823). None where a directory
    element names no file.
    """
    if not is_directory_side(structure):
        return uri
    rel = _element_file(structure, element)
    return directory_file_uri(structure, rel) if rel else None


def is_directory_side(structure: Dict[str, Any]) -> bool:
    """A side resolved from a directory (a plain directory or a ``git://REF/dir`` tree): it has no text of its own."""
    return structure.get('type') in ('directory', 'git_directory')


def directory_file_uri(structure: Dict[str, Any], rel: str) -> str:
    """The URI ``read_source_text`` reads for file ``rel`` (directory-relative) of a directory side: the path under a
    plain directory, ``git://PATH@REF`` in a git tree."""
    if structure.get('type') == 'directory':
        return str(Path(structure['path']) / rel)
    path = posixpath.normpath(posixpath.join(structure.get('path') or '', rel))
    return f"git://{path}@{structure['ref']}"


def _element_file(structure: Dict[str, Any], element: Dict[str, Any]) -> Optional[str]:
    """The directory-relative file an element of a directory side came from; a method's is its class's."""
    if element.get('file'):
        return cast(str, element['file'])
    for cls in structure.get('classes', []):
        if any(method is element for method in cls.get('methods', [])):
            return cast(Optional[str], cls.get('file'))
    return None


def read_element_source(uri: str, element: Dict[str, Any]) -> Optional[str]:
    """Return the source text of ``element`` in the resource ``uri`` names, or None
    where ``read_source_text`` has none."""
    start, end = element.get('line'), element.get('line_end')
    if not isinstance(start, int) or not isinstance(end, int):
        return None
    text = read_source_text(uri)
    if text is None:
        return None
    return '\n'.join(split_lines(text)[start - 1:end])
