"""``reveal check --stdin --format json`` says in its document everything the run says (BACK-3242).

A line that is a URI or a command line was refused on stderr alone: the document said ``exit_code: 2`` with no error, a list
of only such lines printed nothing, and ``--exit-zero`` made the refusal 0, where ``reveal check ssl://x --exit-zero`` exits
2. A listed file that does not parse gave ``exit_code: 3`` without the warnings ``reveal check DIR`` has.
"""
import json
import os

import pytest

from conftest import _run_reveal_in

pytestmark = [pytest.mark.cli, pytest.mark.expects_refusal]

REFUSED = ['ssl://x.com', 'check a.py', 'git://a.py@HEAD --limit 5']


FILES = {'a.py': 'try:\n    pass\nexcept:\n    pass\n', 'clean.py': 'x = 1\n', 'broken.py': 'def f(:\n  x = = 1\n', 'bad.json': '{"a": \n',
         'bad.ipynb': '{"a": \n'}


def _write(root, *names):
    for name in names:
        (root / name).write_text(FILES[name], encoding='utf-8')
    return root


@pytest.fixture(scope='module')
def tree(tmp_path_factory):
    return _write(tmp_path_factory.mktemp('listed'), 'a.py', 'clean.py')


def _check(root, lines, *words):
    return _run_reveal_in(root, 'check', '--stdin', *words, stdin=''.join(f'{line}\n' for line in lines))


def _document(run):
    assert run.stdout, (run.returncode, run.stderr)
    return json.loads(run.stdout)


@pytest.mark.parametrize('kept', [[], ['clean.py'], ['a.py', 'clean.py']], ids=len)
@pytest.mark.parametrize('refused', [REFUSED[:1], REFUSED[1:2], REFUSED], ids=len)
def test_each_refused_line_is_an_error_of_the_document(tree, kept, refused):
    run = _check(tree, [*refused, *kept], '--format', 'json')
    document = _document(run)
    errors = document['meta']['errors']
    assert [error['code'] for error in errors] == ['invalid_request'] * len(refused)
    for line, error in zip(refused, errors):
        assert line in error['message'] and f"Error: {error['message']}\n" in run.stderr
    assert run.returncode == document['summary']['exit_code'] == 2
    assert [row['file'] for row in document['files']] == kept and document['summary']['files_checked'] == len(kept)
    assert bool(document.get('error')) is not bool(kept)  # nothing was checked: a failed answer (OUTPUT_CONTRACT "Outcomes")


def test_a_list_without_a_refused_line_has_no_error(tree):
    run = _check(tree, ['a.py', 'clean.py', 'gone.py'], '--format', 'json')
    document = _document(run)
    assert (run.returncode, document['meta']['errors'], 'error' in document) == (1, [], False)
    assert [warning['code'] for warning in document['meta']['warnings']] == ['input_skipped']


@pytest.mark.parametrize('form', ['text', 'grep', 'json'])
def test_exit_zero_forgives_findings_and_lost_files_not_a_refused_line(tmp_path, form):
    tree = _write(tmp_path, 'a.py', 'broken.py')
    words = ('--exit-zero', '--format', form)
    assert _check(tree, ['a.py', 'broken.py'], *words).returncode == 0
    for lines in (['ssl://x.com'], ['a.py', 'ssl://x.com'], ['broken.py', 'check a.py']):
        assert _check(tree, lines, *words).returncode == 2, lines
    assert _run_reveal_in(tree, 'check', 'ssl://x.com', *words).returncode == 2
    assert _check(tree, ['broken.py', 'ssl://x.com']).returncode == 3  # the most severe


def test_a_file_sink_holds_the_refused_lines_too(tree, tmp_path):
    run = _check(tree, ['a.py', 'check a.py'], '--output', f'json={tmp_path / "s.json"}')
    held = json.loads((tmp_path / 's.json').read_text(encoding='utf-8'))
    assert (run.returncode, [error['code'] for error in held['meta']['errors']]) == (2, ['invalid_request'])


def test_a_uri_beside_a_file_sink_is_refused_with_a_document(tree, tmp_path):
    """The sink's list is read first and refused whole: nothing is checked or written."""
    run = _check(tree, ['a.py', 'ssl://x.com'], '--format', 'json', '--output', f'json={tmp_path / "s.json"}')
    assert run.returncode == 2 and not (tmp_path / 's.json').exists()
    assert _document(run)['meta']['errors'][0]['code'] == 'invalid_request'


def test_a_password_in_a_refused_line_is_not_printed(tree):
    run = _check(tree, ['mysql://u:s3cret@h/db'], '--format', 'json')
    assert run.returncode == 2 and 's3cret' not in run.stdout + run.stderr and 'mysql://' in _document(run)['meta']['errors'][0]['message']


def _losses(document):
    """What the document says was lost; a warning's paths by name, since a list names them as it was given them."""
    return sorted((warning['type'], warning.get('count'), sorted(os.path.basename(path) for path in warning.get('files', ())))
                  for warning in document['meta']['warnings'])


@pytest.mark.parametrize('names', [['clean.py'], ['clean.py', 'broken.py'], ['clean.py', 'bad.json'], ['clean.py', 'bad.ipynb'],
                                   ['clean.py', 'broken.py', 'bad.json', 'bad.ipynb']], ids=' '.join)
def test_a_list_says_what_was_lost_as_the_directory_does(tmp_path, names):
    _write(tmp_path, *names)
    whole = _run_reveal_in(tmp_path, 'check', '.', '--format', 'json')
    listed = _check(tmp_path, names, '--format', 'json')
    assert listed.returncode == whole.returncode == (0 if len(names) == 1 else 3)
    assert _losses(_document(listed)) == _losses(_document(whole))
    kinds = {kind for kind, *_ in _losses(_document(listed))}
    assert ('analysis_incomplete' in kinds) is (len(names) > 1) and ('parse_recovered' in kinds) is bool({'broken.py', 'bad.json'} & {*names})
    assert ('analysis_failed' in kinds) is ('bad.ipynb' in names)
