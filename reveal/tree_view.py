"""Directory tree view for reveal."""

import datetime
import heapq
import os
from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Callable, Generator, List, Optional, Tuple
from .registry import get_analyzer
from .reveal_types import CONTRACT_VERSION
from .utils import format_size
from .utils.results import ResultBuilder
from .utils.shown_names import quoted_name
from .utils.path_utils import (
    DISPLAY, PathFailure, WalkPurpose, _walk_code_files, analysis_skipped_warning, failure_of, hidden_entries_phrase,
    list_dir, shown_path, to_posix, traversal_failed_warning, walk_filter,
)

Hidden = Callable[[Path, bool], Optional[str]]


def _display_purpose(show_hidden: bool) -> WalkPurpose:
    """The display walk (BACK-1581): the tree, --files, --meta, --grep and pack:// show the
    same files -- analysis's, minus dot entries unless asked for and file droppings."""
    return replace(DISPLAY, hide_dot=False) if show_hidden else DISPLAY


def display_filter(root_path: Path, show_hidden: bool = False,
                   respect_gitignore: Optional[bool] = True,
                   exclude_patterns: Optional[List[str]] = None) -> Hidden:
    """The display walk's skip predicate for a tree rooted at *root_path*."""
    return walk_filter(root_path, _display_purpose(show_hidden), exclude_patterns,
                       respect_gitignore)


@dataclass
class TreeViewOptions:
    """Options controlling directory tree rendering."""
    depth: int = 3
    show_hidden: bool = False
    max_entries: int = 200
    fast: bool = False
    respect_gitignore: bool = True
    exclude_patterns: Optional[List[str]] = None
    dir_limit: int = 50
    sort_by: Optional[str] = None
    sort_desc: bool = False
    include_extensions: Optional[List[str]] = None


def _collect_matching_files(
    root_path: Path, show_hidden: bool, respect_gitignore: Optional[bool],
    exclude_patterns: Optional[List[str]], exts: Optional[set],
    lost_dirs: Optional[List[PathFailure]] = None,
) -> Generator[Tuple[Path, os.stat_result], None, None]:
    """Yield (fpath, stat) for each file the display walk keeps under root_path; a directory the
    walk could not list goes to *lost_dirs* (BACK-3015)."""
    on_error = (lambda error: lost_dirs.append(failure_of(error))) if lost_dirs is not None else None
    for fpath in _walk_code_files(root_path, exclude_patterns, respect_gitignore,
                                  purpose=_display_purpose(show_hidden), on_error=on_error):
        if exts and fpath.suffix.lower().lstrip('.') not in exts:
            continue
        try:
            yield fpath, fpath.stat()
        except OSError:
            continue


def _sort_files(files: list, sort_by: Optional[str], sort_desc: bool) -> None:
    """Sort (fpath, stat) list in-place by sort_by key."""
    effective_sort = sort_by or 'mtime'
    if effective_sort in ('mtime', 'modified'):
        files.sort(key=lambda x: x[1].st_mtime, reverse=sort_desc)
    elif effective_sort == 'size':
        files.sort(key=lambda x: x[1].st_size, reverse=sort_desc)
    elif effective_sort == 'name':
        files.sort(key=lambda x: x[0].name.lower(), reverse=sort_desc)


def _collect_sorted_file_entries(root_path: Path, show_hidden: bool,
                                 respect_gitignore: bool,
                                 exclude_patterns: Optional[List[str]],
                                 sort_by: Optional[str], sort_desc: bool,
                                 include_extensions: Optional[List[str]],
                                 max_entries: int,
                                 lost_dirs: Optional[List[PathFailure]] = None,
                                 ) -> Tuple[List[Tuple[Path, os.stat_result]], Optional[int]]:
    """Collect and sort (fpath, stat) entries for a flat file listing.

    Shared by show_file_list (text) and show_file_list_json — the collection/
    sort/cap logic is identical, only the rendering differs.

    Returns:
        (files, total_count) — total_count is set only when capping discarded
        entries beyond max_entries (None if unlimited or nothing was capped).
    """
    exts = {e.lower().lstrip('.') for e in include_extensions} if include_extensions else None

    effective_sort = sort_by or 'mtime'
    file_gen = _collect_matching_files(root_path, show_hidden, respect_gitignore,
                                       exclude_patterns, exts, lost_dirs)
    unlimited = max_entries <= 0

    # For mtime sort (the default and most common case) use a bounded heap so we
    # never hold more than max_entries tuples in memory regardless of directory size.
    # For name/size sorts we need a full pass anyway — materialize then sort.
    total_count = None
    if effective_sort in ('mtime', 'modified'):
        mtime_key = lambda x: x[1].st_mtime  # noqa: E731
        if unlimited:
            files = list(file_gen)
            files.sort(key=mtime_key, reverse=sort_desc)
        elif sort_desc:
            files = heapq.nlargest(max_entries, file_gen, key=mtime_key)
        else:
            files = heapq.nsmallest(max_entries, file_gen, key=mtime_key)
            files.sort(key=mtime_key)  # nsmallest doesn't guarantee order
    else:
        files = list(file_gen)
        _sort_files(files, sort_by, sort_desc)
        if not unlimited and len(files) > max_entries:
            total_count = len(files)
            files = files[:max_entries]

    return files, total_count


