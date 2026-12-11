"""BACK-2925: a failure record ({'cause': ..., 'message': ...}) names the cause without the host path.

``str(OSError)`` is ``[Errno 13] Permission denied: '/abs/path'``. Eight records built their message that way from
an exception the boundary ratchet could not see (a ``(path, exc)`` tuple list, an unannotated parameter), so the
absolute path reached the JSON answer beside a ``source`` field that already carries it.
"""
from pathlib import Path

from reveal.api import query
from reveal.adapters.claude.discovery import _diagnostics
from reveal.adapters.codex.info import _failure
from test_claude_source_evidence_back2617 import transcript  # noqa: F401  (fixture)


def _denied(path) -> PermissionError:
    return PermissionError(13, 'Permission denied', str(path))


def test_claude_catalog_failure_message_omits_the_host_path(transcript, monkeypatch):  # noqa: F811
    original = Path.stat

    def stat(path, *args, **kwargs):
        if path == transcript:
            raise _denied(path)
        return original(path, *args, **kwargs)
    monkeypatch.setattr(Path, 'stat', stat)
    proof = query('claude://sessions')['meta']['session_catalog']
    assert proof['failed_entries'] == 1
    (failure,) = proof['failures']
    assert (failure['cause'], failure['message']) == ('PermissionError', 'Permission denied')
    assert failure['source'].endswith('my-session.jsonl')


def test_claude_discovery_diagnostics_message_omits_the_host_path(tmp_path):
    path = tmp_path / 'project' / 'x.jsonl'
    (record,) = _diagnostics([(path, _denied(path))])
    assert record['message'] == 'Permission denied'
    assert str(tmp_path) not in record['message']


def test_codex_info_failure_message_omits_the_host_path(tmp_path):
    record = _failure('metadata', _denied(tmp_path / 'state.sqlite'))
    assert (record['cause'], record['message']) == ('PermissionError', 'Permission denied')


def test_non_oserror_message_is_kept():
    assert _failure('read', ValueError('bad row'))['message'] == 'bad row'
