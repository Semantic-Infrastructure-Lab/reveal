"""BACK-3110: beside other changes, diff names the edits it does not list."""
import subprocess

import pytest

from reveal import api

OLD = 'LIMIT = 1\n\n\ndef body(x):\n    y = x + 1\n    return y\n\n\ndef same(x):\n    return x\n'
NEW = OLD.replace('x + 1', 'x - 1') + '\n\ndef added():\n    return 1\n'


def _warning(result):
    return next((w for w in result['meta'].get('warnings', []) if w['type'] == 'not_compared'), None)


def _diff(left, right):
    return api.query('diff', f'{left}:{right}')


def _pair(tmp_path, old, new, name='m.py'):
    for side, text in (('a', old), ('b', new)):
        (tmp_path / side).mkdir(exist_ok=True)
        (tmp_path / side / name).write_text(text, encoding='utf-8')
    return tmp_path / 'a' / name, tmp_path / 'b' / name


def test_a_body_edit_beside_an_added_function_is_named(tmp_path):
    result = _diff(*_pair(tmp_path, OLD, NEW))
    assert result['summary']['functions'] == {'added': 1, 'removed': 0, 'modified': 0}
    assert _warning(result)['functions'] == ['body'] and _warning(result)['files'] == []


def test_a_constant_beside_an_added_function_is_said(tmp_path):
    warning = _warning(_diff(*_pair(tmp_path, OLD, NEW.replace('LIMIT = 1', 'LIMIT = 2').replace('x - 1', 'x + 1'))))
    assert warning['functions'] == [] and len(warning['files']) == 1


def test_a_diff_that_lists_everything_says_nothing(tmp_path):
    assert _warning(_diff(*_pair(tmp_path, OLD, OLD + '\n\ndef added():\n    return 1\n'))) is None


def test_directories_name_the_file(tmp_path):
    left, right = _pair(tmp_path, OLD, NEW)
    _pair(tmp_path, OLD, OLD, 'n.py')
    assert _warning(_diff(left.parent, right.parent))['functions'] == ['m.py:body']


def test_git_sides(tmp_path, monkeypatch):
    pytest.importorskip('pygit2')
    git = ['git', '-C', str(tmp_path), '-c', 'user.name=t', '-c', 'user.email=t@example.invalid']
    subprocess.run([*git, 'init', '-q'], check=True)
    for text in (OLD, NEW):
        (tmp_path / 'm.py').write_text(text, encoding='utf-8')
        subprocess.run([*git, 'add', '-A'], check=True)
        subprocess.run([*git, 'commit', '-qm', 'x'], check=True)
    monkeypatch.chdir(tmp_path)
    result = api.query('diff', 'git://HEAD~1/m.py:git://HEAD/m.py')
    assert _warning(result)['functions'] == ['body']
