"""Git resolution methods for diff adapter."""

import logging
import os
import tempfile
from pathlib import Path
from typing import Dict, Any, Optional, Tuple, cast

from ...analyzers._plain_text import reads_as_text
from ...diff.structure_diff import element_categories
from ...errors import MissingResourceError, NotApplicableError, RequestValidationError
from ...registry import get_analyzer
from ...utils.invocation_log import json_answer_running
from ...utils.lines import normalize_newlines
from ...utils.shown_names import noted_name
from .analysis import file_structure, structure_without_analyzer
from ...utils.causes import failure_cause

logger = logging.getLogger(__name__)


def _no_repository(path: str) -> RequestValidationError:
    """A git side with no repository to read is the request's fault, in both spellings (BACK-3577)."""
    return RequestValidationError(f"Not a git repository: {path or '.'}")


def _open_repo(path: str = '.'):
    """Open the pygit2 repository containing the current working directory, for the side that names *path*.

    Raises:
        ImportError: If pygit2 is not installed.
        ValueError: If not inside a git repository.
    """
    try:
        import pygit2
    except ImportError:
        raise ImportError(
            "git:// support requires pygit2\n"
            'Install with: pip install "reveal-cli[git]"'
        )

    repo_path = pygit2.discover_repository('.')
    if not repo_path:
        raise _no_repository(path)
    return pygit2.Repository(repo_path)


def _resolve_commit(repo, git_ref: str):
    """The commit ``git_ref`` names (HEAD, main, HEAD~1, a tag), through git://'s one ref lookup: a ref that names
    nothing is MissingResourceError, exit 2, as ``reveal git FILE@REF`` answers it. diff's own resolver answered
    "Git error: 'feature'", exit 3 (BACK-2824)."""
    from ..git.commits import resolve_commit
    return resolve_commit(repo, git_ref)


def _tree_entry_is_directory(commit, git_ref: str, path: str) -> bool:
    """Return True if path is a directory (or the tree root) at commit; a path not there is an invalid resource."""
    if path in ('', '.'):
        return True
    try:
        entry = commit.tree[path]
    except KeyError:
        raise MissingResourceError(f"Path not found in {git_ref}: {path}")
    return entry.type_str == 'tree'


def _read_blob_text(repo, commit, path: str) -> str:
    """Read a file's content at a commit as decoded text."""
    # The analyzer's line numbers count a lone \r as a break; slices of this text must too (BACK-1736).
    return normalize_newlines(_read_blob(repo, commit, path).decode('utf-8', errors='replace'))


def _read_blob(repo, commit, path: str) -> bytes:
    """A file's bytes at a commit."""
    try:
        entry = commit.tree[path]
    except KeyError as e:
        raise MissingResourceError(f"File not found in git: {path}") from e
    if entry.type_str != 'blob':
        raise ValueError(f"Path is not a file: {path}")
    return bytes(repo[entry.id].data)


def _analyzable_bytes(data: bytes) -> bytes:
    """What an analyzer reads from a blob: a binary one (a NUL in its first 8000 bytes, git's own test) byte for byte,
    so a workbook or document is analyzed and not decoded into damage (BACK-2680); text with newlines normalized."""
    if b'\0' in data[:8000]:
        return data
    return normalize_newlines(data.decode('utf-8', errors='replace')).encode('utf-8')


def _ref_and_path(resource: str) -> Optional[Tuple[str, str]]:
    """``(REF, path)`` of a ``git://`` diff resource: ``path@REF``, or the legacy ``REF/path``; None for a bare ref."""
    if '@' in resource:
        path, git_ref = resource.rsplit('@', 1)
        return git_ref, path
    if '/' in resource:
        git_ref, path = resource.split('/', 1)
        return git_ref, path
    return None


def read_git_text(resource: str) -> Optional[str]:
    """Return the file text a ``git://`` diff URI points at, or None.

    Accepts ``path@REF`` and the legacy ``REF/path`` form. Directories,
    repository overviews and unresolvable refs return None.
    """
    parts = _ref_and_path(resource)
    if parts is None:
        return None
    git_ref, path = parts
    try:
        repo = _open_repo()
        return _read_blob_text(repo, _resolve_commit(repo, git_ref), path)
    except (ValueError, ImportError, KeyError):
        return None


def git_entry_kind(resource: str) -> Optional[str]:
    """What a ``git://`` diff resource (``path@REF`` or ``REF/path``) names at its ref: ``'blob'`` for a file,
    ``'tree'`` for a directory (``.`` and the empty path are the root); None for a bare ref, a ref or path that does not
    resolve, outside a repository and without pygit2. The embedded element's split asks it
    (``parsing.split_trailing_element``, BACK-2768, BACK-2812)."""
    parts = _ref_and_path(resource)
    if parts is None:
        return None
    git_ref, path = parts
    try:
        commit = _resolve_commit(_open_repo(), git_ref)
        return 'tree' if path in ('', '.') else str(commit.tree[path].type_str)
    except (ValueError, ImportError, KeyError):
        return None


