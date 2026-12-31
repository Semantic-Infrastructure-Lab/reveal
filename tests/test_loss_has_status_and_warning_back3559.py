"""A file that was not checked in full has ``status`` in its entry and is named in ``meta.warnings``: in every form of
``reveal check`` and of a front matter validation (BACK-3559; BACK-3554 point 35)."""

import json
import os
import sys

import pytest

from conftest import _run_reveal_in

VALID = '---\ntitle: x\ndate: 2026-01-01\n---\n# x\n'
INVALID = '---\ntitle: x\ndate: nope\n---\n# x\n'
CODE = '"""Doc."""\n\nVALUE = 1\n'
VALIDATE = ('--validate-schema', 'hugo')

# How each form is asked about files, and the key its entries are under.
FORMS = {
    'check, a file': (lambda name: (['check', name], None), 'a.py', 'files'),
    'check, a directory': (lambda name: (['check', '.'], None), 'a.py', 'files'),
    'check, a list': (lambda name: (['check', '--stdin'], f'{name}\n'), 'a.py', 'files'),
    'validation, a file': (lambda name: ([name, *VALIDATE], None), 'a.md', 'files'),
    'validation, a list': (lambda name: (['--stdin', *VALIDATE], f'{name}\n'), 'a.md', 'results'),
}
EVERY_FORM = pytest.mark.parametrize('form', FORMS)


def _answer(root, form):
    asked, name, rows = FORMS[form]
    (root / name).write_text(VALID if name.endswith('.md') else CODE, encoding='utf-8')
    args, stdin = asked(name)
    result = _run_reveal_in(root, *args, '--format', 'json', stdin=stdin)
    document = json.loads(result.stdout)
    return result.returncode, document, document[rows]


def _validate(root, *names):
    result = _run_reveal_in(root, '--stdin', *VALIDATE, '--format', 'json', stdin=''.join(f'{name}\n' for name in names))
    return json.loads(result.stdout)


def _warned(document):
    return [warning['type'] for warning in document['meta']['warnings']]


@pytest.fixture
def crashing_rules(monkeypatch):
    """One rule that reads Python and one that reads front matter both raise."""
    from reveal.rules import RuleRegistry
    RuleRegistry.discover()

    def crash(self, *args, **kwargs):
        raise RuntimeError('INJECTED FAULT')
    for rule in RuleRegistry._rules:
        if rule.code in ('B001', 'F003'):
            monkeypatch.setattr(rule, 'check', crash)


@EVERY_FORM
def test_a_file_a_rule_crashed_on_has_status_warning_beside_the_rule(tmp_path, form, crashing_rules):
    code, _, [entry] = _answer(tmp_path, form)
    assert (entry['status'], entry['total'], code) == ('warning', 0, 3)
    assert [error['rule'] for error in entry['rule_errors']] == ['B001' if form.startswith('check') else 'F003']
    assert 'detail' not in entry, 'the reason is in rule_errors'


@EVERY_FORM
def test_a_file_a_rule_crashed_on_is_named_in_meta_warnings(tmp_path, form, crashing_rules):
    _, document, _ = _answer(tmp_path, form)
    assert _warned(document) == ['check_rules_failed', 'analysis_incomplete']
    [crashed] = [warning for warning in document['meta']['warnings'] if warning['type'] == 'check_rules_failed']
    assert (crashed['count'], crashed['files']) == (1, [FORMS[form][1]])


@pytest.mark.parametrize('form', [form for form in FORMS if form.startswith('validation')])
def test_a_page_that_did_not_parse_cleanly_is_named_in_meta_warnings(tmp_path, form, monkeypatch):
    monkeypatch.setattr('reveal.checks.structure_parse_degraded', lambda structure: True)
    code, document, [entry] = _answer(tmp_path, form)
    assert (entry['status'], code) == ('warning', 3) and entry['detail'].startswith('file did not parse cleanly')
    assert _warned(document) == ['parse_recovered', 'analysis_incomplete']


def test_a_validation_list_names_each_input_it_did_not_validate(tmp_path):
    (tmp_path / 'good.md').write_text(VALID, encoding='utf-8')
    (tmp_path / 'code.py').write_text(CODE, encoding='utf-8')
    (tmp_path / 'folder').mkdir()
    document = _validate(tmp_path, 'gone.md', 'good.md', 'code.py', 'folder')
    [lost] = [warning for warning in document['meta']['warnings'] if warning['type'] == 'analysis_failed']
    for said in ('gone.md', 'code.py', 'folder', 'Input is not a readable file', 'Schema validation requires a Markdown file'):
        assert said in lost['message']
    assert 'good.md' not in lost['message']
    assert _warned(document) == ['analysis_failed', 'analysis_incomplete']


@pytest.mark.skipif(sys.platform == 'win32' or not hasattr(os, 'geteuid') or os.geteuid() == 0,
                    reason='needs a file its reader may not read')
def test_a_validation_list_names_a_file_it_could_not_read(tmp_path):
    (tmp_path / 'lock.md').write_text(VALID, encoding='utf-8')
    (tmp_path / 'lock.md').chmod(0)
    try:
        document = _validate(tmp_path, 'lock.md')
    finally:
        (tmp_path / 'lock.md').chmod(0o600)
    [lost] = [warning for warning in document['meta']['warnings'] if warning['type'] == 'analysis_failed']
    assert 'lock.md' in lost['message'] and 'PermissionError' in lost['message']


def test_a_status_finds_every_file_of_a_list_that_was_not_validated(tmp_path, crashing_rules):
    (tmp_path / 'crashed.md').write_text(VALID, encoding='utf-8')
    document = _validate(tmp_path, 'crashed.md', 'gone.md')
    assert {row['file']: row.get('status') for row in document['results']} == {'crashed.md': 'warning', 'gone.md': 'error'}
    assert document['summary'] == {'total': 2, 'valid': 0, 'invalid': 0, 'errors': 2}


def test_a_list_validated_in_full_has_no_status_and_no_warning(tmp_path):
    """The control: findings are no loss."""
    (tmp_path / 'good.md').write_text(VALID, encoding='utf-8')
    (tmp_path / 'bad.md').write_text(INVALID, encoding='utf-8')
    document = _validate(tmp_path, 'good.md', 'bad.md')
    assert document['meta']['warnings'] == []
    assert [('status' in row, row['total'] > 0) for row in document['results']] == [(False, False), (False, True)]


@EVERY_FORM
def test_a_file_checked_in_full_has_no_status(tmp_path, form):
    """The control. A directory lists no clean file."""
    code, document, rows = _answer(tmp_path, form)
    assert (code, _warned(document)) == (0, [])
    assert ['status' in entry for entry in rows] == ([] if form == 'check, a directory' else [False])
