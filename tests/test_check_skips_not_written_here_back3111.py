"""BACK-3111: a directory check skips vendored, minified and generated files, counts each kind in every
format, and checks one when its file or folder is named."""
import json
from pathlib import PurePath

import pytest

from conftest import _run_reveal_direct as run

BAD = 'def f():\n    try:\n        g()\n    except:\n        pass\n'  # B001
BAD_JS = 'function f() { try { g(); } catch (e) {} }\n'
LONG_JS = 'var a = [' + ','.join(['"xxxxxxxx"'] * 2000) + '];\n' + BAD_JS


@pytest.fixture
def root(tmp_path):
    top = tmp_path / 'p'
    files = {
        'app.py': BAD, 'src/deps/lib/x.py': BAD, 'src/deps/y.py': BAD, 'third_party/z.py': BAD,
        'web/a.min.js': BAD_JS, 'web/bundle.js': LONG_JS, 'gen.py': '# @generated\n' + BAD,
        'dependencies/mine.py': BAD, 'docs/long.md': '# T\n\n' + 'word ' * 4000 + '\n',
    }
    for name, text in files.items():
        (top / name).parent.mkdir(parents=True, exist_ok=True)
        (top / name).write_text(text, encoding='utf-8')
    return top.resolve()


def check(*args):
    return run('check', *args, '--fail-on', 'none')


def answer(*args):
    out = check(*args, '--format', 'json')
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def flagged(result):
    return sorted(PurePath(row['file']).name for row in result['files'] if row['detections'])


def test_only_the_projects_own_files_are_reported_and_every_skip_is_counted(root):
    result = answer(root, '--select', 'B001')
    assert flagged(result) == ['app.py', 'mine.py']
    scope = result['scope']
    assert (scope['skipped_vendored'], scope['skipped_minified'], scope['skipped_generated']) == (3, 2, 1)
    assert scope['vendored_folders'] == ['src/deps/', 'third_party/']
    assert result['summary']['files_checked'] == 3  # app.py, mine.py, long.md


def test_text_says_what_was_skipped_and_how_to_check_it(root):
    out = check(root, '--select', 'B001').stdout
    assert 'Checked 3 files' in out
    assert ('Skipped 6 files not written here (3 vendored in src/deps/, third_party/, 2 minified, 1 generated); '
            'name a file or folder to check it') in out


def test_grep_says_it_on_stderr_only(root):
    out = check(root, '--select', 'B001', '--format', 'grep')
    assert 'Skipped 6 files' in out.stderr and 'Skipped' not in out.stdout


@pytest.mark.parametrize('target, expected', [
    ('src/deps', ['x.py', 'y.py']), ('src/deps/lib', ['x.py']), ('third_party', ['z.py'])])
def test_a_named_folder_is_checked(root, target, expected):
    result = answer(root / target, '--select', 'B001')
    assert flagged(result) == expected
    assert result['scope']['skipped_vendored'] == 0


@pytest.mark.parametrize('name', ['third_party/z.py', 'gen.py'])
def test_a_named_file_is_checked(root, name):
    assert answer(root / name, '--select', 'B001')['summary']['total_issues'] == 1


def test_a_run_with_nothing_skipped_says_nothing(root):
    assert 'Skipped' not in check(root / 'dependencies').stdout


@pytest.mark.parametrize('keep', ['third_party/z.py', 'gen.py'])
def test_a_folder_with_only_skipped_files_is_not_called_clean(tmp_path, root, keep):
    only = tmp_path / 'only'
    (only / keep).parent.mkdir(parents=True, exist_ok=True)
    (only / keep).write_text((root / keep).read_text(encoding='utf-8'), encoding='utf-8')
    out = check(only)
    assert out.returncode == 0
    assert 'Skipped 1 file not written here' in out.stdout
    assert '✅' not in out.stdout and 'No supported files' not in out.stdout
    result = answer(only)
    assert result['summary']['files_checked'] == 0
    assert result['scope']['skipped_vendored'] + result['scope']['skipped_generated'] == 1
