"""Legacy spellings disclose their replacement without changing the answer.

The legacy spellings (``--search``, a file's ``--check``) retire at the cut: their tests carry ``until_cut``. Their
replacements answer with no retirement note, which the tests without the mark keep.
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


@pytest.mark.until_cut
@pytest.mark.parametrize('spelling', ['--search', '--search=auth'])
def test_search_alias_names_replacement_and_preserves_json(source, spelling):
    flags = [spelling, 'auth'] if spelling == '--search' else [spelling]
    legacy = _run_reveal_direct(source, *flags, '--format', 'json')
    current = _run_reveal_direct(source, '--name', 'auth', '--format', 'json')
    assert legacy.returncode == current.returncode == 0
    (legacy_doc, legacy_retired), (current_doc, current_retired) = _answer(legacy.stdout), _answer(current.stdout)
    assert legacy_doc == current_doc
    assert legacy_retired == ['flag:--search'] and current_retired == []
    assert 'deprecated' not in legacy.stderr  # the JSON carries the note (BACK-2659)
    assert [w['replacement'] for w in json.loads(legacy.stdout)['meta']['warnings']
            if w.get('code') == 'retired_spelling'] == ['--name PATTERN (regex)']
    assert 'deprecated' not in current.stderr


@pytest.mark.until_cut
@pytest.mark.parametrize('has_issue', [False, True])
def test_file_check_alias_names_replacement_and_preserves_findings(source, has_issue):
    if has_issue:
        source.write_text('try:\n    work()\nexcept:\n    pass\n', encoding='utf-8')
    legacy = _run_reveal_direct(source, '--check', '--select', 'B001', '--format', 'json')
    current = _run_reveal_direct('check', source, '--select', 'B001', '--format', 'json')
    assert legacy.returncode == current.returncode == int(has_issue)
    (legacy_doc, legacy_retired), (current_doc, current_retired) = _answer(legacy.stdout), _answer(current.stdout)
    if 'meta' in legacy_doc and 'meta' not in current_doc:  # the warning created the only meta key
        assert legacy_doc['meta'] == {'warnings': []}
        del legacy_doc['meta']
    assert legacy_doc == current_doc
    assert legacy_retired == ['flag:--check'] and current_retired == []
    if has_issue:
        assert 'B001' in legacy.stdout
    assert 'deprecated' not in legacy.stderr  # the JSON carries the note (BACK-2659)
    assert 'deprecated' not in current.stderr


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
