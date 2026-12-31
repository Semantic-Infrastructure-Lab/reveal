"""Git file operations: history, blame, and content retrieval."""

import logging
import os
import re
from datetime import datetime
from pathlib import PurePosixPath
from typing import Dict, Any, List, Optional, Tuple, cast, TYPE_CHECKING
from reveal.reveal_types import CONTRACT_VERSION

from ...errors import MissingResourceError, RequestValidationError
from ...utils.git_command import git_argv
from ...utils.path_utils import failure_of
from ...utils.results import ResultBuilder, note_known_limits, note_truncation
from .params import AGGREGATE_INPUT_HINT, LIMIT
from .qualification import text_evidence
from .commits import (commit_time_text, commit_filter, resolve_commit, disclose_timeline_cut, history_sort, timeline_fields,
                      walk_history)
from reveal.utils.lines import newline_line, normalize_newlines, split_lines

logger = logging.getLogger(__name__)

# Seconds a `git diff` child may run before it is abandoned. The git subprocess calls
# elsewhere in the tree use 30 (utils/gitignore.py _GIT_TIMEOUT_S, `git ls-files`), 10
# (utils/git_range.py) and 5 (utils/provenance.py); none exist
# in adapters/git/. A whole-commit diff is the heavy one, so it takes 30 (BACK-1762).
_GIT_DIFF_TIMEOUT_S = 30

# git's own diff, never a program a git config names (diff.external, a textconv): its output is no diff, and
# the repository's own config can name one. Nor its colours: color.ui=always puts escape codes before each + and -
# (BACK-3158).
_GIT_DIFF = ('diff', '--no-ext-diff', '--no-textconv', '--no-color')

_LINE_RANGE_RE = re.compile(r'^[Ll](\d+)-[Ll]?(\d+)$')

_BLAME_NOISE_RE = re.compile(
    r'normalize|line.end|gitattributes|format|whitespace|prettier|eslint'
    r'|black|isort|autopep8|clang.?format',
    re.IGNORECASE,
)

if TYPE_CHECKING:
    import pygit2



def _decode_blob(data: bytes) -> Tuple[str, bool]:
    try:
        return data.decode('utf-8'), False
    except UnicodeDecodeError:
        return data.decode('utf-8', errors='replace'), True


class BlobLines(list):
    """The existing list of lines with read evidence retained until the result is built."""
    def __init__(self, content: str, decoding_loss: bool):
        super().__init__(split_lines(content))
        self.decoding_loss = decoding_loss

def raw_window(query: Dict[str, Any]) -> Tuple[int, Optional[int]]:
    """The (offset, limit) lines of a raw file at a ref: the request's own, else the whole file (BACK-3058)."""
    limit = LIMIT.row_cap(query['limit']) if 'limit' in query else None
    return int(query.get('offset') or 0), limit


def get_file_at_ref(
    repo: 'pygit2.Repository',
    ref: str,
    subpath: str,
    raw: bool = False,
    window: Tuple[int, Optional[int]] = (0, None),
) -> Dict[str, Any]:
    """Get file structure (or raw contents when raw=True) at a specific ref."""
    import pygit2

    commit = resolve_commit(repo, ref)

    try:
        # Navigate to the file in the tree
        tree = commit.tree
        entry = tree[subpath]

        if entry.type_str == 'blob':
            blob = cast('pygit2.Blob', repo[entry.id])
            content, decoding_loss = _decode_blob(blob.data)
            short_hash = str(commit.id)[:7]
            commit_info = {
                'hash': short_hash,
                'author': commit.author.name,
                'date': datetime.fromtimestamp(commit.commit_time).strftime('%Y-%m-%d'),
                'message': commit.message.split('\n')[0].strip(),
            }

            if raw:
                offset, limit = window
                shown_lines = split_lines(content)
                line_count = len(shown_lines)
                if offset or limit is not None:
                    shown_lines = shown_lines[offset:(offset + limit) if limit is not None else None]
                    content = '\n'.join(shown_lines) + ('\n' if shown_lines else '')
                result = ResultBuilder.create(
                    result_type='git_file',
                    source=f"{subpath}@{ref}",
                    source_type='file',
                    contract_version=CONTRACT_VERSION,
                    path=subpath,
                    ref=ref,
                    commit=short_hash,
                    commit_info=commit_info,
                    size=blob.size,
                    content=content,
                    lines=line_count,
                    meta=text_evidence(decoding_loss),
                )
                if len(shown_lines) < line_count:
                    note_truncation(result, 'content', len(shown_lines), line_count, 'limit',
                                    hint=f'lines {offset + 1}-{offset + len(shown_lines)} of {line_count}; '
                                         '--offset N --limit M moves the window')
                return result

            outline = _blob_outline(content, subpath)
            return ResultBuilder.create(
                result_type='git_file_structure',
                source=f"{subpath}@{ref}",
                source_type='file',
                contract_version=CONTRACT_VERSION,
                path=subpath,
                ref=ref,
                commit=short_hash,
                commit_info=commit_info,
                size=blob.size,
                lines=len(split_lines(normalize_newlines(content))),  # numbered as the structure's lines are (BACK-1749)
                meta={**text_evidence(decoding_loss), **outline.pop('meta')},
                **outline,
            )
        else:
            raise RequestValidationError(
                f"Path is not a file: {subpath}\n"
                f"  A file's content needs a file path; a directory has a history and ownership (--view history).\n"
                f"  For the repository overview: reveal git .\n"
                f"  For a specific repo: reveal git /path/to/repo"
            )

    except KeyError as e:
        # Not in the tree at this ref: an invalid resource (exit 2), not a findings answer
        # (BACK-2545). A file deleted earlier still has its history.
        raise MissingResourceError(
            f"File not found at {ref}: {subpath}\n"
            "  A file deleted earlier still has its history: --view history"
        ) from e
    except pygit2.GitError as e:
        raise ValueError(f"File not found at {ref}: {subpath}") from e


