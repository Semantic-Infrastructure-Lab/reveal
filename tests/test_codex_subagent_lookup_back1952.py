"""BACK-1952: a Codex sub-agent thread reads by id; the list stays user threads and counts what it hides."""
import pytest

from reveal.adapters.codex.lookup import SessionLookup
from reveal.adapters.codex.handlers.sessions import list_sessions
from tests.codex_session_fixture import SESSION_UUID, make_sqlite_db, write_fixture_jsonl


@pytest.fixture
def db(tmp_path):
    return make_sqlite_db(tmp_path, write_fixture_jsonl(tmp_path))


@pytest.mark.parametrize('identifier', ['subagent-0001', 'subagent'])
def test_subagent_thread_is_found_by_id_and_prefix(db, identifier):
    row, suggestions = SessionLookup(db, identifier).find()
    assert row is not None and row['id'] == 'subagent-0001'
    assert suggestions == []


def test_user_thread_wins_a_shared_prefix(db):
    import sqlite3
    conn = sqlite3.connect(str(db))
    conn.execute("INSERT INTO threads (id, rollout_path, created_at, updated_at, thread_source) "
                 "VALUES (?, 'x', 1, 1, 'subagent')", (SESSION_UUID[:8] + '-ffff',))
    conn.commit()
    conn.close()
    row, _ = SessionLookup(db, SESSION_UUID[:8]).find()
    assert row is not None and row['id'] == SESSION_UUID


def test_archived_subagent_stays_hidden(db):
    import sqlite3
    conn = sqlite3.connect(str(db))
    conn.execute("UPDATE threads SET archived = 1 WHERE id = 'subagent-0001'")
    conn.commit()
    conn.close()
    assert SessionLookup(db, 'subagent-0001').find()[0] is None


def test_list_counts_the_threads_it_leaves_out(db):
    result = list_sessions(db)
    assert [s['id'] for s in result['sessions']] == [SESSION_UUID]
    assert result['hidden_subagent_threads'] == 1
