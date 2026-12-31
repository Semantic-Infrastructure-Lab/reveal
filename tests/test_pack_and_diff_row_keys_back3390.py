"""BACK-3390 rows L23 and L13 (Scott 2026-12-30): one fact has one key in ``pack`` and in ``diff``.

- ``pack`` named a file ``relative`` in ``files`` and ``file`` in ``content``: it is ``file`` in both, the name under the
  folder asked about, as in every other noun's rows; ``path`` is still that name joined to the target.
- ``diff`` said what happened to a function in ``type`` (``added``) in its lists and in ``change`` when asked about one
  element: it is ``change`` in both. ``type`` is what a thing is, everywhere else.
"""
import json
import subprocess

import pytest

from conftest import _run_reveal_direct

OLD = ('import os\n\n\nclass Gone:\n    pass\n\n\nclass Kept:\n    def one(self):\n        return 1\n\n\n'
       'def same():\n    return os.name\n\n\ndef moved(a):\n    return a\n\n\ndef dropped():\n    return 2\n')
NEW = ('import sys\n\n\nclass Kept(dict):\n    def one(self):\n        return 1\n\n    def two(self):\n        return 2\n\n\n'
       'class Fresh:\n    pass\n\n\ndef same():\n    return sys.path\n\n\ndef moved(a, b):\n    if a:\n        return b\n'
       '    return a\n\n\ndef added():\n    return 3\n')
CHANGES = {'added', 'removed', 'modified'}


def _json(*argv):
    run = _run_reveal_direct(*argv, '--format', 'json')
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


@pytest.fixture
def tree(tmp_path, monkeypatch):
    for side, source, title in (('old', OLD, 'One'), ('new', NEW, 'Two')):
        (tmp_path / side / 'pkg').mkdir(parents=True)
        (tmp_path / side / 'pkg' / 'app.py').write_text(source, encoding='utf-8')
        extra = '  b: string\n' if side == 'new' else ''
        (tmp_path / side / 'api.ts').write_text(f'interface {title} {{ a: string }}\ninterface Both {{\n  a: string\n{extra}}}\n', encoding='utf-8')
        (tmp_path / side / 'notes.md').write_text(f'# {title}\n\n[a](http://{side}.example)\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _git(folder, *argv):
    subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.com', *argv], cwd=folder, check=True,
                   capture_output=True, timeout=60)


@pytest.mark.parametrize('target, names', [('new', {'pkg/app.py', 'api.ts', 'notes.md'}), ('new/pkg/app.py', {'app.py'})])
def test_a_packed_file_is_file_and_path(tree, target, names):
    answer = _json('pack', target, '--content')
    assert {row.get('file') for row in answer['files']} == names
    assert all(row['path'] in (target, f"{target}/{row['file']}") for row in answer['files'])
    assert not [row for row in answer['files'] if 'relative' in row]
    assert {row['file'] for row in answer['content']} == names, 'the same name in both lists'


def test_a_changed_file_has_the_same_keys(tree):
    _git(tree / 'new', 'init', '-q')
    _git(tree / 'new', 'add', '.')
    _git(tree / 'new', 'commit', '-qm', 'one')
    (tree / 'new' / 'notes.md').write_text('# Three\n', encoding='utf-8')
    _git(tree / 'new', 'commit', '-qam', 'two')
    rows = {row.get('file'): row for row in _json('pack', 'new', '--against', 'HEAD~1')['files']}
    assert rows['notes.md']['changed'] is True and 'relative' not in rows['notes.md']


@pytest.mark.parametrize('sides', [('old/pkg/app.py', 'new/pkg/app.py'), ('old/api.ts', 'new/api.ts'), ('old', 'new')],
                         ids=['python', 'typescript', 'folders'])
def test_every_diff_row_says_what_happened_in_change(tree, sides):
    details = _json('diff', *sides)['diff']
    rows = [row for category in details.values() for row in category]
    assert rows and {row.get('change') for row in rows} <= CHANGES
    assert not [row for row in rows if 'type' in row]
    if sides[0].endswith('.ts'):
        assert {row['change'] for row in details['interfaces']} == CHANGES
    else:
        assert {(row['name'], row['change']) for row in details['functions'] if row['name'] in ('added', 'dropped', 'moved')} == {
            ('added', 'added'), ('dropped', 'removed'), ('moved', 'modified')}
        assert {row['change'] for row in details['classes']} == CHANGES
        assert {row['change'] for row in details['imports']} == {'added', 'removed'}


@pytest.mark.parametrize('name', ['added', 'dropped', 'moved'])
def test_a_row_and_the_element_it_names_say_the_same(tree, name):
    left, right = 'old/pkg/app.py', 'new/pkg/app.py'
    row = next(row for row in _json('diff', left, right)['diff']['functions'] if row['name'] == name)
    assert row.get('change') == _json('diff', left, f'{right}/{name}')['change']


def test_sibling_the_text_answers_name_the_same_files_and_changes(tree):
    packed = _run_reveal_direct('pack', 'new').stdout
    assert 'pkg/app.py' in packed and 'notes.md' in packed
    compared = _run_reveal_direct('diff', 'old/pkg/app.py', 'new/pkg/app.py').stdout
    assert '+ added' in compared and '- dropped' in compared and '~ moved' in compared