def _blob_outline(content: str, subpath: str) -> Dict[str, Any]:
    """The outline of a file at a ref, from the document ``reveal FILE --format json`` prints (BACK-3544). Not its
    ``meta.extractable``: no command reads one element of a file at a ref."""
    from ...display.structure import structure_document  # noqa: I006 -- the one writer of a file's document
    read = _analyze_blob_content(content, subpath)
    if read is None:
        return {'structure': {}, 'meta': {'blob_analysis': {'available': False}}}
    document = structure_document(*read, at_path=subpath)
    meta = {key: value for key, value in document['meta'].items() if key != 'extractable'}
    return {'meta': {'blob_analysis': {'available': True}, **meta},
            **{key: document[key] for key in ('error', 'analyzer', 'structure', 'relationships') if key in document}}


def _analyze_blob_content(content: str, subpath: str) -> Optional[Tuple[Any, Dict[str, Any]]]:
    """``(analyzer, its structure)`` of blob content, written to a temp file for it; None when no analyzer reads it."""
    import tempfile
    from reveal.registry import get_analyzer

    suffix = PurePosixPath(subpath).suffix
    # newline='': write the blob's own line ends; text mode would turn a CRLF blob's \r\n into
    # \r\r\n on Windows, which the analyzer reads as two line breaks (BACK-1736).
    with tempfile.NamedTemporaryFile(mode='w', newline='', suffix=suffix, delete=False,
                                     encoding='utf-8') as f:
        f.write(content)
        temp_path = f.name

    try:
        analyzer_class = get_analyzer(temp_path, allow_fallback=False)
        if not analyzer_class:
            return None
        analyzer = analyzer_class(temp_path)
        return analyzer, analyzer.get_structure()
    finally:
        os.unlink(temp_path)


def get_file_diff(
    repo: 'pygit2.Repository',
    ref: str,
    subpath: str,
    query: Dict[str, Any],
) -> Dict[str, Any]:
    """Get a unified diff of a file at a commit vs its parent.

    Returns commit metadata + the raw diff text. Supports:
    - ?context=N  — context lines (default 3)
    - ?element=func_name  — pre-filter to hunks touching that element
    """
    import subprocess

    commit = resolve_commit(repo, ref)
    if not _diff_target_exists(commit, subpath):
        raise MissingResourceError(f'Path not found at {ref} or its parent: {subpath}')

    short_hash = str(commit.id)[:7]
    context = int(query.get('context', 3))
    element = query.get('element')
    repo_root = repo.workdir.rstrip('/\\') if repo.workdir else '.'

    if commit.parents:
        cmd = git_argv('-C', repo_root, *_GIT_DIFF, f'-U{context}',
                       str(commit.parents[0].id), str(commit.id), '--', subpath)
    else:
        # First commit — diff against the empty tree
        empty_tree = '4b825dc642cb6eb9a060e54bf8d69288fbee4904'
        cmd = git_argv('-C', repo_root, *_GIT_DIFF, f'-U{context}',
                       empty_tree, str(commit.id), '--', subpath)

    try:
        result = subprocess.run(cmd, capture_output=True, timeout=_GIT_DIFF_TIMEOUT_S)
    except FileNotFoundError as e:
        # BACK-1166: match _check_pygit2()'s style of actionable guidance
        # instead of letting a raw errno bubble up through main.py's
        # generic handler.
        raise ValueError(
            "git:// diff requires the 'git' binary on PATH\n\n"
            "Install git: https://git-scm.com/downloads"
        ) from e
    except subprocess.TimeoutExpired as e:
        raise ValueError(
            f"git:// diff timed out after {_GIT_DIFF_TIMEOUT_S}s running 'git diff' on {subpath}"
        ) from e
    if result.returncode != 0:
        # A diff that did not run has empty output, which read as "no changes" (BACK-2616 B7): it is a failure.
        stderr, _ = _decode_blob(result.stderr or b'')
        detail = split_lines(stderr.strip())
        raise ValueError(f"git diff exited {result.returncode} on {subpath}" + (f": {detail[-1]}" if detail else ''))
    diff_text, decoding_loss = _decode_blob(result.stdout)

    if not diff_text:
        diff_text = f"(no changes to {subpath} in this commit)"

    if element:
        diff_text = _filter_diff_to_element(diff_text, element)
        if diff_text.startswith('(no hunks') and not any(
                _get_element_content_at_commit(repo, revision, subpath, element) is not None
                for revision in [commit] + list(commit.parents[:1])):
            raise RequestValidationError(_element_not_found(element, f'{subpath} at {ref} or its parent'))

    commit_info = {
        'hash': short_hash,
        'author': commit.author.name,
        'date': commit_time_text(commit.commit_time),
        'message': commit.message.split('\n')[0].strip(),
    }

    return ResultBuilder.create(
        result_type='git_file_diff',
        source=f"{subpath}@{ref}",
        source_type='file',
        contract_version=CONTRACT_VERSION,
        path=subpath,
        ref=ref,
        commit=short_hash,
        commit_info=commit_info,
        diff_text=diff_text,
        meta=text_evidence(decoding_loss),
        element_filter=element,
    )



