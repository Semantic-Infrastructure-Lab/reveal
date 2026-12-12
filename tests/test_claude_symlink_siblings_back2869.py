"""BACK-2869: claude://session/NAME and claude://sessions/ with --base-path on a
session directory whose conversation.jsonl is a symlink into a multi-transcript
project directory must disclose sibling transcripts and reflect the latest mtime."""

import json
import os
from datetime import datetime

from conftest import _run_reveal_direct


def _write_transcript(path, ts: str, text: str) -> None:
    record = {
        'type': 'user',
        'timestamp': ts,
        'message': {'role': 'user', 'content': text},
    }
    path.write_text(json.dumps(record) + '\n', encoding='utf-8')


def _setup_symlinked_session(tmp_path):
    store = tmp_path / 'claude_projects' / '-home-u-sessions-demo-1204'
    store.mkdir(parents=True)
    t1 = store / '11111111-1111-1111-1111-111111111111.jsonl'
    t2 = store / '22222222-2222-2222-2222-222222222222.jsonl'
    agent_t = store / 'agent-sub1.jsonl'
    _write_transcript(t1, '2026-12-03T10:00:00Z', 'first transcript')
    _write_transcript(t2, '2026-12-04T15:30:00Z', 'second transcript after /clear')
    _write_transcript(agent_t, '2026-12-04T16:00:00Z', 'subagent transcript')
    # Make t2 clearly newer than t1 on disk
    os.utime(t1, (1700000000, 1700000000))
    os.utime(t2, (1700100000, 1700100000))
    os.utime(agent_t, (1700200000, 1700200000))

    sessions_base = tmp_path / 'sessions'
    sess_dir = sessions_base / 'demo-1204'
    sess_dir.mkdir(parents=True)
    (sess_dir / 'conversation.jsonl').symlink_to(t1)
    return sessions_base, t1, t2


def test_session_read_via_base_path_symlink_discloses_other_transcripts(tmp_path):
    sessions_base, _t1, t2 = _setup_symlinked_session(tmp_path)
    res = _run_reveal_direct('claude', 'session/demo-1204', '--base-path', str(sessions_base), '--format', 'json')
    assert res.returncode == 0, res.stderr
    data = json.loads(res.stdout)
    warnings = data.get('meta', {}).get('warnings', [])
    other = [w for w in warnings if w.get('type') == 'other_transcripts']
    assert len(other) == 1, warnings
    assert other[0]['count'] == 1
    assert t2.name in other[0]['transcripts'][0]


def test_sessions_listing_via_base_path_uses_latest_sibling_mtime(tmp_path):
    sessions_base, _t1, _t2 = _setup_symlinked_session(tmp_path)
    res = _run_reveal_direct('claude', 'sessions', '--base-path', str(sessions_base), '--format', 'json')
    assert res.returncode == 0, res.stderr
    data = json.loads(res.stdout)
    rows = data.get('recent_sessions', [])
    assert len(rows) == 1
    expected_modified = datetime.fromtimestamp(1700100000).isoformat()
    assert rows[0]['modified'] == expected_modified
