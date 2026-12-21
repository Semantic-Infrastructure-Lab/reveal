"""BACK-2088: a cross-session search marks the session running it (its own prompt holds the term), not leaves it out."""
import json
from pathlib import Path

import pytest

from reveal.adapters.claude.analysis.search import is_current_session, search_sessions_for_term
from reveal.adapters.claude.render_sessions import _render_claude_cross_session_search

CURRENT = '93192682-0000-4000-8000-000000000001'
OTHER = '93192682-0000-4000-8000-000000000002'


def _transcript(directory: Path, stem: str, text: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f'{stem}.jsonl'
    record = {'type': 'user', 'timestamp': '2026-12-20T10:00:00Z', 'message': {'role': 'user', 'content': text}}
    path.write_text(json.dumps(record) + '\n', encoding='utf-8')
    return path


def _session(name: str, path: Path) -> dict:
    return {'session': name, 'path': str(path), 'modified': '2026-12-20T10:00:00', 'project': 'p', 'size_kb': 1}


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv('REVEAL_MAX_WORKERS', '1')
    projects = tmp_path / 'projects' / 'p'
    return [_session('mine', _transcript(projects, CURRENT, 'find the needle_term please')),
            _session('theirs', _transcript(projects, OTHER, 'an old needle_term mention'))]


def test_the_searching_session_is_marked_and_kept(store, monkeypatch):
    monkeypatch.setenv('CLAUDE_CODE_SESSION_ID', CURRENT)
    rows = {r['session']: r for r in search_sessions_for_term(store, 'needle_term', workers=1)}
    assert set(rows) == {'mine', 'theirs'}
    assert rows['mine']['current_session'] is True
    assert 'current_session' not in rows['theirs']


def test_no_session_id_marks_nothing(store, monkeypatch):
    monkeypatch.delenv('CLAUDE_CODE_SESSION_ID', raising=False)
    rows = search_sessions_for_term(store, 'needle_term', workers=1)
    assert len(rows) == 2 and not any('current_session' in r for r in rows)


def test_a_session_directory_link_resolves_to_the_running_transcript(tmp_path, monkeypatch):
    target = _transcript(tmp_path / 'projects', CURRENT, 'x')
    link = tmp_path / 'sessions' / 'heating-storm-1220' / 'conversation.jsonl'
    link.parent.mkdir(parents=True)
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip('symlinks unavailable on this filesystem')
    monkeypatch.setenv('CLAUDE_CODE_SESSION_ID', CURRENT)
    assert is_current_session(link)
    monkeypatch.setenv('CLAUDE_CODE_SESSION_ID', OTHER)
    assert not is_current_session(link)


def test_text_names_this_session(capsys):
    _render_claude_cross_session_search({'term': 't', 'sessions_scanned': 2, 'match_count': 2, 'matches': [
        {'session': 'mine', 'modified': '2026-12-20T10:00:00', 'current_session': True, 'message_index': 0},
        {'session': 'theirs', 'modified': '2026-12-20T09:00:00', 'message_index': 0}]})
    lines = [line for line in capsys.readouterr().out.splitlines() if line.startswith(('mine', 'theirs'))]
    assert lines[0].startswith('mine  (this session)')
    assert '(this session)' not in lines[1]