def _diff_target_exists(commit, subpath):
    revisions = [commit] + list(commit.parents[:1])
    for revision in revisions:
        try:
            revision.tree[subpath]
            return True
        except KeyError:
            continue
    return False

def _filter_diff_to_element(diff_text: str, element: str) -> str:
    """Return only the hunks from diff_text whose context or body mention element."""
    lines = split_lines(diff_text, keepends=True)
    header_lines: List[str] = []
    hunks: List[List[str]] = []
    current: List[str] = []
    in_header = True

    for line in lines:
        if line.startswith('@@'):
            in_header = False
            if current:
                hunks.append(current)
            current = [line]
        elif in_header:
            header_lines.append(line)
        else:
            current.append(line)

    if current:
        hunks.append(current)

    matching = [h for h in hunks if any(element in l for l in h)]
    if not matching:
        return f"(no hunks in this diff mention '{element}')\n\n" + diff_text

    return ''.join(header_lines) + ''.join(''.join(h) for h in matching)


def get_file_history(
    repo: 'pygit2.Repository',
    ref: str,
    subpath: str,
    query: Dict[str, str],
    result_control,
    query_filters: list,
    format_commit_func,
    matches_all_filters_func,
    commit_touches_file_func,
    is_dir: bool = False,
) -> Dict[str, Any]:
    """Get commit history for a specific file or directory (BACK-1225: is_dir
    labels the result honestly -- the touch-detection function passed in
    (commit_touches_file vs commit_touches_directory) is what actually
    changes behavior; is_dir only affects result_type/source_type/error text."""
    import pygit2

    try:
        limit = LIMIT.row_cap(query.get('limit', 50))

        # Start from HEAD or specified ref
        commit = resolve_commit(repo, ref)

        content_pattern: Optional[str] = query.get('content~') or query.get('content') or None
        keep = commit_filter(repo, format_commit_func, matches_all_filters_func,
                             no_merges=query.get('no_merges') in ('1', 'true', 'yes'),
                             touches=commit_touches_file_func, subpath=subpath,
                             content_pattern=content_pattern)
        walk = walk_history(repo, commit.id, keep, limit, result_control)

        result = ResultBuilder.create(
            result_type='git_directory_history' if is_dir else 'git_file_history',
            source=f"{subpath}@{ref}",
            source_type='directory' if is_dir else 'file',
            contract_version=CONTRACT_VERSION,
            path=subpath,
            ref=ref,
            commits=walk.commits,
            count=len(walk.commits),
            # The whole count when the walk knows it; a walk that stopped at the page only
            # knows a lower bound, which its truncated entry carries (BACK-1547).
            total_matches=walk.total if walk.exact and walk.total != len(walk.commits) else None,
        )
        walk.disclose(result, 'commits')
        if content_pattern:
            disclosure = get_content_search_disclosure()
            if disclosure:
                result.setdefault('warnings', []).append({
                    'type': 'content_search_unavailable',
                    'message': disclosure,
                })
        if getattr(repo, 'is_shallow', False):
            result['shallow_clone'] = True
        return result

    except (KeyError, pygit2.GitError) as e:
        kind = 'directory' if is_dir else 'file'
        raise ValueError(f"Failed to get {kind} history: {subpath}") from e


