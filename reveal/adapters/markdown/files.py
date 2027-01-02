"""File operations for markdown adapter."""

import logging
import re
import stat
import yaml
from pathlib import Path
from typing import Callable, Dict, Any, Optional, List, Tuple, cast

from ...registry import get_markdown_extensions
from ...utils.links import link_kind
from ...utils.path_utils import OnHidden, _walk_code_files, to_posix, to_relative_display, failure_of, failure_records

logger = logging.getLogger(__name__)


def find_markdown_files(base_path: Path, *,
                        on_error: Optional[Callable[[OSError], None]] = None,
                        on_hidden: Optional[OnHidden] = None) -> List[Path]:
    """Find all markdown files in base_path recursively.

    Args:
        base_path: Directory or file path to search
        on_error: Receive root-stat and directory-enumeration errors when requested
        on_hidden: Receive each entry the shared walk left out and why (a ``HiddenTally``), BACK-2834

    Returns:
        List of Path objects to markdown files
    """
    if on_error is not None:
        try:
            is_file = stat.S_ISREG(base_path.stat().st_mode)
        except OSError as exc:
            on_error(exc)
            return []
    else:
        if not base_path.exists():
            return []
        is_file = base_path.is_file()

    md_exts = tuple(get_markdown_extensions())

    if is_file:
        if base_path.suffix.lower() in md_exts:
            return [base_path]
        return []

    # The shared walk (BACK-1516): what git ignores (BACK-1386), REVEAL_IGNORE and
    # --exclude. Its own os.walk honored only .gitignore. Only .git is pruned beyond
    # those -- the code walkers' skip list (build/, dist/, vendor/...) is not applied to docs.
    return sorted(fp for fp in _walk_code_files(base_path, prune_noise=False, on_error=on_error,
                                              on_hidden=on_hidden)
                  if fp.name.lower().endswith(md_exts))