def show_file_list(path: str, show_hidden: bool = False,
                   respect_gitignore: bool = True,
                   exclude_patterns: Optional[List[str]] = None,
                   sort_by: Optional[str] = None,
                   sort_desc: bool = True,
                   include_extensions: Optional[List[str]] = None,
                   max_entries: int = 500,
                   traversal_failures: Optional[List[PathFailure]] = None) -> str:
    """Show a flat sorted file list — replaces `find dir/ | sort -rn`.

    Args:
        path: Directory path
        show_hidden: Whether to include hidden files/dirs
        respect_gitignore: Whether to respect .gitignore rules
        exclude_patterns: Additional patterns to exclude
        sort_by: Sort key: 'mtime'/'modified' (default), 'name', 'size'
        sort_desc: If True, newest/largest/z-first (default: True)
        include_extensions: If set, only include files with these extensions
        max_entries: Cap on files shown. 0 (or negative) means unlimited,
                     matching show_directory_tree's --max-entries semantics.
        traversal_failures: Receives each directory the walk could not list; the list says so
                     after its body (BACK-3015)

    Returns:
        Formatted list string, one file per line with date prefix
    """
    root_path = Path(path)
    if not root_path.is_dir():
        return f"Error: {root_path} is not a directory"

    lost_dirs: List[PathFailure] = [] if traversal_failures is None else traversal_failures
    files, total_count = _collect_sorted_file_entries(
        root_path, show_hidden, respect_gitignore, exclude_patterns,
        sort_by, sort_desc, include_extensions, max_entries, lost_dirs)

    if not files:
        ext_suffix = f" (ext: {','.join(include_extensions)})" if include_extensions else ""
        return '\n'.join([f"No files found in {quoted_name(str(path))}{ext_suffix}", *_lost_dirs_lines(lost_dirs, root_path)])

    lines = []
    for fpath, stat in files:
        date_str = datetime.datetime.fromtimestamp(stat.st_mtime).strftime('%Y-%m-%d %H:%M')
        try:
            rel = fpath.relative_to(root_path)
        except ValueError:
            rel = fpath
        lines.append(f"{date_str}  {shown_path(rel)}")

    if not (max_entries <= 0) and len(files) == max_entries:
        lines.append(f"\n... showing first {max_entries} entries (use --max-entries 0 to show all)"
                      if total_count is None else
                      f"\n... showing first {max_entries} of {total_count} entries (use --max-entries 0 to show all)")
    lines.extend(_lost_dirs_lines(lost_dirs, root_path))

    return '\n'.join(lines)


def show_file_list_json(path: str, show_hidden: bool = False,
                        respect_gitignore: bool = True,
                        exclude_patterns: Optional[List[str]] = None,
                        sort_by: Optional[str] = None,
                        sort_desc: bool = True,
                        include_extensions: Optional[List[str]] = None,
                        max_entries: int = 500,
                        traversal_failures: Optional[List[PathFailure]] = None) -> dict:
    """JSON counterpart to show_file_list — same entries, structured shape; a directory the walk
    could not list is an ``analysis_incomplete`` warning in ``meta.warnings`` (BACK-3015)."""
    root_path = Path(path)
    if not root_path.is_dir():
        return {'error': f'{root_path} is not a directory'}

    lost_dirs: List[PathFailure] = [] if traversal_failures is None else traversal_failures
    files, total_count = _collect_sorted_file_entries(
        root_path, show_hidden, respect_gitignore, exclude_patterns,
        sort_by, sort_desc, include_extensions, max_entries, lost_dirs)

    entries = []
    for fpath, stat in files:
        try:
            rel = fpath.relative_to(root_path)
        except ValueError:
            rel = fpath
        entries.append({
            'path': to_posix(rel),  # '/' on every OS (BACK-1586)
            'modified': datetime.datetime.fromtimestamp(stat.st_mtime).isoformat(timespec='seconds'),
            'size': stat.st_size,
        })

    result: dict = dict(ResultBuilder.create('file_list', to_posix(root_path), source_type='directory',
                                  contract_version=CONTRACT_VERSION,
                                  data={'path': to_posix(root_path), 'entries': entries}))
    if total_count is not None:
        result['total_count'] = total_count
    lost = traversal_failed_warning(lost_dirs, root_path)
    if lost:
        result['meta']['warnings'].append(lost)
    return result