def get_file_timeline(
    repo: 'pygit2.Repository',
    ref: str,
    subpath: str,
    query: Dict[str, str],
    format_commit_func,
    matches_all_filters_func,
    commit_touches_file_func,
    is_dir: bool = False,
) -> Dict[str, Any]:
    """Bucket commit history for a file or directory by week/month.

    Same walk/filter semantics as get_file_history (works on files and
    directories via the subtree-oid touch check), but returns aggregated
    period counts instead of a flat commit list. Uses a much higher default
    limit than get_file_history since a meaningful timeline needs the full
    matching range, not a 50-commit page. ``is_dir`` only labels ``source_type``,
    as in get_file_history (BACK-1761).
    """
    import pygit2

    bucket = query.get('bucket', 'month')  # its declaration's choices bound it (BACK-2724)

    try:
        limit = LIMIT.row_cap(query.get('limit', 20000))

        commit = resolve_commit(repo, ref)
        keep = commit_filter(repo, format_commit_func, matches_all_filters_func,
                             no_merges=query.get('no_merges') in ('1', 'true', 'yes'),
                             touches=commit_touches_file_func, subpath=subpath)
        walk = walk_history(repo, commit.id, keep, limit)

        result = ResultBuilder.create(
            result_type='git_timeline',
            source=f"{subpath}@{ref}",
            source_type='directory' if is_dir else 'file',
            contract_version=CONTRACT_VERSION,
            path=subpath,
            ref=ref,
            **timeline_fields(walk.commits, bucket),
        )
        disclose_timeline_cut(result, walk)
        if getattr(repo, 'is_shallow', False):
            result['shallow_clone'] = True
        return result

    except (KeyError, pygit2.GitError) as e:
        raise ValueError(f"Failed to get file timeline: {subpath}") from e


# BACK-1166: most recent content-pattern search failure, if any. Reset by
# each of the three entry points that use _commit_diff_contains
# (get_recent_commits, get_commit_history, get_file_history) so a caller can
# tell "pattern genuinely not found" from "search silently degraded" instead
# of both reading as zero matches.
_content_search_error: Optional[str] = None


def get_content_search_disclosure() -> Optional[str]:
    """BACK-1166: one-line reason the content-pattern search degraded during
    the most recent call, or None if it completed cleanly (or wasn't used).
    Callers must reset via _reset_content_search_error() before a new search.
    """
    return _content_search_error


def _reset_content_search_error() -> None:
    global _content_search_error
    _content_search_error = None


def _commit_diff_contains(
    repo: 'pygit2.Repository',
    commit: 'pygit2.Commit',
    subpath: str,
    pattern: str,
) -> bool:
    """Return True if pattern appears in the diff introduced by commit.

    Searches the raw unified diff text, so it matches both added and removed
    lines (classic pickaxe behaviour). Pass subpath='' to search all files.

    BACK-1166: on failure (e.g. the git binary is missing from PATH), records
    the reason via _content_search_error rather than only logging it — used
    as a match filter, so a silent failure here previously made every commit
    fail the check, indistinguishable from a genuine "pattern not found".
    """
    global _content_search_error
    import subprocess
    import pygit2
    repo_root = repo.workdir.rstrip('/\\') if repo.workdir else '.'
    if commit.parents:
        cmd = git_argv('-C', repo_root, *_GIT_DIFF,
                       str(commit.parents[0].id), str(commit.id))
    else:
        empty_tree = '4b825dc642cb6eb9a060e54bf8d69288fbee4904'
        cmd = git_argv('-C', repo_root, *_GIT_DIFF, empty_tree, str(commit.id))
    if subpath:
        cmd += ['--', subpath]
    try:
        result = subprocess.run(cmd, capture_output=True, timeout=_GIT_DIFF_TIMEOUT_S)
        if result.returncode != 0:
            # A diff that did not run is empty output, which reads as "pattern not found"
            # (BACK-1854): say it was not searched.
            stderr, _ = _decode_blob(result.stderr or b'')
            detail = split_lines(stderr.strip())
            raise subprocess.SubprocessError(
                f"git diff exited {result.returncode}" + (f": {detail[-1]}" if detail else ''))
        # The diff is file content: split at \n as git does, or a U+2028/NEL/form feed on a
        # changed line hides the rest of it from the search (BACK-1731).
        diff_text, decoding_loss = _decode_blob(result.stdout)
        if decoding_loss:
            _content_search_error = (
                'content-pattern search decoded invalid UTF-8 with replacements '
                '(known matches retained; results may be incomplete)')
        for line in split_lines(diff_text):
            if (line and line[0] in ('+', '-')
                    and not line.startswith('+++')
                    and not line.startswith('---')
                    and pattern in line):
                return True
        return False
    # What the body can raise: the git subprocess (OSError: git missing; SubprocessError:
    # TimeoutExpired) and the commit's parent lookup (GitError, KeyError on a missing object).
    except (OSError, subprocess.SubprocessError, UnicodeError, pygit2.GitError, KeyError) as e:
        # The result owns the visible disclosure; keep debug detail out of JSON/tool stdout.
        logger.debug("pattern search failed for commit %s: %s", commit.id, e)
        _content_search_error = (
            f"content-pattern search degraded: {failure_of(e).cause} "
            "(results may be missing matches, not confirmed absent)"
        )
        return False


