"""BACK-3464: a pack of one file names the file, and counts its lines as every other answer does.

``pack one.py`` gave its name as ``"."`` (and headed the text row and the content entry with it), so the documented
``jq '.files[].relative'`` (now ``.files[].file``, BACK-3390) named nothing and ``--focus one`` said it matched no path. ``lines`` counted newline
characters, one too few for a file whose last line has none, and a line budget was charged that number.
"""
import json

import pytest

from conftest import _run_reveal_direct
from reveal import api
from reveal.utils.lines import split_lines

# label -> file bytes
SHAPES = {
    'no-final-newline': b'def a(): pass',
    'final-newline': b'def a(): pass\n',
    'two-lines-no-final-newline': b'def a():\n    pass',
    'crlf-no-final-newline': b'def a():\r\n    pass',
    'blank-last-line': b'def a(): pass\n\n',
    'form-feed-is-no-line-end': b'x = 1\n\x0cy = 2',
    'empty': b'',
}


def _pack(*argv):
    run = _run_reveal_direct('pack', *argv, '--format', 'json')
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


@pytest.fixture
def one(tmp_path):
    path = tmp_path / 'one.py'
    path.write_bytes(SHAPES['no-final-newline'])
    return path


def test_a_pack_of_one_file_names_it(one):
    answer = _pack(one.as_posix(), '--content')
    assert [file['file'] for file in answer['files']] == ['one.py']
    assert [entry['file'] for entry in answer['content']] == ['one.py']
    text = _run_reveal_direct('pack', one.as_posix()).stdout
    assert '  one.py' in text.splitlines() and '  .' not in text.splitlines()
    assert api.query('pack', one.as_posix())['files'][0]['file'] == 'one.py'


def test_one_file_is_found_and_ranked_by_its_name_as_in_its_folder(one):
    focused = _run_reveal_direct('pack', one.as_posix(), '--focus', 'one')
    assert 'matches no file path' not in focused.stderr + focused.stdout
    main = one.with_name('main.py')
    main.write_text('def main(): pass\n', encoding='utf-8')
    alone = _pack(main.as_posix())['files'][0]
    listed = next(file for file in _pack(one.parent.as_posix())['files'] if file['file'] == 'main.py')
    assert alone == {**listed, 'priority': alone['priority']}
    assert alone['priority'] == pytest.approx(listed['priority'], abs=0.01)  # recency moves between two runs


@pytest.mark.parametrize('shape', sorted(SHAPES))
def test_lines_are_the_lines_split_lines_gives(tmp_path, shape):
    (tmp_path / 'one.py').write_bytes(SHAPES[shape])
    expected = len(split_lines(SHAPES[shape].decode('utf-8')))
    answer = _pack(tmp_path.as_posix())
    assert [(file['file'], file['lines']) for file in answer['files']] == [('one.py', expected)]


def test_a_line_budget_is_charged_the_last_line_too(tmp_path):
    for name in ('one.py', 'two.py'):
        (tmp_path / name).write_bytes(SHAPES['two-lines-no-final-newline'])
    assert len(_pack(tmp_path.as_posix(), '--budget', '3-lines')['files']) == 1
    assert len(_pack(tmp_path.as_posix(), '--budget', '4-lines')['files']) == 2


def test_sibling_a_folder_keeps_its_relative_names(tmp_path):
    (tmp_path / 'pkg').mkdir()
    (tmp_path / 'pkg' / 'a.py').write_bytes(SHAPES['final-newline'])
    assert [file['file'] for file in _pack(tmp_path.as_posix())['files']] == ['pkg/a.py']