def resolve_git_ref(git_ref: str, path: str) -> Dict[str, Any]:
    """Resolve a git reference to a structure.

    Args:
        git_ref: Git reference (HEAD, main, HEAD~1, etc.)
        path: Path to file or directory in the git tree

    Returns:
        Structure dict from the git version

    Raises:
        ValueError: If the ref/path can't be resolved
    """
    repo = _open_repo(path)
    commit = _resolve_commit(repo, git_ref)

    if _tree_entry_is_directory(commit, git_ref, path):
        return resolve_git_directory(git_ref, path)
    else:
        return resolve_git_file(git_ref, path)


def resolve_git_adapter(resource: str) -> Dict[str, Any]:
    """Resolve git:// adapter URI to structure.

    Supports git:// adapter format: git://path@REF or git://.@REF

    Args:
        resource: Resource part of git:// URI (e.g., "reveal/main.py@HEAD" or ".@main")

    Returns:
        Structure dict from the git version (analyzed code structure, not file metadata)

    Raises:
        ImportError: If GitAdapter is not available (pygit2 not installed)
        ValueError: If URI format is invalid or resolution fails
    """
    try:
        from ..git.adapter import GitAdapter
    except ImportError:
        raise ImportError(
            'GitAdapter not available. Install with: pip install "reveal-cli[git]"\n'
            "Note: diff:// also supports git CLI format: git://REF/path"
        )

    # Validate git URI format - should have path@REF or .@REF format
    # Detect common mistake: REF:path instead of path@REF
    if ':' in resource and '@' not in resource:
        # Likely wrong format: "HEAD~1:file.py" instead of "file.py@HEAD~1"
        parts = resource.split(':', 1)
        raise RequestValidationError(
            f"Git URI format error. Got '{resource}' but expected 'path@ref' format.\n"
            f"Hint: Use 'git://{parts[1]}@{parts[0]}' instead of 'git://{resource}'\n"
            f"Example: 'git://app.py@HEAD~1' (not 'git://HEAD~1:app.py')"
        )

    # Simple check: if no @ and no / in resource, it's likely just a ref without path
    if '@' not in resource and '/' not in resource and resource:
        raise RequestValidationError(
            f"Git URI must be in format 'path@REF' or '.@REF'. "
            f"Got: '{resource}'. Example: 'main.py@HEAD' or '.@main'"
        )

    if '@' in resource:
        path, git_ref = resource.rsplit('@', 1)
        # A directory at the ref is compared as a directory, as the legacy REF/path form already was; GitAdapter reads
        # a file's content and refused one with "Path is not a file" (BACK-2825). The root keeps its repository view.
        if path not in ('', '.') and git_entry_kind(resource) == 'tree':
            return resolve_git_directory(git_ref, path)

    try:
        # GitAdapter will parse the resource (handles path@REF format)
        adapter = GitAdapter(resource=resource)
        # A file's result carries its analyzed structure (git_file_structure); a repository or ref view is itself.
        structure = adapter.get_structure()
        read = structure.get('meta', {}).get('blob_analysis', {}).get('available', True)
        if not read and get_analyzer(adapter.subpath) is None:  # one it has by its name or as a fallback: BACK-3548
            repo = adapter._open_repository()  # the target's, which need not be the current directory's
            blob = _read_blob(repo, _resolve_commit(repo, adapter.ref), adapter._repo_relative_subpath(repo))
            return structure_without_analyzer(adapter.subpath, reads_as_text(blob))
        return structure

    except RequestValidationError:
        # An unknown ref or a path not at the ref is the request's fault, exit 2, as git:// says it (BACK-2824).
        raise
    except NotApplicableError as e:  # the plain read's "no repository here", which a side of a pair cannot answer
        raise _no_repository(resource.rsplit('@', 1)[0]) from e
    except Exception as e:  # boundary-ok: broad-except -- re-raised at once as the documented ValueError with the cause chained; the body runs GitAdapter and an arbitrary analyzer, and callers (diff resolution) report a ValueError as the failed comparison
        raise ValueError(f"Failed to resolve git:// adapter URI: {e}") from e


def resolve_git_file(git_ref: str, path: str) -> Dict[str, Any]:
    """Get structure from a file in git.

    Args:
        git_ref: Git reference
        path: File path in git tree

    Returns:
        Structure dict
    """
    repo = _open_repo()
    commit = _resolve_commit(repo, git_ref)
    content = _read_blob_text(repo, commit, path)

    # Write to temp file for analysis
    with tempfile.NamedTemporaryFile(mode='w', newline='', suffix=Path(path).suffix, delete=False, encoding='utf-8') as f:
        f.write(content)
        temp_path = f.name

    try:
        analyzer_class = get_analyzer(temp_path, allow_fallback=True)
        if not analyzer_class:
            if get_analyzer(path):  # by its name, which the copy has not: reveal's failure, not the request's (BACK-3548)
                raise ValueError(f"No analyzer found for file: {path}")
            # The blob's own bytes decide: the copy was decoded with replacement characters.
            return structure_without_analyzer(path, reads_as_text(_read_blob(repo, commit, path)))
        analyzer = analyzer_class(temp_path)
        return cast(Dict[str, Any], analyzer.get_structure())
    finally:
        os.unlink(temp_path)