def _filter_ignored_hunks(hunks: List[Dict[str, Any]], ignore_shas: List[str]):
    """Remove hunks whose commit hash starts with any of the given sha prefixes.

    Returns (kept_hunks, ignored_summary) where ignored_summary is a list of
    {hash, message, lines} dicts for suppressed commits.
    """
    if not ignore_shas:
        return hunks, []

    ignored_by_sha: Dict[str, Dict[str, Any]] = {}
    kept = []
    for h in hunks:
        h_hash = h['commit_info']['hash']
        matched = next((s for s in ignore_shas if h_hash.startswith(s) or s.startswith(h_hash)), None)
        if matched:
            if h_hash not in ignored_by_sha:
                ignored_by_sha[h_hash] = {
                    'hash': h_hash,
                    'message': h['commit_info']['message'],
                    'lines': 0,
                }
            ignored_by_sha[h_hash]['lines'] += h.get('clipped_lines', h['lines']['count'])
        else:
            kept.append(h)

    return kept, list(ignored_by_sha.values())


def _apply_element_blame_filter(element_name, hunks, path, subpath, get_range_func):
    """Filter blame hunks to the line range of a named element or explicit L<s>-L<e> range.

    Returns (element_info, filtered_hunks). A proven absent named element rejects the request.
    """
    # Handle explicit line-range syntax: L128-L162 or L128-162
    lr_match = _LINE_RANGE_RE.match(element_name)
    if lr_match:
        el_start = int(lr_match.group(1))
        el_end = int(lr_match.group(2))
        if el_start > el_end:
            el_start, el_end = el_end, el_start
        element_info = {'name': element_name, 'line_start': el_start, 'line_end': el_end}
        filtered = []
        for h in hunks:
            h_start = h['lines']['start']
            h_end = h_start + h['lines']['count'] - 1
            if h_start <= el_end and h_end >= el_start:
                clipped = min(h_end, el_end) - max(h_start, el_start) + 1
                filtered.append({**h, 'clipped_lines': clipped})
        return element_info, filtered

    # Named element lookup
    element_range = get_range_func(element_name, path, subpath)
    if not element_range:
        raise MissingResourceError(
            f"Element not found: {element_name} in {subpath}. "
            'Use --element L<start>-L<end> for an explicit line range.')

    element_info = {
        'name': element_name,
        'line_start': element_range['line'],
        'line_end': element_range['line_end'],
    }
    el_start = element_range['line']
    el_end = element_range['line_end']
    filtered = []
    for h in hunks:
        h_start = h['lines']['start']
        h_end = h_start + h['lines']['count'] - 1
        if h_start <= el_end and h_end >= el_start:
            clipped = min(h_end, el_end) - max(h_start, el_start) + 1
            filtered.append({**h, 'clipped_lines': clipped})
    return element_info, filtered


def _read_blob_lines(repo: 'pygit2.Repository', commit: 'pygit2.Commit', subpath: str) -> List[str]:
    """Read file lines from a blob in the given commit's tree."""
    tree = commit.tree
    try:
        entry = tree[subpath]
    except KeyError as exc:
        raise MissingResourceError(f'File not found at {commit.id}: {subpath}') from exc
    if entry.type_str != 'blob':
        raise RequestValidationError(f'Path is not a file: {subpath}')
    blob = cast('pygit2.Blob', repo[entry.id])
    content, loss = _decode_blob(blob.data)
    return BlobLines(content, loss)


def _format_blame_hunks(repo: 'pygit2.Repository', blame: Any) -> List[Dict[str, Any]]:
    """Convert pygit2 blame hunks to serializable dicts."""
    hunks: List[Dict[str, Any]] = []
    for hunk in blame:
        commit_obj = cast('pygit2.Commit', repo[hunk.final_commit_id])
        committer = hunk.final_committer
        if not committer:
            continue
        hunks.append({
            'lines': {
                'start': hunk.final_start_line_number,
                'count': hunk.lines_in_hunk,
            },
            'commit_info': {
                'hash': str(hunk.final_commit_id)[:7],
                'author': committer.name,
                'email': committer.email,
                'date': commit_time_text(committer.time),
                'message': commit_obj.message.split('\n')[0],
            },
        })
    return hunks


def _read_blame_ignore_revs(workdir: Optional[str]) -> List[str]:
    """Read short SHAs from .git-blame-ignore-revs if present in workdir."""
    if not workdir:
        return []
    revs_path = os.path.join(workdir, '.git-blame-ignore-revs')
    if not os.path.exists(revs_path):
        return []
    shas: List[str] = []
    with open(revs_path, encoding='utf-8', errors='replace') as f:
        for line in f:
            sha = line.split('#')[0].strip()
            if sha and len(sha) >= 7:
                shas.append(sha[:7])
    return shas


