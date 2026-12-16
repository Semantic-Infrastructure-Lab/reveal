"""JSON ``?gron&data-only`` (``?flatten&data-only``) is a standalone legacy spelling with its own note (BACK-2725).

It answers the flatten lines as a bare JSON array, which ``--view flatten --detail raw`` does not (the lines inside the
JSON envelope), so it translates to nothing (COMMAND_MODEL "Legacy operations": a legacy spelling is translated only
when its answer is identical). It was a ``where`` term the adapter took back after binding, so the generic json://
request note recommended a different answer: ``reveal json://F --view flatten`` on the CLI and
``api.query("json://F", view='flatten', where=['data-only'])`` in Python. It is now its own declared control with no
flag and a standalone ``param:json.data-only`` RETIREMENTS row: the request has no canonical form, so the one note is
the row's, on every transport, and the answer is unchanged.
"""
import json

import pytest

from conftest import _run_reveal_direct


@pytest.fixture
def data(tmp_path, monkeypatch):
    (tmp_path / 'd.json').write_text('{"a": {"b": [1, 2]}, "c": "x"}', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return tmp_path


LINES = ['json = {}', 'json.a = {}', 'json.a.b = []', 'json.a.b[0] = 1', 'json.a.b[1] = 2', 'json.c = "x"']


def test_the_replacement_answers_the_flatten_lines_in_the_envelope(data):
    """The row's replacement, on the CLI (text and JSON) and the API: the same lines, no note."""
    run = _run_reveal_direct('json', 'd.json', '--view', 'flatten', '--detail', 'raw')
    assert run.returncode == 0 and not run.stderr, run.stderr
    assert run.stdout.splitlines() == LINES
    run = _run_reveal_direct('json', 'd.json', '--view', 'flatten', '--detail', 'raw', '--format', 'json')
    assert run.returncode == 0 and not run.stderr, run.stderr
    document = json.loads(run.stdout)
    assert (document['type'], document['lines'], document['meta']['warnings']) == ('json_flatten', LINES, [])
    from reveal import api
    assert api.query('json', 'd.json', view='flatten', detail='raw') == document


def test_raw_detail_outside_the_flatten_answer_is_refused(data):
    run = _run_reveal_direct('json', 'd.json', '--view', 'keys', '--detail', 'raw')
    assert run.returncode == 2
    assert "control 'detail' is not read by this answer" in run.stderr, run.stderr