def show_directory_tree(path: str, options: Optional[TreeViewOptions] = None, *,
                        failures: Optional[List[Tuple[str, str]]] = None,
                        traversal_failures: Optional[List[PathFailure]] = None, **kwargs) -> str:
    """Show directory tree with file info.

    Args:
        path: Directory path
        options: TreeViewOptions instance. If not provided, built from kwargs for
                 backwards compatibility.
        failures: Receives ``(path, cause)`` for each file whose line count could not be read; the tree
                  discloses them in a warning line after the body (BACK-2325)
        traversal_failures: Receives each directory the walk could not list, disclosed the same way
                  (an unreadable directory is not an empty one, BACK-3015)
        **kwargs: Backwards-compatible keyword arguments corresponding to TreeViewOptions
                  fields (depth, show_hidden, max_entries, fast, respect_gitignore,
                  exclude_patterns, dir_limit, sort_by, sort_desc, include_extensions).

    Returns:
        Formatted tree string
    """
    if options is None:
        options = TreeViewOptions(
            depth=kwargs.get('depth', 3),
            show_hidden=kwargs.get('show_hidden', False),
            max_entries=kwargs.get('max_entries', 200),
            fast=kwargs.get('fast', False),
            respect_gitignore=kwargs.get('respect_gitignore', True),
            exclude_patterns=kwargs.get('exclude_patterns', None),
            dir_limit=kwargs.get('dir_limit', 50),
            sort_by=kwargs.get('sort_by', None),
            sort_desc=kwargs.get('sort_desc', False),
            include_extensions=kwargs.get('include_extensions', None),
        )

    root_path = Path(path)

    if not root_path.is_dir():
        return f"Error: {root_path} is not a directory"

    hidden = display_filter(root_path, options.show_hidden, options.respect_gitignore,
                            options.exclude_patterns)

    # Count total entries first for warnings, plus tally what's suppressed (BACK-1224)
    total_entries, suppressed = _count_entries_with_suppressed(root_path, options.depth, hidden)

    lines = [f"{quoted_name(root_path.name or str(root_path))}/\n"]

    # Warn if directory is large and user hasn't disabled limits
    if total_entries > 500 and (options.max_entries > 0 or options.dir_limit > 0):
        lines.append(f"⚠️  Large directory detected ({total_entries} entries)")
        lines.append(f"   Showing first {options.max_entries} entries, {options.dir_limit} per directory "
                      f"(use --max-entries 0 --dir-limit 0 for unlimited)")
        if not options.fast:
            lines.append("   Consider using --fast to skip line counting for better performance\n")

    # Track how many entries we've shown
    context: dict[str, Any] = {
        'count': 0, 'max_entries': options.max_entries, 'truncated': 0,
        'dir_limit': options.dir_limit, 'sort_by': options.sort_by,
        'sort_desc': options.sort_desc, 'include_extensions': options.include_extensions,
        'max_entries_hit': False, 'dir_limit_hit': False, 'failures': [] if failures is None else failures,
        'lost_dirs': [] if traversal_failures is None else traversal_failures,
    }
    _walk_directory(root_path, lines, depth=options.depth, fast=options.fast, context=context,
                   hidden=hidden)

    # Show truncation message if we hit the limit — name whichever flag(s) actually fired,
    # since --max-entries 0 alone won't expand a directory still capped by --dir-limit (BACK-864).
    if context['truncated'] > 0:
        hints = []
        if context['max_entries_hit']:
            hints.append('--max-entries 0')
        if context['dir_limit_hit']:
            hints.append('--dir-limit 0')
        lines.append(f"\n... {context['truncated']} more entries (use {' '.join(hints)} to show all)")

    # Show suppressed-entries footer (BACK-1224) — filtering is legitimate, silence isn't
    suppressed_footer = _format_suppressed_footer(suppressed)
    if suppressed_footer:
        lines.append(f"\n{suppressed_footer}")
    lost = _lost_files_warning(context['failures'], root_path)
    if lost:
        from .utils.warning_render import meta_warning_lines
        lines.append('')
        lines.extend(meta_warning_lines({'meta': {'warnings': [lost]}}))
    lines.extend(_lost_dirs_lines(context['lost_dirs'], root_path))

    # Add navigation hint
    lines.append(f"\nUsage: reveal {quoted_name(str(path))}/<file>")

    return '\n'.join(lines)