def _detect_noise_commits(hunks: List[Dict[str, Any]]) -> List[str]:
    """Return hunk SHAs that match the noise pattern AND own >50% of hunks."""
    total = len(hunks)
    if total == 0:
        return []
    hunk_counts: Dict[str, int] = {}
    hunk_msg: Dict[str, str] = {}
    for h in hunks:
        sha7 = h['commit_info']['hash']
        hunk_counts[sha7] = hunk_counts.get(sha7, 0) + 1
        hunk_msg[sha7] = h['commit_info']['message']
    return [
        sha7 for sha7, count in hunk_counts.items()
        if count / total > 0.5 and _BLAME_NOISE_RE.search(hunk_msg[sha7])
    ]


def get_file_blame(
    repo: 'pygit2.Repository',
    ref: str,
    subpath: str,
    query: Dict[str, str],
    path: str,
    get_element_line_range_func
) -> Dict[str, Any]:
    """Get blame information for a file or specific element."""
    import pygit2

    try:
        commit = resolve_commit(repo, ref)
        lines = _read_blob_lines(repo, commit, subpath)
        blame = repo.blame(subpath, newest_commit=commit.id)
        hunks = _format_blame_hunks(repo, blame)

        element_name = query.get('element')
        element_info = None
        if element_name:
            element_info, hunks = _apply_element_blame_filter(
                element_name, hunks, path, subpath, get_element_line_range_func
            )

        # --ignore-commits suppresses the commits named; --auto-ignore off turns off .git-blame-ignore-revs and the
        # noise heuristic, with or without them (BACK-2733).
        explicit_shas: List[str] = list(query.get('ignore-commits') or [])
        ignore_revs_shas: List[str] = []
        auto_shas: List[str] = []
        if query.get('auto-ignore') != 'off':
            ignore_revs_shas = _read_blame_ignore_revs(getattr(repo, 'workdir', None))
            auto_shas = _detect_noise_commits(hunks)

        all_ignore_shas = list(dict.fromkeys(explicit_shas + ignore_revs_shas + auto_shas))
        ignored_summary: List[Dict[str, Any]] = []
        if all_ignore_shas:
            hunks, ignored_summary = _filter_ignored_hunks(hunks, all_ignore_shas)
            explicit_set = {s[:7] for s in explicit_shas}
            revs_set = {s[:7] for s in ignore_revs_shas}
            for entry in ignored_summary:
                h7 = entry['hash'][:7]
                if h7 in explicit_set:
                    entry['source'] = 'explicit'
                elif h7 in revs_set:
                    entry['source'] = 'ignore-revs'
                else:
                    entry['source'] = 'auto-detect'

        detail_mode = query.get('detail') == 'full'

        result = ResultBuilder.create(
            result_type='git_file_blame',
            source=f"{subpath}@{ref}",
            source_type='file',
            contract_version=CONTRACT_VERSION,
            path=subpath,
            ref=ref,
            commit=str(commit.id)[:7],
            lines=len(lines),
            hunks=hunks,
            file_content=lines,
            detail=detail_mode,
            meta=text_evidence(getattr(lines, 'decoding_loss', False)),
        )

        if getattr(repo, 'is_shallow', False):
            result['shallow_clone'] = True

        if element_info:
            result['element'] = element_info
        if ignored_summary:
            result['ignored'] = ignored_summary

        return result

    except (KeyError, pygit2.GitError) as e:
        raise ValueError(f"Failed to get file blame: {subpath}") from e


def _aggregate_commit_authors(
    repo: 'pygit2.Repository',
    start_commit: 'pygit2.Commit',
    git_subpath: Optional[str],
    include_merges: bool,
    limit: Optional[int],
) -> tuple:
    """Walk history from start_commit, attributing touching commits to authors.

    Returns (author_list, total, window). author_list is sorted by commit count
    descending and each entry carries name, email, commits, share, last_touch.
    ``limit`` is a window of commits to look at, touching or not; ``window`` says how many
    were counted and whether the walk stopped with older commits unread (BACK-1552).
    """
    authors: Dict[tuple, Dict[str, Any]] = {}
    total = 0
    walked = 0
    complete = True

    walker = repo.walk(start_commit.id, history_sort())  # type: ignore[arg-type]
    for c in walker:
        if not include_merges and len(c.parents) > 1:
            continue
        if limit is not None and walked >= limit:
            complete = False  # a commit past the window proves older history exists
            break
        walked += 1
        if not commit_touches_path(repo, c, git_subpath):
            continue
        total += 1
        key = (c.author.name, c.author.email)
        rec = authors.get(key)
        if rec is None:
            authors[key] = {
                'name': c.author.name,
                'email': c.author.email,
                'commits': 1,
                '_ts': c.commit_time,
            }
        else:
            rec['commits'] += 1
            if c.commit_time > rec['_ts']:
                rec['_ts'] = c.commit_time

    author_list = sorted(authors.values(), key=lambda a: a['commits'], reverse=True)
    for a in author_list:
        a['share'] = round(a['commits'] / total, 4) if total else 0.0
        a['last_touch'] = datetime.fromtimestamp(a.pop('_ts')).strftime('%Y-%m-%d')

    return author_list, total, {'limit': limit, 'commits_counted': walked, 'complete': complete}


