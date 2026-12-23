"""Cross-session content search for the claude:// adapter."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Tuple

from .messages import _content_to_blocks, _collect_block_matches, _find_excerpt, _matches_term
from .normalize import normalize_record
from .records import TranscriptRecords
from ....utils.jsonl_records import read_required, scan_transcripts
from ....utils.match_terms import match_terms


def _snippet_timestamp(record: Dict[str, Any]) -> str:
    value = record.get('timestamp')
    return value[:16].replace('T', ' ') if isinstance(value, str) else ''


_NO_SNIPPET: Dict[str, Any] = {'excerpt': '', 'role': '', 'timestamp': '', 'message_index': None}


def _extract_first_snippet(jsonl_path: Path, term: str, *, whole_word: bool = False,
                           window_chars: int = 120,
                           errors_out: List[Tuple[Path, BaseException]] | None = None,
                           reads_out: List[TranscriptRecords] | None = None) -> Dict[str, Any]:
    """Scan a JSONL file line-by-line and return the first matching excerpt.

    Parses every valid JSON line to maintain an accurate ``message_index`` that
    matches what ``reveal claude://session/NAME/message/N`` expects.  Returns a
    dict with ``excerpt``, ``role``, ``timestamp``, and ``message_index``.
    Falls back to empty strings / ``None`` when the file can't be read, so a
    missing snippet never breaks the search result; malformed lines are skipped.

    Args:
        jsonl_path: Path to the session ``.jsonl`` file.
        term: Search term (case-insensitive).
        whole_word: If True, only match whole words (word-boundary semantics).
        window_chars: Characters of context around the match (default 120).

    Returns:
        Dict with keys ``excerpt``, ``role``, ``timestamp``, ``message_index``.
        ``message_index`` is ``None`` when no match is found.
    """
    return _extract_first_snippets(jsonl_path, [term], whole_word=whole_word, window_chars=window_chars,
                                   errors_out=errors_out, reads_out=reads_out)[0]


def _extract_first_snippets(jsonl_path: Path, terms: List[str], *, whole_word: bool = False,
                            window_chars: int = 120,
                            errors_out: List[Tuple[Path, BaseException]] | None = None,
                            reads_out: List[TranscriptRecords] | None = None) -> List[Dict[str, Any]]:
    """Each term's first excerpt in one read of the file (``_extract_first_snippet`` for several terms): a content
    match, else the first sidecar match, else no snippet. The read stops once every term has a content match."""
    found: List[Dict[str, Any] | None] = [None] * len(terms)
    fallbacks: List[Dict[str, Any] | None] = [None] * len(terms)
    message_index = 0
    reader = TranscriptRecords(jsonl_path, replace_decode=True)
    if reads_out is not None:
        reads_out.append(reader)
    try:
        for msg in map(normalize_record, reader.records()):
            role = msg.get('type', '')
            for slot, term in enumerate(terms):
                if fallbacks[slot] is None:
                    fallbacks[slot] = _sidecar_hit(msg, role, term, message_index, whole_word, window_chars)
            if _content_hits(msg, role, terms, found, message_index, whole_word, window_chars):
                reader.decision = 'matched-prefix'
                return [hit for hit in found if hit is not None]
            message_index += 1
    except OSError as exc:
        if errors_out is not None:
            errors_out.append((jsonl_path, exc))
    return [hit or fallback or dict(_NO_SNIPPET) for hit, fallback in zip(found, fallbacks)]


def _content_hits(msg: Dict[str, Any], role: str, terms: List[str], found: List[Dict[str, Any] | None],
                  message_index: int, whole_word: bool, window_chars: int) -> bool:
    """Record in *found* each term's first content match in this record; True once every term has one."""
    message = msg.get('message')
    if role not in ('user', 'assistant') or not isinstance(message, dict):
        return False
    blocks = _content_to_blocks(message.get('content', []))
    ts = _snippet_timestamp(msg)
    for slot, term in enumerate(terms):
        if found[slot] is not None:
            continue
        matches = _collect_block_matches(blocks, term.lower(), term, message_index, role, ts,
                                        whole_word=whole_word, window_chars=window_chars)
        if matches:
            found[slot] = {'excerpt': matches[0].get('excerpt', ''), 'role': role, 'timestamp': ts,
                           'message_index': message_index}
    return all(hit is not None for hit in found)


