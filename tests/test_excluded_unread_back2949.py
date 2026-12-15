"""``--exclude`` leaves files unread, and an answer that depends on who imports or calls something says so (BACK-2949).

``app/lib.py`` is used only by ``scripts/``. With ``--exclude scripts`` it read as unimported (an entry point,
fan-in 0, no callers) with exit 0 and no word that anything was left unread. The files stay unread (Scott's
ruling): the answer warns, the exit code does not change, and a broken excluded file stays silent.
"""
import json

import pytest

from conftest import _run_reveal_direct


@pytest.fixture(scope='module')
def project(tmp_path_factory):
    root = tmp_path_factory.mktemp('proj')
    (root / '.git').mkdir()
    files = {
        'app/__init__.py': '',
        'app/lib.py': 'def f():\n    return 1\n',
        'scripts/run.py': 'from app.lib import f\n\n\ndef g():\n    f()\n',
        'scripts/sub/bad.py': 'def broken(:\n',
        'notes/readme.md': '# notes\n',
    }
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
    return root


def _run(*args):
    return _run_reveal_direct(*[str(arg) for arg in args])


def _unread(*args):
    """The answer's ``excluded_unread`` warnings, after checking the exit code was not raised by them."""
    result = _run(*args, '--format', 'json')
    assert result.returncode == 0, result.stderr
    return [w for w in json.loads(result.stdout)['meta']['warnings'] if w['type'] == 'excluded_unread']


JUDGES_ABSENCE = {
    'fan-in': lambda root: ['imports', root, '--sort=-fan-in'],
    'entrypoints': lambda root: ['imports', root, '--entrypoints'],
    'importers': lambda root: ['imports', root, '--importers', root / 'app' / 'lib.py'],
    'circular': lambda root: ['imports', root, '--circular'],
    'components': lambda root: ['imports', root, '--components'],
    'callers': lambda root: ['calls', root, '--callers', 'f'],
    'rank-callers': lambda root: ['calls', root, '--sort=-callers'],
    'overview': lambda root: ['overview', root],
}


@pytest.mark.parametrize('name', JUDGES_ABSENCE)
def test_unread_excluded_sources_are_counted_in_one_warning(project, name):
    [warning] = _unread(*JUDGES_ABSENCE[name](project), '--exclude', 'scripts')
    assert warning['count'] == 1 and warning['unit'] == 'entries'  # the directory, not opened to count inside it
    assert '--exclude left 1 source file(s) or directories unread' in warning['message']


def test_excluded_source_files_are_counted_one_by_one(project):
    [warning] = _unread('imports', project, '--entrypoints', '--exclude', '*.py')
    assert warning['count'] == 4


@pytest.mark.parametrize('name', JUDGES_ABSENCE)
@pytest.mark.parametrize('exclude', [[], ['--exclude', '*.md']], ids=['no-exclude', 'no-source-excluded'])
def test_nothing_is_said_when_no_source_file_was_excluded(project, name, exclude):
    result = _run(*JUDGES_ABSENCE[name](project), *exclude, '--format', 'json')
    assert 'excluded_unread' not in result.stdout


@pytest.mark.parametrize('argv', [['imports', '--unused'], ['imports', '--external'], ['calls', '--callees', 'f']],
                         ids=['unused', 'external', 'callees'])
def test_an_answer_that_does_not_depend_on_other_files_says_nothing(project, argv):
    noun, *view = argv
    result = _run(noun, project, *view, '--exclude', 'scripts', '--format', 'json')
    assert 'excluded_unread' not in result.stdout


@pytest.mark.parametrize('argv,absent', [
    (['imports', '.', '--importers', 'app/lib.py'], 'No importers found.'),
    (['calls', '.', '--callers', 'f'], 'No callers found'),
], ids=['importers', 'callers'])
def test_text_answer_shows_the_warning_and_no_bare_verdict(project, monkeypatch, argv, absent):
    monkeypatch.chdir(project)
    result = _run(*argv, '--exclude', 'scripts')
    assert result.returncode == 0
    assert 'left 1 source file(s) or directories unread' in result.stdout + result.stderr
    assert absent not in result.stdout and 'may be incomplete' in result.stdout
