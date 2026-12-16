"""Codex typed controls bind at the existing SQLite and JSONL reader boundary."""
import json

import pytest

from codex_session_fixture import DOC_SESSION_ID, build_codex_home
from reveal.api import query
from reveal.adapters.codex.adapter import CodexAdapter


@pytest.fixture
def codex(tmp_path, monkeypatch):
    home = build_codex_home(tmp_path)
    monkeypatch.setattr(CodexAdapter, 'CODEX_HOME', home)
    monkeypatch.setattr(CodexAdapter, 'CODEX_DB', home / 'state_5.sqlite')
    return home


def add_messages(home, term, count=1):
    path = next((home / 'sessions').rglob('*.jsonl'))
    with path.open('a', encoding='utf-8') as handle:
        for _ in range(count):
            handle.write(json.dumps({'type': 'event_msg', 'payload': {'type': 'user_message', 'message': term}}) + '\n')


def sessions(**kwargs):
    return query('codex', 'sessions', **kwargs)


def test_match_text_stays_literal(codex):
    needle = 'a&tokens=%26+雪'
    add_messages(codex, needle)
    result = sessions(match=needle)
    assert result['type'] == 'codex_content_search' and result['total'] == 1
    assert result['sessions'][0]['match_count'] == 1


def test_zero_matches_removes_only_the_snippet_cap(codex):
    add_messages(codex, 'needle', 6)
    result = sessions(match='needle', matches=0)
    assert result['sessions'][0]['match_count'] == 6
    assert len(result['sessions'][0]['matches']) == 6


def test_normal_detail_keeps_bounded_text_default(codex):
    result = query('codex', f'{DOC_SESSION_ID}/exchanges', detail='normal')
    assert result['full'] is False and result['exchanges']


def test_metadata_date_bound_reaches_existing_index_owner(codex):
    result = sessions(where='session~=auth-refactor', until='2100-01-01')
    assert result['type'] == 'codex_session_list' and result['total'] == 1


def test_bad_matches_is_rejected(codex):
    with pytest.raises(ValueError, match='matches'):
        sessions(match='authentication', matches=-1)


def test_unknown_override_rejects(codex):
    with pytest.raises(TypeError, match="unsupported control 'invented_control'; supported controls: "):
        query('codex://sessions', invented_control=True)  # rule 7's one message (BACK-2654)
