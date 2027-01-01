"""``reveal --stdin --validate-schema NAME`` treats its lines as ``reveal check --stdin`` treats them (BACK-3559): a line that is
no Markdown file to validate is left out with an ``input_skipped`` warning, one that cannot be read is an ``error`` entry and
exit 3, and a request (a URI, a command line, a patch) is refused with exit 2. A rule module that did not load makes any
validation incomplete, and the list says its verdict in ``summary.exit_code``."""

import json
import os
import subprocess
import sys

import pytest

from conftest import _run_reveal_in

VALID = '---\ntitle: x\ndate: 2026-01-01\n---\n# x\n'
INVALID = '---\ntitle: x\ndate: nope\n---\n# x\n'
VALIDATE = ('--stdin', '--validate-schema', 'hugo')
CHECK = ('check', '--stdin')
FORMATS = pytest.mark.parametrize('fmt', ['json', 'text', 'grep'])
NEEDS_CHMOD = pytest.mark.skipif(sys.platform == 'win32' or not hasattr(os, 'geteuid') or os.geteuid() == 0,
                                 reason='needs a file its reader may not read')


@pytest.fixture
def posts(tmp_path):
    (tmp_path / 'good.md').write_text(VALID, encoding='utf-8')
    (tmp_path / 'bad.md').write_text(INVALID, encoding='utf-8')
    (tmp_path / 'code.py').write_text('"""Doc."""\n\nVALUE = 1\n', encoding='utf-8')
    (tmp_path / 'folder').mkdir()
    return tmp_path


def _list(root, form, *names, fmt='json'):
    return _run_reveal_in(root, *form, '--format', fmt, stdin=''.join(f'{name}\n' for name in names))


def _document(root, form, *names):
    result = _list(root, form, *names)
    document = json.loads(result.stdout)
    assert document['summary']['exit_code'] == result.returncode
    return result.returncode, document


SKIPPED = {'gone.md': 'gone.md not found, skipping',
           'folder': 'folder is a directory, skipping (use reveal folder/ directly)'}


@pytest.mark.parametrize('form', [CHECK, VALIDATE], ids=['check', 'validation'])
@pytest.mark.parametrize('name', SKIPPED)
def test_a_line_that_is_no_file_is_skipped_with_a_warning(posts, form, name):
    code, document = _document(posts, form, 'good.md', name)
    assert code == 0
    assert document['meta'] == {**document['meta'], 'errors': [], 'warnings': [
        {'type': 'input_skipped', 'code': 'input_skipped', 'message': SKIPPED[name]}]}
    assert [row['file'] for row in document.get('results', document.get('files'))] == ['good.md']


def test_a_file_that_is_not_markdown_is_skipped_with_a_warning(posts):
    code, document = _document(posts, VALIDATE, 'code.py', 'good.md')
    assert code == 0
    assert document['meta']['warnings'] == [
        {'type': 'input_skipped', 'code': 'input_skipped', 'message': 'code.py is not a Markdown file, skipping'}]
    assert [row['file'] for row in document['results']] == ['good.md']


@FORMATS
@pytest.mark.parametrize('name', ['gone.md', 'folder', 'code.py'])
def test_a_skipped_line_does_not_decide_the_exit(posts, name, fmt):
    assert _list(posts, VALIDATE, name, 'good.md', fmt=fmt).returncode == 0
    assert _list(posts, VALIDATE, name, 'bad.md', fmt=fmt).returncode == 1
    alone = _list(posts, VALIDATE, name, fmt=fmt)
    assert alone.returncode == 2  # nothing else decides it: a list that read none of its paths (BACK-3571)
    assert f'Warning: {name} ' in alone.stderr and 'skipping' in alone.stderr


@pytest.mark.parametrize('line', ['git://good.md@HEAD', 'ast folder', 'diff --git a/good.md b/good.md'])
@FORMATS
def test_a_line_that_is_a_request_is_refused(posts, line, fmt):
    """Not passed over as a gone file is: nothing it names would be validated, and the run would be clean."""
    for names in ((line,), (line, 'good.md')):
        assert _list(posts, CHECK, *names, fmt=fmt).returncode == 2
        assert _list(posts, VALIDATE, *names, fmt=fmt).returncode == 2


