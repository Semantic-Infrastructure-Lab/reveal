"""A ``--stdin`` list that names paths and reads none of them is an invalid request, exit 2, as each path is as an argument
(BACK-3571): a gate over a renamed file passed, exit 0, with a warning. One readable path decides the exit as before, and a
list with no line stays as it was."""

import json
import os
import sys

import pytest

from conftest import _run_reveal_in

LISTS = {'check': ('check', '--stdin'), 'paths': ('--stdin',), 'validation': ('--stdin', '--validate-schema', 'hugo')}
EXIT_KEY = {'check': ('summary', 'exit_code'), 'paths': ('overall_exit',), 'validation': ('summary', 'exit_code')}
FORMS = pytest.mark.parametrize('form', LISTS)
FORMATS = pytest.mark.parametrize('fmt', ['json', 'text', 'grep'])
PASSED_OVER = {'gone.md': 'gone.md not found', 'folder': 'folder is a directory', 'logo.png': 'logo.png is not a file reveal reads'}


@pytest.fixture
def posts(tmp_path):
    (tmp_path / 'good.md').write_text('---\ntitle: x\ndate: 2026-01-01\n---\n# x\n', encoding='utf-8')
    (tmp_path / 'logo.png').write_bytes(b'\x89PNG\r\n\x1a\n\x00\x01\xff')
    (tmp_path / 'folder').mkdir()
    return tmp_path


def _list(root, form, *names, fmt='json', more=()):
    return _run_reveal_in(root, *LISTS[form], '--format', fmt, *more, stdin=''.join(f'{name}\n' for name in names))


@FORMS
@FORMATS
@pytest.mark.parametrize('name', PASSED_OVER)
def test_a_list_that_reads_none_of_its_paths_exits_2(posts, form, fmt, name):
    run = _list(posts, form, name, fmt=fmt)
    assert run.returncode == 2
    assert f'Warning: {name} ' in run.stderr
    said = f'No listed path was read: {PASSED_OVER[name]}'
    if fmt != 'json':
        assert said in run.stderr
        return
    document = json.loads(run.stdout)
    assert document['error'] == said
    assert document['meta']['errors'] == [{'code': 'invalid_request', 'message': said}]
    assert [warning['type'] for warning in document['meta']['warnings']] == ['input_skipped']
    value = document
    for key in EXIT_KEY[form]:
        value = value[key]
    assert value == 2


@FORMS
def test_every_path_of_a_longer_list_is_passed_over(posts, form):
    document = json.loads(_list(posts, form, 'gone.md', 'folder', 'logo.png').stdout)
    assert document['error'] == 'No listed path was read: gone.md not found (and 2 more)'
    assert len(document['meta']['warnings']) == 3


@FORMS
@FORMATS
def test_one_readable_path_decides_the_exit(posts, form, fmt):
    """The control: the other ones stay warnings."""
    run = _list(posts, form, 'gone.md', 'good.md', 'folder', fmt=fmt)
    assert run.returncode == 0 and 'No listed path' not in run.stderr
    if fmt == 'json':
        document = json.loads(run.stdout)
        assert 'error' not in document and document['meta']['errors'] == []


@FORMATS
@pytest.mark.parametrize('form, exit_', [('check', 0), ('paths', 0), ('validation', 2)])
def test_an_empty_list_is_as_it_was(posts, form, exit_, fmt):
    """The validation list has always refused one ("No files selected"); the other two answer nothing."""
    run = _list(posts, form, '', fmt=fmt)
    assert run.returncode == exit_ and 'No listed path' not in run.stderr + run.stdout


@FORMATS
def test_a_list_that_ext_leaves_empty_is_an_empty_list(posts, fmt):
    assert _list(posts, 'paths', 'good.md', fmt=fmt, more=('--ext', 'py')).returncode == 0


@FORMATS
def test_exit_zero_does_not_forgive_it(posts, fmt):
    """It forgives findings, as with ``reveal check gone.md --exit-zero``, which exits 2."""
    assert _run_reveal_in(posts, 'check', 'gone.md', '--exit-zero').returncode == 2
    assert _list(posts, 'check', 'gone.md', fmt=fmt, more=('--exit-zero',)).returncode == 2


def test_a_list_in_a_file_and_a_json_sink_say_it_too(posts):
    (posts / 'list.txt').write_text('gone.md\n', encoding='utf-8')
    assert _run_reveal_in(posts, '@list.txt').returncode == 2
    assert _list(posts, 'check', 'gone.md', fmt='text', more=('--output', 'json=out.json')).returncode == 2
    document = json.loads((posts / 'out.json').read_text(encoding='utf-8'))
    assert (document['summary']['exit_code'], document['error']) == (2, 'No listed path was read: gone.md not found')


@FORMS
@pytest.mark.skipif(sys.platform == 'win32' or not hasattr(os, 'geteuid') or os.geteuid() == 0,
                    reason='needs a file its reader may not read')
def test_a_file_that_is_there_and_cannot_be_read_stays_exit_3(posts, form):
    (posts / 'lock.md').write_text('# x\n', encoding='utf-8')
    (posts / 'lock.md').chmod(0)
    try:
        run = _list(posts, form, 'gone.md', 'lock.md')
    finally:
        (posts / 'lock.md').chmod(0o600)
    assert run.returncode == 3 and 'No listed path' not in run.stderr