def get_ownership(
    repo: 'pygit2.Repository',
    ref: str,
    git_subpath: Optional[str],
    query: Dict[str, str],
    result_control,
) -> Dict[str, Any]:
    """Aggregate git-log authorship over a file, directory, or whole repo.

    Returns commit-share ownership: primary author, per-author commit share,
    contributor count, and last-touch date. This is straight commit-log
    aggregation (commit-share, NOT line-ownership — use --view blame for
    surviving-line attribution). The consumer applies the bus-factor /
    key-person judgment over this data.

    git_subpath is repo-root-relative; None means the whole repository.
    """
    import pygit2

    try:
        commit = resolve_commit(repo, ref)
    except (KeyError, pygit2.GitError) as e:
        raise ValueError(f"Failed to resolve ref for ownership: {ref}") from e

    # Classify the target (file / directory / repository) from the tree entry.
    if git_subpath is None:
        source_type = 'repository'
    else:
        try:
            entry = commit.tree[git_subpath]
        except KeyError as e:
            raise MissingResourceError(
                f"Path not found at {ref}: {git_subpath}"
            ) from e
        source_type = 'directory' if isinstance(repo[entry.id], pygit2.Tree) else 'file'

    include_merges = query.get('merges') in ('1', 'true', 'yes')
    limit = getattr(result_control, 'limit', None) if result_control else None

    author_list, total, window = _aggregate_commit_authors(
        repo, commit, git_subpath, include_merges, limit
    )

    result: Dict[str, Any] = ResultBuilder.create(
        result_type='git_ownership',
        source=f"{git_subpath or '.'}@{ref}",
        source_type=source_type,
        contract_version=CONTRACT_VERSION,
        scope={'history_window': window} if limit is not None else None,
        path=git_subpath or '.',
        ref=ref,
        total_commits=total,
        contributor_count=len(author_list),
        primary_author=author_list[0] if author_list else None,
        last_touch=max((a['last_touch'] for a in author_list), default=None),
        authors=author_list,
    )
    note_known_limits(result, [  # the envelope's meta, not a payload '_meta' (BACK-2991)
        'commit-share, not line-ownership — use --view blame for surviving-line attribution',
        'merge commits excluded by default (--merges on includes them)',
        'author identity is name+email — aliases / multiple emails count as distinct contributors',
    ], analysis_kind='commit-ownership')

    if not window['complete']:
        note_truncation(
            result, 'commits', window['commits_counted'], window['commits_counted'] + 1,
            'scan-limit', exact=False, hint=AGGREGATE_INPUT_HINT)

    if getattr(repo, 'is_shallow', False):
        result['shallow_clone'] = True

    return result



def _element_range(structure, element_name):
    for item in structure.get('functions', []) + structure.get('classes', []):
        if item.get('name') == element_name:
            return {'line': item['line'], 'line_end': item.get('line_end', item['line'])}
    return None


def _element_source_at_commit(repo, commit, filepath):
    """Read the selected Git blob once for semantic analysis; loss is never absence."""
    import pygit2
    try:
        entry = commit.tree[filepath]
    except KeyError:
        return None
    if entry.type_str == 'tree':  # BACK-2690: a directory has no elements (it read a Tree as a blob, exit 3)
        raise RequestValidationError(f"element names an element of a file: {filepath} is a directory "
                                     f"(give a file's path: reveal git {filepath}/FILE --element NAME)")
    try:
        blob = cast('pygit2.Blob', repo[entry.id])
    except KeyError as exc:
        raise pygit2.GitError(f"blob {entry.id} of {filepath} is missing from the repository") from exc
    content, loss = _decode_blob(blob.data)
    if loss:
        raise ValueError(f'Cannot analyze semantic elements in undecodable source: {filepath}')
    read = _analyze_blob_content(content, filepath)
    structure = read[1] if read else {}
    if not read or structure.get('_has_errors') or structure.get('error'):
        raise ValueError(f'Cannot resolve semantic elements from unavailable or recovered analysis: {filepath}')
    return normalize_newlines(content), structure, content