def unreadable_warning(unreadable: List[Tuple[str, str]], consequence: str,
                       base: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    """One ``unreadable_files`` meta warning for markdown files that could not be read
    (BACK-1854); None when none failed. *consequence* says what is missing."""
    if not unreadable:
        return None
    paths = sorted(unreadable)
    shown = [to_relative_display(f, base) if base else to_posix(f) for f, _ in paths[:5]]
    more = f" and {len(paths) - len(shown)} more" if len(paths) > len(shown) else ''
    causes = ', '.join(sorted({cause.split(':', 1)[0] for _, cause in paths}))
    return {
        'type': 'unreadable_files',
        'count': len(paths),
        'files': shown,
        'failures': failure_records(paths, base),
        'message': f"{len(paths)} file(s) could not be read ({causes}) -- {consequence}: "
                   f"{', '.join(shown)}{more}",
    }


def malformed_warning(malformed: List[Tuple[str, str]], base: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    """The loss of an answer over documents whose front matter did not parse, each ``(path, reason)`` with the reason ``--view
    lint`` prints (``extract_frontmatter_diagnostic``); None when there is none. Every field of theirs reads as absent, so a
    filter, a column or a count is wrong about them, not merely short (BACK-3388)."""
    if not malformed:
        return None
    records = failure_records(malformed, base, cause='malformed_yaml')
    names = [str(record['path']) for record in records[:5]]
    more = f' and {len(records) - len(names)} more' if len(records) > len(names) else ''
    return {
        'type': 'analysis_failed', 'field': 'front_matter', 'count': len(records), 'files': names, 'failures': records,
        'message': f"{len(records)} document(s) have front matter that does not parse, so their fields read as absent here: "
                   f"{', '.join(names)}{more} (--view lint says why)",
    }


def is_content_failure(failure: str) -> bool:
    """Whether an ``"ErrorType: message"`` read failure came from the file's bytes.

    Undecodable bytes fail the same way on every read of an unchanged file; any other
    failure (``PermissionError``, a vanished file) belongs to the environment and can clear
    with mtime and size unchanged, so no stat-keyed cache may keep it (BACK-2119).
    """
    return failure.startswith('UnicodeDecodeError:')


def read_body_outcome(path: Path, *, content: Optional[str] = None) -> Tuple[str, Optional[str]]:
    """``(body, failure)``: the body text of a markdown file (content after frontmatter), or
    ``('', "ErrorType: message")`` when the file could not be read -- an empty body that
    means "unreadable", which a caller must not treat as "contains nothing" (BACK-1854).
    Supplying already-read ``content`` keeps selection and ranking on the same read.
    """
    if content is None:
        try:
            content = path.read_text(encoding='utf-8')
        except (OSError, UnicodeDecodeError) as e:
            cause = failure_of(e).cause  # returned and disclosed (unreadable_files), not printed again (BACK-2614 B10)
            logger.debug("Failed to read %s, treating body as empty: %s", to_posix(path), cause)
            return '', cause

    if not content.startswith('---'):
        return content, None

    end_match = re.search(r'\n---\s*\n', content[3:])
    if not end_match:
        return content, None

    body_start = 3 + end_match.end()
    return content[body_start:], None


def read_body_text(path: Path) -> str:
    """Read the body text of a markdown file (content after frontmatter).

    Args:
        path: Path to markdown file

    Returns:
        Body text as string, or full content if no frontmatter; '' when the file cannot be
        read (use read_body_outcome to tell that from an empty body)
    """
    return read_body_outcome(path)[0]


def extract_internal_links(path: Path, base_path: Path) -> List[str]:
    """``extract_internal_links_outcome`` without the failure: [] for an unreadable file."""
    return extract_internal_links_outcome(path, base_path)[0]


def extract_internal_links_outcome(path: Path, base_path: Path) -> Tuple[List[str], Optional[str]]:
    """``(links, failure)``: internal markdown links from a file as relative paths;
    ``([], "ErrorType: message")`` when the file could not be read (BACK-1854).

    Scans for ``[text](url)`` patterns.  Skips links that name no file (``link_kind``)
    and anchor-only links (#section).  Resolves each URL relative to the source
    file's directory, then expresses the target as a path relative to base_path.
    Only returns targets that actually exist on disk within base_path.

    Args:
        path: Source markdown file.
        base_path: The directory being indexed (links outside it are ignored).

    Returns:
        Sorted list of relative path strings (using forward slashes).
    """
    try:
        content = path.read_text(encoding='utf-8')
    except (OSError, UnicodeDecodeError) as e:
        cause = failure_of(e).cause  # returned and disclosed (unreadable_files), not printed again (BACK-2614 B10)
        logger.debug("Failed to read %s, reporting no internal links: %s", to_posix(path), cause)
        return [], cause

    # [text](url) — grab the URL portion
    pattern = re.compile(r'\[([^\]]*)\]\(([^)\s]+)[^)]*\)')
    base_resolved = base_path.resolve()
    seen: set = set()
    results: List[str] = []

    for m in pattern.finditer(content):
        url = m.group(2)
        # Skip external, anchor-only, and non-markdown links
        if link_kind(url) != 'internal':
            continue
        if url.startswith('#'):
            continue
        # Strip inline anchor from the filename
        url_file = url.split('#')[0]
        if not url_file:
            continue
        if not url_file.lower().endswith(tuple(get_markdown_extensions())):
            continue

        # Resolve relative to the source file's directory
        try:
            resolved = (path.parent / url_file).resolve()
        except (OSError, RuntimeError, ValueError):  # unresolvable: a symlink loop, a NUL in the URL
            continue

        # Must exist and live under base_path
        try:
            rel = resolved.relative_to(base_resolved)
        except ValueError:
            continue

        if not resolved.exists():
            continue

        rel_str = to_posix(rel)
        if rel_str not in seen:
            seen.add(rel_str)
            results.append(rel_str)

    return sorted(results), None


def extract_frontmatter(path: Path) -> Optional[Dict[str, Any]]:
    """Extract YAML frontmatter from a markdown file.

    Args:
        path: Path to markdown file

    Returns:
        Frontmatter dict or None if no valid frontmatter
    """
    return extract_frontmatter_diagnostic(path)['frontmatter']


def extract_frontmatter_diagnostic(path: Path, *, content: Optional[str] = None) -> Dict[str, Any]:
    """Extract YAML frontmatter, distinguishing *why* it's missing (BACK-871).

    ``extract_frontmatter`` collapses "no frontmatter block", "block present
    but truncated/invalid YAML", and "block parses to a non-mapping" into a
    single ``None`` — fine for filtering, useless for a lint report that needs
    to tell an author *what's wrong*.

    Args:
        path: Path to markdown file
        content: Already-read UTF-8 text, when a caller owns the source read

    Returns:
        Dict with keys:
            frontmatter — parsed dict ({} for a block that says so), or None if there is no mapping
            status      — one of 'ok', 'missing', 'empty' (a block with no fields, F002's word), 'malformed'
            error       — human-readable reason when 'malformed' or unreadable, else None
    """
    if content is None:
        try:
            content = path.read_text(encoding='utf-8')
        except (OSError, UnicodeDecodeError) as exc:
            return {'frontmatter': None, 'status': 'missing', 'error': f'unreadable: {failure_of(exc).cause}'}

    if not re.match(r'---[ \t]*(\n|$)', content):  # a longer line of dashes is a rule, not front matter
        return {'frontmatter': None, 'status': 'missing', 'error': None}

    end_match = re.search(r'\n---\s*\n', content[3:])
    if not end_match:
        return {'frontmatter': None, 'status': 'malformed', 'error': 'no closing --- delimiter found'}

    yaml_content = content[3:end_match.start() + 3]

    try:
        result = yaml.safe_load(yaml_content)
    except (yaml.YAMLError, ValueError, RecursionError) as exc:
        # ValueError: safe_load builds a date as it parses, so `date: 2001-02-30` raises it
        # (not a YAMLError) and used to end the whole query over one document (BACK-1855).
        return {'frontmatter': None, 'status': 'malformed', 'error': str(exc)}

    if result is None or result == {}:
        return {'frontmatter': result, 'status': 'empty', 'error': None}
    if not isinstance(result, dict):
        return {
            'frontmatter': None,
            'status': 'malformed',
            'error': f'frontmatter is not a mapping (got {type(result).__name__})',
        }

    return {'frontmatter': cast(Dict[str, Any], result), 'status': 'ok', 'error': None}