def _symlink_loop(entry: Path) -> Optional[str]:
    """The link text of a directory symlink whose target holds the link itself, else None.

    ``back -> ..`` makes the tree contain itself; following it prints the same directories
    again under ``back/``, bounded only by the depth limit (BACK-1416). Other directory
    symlinks are followed as before.
    """
    try:
        if not entry.is_symlink():
            return None
        target = entry.resolve()
        parent = entry.parent.resolve()
        return os.readlink(entry) if target == parent or target in parent.parents else None
    except OSError:
        return None


def _count_entries(path: Path, depth: int, hidden: Hidden) -> int:
    """Count total entries in directory tree (fast, no analysis)."""
    count, _ = _count_entries_with_suppressed(path, depth, hidden)
    return count


# A walk cause -> the tally key the footer and JSON suppressed_count use.
_TALLY_KEY = {'dot': 'hidden'}


def _count_entries_with_suppressed(path: Path, depth: int, hidden: Hidden) -> Tuple[int, Counter]:
    """Count kept entries, plus a tally of suppressed ones by cause (BACK-1224).

    Only descends into KEPT directories, so a suppressed directory contributes one tally
    entry for itself rather than walking its full subtree -- the footer's framing ("N
    entries hidden here"), and cheap.
    """
    suppressed: Counter = Counter()

    if depth <= 0:
        return 0, suppressed

    kept = list_dir(path, hidden, lambda _p, _d, cause: suppressed.update(
        [_TALLY_KEY.get(cause, cause)]))
    if kept is None:
        return 0, suppressed

    count = len(kept)
    for entry, is_dir in kept:
        if is_dir and _symlink_loop(entry) is None:
            sub_count, sub_suppressed = _count_entries_with_suppressed(entry, depth - 1, hidden)
            count += sub_count
            suppressed += sub_suppressed

    return count, suppressed


def _format_suppressed_footer(suppressed: Counter) -> Optional[str]:
    """Render the '... N entries hidden by ...' footer from a cause tally (BACK-1224).

    The wording is the walker seam's (``hidden_entries_phrase``), which the analysis
    engines' ``scope_hidden`` warning uses too (BACK-2065).
    """
    phrase = hidden_entries_phrase(suppressed)
    return f"... {phrase}" if phrase else None


def _initialize_context() -> dict:
    """Initialize empty context dictionary."""
    return {'count': 0, 'max_entries': 0, 'truncated': 0, 'dir_limit': 0,
             'max_entries_hit': False, 'dir_limit_hit': False}


def _get_sorted_entries(path: Path, hidden: Hidden, sort_by: Optional[str] = None,
                        sort_desc: bool = False, context: Optional[dict] = None) -> Optional[List[Path]]:
    """The display walk's entries of one directory, sorted; None if it can't be listed, which
    *context*'s ``lost_dirs`` records (BACK-3015)."""
    lost_dirs = context.get('lost_dirs') if context is not None else None
    on_error = (lambda error: lost_dirs.append(failure_of(error))) if lost_dirs is not None else None
    listed = list_dir(path, hidden, on_error=on_error)
    if listed is None:
        return None
    entries = [entry for entry, _ in listed]

    if sort_by in ('mtime', 'modified'):
        entries.sort(key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=sort_desc)
    elif sort_by == 'size':
        entries.sort(key=lambda p: p.stat().st_size if p.is_file() else 0, reverse=sort_desc)
    elif sort_by == 'name':
        entries.sort(key=lambda p: p.name.lower(), reverse=sort_desc)
    else:
        # Default: dirs first, then alphabetical
        entries.sort(key=lambda p: (not p.is_dir(), p.name))

    return entries