def test_a_refused_line_is_an_invalid_request_and_the_rest_are_validated(posts):
    code, document = _document(posts, VALIDATE, 'git://good.md@HEAD', 'bad.md')
    assert code == 2
    [error] = document['meta']['errors']
    assert error['code'] == 'invalid_request' and error['message'].startswith('git://good.md@HEAD: ')
    assert [row['file'] for row in document['results']] == ['bad.md']
    assert 'error' not in document
    _, alone = _document(posts, VALIDATE, 'git://good.md@HEAD')
    assert alone['error'].startswith('No file was validated: git://good.md@HEAD: ') and alone['results'] == []


@NEEDS_CHMOD
@FORMATS
def test_a_file_that_cannot_be_read_stays_an_error_and_exit_3(posts, fmt):
    """The control."""
    (posts / 'lock.md').write_text(VALID, encoding='utf-8')
    (posts / 'lock.md').chmod(0)
    try:
        exits = [_list(posts, form, 'lock.md', 'good.md', fmt=fmt).returncode for form in (CHECK, VALIDATE)]
    finally:
        (posts / 'lock.md').chmod(0o600)
    assert exits == [3, 3]


@NEEDS_CHMOD
def test_a_file_that_cannot_be_read_is_an_entry_and_the_gone_one_beside_it_is_not(posts):
    (posts / 'lock.md').write_text(VALID, encoding='utf-8')
    (posts / 'lock.md').chmod(0)
    try:
        document = json.loads(_list(posts, VALIDATE, 'lock.md', 'gone.md').stdout)
    finally:
        (posts / 'lock.md').chmod(0o600)
    assert [(row['file'], row['status']) for row in document['results']] == [('lock.md', 'error')]
    assert {warning['type'] for warning in document['meta']['warnings']} == {
        'input_skipped', 'analysis_failed', 'analysis_incomplete'}


def test_the_summary_says_the_verdict_and_counts_the_findings(posts):
    code, document = _document(posts, VALIDATE, 'good.md', 'bad.md')
    assert (code, document['summary']) == (1, {
        'total': 2, 'valid': 1, 'invalid': 1, 'errors': 0, 'total_issues': 2,
        'severity_counts': {'low': 0, 'medium': 2, 'high': 0, 'critical': 0}, 'exit_code': 1})
    assert _document(posts, VALIDATE)[0] == 2


@pytest.fixture
def broken_module(posts):
    rules = posts / '.reveal' / 'rules' / 'custom'
    rules.mkdir(parents=True)
    (rules / 'F902.py').write_text('import nosuchmod_back3559\n', encoding='utf-8')
    (posts / '.reveal.yaml').write_text('root: true\n', encoding='utf-8')
    return posts


def _own_process(root, *args, stdin=None):
    """Rules are discovered once a process, from its working directory."""
    env = {**os.environ, 'REVEAL_DISK_CACHE': '0', 'REVEAL_TRUST_PROJECT_PLUGINS': '1'}
    return subprocess.run([sys.executable, '-m', 'reveal', *args], cwd=root, env=env, input=stdin, capture_output=True,
                          text=True, encoding='utf-8', timeout=120)


@FORMATS
@pytest.mark.parametrize('listed', [False, True], ids=['file', 'list'])
@pytest.mark.parametrize('name', ['good.md', 'bad.md'])
def test_a_rule_module_that_did_not_load_makes_a_validation_incomplete(broken_module, name, listed, fmt):
    result = _own_process(broken_module, *(VALIDATE if listed else (name, *VALIDATE[1:])), '--format', fmt,
                          stdin=f'{name}\n' if listed else '')
    assert result.returncode == 3
    if fmt == 'json':
        document = json.loads(result.stdout)
        assert document['summary']['exit_code'] == 3
        [lost] = [w for w in document['meta']['warnings'] if w['type'] == 'check_rules_failed']
        assert lost['code'] == 'rule_module_not_loaded' and lost['files'][0].endswith('.reveal/rules/custom/F902.py')
        assert 'analysis_incomplete' in [w['type'] for w in document['meta']['warnings']]


def test_text_does_not_call_a_file_clean_when_a_rule_module_did_not_load(broken_module):
    listed = _own_process(broken_module, *VALIDATE, stdin='good.md\n').stdout
    named = _own_process(broken_module, 'good.md', *VALIDATE[1:], stdin='').stdout
    assert 'No issues found' not in listed + named
    assert 'scan incomplete' in listed and 'scan incomplete' in named