def _sidecar_hit(msg: Dict[str, Any], role: str, term: str, message_index: int,
                 whole_word: bool, window_chars: int) -> Dict[str, Any] | None:
    """Excerpt for a record whose match sits outside ``message.content`` (BACK-2088).

    The phase-1 byte filter matches anywhere in the file, e.g. the top-level
    ``toolUseResult`` sidecar, while the content-block matcher only sees
    ``message.content``. Without this the session is listed with no snippet.
    """
    sidecar = msg.get('toolUseResult')
    if sidecar is None:
        return None
    text = sidecar if isinstance(sidecar, str) else json.dumps(sidecar, ensure_ascii=False)
    if not _matches_term(text, term.lower(), whole_word):
        return None
    ts = _snippet_timestamp(msg)
    return {
        'excerpt': '[toolUseResult] ' + _find_excerpt(text, term, window=window_chars, whole_word=whole_word),
        'role': role,
        'timestamp': ts,
        'message_index': message_index,
    }


def search_sessions_for_term(
    sessions: List[Dict[str, Any]],
    term: Any,
    *,
    workers: int = 8,
    whole_word: bool = False,
    window_chars: int = 120,
    lost_out: List[Path] | None = None,
    errors_out: List[Tuple[Path, BaseException]] | None = None,
    reads_out: List[TranscriptRecords] | None = None,
) -> List[Dict[str, Any]]:
    """Search across multiple sessions for a term and return one snippet per match.

    A parallel byte scan first rules out the sessions whose bytes lack a required term
    (``utils.jsonl_records.scan_transcripts``: it tests only what the decoded matcher cannot find
    under another spelling, and reads every file it cannot judge). Each remaining session's
    JSONL reader then matches decoded content and extracts one representative snippet.

    Args:
        sessions: List of session dicts (each must have ``path``, ``session``,
            ``modified``, ``project``).  Produced by
            ``_collect_sessions_from_dir``.
        term: Search term (case-insensitive substring match), or terms ANDed per session: a session qualifies
            when every term matches, and gets one snippet per term.
        workers: Byte-scan worker processes (``REVEAL_MAX_WORKERS`` overrides; 1 scans serially).
        whole_word: If True, only return sessions where the term appears as a
            whole word (word-boundary semantics) in decoded content.
        lost_out: When given, receives sessions a dead byte-scan worker kept from the search.
        errors_out: When given, receives sessions whose required read failed.
        reads_out: When given, receives one record reader per session, holding its receipt; a session
            the byte scan ruled out gets the decision ``source-absent`` and consumes no records.

    Returns:
        List of match dicts, sorted most-recent-first, each containing:
        ``session``, ``modified``, ``project``, ``size_kb``,
        ``readme_present``, ``excerpt``, ``role``, ``timestamp``,
        ``message_index`` (0-based index for ``claude://session/NAME/message/N``).
    """
    terms = [item for item in match_terms(term) if item]
    if not sessions or not terms:
        return []

    path_to_session: Dict[Path, Dict[str, Any]] = {
        Path(s['path']): s for s in sessions if s.get('path')
    }
    all_paths = list(path_to_session)
    scan = scan_transcripts(all_paths, terms, whole_word=whole_word, workers=workers)

    results = []
    for path in all_paths:
        session = path_to_session[path]
        if not read_required(path, scan, reads_out, lost_out, replace_decode=True):
            continue
        snippets = _extract_first_snippets(path, terms, whole_word=whole_word, window_chars=window_chars,
                                           errors_out=errors_out, reads_out=reads_out)
        if any(snippet['message_index'] is None for snippet in snippets):
            continue
        results.extend(_session_rows(session, [s for n, s in enumerate(snippets) if s not in snippets[:n]]))

    results.sort(key=lambda x: x['modified'], reverse=True)
    return results


def is_current_session(path: Any) -> bool:
    """True when *path* is the transcript of the Claude Code session running this search (``CLAUDE_CODE_SESSION_ID``
    names its transcript stem). A session directory's ``conversation.jsonl`` links to that transcript, so the link's
    target is read too. Its own prompt holds the search term, so a search finds the searching session (BACK-2088)."""
    current = os.environ.get('CLAUDE_CODE_SESSION_ID')
    if not current or not path:
        return False
    transcript = Path(path)
    if transcript.stem == current:
        return True
    try:
        return transcript.resolve().stem == current
    except (OSError, RuntimeError):  # an unreadable link or a link loop: not this session's transcript
        return False


def _session_rows(session: Dict[str, Any], snippets: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """One result row per distinct snippet of a qualifying session; the searching session's rows carry
    ``current_session: true``."""
    current = is_current_session(session.get('path'))
    results: List[Dict[str, Any]] = []
    for snippet in snippets:
        results.append({
            'session':       session['session'],
            'modified':      session['modified'],
            'project':       session.get('project', ''),
            'size_kb':       session.get('size_kb', 0),
            'excerpt':       snippet['excerpt'],
            'role':          snippet['role'],
            'timestamp':     snippet['timestamp'],
            'message_index': snippet.get('message_index'),
        })
        if session.get('readme_present'):
            results[-1]['readme_present'] = True
        if current:
            results[-1]['current_session'] = True
    return results