def _filter_entries(entries: List[Path],
                    include_extensions: Optional[List[str]] = None) -> List[Path]:
    """Keep directories, and files with one of *include_extensions* (all if unset)."""
    if include_extensions:
        exts = {e.lower().lstrip('.') for e in include_extensions}
        entries = [e for e in entries if e.is_dir() or e.suffix.lower().lstrip('.') in exts]
    return entries


def _check_global_limit(context: dict, entries: List[Path], i: int) -> bool:
    """Check if global entry limit reached. Updates truncated count if so.

    Returns:
        True if limit reached and should stop
    """
    if context['max_entries'] > 0 and context['count'] >= context['max_entries']:
        context['truncated'] += len(entries) - i
        context['max_entries_hit'] = True
        return True
    return False


def _check_dir_limit(dir_limit: int, dir_entry_count: int, entries: List[Path], i: int,
                     lines: List[str], prefix: str, context: dict) -> bool:
    """Check if per-directory limit reached. Adds snip message if so.

    Returns:
        True if limit reached and should stop
    """
    if dir_limit > 0 and dir_entry_count >= dir_limit:
        snipped_count = len(entries) - i
        lines.append(f"{prefix}└── [snipped {snipped_count} more entries] (--dir-limit 0 to show all)")
        context['truncated'] += snipped_count
        context['dir_limit_hit'] = True
        return True
    return False


def _get_tree_connectors(is_last: bool) -> tuple:
    """Get tree connector and extension characters.

    Returns:
        (connector, extension) tuple
    """
    if is_last:
        return '└── ', '    '
    else:
        return '├── ', '│   '


def _process_file_entry(entry: Path, lines: List[str], prefix: str, connector: str,
                       context: dict, fast: bool) -> int:
    """Process file entry and add to output.

    Returns:
        Number of entries added (always 1 for files)
    """
    file_info = _get_file_info(entry, fast=fast, failures=context.get('failures'))
    lines.append(f"{prefix}{connector}{file_info}")
    context['count'] += 1
    return 1


def _process_dir_entry(entry: Path, lines: List[str], prefix: str, connector: str, extension: str,
                      context: dict, depth: int, fast: bool, hidden: Hidden) -> int:
    """Process directory entry and recurse.

    Returns:
        Number of entries added (always 1 for directories)
    """
    loop = _symlink_loop(entry)
    if loop is not None:
        lines.append(f"{prefix}{connector}{quoted_name(entry.name)}/ -> {quoted_name(loop)}  (symlink loop, not followed)")
        context['count'] += 1
        return 1
    lines.append(f"{prefix}{connector}{quoted_name(entry.name)}/")
    context['count'] += 1
    _walk_directory(entry, lines, prefix + extension, depth - 1, fast, context, hidden)
    return 1


def _walk_directory(path: Path, lines: List[str], prefix: str = '', depth: int = 3,
                   fast: bool = False, context: Optional[dict] = None,
                   hidden: Optional[Hidden] = None):
    """Recursively walk directory and build tree.

    Args:
        path: Directory to walk
        lines: Output lines list
        prefix: Tree prefix for indentation
        depth: Remaining depth
        fast: Skip expensive operations
        context: Shared context dict with 'count', 'max_entries', 'truncated', 'dir_limit'
        hidden: the display walk's predicate (``display_filter``); default: rooted at *path*
    """
    if depth <= 0:
        return

    context = context or _initialize_context()
    hidden = hidden or display_filter(path)

    sort_by = context.get('sort_by')
    sort_desc = context.get('sort_desc', False)
    include_extensions = context.get('include_extensions')

    entries = _get_sorted_entries(path, hidden, sort_by=sort_by, sort_desc=sort_desc, context=context)
    if entries is None:
        return

    entries = _filter_entries(entries, include_extensions=include_extensions)

    dir_limit = context.get('dir_limit', 0)
    dir_entry_count = 0

    for i, entry in enumerate(entries):
        if _check_global_limit(context, entries, i):
            return

        if _check_dir_limit(dir_limit, dir_entry_count, entries, i, lines, prefix, context):
            return

        is_last = (i == len(entries) - 1)
        connector, extension = _get_tree_connectors(is_last)

        if entry.is_file():
            dir_entry_count += _process_file_entry(entry, lines, prefix, connector, context, fast)
        elif entry.is_dir():
            dir_entry_count += _process_dir_entry(entry, lines, prefix, connector, extension,
                                                  context, depth, fast, hidden)


