"""BACK-2926: codex:// cross-session content search parallel byte-scan prefilter.

Differential tests prove that ``scan_transcripts`` + ``scan_rollout`` matches full
JSONL decoding across legacy ``user_message``/``agent_message`` events, modern
``item_completed`` multi-block messages, JSON unicode escapes, case-fold traps,
multi-term AND queries, and unreadable rollouts, with broken-variant controls.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from unittest.mock import patch

import pytest

from reveal.adapters.codex.handlers.sessions import search_sessions
from reveal.utils.jsonl_records import ByteScan, SOURCE_ABSENT


def _make_store(tmp_path: Path, sessions: list[tuple[str, str]]) -> Path:
    db = tmp_path / 'state_5.sqlite'
    conn = sqlite3.connect(db)
    conn.execute(
        'CREATE TABLE threads ('
        'id TEXT PRIMARY KEY, rollout_path TEXT, title TEXT, first_user_message TEXT, '
        'model TEXT, model_provider TEXT, reasoning_effort TEXT, tokens_used INTEGER, '
        'cwd TEXT, created_at INTEGER, updated_at INTEGER, cli_version TEXT, '
        'git_branch TEXT, approval_mode TEXT, thread_source TEXT, archived INTEGER DEFAULT 0)'
    )
    for idx, (sid, raw_jsonl) in enumerate(sessions, start=1):
        rollout = tmp_path / f'{sid}.jsonl'
        if raw_jsonl is not None:
            rollout.write_text(raw_jsonl, encoding='utf-8')
        conn.execute(
            'INSERT INTO threads VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
            (sid, str(rollout), f'Session {sid}', 'hello', 'gpt-5', 'openai',
             'medium', 100, str(tmp_path), 1700000000 + idx, 1700000100 + idx,
             '0.1.0', 'main', 'auto', 'user', 0),
        )
    conn.commit()
    conn.close()
    return db


def _event(ptype: str, message: str) -> str:
    return json.dumps({'type': 'event_msg', 'timestamp': '2026-06-01T00:00:00Z',
                       'payload': {'type': ptype, 'message': message}})


def _item_event(kind: str, blocks: list[str]) -> str:
    return json.dumps({
        'type': 'event_msg', 'timestamp': '2026-06-01T00:00:00Z',
        'payload': {
            'type': 'item_completed',
            'item': {'type': kind, 'content': [{'type': 'text', 'text': b} for b in blocks]},
        },
    })


def _strip_proofs(result: dict) -> dict:
    return {
        'total': result['total'],
        'sessions': [(s['id'], s['match_count'], s['matches']) for s in result['sessions']],
    }


@pytest.mark.parametrize('query', [
    'sentinel',
    ['alpha', 'beta'],
    'cross\nblock',
    'escaped_cafe',
    'kelvin',
    'absent_everywhere',
])
def test_byte_scan_matches_full_decode_differentially(tmp_path, query):
    # Crafted corpus covering every codex matcher text form:
    # 1. legacy user_message hit
    # 2. modern item_completed multi-block (\n join) hit
    # 3. unicode-escaped ASCII (\u0063 -> c)
    # 4. Kelvin sign U+212A (case-fold trap -> inconclusive -> read)
    # 5. negative session (proved source-absent)
    escaped_line = (
        '{"type":"event_msg","timestamp":"2026-06-01T00:00:00Z",'
        '"payload":{"type":"agent_message","message":"escaped_\\u0063afe"}}'
    )
    db = _make_store(tmp_path, [
        ('s-legacy', _event('user_message', 'Found SENTINEL and alpha here') + '\n'
         + _event('agent_message', 'beta confirmed') + '\n'),
        ('s-blocks', _item_event('AgentMessage', ['cross', 'block']) + '\n'),
        ('s-escape', escaped_line + '\n'),
        ('s-kelvin', _event('user_message', '\u212aelvin temperature') + '\n'),
        ('s-absent', _event('user_message', 'completely unrelated chatter') + '\n'),
    ])

    with_scan = search_sessions(db, query)
    with patch('reveal.adapters.codex.handlers.sessions.scan_transcripts', return_value=None):
        full_decode = search_sessions(db, query)

    assert _strip_proofs(with_scan) == _strip_proofs(full_decode)
    if query != 'absent_everywhere':
        assert with_scan['total'] == 1, f'expected 1 match for {query!r}, got {with_scan}'


def test_absent_rollout_gets_source_absent_receipt_without_opening(tmp_path):
    db = _make_store(tmp_path, [
        ('s-hit', _event('user_message', 'needle_token here') + '\n'),
        ('s-miss', _event('user_message', 'nothing relevant') + '\n'),
    ])
    result = search_sessions(db, 'needle_token')
    assert [s['id'] for s in result['sessions']] == ['s-hit']
    by_id = {r['session_id']: r for r in result['meta']['content_analysis']['rollouts']}
    assert by_id['s-miss']['decision'] == SOURCE_ABSENT
    assert by_id['s-miss']['candidate_records'] == 0
    assert by_id['s-miss']['opened'] is False
    assert result['meta']['content_analysis']['failed_sources'] == 0
    assert result['meta']['content_analysis']['usable_sources'] == 2


def test_dead_worker_marks_rollout_interrupted_and_warns(tmp_path):
    db = _make_store(tmp_path, [('s-lost', _event('user_message', 'needle') + '\n')])
    lost_path = tmp_path / 's-lost.jsonl'
    fake_scan = ByteScan(candidates=frozenset(), lost=frozenset([lost_path]))
    with patch('reveal.adapters.codex.handlers.sessions.scan_transcripts', return_value=fake_scan):
        result = search_sessions(db, 'needle')
    assert result['sessions'] == []
    assert result['meta']['content_analysis']['failed_sources'] == 1
    assert any(w.get('type') == 'worker_lost' for w in result['meta']['warnings'])


def test_broken_variant_control_detects_false_skip(tmp_path):
    """Negative control: a broken prefilter that skips a matching file diverges from full decode."""
    db = _make_store(tmp_path, [('s-hit', _event('user_message', 'needle_token') + '\n')])
    broken_scan = ByteScan(candidates=frozenset(), lost=frozenset())
    with patch('reveal.adapters.codex.handlers.sessions.scan_transcripts', return_value=broken_scan):
        broken = search_sessions(db, 'needle_token')
    with patch('reveal.adapters.codex.handlers.sessions.scan_transcripts', return_value=None):
        truth = search_sessions(db, 'needle_token')
    assert _strip_proofs(broken) != _strip_proofs(truth)