def require_history_target(repo, ref: str, subpath: str, element: Optional[str], result: Dict[str, Any],
                           filters: tuple) -> None:
    """Plan rule 9 for a path's history (BACK-2616 Q8): an unfiltered history with no commit is an invalid request
    naming what was searched when its target is not at the ref either (a path never in history, an element the file
    never had). A deleted file or element keeps its history (the commits that added and removed it, BACK-2545), and a
    filter that matches no commit is an empty answer, not an unknown target (*filters*: any filter the walk applied)."""
    if result.get('count') or result.get('total_matches') or any(filters):
        return
    commit = resolve_commit(repo, ref)
    if element:
        if _get_element_content_at_commit(repo, commit, subpath, element) is None:
            raise RequestValidationError(_element_not_found(element, f"{subpath} at {ref}, and no commit in its "
                                                                     'history changed it'))
    elif _tree_entry(commit, subpath) is None:
        raise MissingResourceError(f'Path not found: {subpath} at {ref}, and no commit in its history touched it')


def _element_not_found(element: str, searched: str) -> str:
    """Rule 9's message for an element a history or diff did not find; a line range narrows blame only."""
    if re.fullmatch(r'L\d+-L\d+', element):
        return f'element {element} is a line range, which only blame reads; history and diff take an element name'
    return f'Element not found: {element} in {searched}'


def _tree_entry(commit, subpath):
    try:
        return commit.tree[subpath]
    except KeyError:
        return None


def get_element_line_range_at_ref(repo, ref, subpath, element_name):
    """Resolve named blame bounds in the requested revision, including deleted worktree files. They are blame's own
    line numbers: git counts ``\\n``, the analyzer also a lone ``\\r`` (BACK-1749)."""
    source = _element_source_at_commit(repo, resolve_commit(repo, ref), subpath)
    if source is None:
        raise MissingResourceError(f'File not found at {ref}: {subpath}')
    _content, structure, blob_text = source
    bounds = _element_range(structure, element_name)
    return bounds and {end: newline_line(blob_text, line) for end, line in bounds.items()}


def commit_touches_file(
    repo: 'pygit2.Repository',
    commit: 'pygit2.Commit',
    filepath: str
) -> bool:
    """Check if a commit modified a specific file.

    A repository that cannot be read (pygit2.GitError: a missing tree, a corrupt object)
    raises: answering False would drop the commit from a history or ownership walk, which
    then reads as complete (BACK-1059). The history walk turns the error into its
    "history walk failed" ValueError.
    """
    # Get file at this commit
    tree = commit.tree
    try:
        entry = tree[filepath]
        current_oid = entry.id
    except KeyError:
        # File doesn't exist in this commit
        return False

    # Check parents
    if not commit.parents:
        # Initial commit - file exists, so it was added
        return True

    for parent in commit.parents:
        if _parent_has_different_file(parent, filepath, current_oid):
            return True
    return False


def _parent_has_different_file(parent, filepath: str, current_oid) -> bool:
    """Return True if parent commit has a different (or missing) version of filepath."""
    try:
        parent_entry = parent.tree[filepath]
        return current_oid != parent_entry.id
    except KeyError:
        return True


def commit_touches_path(
    repo: 'pygit2.Repository',
    commit: 'pygit2.Commit',
    path: Optional[str]
) -> bool:
    """Check if a commit changed the tree entry at `path` (file OR directory).

    A directory path resolves to a tree entry whose id is the subtree oid, so
    comparing it against the parent's subtree oid detects any change beneath it.
    `path` of None/'' means the whole repository (any change vs parent).
    """
    if not path:
        if not commit.parents:
            return True
        return any(commit.tree.id != p.tree.id for p in commit.parents)
    return commit_touches_file(repo, commit, path)



def _get_element_content_at_commit(
    repo: 'pygit2.Repository', commit: 'pygit2.Commit', filepath: str, element_name: str,
) -> Optional[str]:
    """Absent file/element returns None; required source or parser failure propagates."""
    source = _element_source_at_commit(repo, commit, filepath)
    if source is None:
        return None
    content, structure, _blob_text = source
    bounds = _element_range(structure, element_name)
    if bounds is None:
        return None
    return '\n'.join(split_lines(content)[bounds['line'] - 1:bounds['line_end']])


def commit_touches_element(
    repo: 'pygit2.Repository',
    commit: 'pygit2.Commit',
    filepath: str,
    element_name: str,
) -> bool:
    """Check if a commit changed a specific named element within a file.

    Uses commit_touches_file as a fast gate, then compares the element's text
    at this commit vs each parent to detect actual content changes.
    """
    if not commit_touches_file(repo, commit, filepath):
        return False

    current = _get_element_content_at_commit(repo, commit, filepath, element_name)
    if current is None:
        return False

    if not commit.parents:
        return True

    for parent in commit.parents:
        parent_content = _get_element_content_at_commit(repo, parent, filepath, element_name)
        if parent_content != current:
            return True

    return False