def show_directory_tree_json(path: str, options: Optional[TreeViewOptions] = None, *,
                             failures: Optional[List[Tuple[str, str]]] = None,
                             traversal_failures: Optional[List[PathFailure]] = None, **kwargs) -> dict:
    """JSON counterpart to show_directory_tree — same traversal (depth,
    dir_limit, max_entries, sort, filters), structured shape instead of an
    ASCII tree. See show_directory_tree for arg semantics; a file whose line count
    could not be read is an ``analysis_failed`` warning in ``meta.warnings``.
    """
    if options is None:
        options = TreeViewOptions(
            depth=kwargs.get('depth', 3),
            show_hidden=kwargs.get('show_hidden', False),
            max_entries=kwargs.get('max_entries', 200),
            fast=kwargs.get('fast', False),
            respect_gitignore=kwargs.get('respect_gitignore', True),
            exclude_patterns=kwargs.get('exclude_patterns', None),
            dir_limit=kwargs.get('dir_limit', 50),
            sort_by=kwargs.get('sort_by', None),
            sort_desc=kwargs.get('sort_desc', False),
            include_extensions=kwargs.get('include_extensions', None),
        )

    root_path = Path(path)
    if not root_path.is_dir():
        return {'error': f'{root_path} is not a directory'}

    hidden = display_filter(root_path, options.show_hidden, options.respect_gitignore,
                            options.exclude_patterns)

    context: dict[str, Any] = {
        'count': 0, 'max_entries': options.max_entries, 'truncated': 0,
        'dir_limit': options.dir_limit, 'sort_by': options.sort_by,
        'sort_desc': options.sort_desc, 'include_extensions': options.include_extensions,
        'max_entries_hit': False, 'dir_limit_hit': False, 'failures': [] if failures is None else failures,
        'lost_dirs': [] if traversal_failures is None else traversal_failures,
    }
    entries = _walk_directory_json(root_path, depth=options.depth, fast=options.fast,
                                   context=context, hidden=hidden)

    # The Output Contract envelope every other JSON answer carries (BACK-1591).
    result: dict = dict(ResultBuilder.create('directory_tree', to_posix(root_path), source_type='directory',
                                  contract_version=CONTRACT_VERSION,
                                  data={'path': to_posix(root_path), 'name': root_path.name or to_posix(root_path),
                                        'entries': entries}))
    if context['truncated'] > 0:
        result['truncated'] = context['truncated']
    for lost in (_lost_files_warning(context['failures'], root_path),
                 traversal_failed_warning(context['lost_dirs'], root_path)):
        if lost:
            result['meta']['warnings'].append(lost)

    # Suppressed-entries tally (BACK-1224) — same footer info as show_directory_tree,
    # structured for MCP/agent consumers instead of formatted text.
    _, suppressed = _count_entries_with_suppressed(root_path, options.depth, hidden)
    if suppressed:
        result['suppressed_count'] = {'total': sum(suppressed.values()), **dict(suppressed)}

    return result


def _check_dir_limit_json(dir_limit: int, dir_entry_count: int, entries: List[Path], i: int,
                          context: dict) -> bool:
    """JSON counterpart to _check_dir_limit — records the truncation count
    without appending an ASCII "[snipped ...]" line."""
    if dir_limit > 0 and dir_entry_count >= dir_limit:
        context['truncated'] += len(entries) - i
        context['dir_limit_hit'] = True
        return True
    return False


def _lost_dirs_lines(lost_dirs: List[PathFailure], root_path: Path) -> List[str]:
    """The text lines of the directories the listing could not list: the shared
    ``analysis_incomplete`` warning the JSON carries, rendered as every warning is (BACK-3015)."""
    lost = traversal_failed_warning(lost_dirs, root_path)
    if not lost:
        return []
    from .utils.warning_render import meta_warning_lines
    return ['', *meta_warning_lines({'meta': {'warnings': [lost]}})]


def _lost_files_warning(failures: List[Tuple[str, str]], root_path: Path):
    """The ``analysis_failed`` warning of the files the tree could not read, as ``--grep`` on the same tree says it
    (BACK-2520): the cause without the errno or the path (``failure_of``, BACK-2249), each file relative to the tree."""
    return analysis_skipped_warning(failures, root_path, 'the listing is incomplete; their line counts are missing')


