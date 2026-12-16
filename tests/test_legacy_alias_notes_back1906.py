"""Legacy spellings disclose their replacement without changing the answer.

The legacy spellings (``--search``, a file's ``--check``) are refused now. Their replacements answer with no
retirement note.
"""

import json
from io import StringIO

import pytest

from conftest import _run_reveal_direct


def _answer(stdout):
    """The JSON answer minus the ``retired_spelling`` warning (BACK-2066), which must be the
    legacy spelling's one extra fact: returns (answer, [retired keys])."""
    doc = json.loads(stdout)
    meta = doc.get('meta') or {}
    kept = [w for w in meta.get('warnings') or [] if w.get('code') != 'retired_spelling']
    retired = [w['field'] for w in meta.get('warnings') or [] if w.get('code') == 'retired_spelling']
    if 'warnings' in meta:
        meta['warnings'] = kept
    return doc, retired


@pytest.fixture
def source(tmp_path):
    path = tmp_path / 'sample.py'
    path.write_text('def auth_gate(value):\n    return value\n', encoding='utf-8')
    return path


def test_name_answers_without_a_retirement_note(source):
    current = _run_reveal_direct(source, '--name', 'auth', '--format', 'json')
    assert current.returncode == 0, current.stderr
    doc, retired = _answer(current.stdout)
    assert retired == [] and 'deprecated' not in current.stderr
    assert 'auth_gate' in current.stdout and 'error' not in doc


@pytest.mark.parametrize('has_issue', [False, True])
def test_check_subcommand_answers_without_a_retirement_note(source, has_issue):
    if has_issue:
        source.write_text('try:\n    work()\nexcept:\n    pass\n', encoding='utf-8')
    current = _run_reveal_direct('check', source, '--select', 'B001', '--format', 'json')
    assert current.returncode == int(has_issue), current.stderr
    doc, retired = _answer(current.stdout)
    assert doc['type'] == 'check' and retired == [] and 'deprecated' not in current.stderr
    assert [d['rule_code'] for d in doc['detections']] == (['B001'] if has_issue else [])
    assert doc['coverage']['rules'][0]['rule'] == 'B001' and doc['coverage']['rules'][0]['status'] == 'run'


def test_uri_check_is_not_the_deprecated_file_alias():
    result = _run_reveal_direct('reveal://', '--check', '--select', 'V001', '--format', 'json')
    assert result.returncode == 0
    assert json.loads(result.stdout)
    assert 'deprecated' not in result.stderr


@pytest.mark.parametrize('degraded', [False, True])
def test_stdin_check_keeps_required_batch_spelling(source, monkeypatch, degraded):
    other = source.parent / 'other.py'
    other.write_text('def broken(:\n' if degraded else 'value = 1\n', encoding='utf-8')
    monkeypatch.setattr('sys.stdin', StringIO(f'{source}\n{other}\n'))
    result = _run_reveal_direct('--stdin', '--check', '--select', 'B001', '--format', 'json')
    assert result.returncode == (3 if degraded else 0)
    decoder = json.JSONDecoder()
    remaining = result.stdout.lstrip()
    payloads = []
    while remaining:
        payload, end = decoder.raw_decode(remaining)
        payloads.append(payload)
        remaining = remaining[end:].lstrip()
    assert len(payloads) == 2
    assert all(p['type'] == 'check' for p in payloads)
    assert {p['source'].replace('\\', '/').rsplit('/', 1)[-1] for p in payloads} == {
        'sample.py', 'other.py'}
    assert 'deprecated' not in result.stderr