def _fetch_and_analyze_git_file(git_ref: str, file_path: str) -> Tuple[Dict[str, Any], Optional[str]]:
    """Fetch a file from git and analyze its structure: ``(structure, failure)``, as ``file_structure`` reads it.

    A blob that cannot be read, or an analyzer that raises, still raises.
    """
    repo = _open_repo()
    commit = _resolve_commit(repo, git_ref)
    content = _analyzable_bytes(_read_blob(repo, commit, file_path))

    with tempfile.NamedTemporaryFile(mode='wb', suffix=Path(file_path).suffix, delete=False) as f:
        f.write(content)
        temp_path = f.name

    try:
        analyzer_class = get_analyzer(temp_path, allow_fallback=False)
        if not analyzer_class:
            return {}, None
        return file_structure(analyzer_class, temp_path)
    finally:
        os.unlink(temp_path)


def _ls_tree_files(git_ref: str, dir_path: str) -> list:
    """Recursively list blob (file) paths under dir_path at git_ref."""
    repo = _open_repo()
    commit = _resolve_commit(repo, git_ref)

    if dir_path in ('', '.'):
        tree = commit.tree
        prefix = ''
    else:
        try:
            entry = commit.tree[dir_path]
        except KeyError:
            raise MissingResourceError(f"Directory not found in {git_ref}: {dir_path}")
        if entry.type_str != 'tree':
            raise ValueError(f"Path is not a directory: {dir_path}")
        tree = repo[entry.id]
        prefix = dir_path.rstrip('/') + '/'

    file_paths: list = []

    def _walk(subtree, path_prefix: str) -> None:
        for item in subtree:
            full_path = path_prefix + item.name
            if item.type_str == 'blob':
                file_paths.append(noted_name(full_path))
            elif item.type_str == 'tree':
                _walk(repo[item.id], full_path + '/')

    _walk(tree, prefix)

    if not file_paths:
        raise ValueError(f"Directory not found in {git_ref}: {dir_path}")

    return file_paths


def _tag_items_with_file(struct: Dict[str, Any], rel_path: str, key: str) -> list:
    """Return items from struct[key] with 'file' set to rel_path."""
    items = []
    for item in struct.get(key, []):
        if isinstance(item, dict):
            item['file'] = rel_path
        items.append(item)
    return items


def resolve_git_directory(git_ref: str, dir_path: str) -> Dict[str, Any]:
    """Get aggregated structure from a directory in git.

    Args:
        git_ref: Git reference
        dir_path: Directory path in git tree

    Returns:
        Aggregated structure dict
    """

    file_paths = _ls_tree_files(git_ref, dir_path)

    # Every element category any file has, not only functions/classes/imports (BACK-1732).
    aggregated: Dict[str, list] = {'functions': [], 'classes': [], 'imports': []}
    file_count = 0
    files: list = []
    recovered: list = []
    skipped: Dict[str, str] = {}

    for file_path in file_paths:
        if not get_analyzer(file_path, allow_fallback=False):
            continue
        try:
            struct, failure = _fetch_and_analyze_git_file(git_ref, file_path)
        except Exception as e:  # boundary-ok: broad-except -- one blob that the analyzer (arbitrary per-language parser code) or the blob read cannot handle must not end a whole-tree comparison; logged at warning naming the file and ref
            # The answer's analysis_failed warning names the file and this reason (``failures``), so beside a
            # JSON answer the line would only repeat it (BACK-2659).
            logger.log(logging.DEBUG if json_answer_running() else logging.WARNING,
                       "Skipping %s@%s in directory scan: %s", file_path, git_ref, e)
            skipped[file_path] = f"{failure_cause(e)}"
            continue
        if failure is not None:
            skipped[file_path] = failure
            continue

        rel_path = file_path
        if dir_path and dir_path != '.':
            rel_path = noted_name(file_path[len(dir_path.rstrip('/')) + 1:])
        files.append(rel_path)
        if struct and struct.get('_has_errors'):
            recovered.append(rel_path)  # syntax tree-sitter could not read (BACK-2680)
        if not struct:
            continue

        for category in element_categories(struct):
            aggregated.setdefault(category, []).extend(
                _tag_items_with_file(struct, rel_path, category))
        file_count += 1

    return {
        **aggregated,
        'type': 'git_directory',
        'ref': git_ref,
        'path': dir_path,
        'file_count': file_count,
        # The files read, tree-relative; a tuple, not a category (resolution.resolve_directory, BACK-2854).
        'files': tuple(files),
        'recovered_files': tuple(recovered),  # as resolution.resolve_directory
        # A dict, not a list: every list-valued key is an element category to compare.
        # A file skipped on one side reads as added/removed on the other (BACK-1854).
        **({'skipped_files': skipped} if skipped else {}),
    }