def _record_failure(path: Path, error: BaseException, failures: Optional[List[Tuple[str, str]]]) -> str:
    """The entry's error text (``failure_of``: no errno or path); a file that could not be read (an ``OSError``) is
    also lost evidence, recorded in *failures*. Another error is the analyzer's (an office file's metadata has no line
    count): the entry says it, the listing is not incomplete for it."""
    cause = failure_of(error).cause
    if failures is not None and isinstance(error, OSError):
        failures.append((to_posix(path), cause))
    return cause


def _file_entry_json(path: Path, fast: bool, failures: Optional[List[Tuple[str, str]]] = None) -> dict:
    """Structured counterpart to _get_file_info."""
    entry: dict = {'name': path.name, 'type': 'file'}
    try:
        entry.update(_file_facts(path, fast))
    except Exception as e:  # boundary-ok: broad-except -- an analyzer is arbitrary per-language code; the tree entry carries the error text instead of lines or size
        entry['error'] = _record_failure(path, e, failures)
    return entry


def _file_facts(path: Path, fast: bool) -> dict:
    """What a tree entry says about a file: ``lines`` and ``language`` from its analyzer when the analyzer counts lines,
    else ``size`` (and ``language`` when an analyzer reads it: an office file's metadata has no line count, BACK-2783);
    ``size`` alone in fast mode or with no analyzer."""
    if fast:
        return {'size': os.stat(path).st_size}
    analyzer_class = get_analyzer(str(path))
    if not analyzer_class:
        return {'size': os.stat(path).st_size}
    analyzer = analyzer_class(str(path))
    meta = analyzer.get_metadata()
    if 'lines' in meta:
        return {'lines': meta['lines'], 'language': analyzer.type_name}
    return {'size': os.stat(path).st_size, 'language': analyzer.type_name}


def _walk_directory_json(path: Path, depth: int = 3, fast: bool = False,
                         context: Optional[dict] = None,
                         hidden: Optional[Hidden] = None) -> List[dict]:
    """JSON counterpart to _walk_directory — same traversal/filter/limit
    logic, building nested entry dicts instead of ASCII tree lines."""
    if depth <= 0:
        return []

    context = context or _initialize_context()
    hidden = hidden or display_filter(path)

    sort_by = context.get('sort_by')
    sort_desc = context.get('sort_desc', False)
    include_extensions = context.get('include_extensions')

    entries = _get_sorted_entries(path, hidden, sort_by=sort_by, sort_desc=sort_desc, context=context)
    if entries is None:
        return []

    entries = _filter_entries(entries, include_extensions=include_extensions)

    dir_limit = context.get('dir_limit', 0)
    dir_entry_count = 0
    result: List[dict] = []

    for i, entry in enumerate(entries):
        if _check_global_limit(context, entries, i):
            return result

        if _check_dir_limit_json(dir_limit, dir_entry_count, entries, i, context):
            return result

        if entry.is_file():
            result.append(_file_entry_json(entry, fast, context.get('failures')))
            context['count'] += 1
            dir_entry_count += 1
        elif entry.is_dir():
            loop = _symlink_loop(entry)
            if loop is not None:
                result.append({'name': entry.name, 'type': 'dir', 'children': [],
                               'symlink_loop': loop})
                context['count'] += 1
                dir_entry_count += 1
                continue
            children = _walk_directory_json(entry, depth - 1, fast, context, hidden)
            result.append({'name': entry.name, 'type': 'dir', 'children': children})
            context['count'] += 1
            dir_entry_count += 1

    return result


def _get_file_info(path: Path, fast: bool = False, failures: Optional[List[Tuple[str, str]]] = None) -> str:
    """Get formatted file info for tree display.

    Args:
        path: File path
        fast: If True, skip expensive line counting
        failures: Receives ``(path, cause)`` when the file's info could not be read

    Returns:
        Formatted string like "app.py (247 lines, Python)" or "app.py (12.5 KB)"
    """
    try:
        facts = _file_facts(path, fast)
        amount = f"{facts['lines']} lines" if 'lines' in facts else format_size(facts['size'])
        language = facts.get('language')
        name = quoted_name(path.name)
        return f"{name} ({amount}, {language})" if language else f"{name} ({amount})"
    except Exception as e:  # boundary-ok: broad-except -- an analyzer is arbitrary per-language code; the label falls back to the file name and the loss is recorded for the tree's warning
        _record_failure(path, e, failures)
        return quoted_name(path.name)
