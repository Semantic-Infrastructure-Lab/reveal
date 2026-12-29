"""BACK-3262, the rulings on ``root: true`` (Scott, 2026-12-28; R9 and BACK-3510).

A project's ``root: true`` counts only when its file is read: under ``REVEAL_NO_CONFIG`` or ``REVEAL_CONFIG`` it used to move
the project root although no other setting beside it applied. A ``root`` that is no boolean exits 2, as any other setting of the
wrong type does; it was a warning and exit 0. ``edge_rule.root_source`` names no file: it said ``reveal_yaml`` for a
``pyproject.toml``. A negative limit in a variable exits 2, as in a file.
"""
import json

import pytest

from reveal.rules import RuleRegistry
from reveal.utils.env_settings import ENV_VARS
from reveal.utils.request_cache import reset_request_caches

from conftest import _run_reveal_direct

BARE_EXCEPT = 'def f():\n    try:\n        return 1\n    except:\n        return 2\n'
PROJECT_FILES = {'.reveal.yaml': 'root: {root}\n', 'pyproject.toml': '[tool.reveal]\nroot = {root}\n'}
SOURCES = ('.reveal.yaml', 'pyproject.toml', 'REVEAL_CONFIG', 'user')


@pytest.fixture
def pkg(tmp_path, monkeypatch):
    """``outer/pkg``, a project inside a larger git repository; ``web`` in it has a package marker of its own."""
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'xdg'))
    for name in ('REVEAL_NO_CONFIG', 'REVEAL_CONFIG', 'REVEAL_C901_THRESHOLD', 'REVEAL_E501_MAX_LENGTH'):
        monkeypatch.delenv(name, raising=False)
    pkg = tmp_path / 'outer' / 'pkg'
    (tmp_path / 'outer' / '.git').mkdir(parents=True)
    for rel, text in {'app.py': BARE_EXCEPT, 'web/package.json': '{"name": "web"}\n',
                      'web/a.js': "import { b } from './b';\nexport const a = b;\n", 'web/b.js': 'export const b = 1;\n'}.items():
        (pkg / rel).parent.mkdir(parents=True, exist_ok=True)
        (pkg / rel).write_text(text, encoding='utf-8')
    monkeypatch.chdir(pkg)
    return pkg


def _run(*argv):
    reset_request_caches()
    return _run_reveal_direct(*argv)


def _json(*argv):
    run = _run(*argv, '--format', 'json')
    assert run.returncode in (0, 1), (run.returncode, run.stdout[-600:], run.stderr[-600:])
    return json.loads(run.stdout)


def _roots():
    """The config's project root, and where an import scan of ``web`` starts, with what declared it."""
    rule = _json('imports', 'web', '--sort=-fan-in')['edge_rule']
    return _json('reveal://config')['metadata']['project_root'], rule['root'], rule['root_source']


@pytest.mark.parametrize('name', sorted(PROJECT_FILES))
@pytest.mark.parametrize('selection', ['read', 'REVEAL_NO_CONFIG', 'REVEAL_CONFIG'])
def test_a_projects_root_counts_only_when_its_file_is_read(pkg, monkeypatch, name, selection):
    (pkg / name).write_text(PROJECT_FILES[name].format(root='true'), encoding='utf-8')
    if selection == 'REVEAL_NO_CONFIG':
        monkeypatch.setenv('REVEAL_NO_CONFIG', '1')
    if selection == 'REVEAL_CONFIG':
        elsewhere = pkg.parent.parent / 'ci.yaml'
        elsewhere.write_text('ignore: []\n', encoding='utf-8')
        monkeypatch.setenv('REVEAL_CONFIG', str(elsewhere))
    if selection == 'read':
        assert _roots() == (pkg.resolve().as_posix(), '..', 'declared')
    else:
        assert _roots() == (pkg.parent.resolve().as_posix(), '.', 'package_marker')


def test_the_selected_files_own_root_is_declared_too(pkg, monkeypatch):
    (pkg / 'ci.yaml').write_text('root: true\n', encoding='utf-8')
    monkeypatch.setenv('REVEAL_CONFIG', str(pkg / 'ci.yaml'))
    assert _roots() == (pkg.resolve().as_posix(), '..', 'declared')


def test_a_root_no_file_declares_keeps_its_source(pkg):
    assert _roots() == (pkg.parent.resolve().as_posix(), '.', 'package_marker')
    assert _json('imports', '.', '--sort=-fan-in')['edge_rule']['root_source'] == 'vcs'


def _write_root(pkg, monkeypatch, source, value):
    text = f'root: {value}\n'
    path = pkg / source
    if source == 'pyproject.toml':
        text = PROJECT_FILES[source].format(root=value)
    elif source == 'REVEAL_CONFIG':
        path = pkg / 'ci.yaml'
        monkeypatch.setenv('REVEAL_CONFIG', str(path))
    elif source == 'user':
        path = pkg.parent.parent / 'xdg' / 'reveal' / 'config.yaml'
        path.parent.mkdir(parents=True)
    path.write_text(text, encoding='utf-8')
    return path.as_posix()


@pytest.mark.parametrize('argv', [('check', 'app.py'), ('check', '.'), ('metrics', '.'), ('ast', '.'), ('imports', '.')], ids=' '.join)
@pytest.mark.parametrize('value', ['"yes"', '1'])
@pytest.mark.parametrize('source', SOURCES)
def test_a_root_that_is_no_boolean_is_refused(pkg, monkeypatch, source, value, argv):
    path = _write_root(pkg, monkeypatch, source, value)
    run = _run(*argv)
    assert run.returncode == 2, (run.returncode, run.stdout[-300:], run.stderr[-500:])
    assert f'config {path}: root: ' in run.stderr


@pytest.mark.parametrize('source', SOURCES)
def test_the_view_of_the_config_lists_it(pkg, monkeypatch, source):
    path = _write_root(pkg, monkeypatch, source, '"yes"')
    (entry,) = _json('reveal://config')['sources']['invalid_values']
    assert (entry['source'], entry['key']) == (path, 'root')


@pytest.mark.parametrize('source', SOURCES)
def test_an_answer_that_reads_no_setting_still_answers(pkg, monkeypatch, source):
    """Control, as for every other setting of the wrong type."""
    _write_root(pkg, monkeypatch, source, '"yes"')
    assert _run('env://PATH').returncode == 0


# --- a limit in a variable ---------------------------------------------------------------------------------------

LIMITS = sorted(row.name for row in ENV_VARS.values() if row.config_key[:1] == ('rules',) and row.kind == 'integer')


@pytest.mark.parametrize('name', LIMITS)
def test_a_negative_limit_in_a_variable_is_refused(pkg, monkeypatch, name):
    monkeypatch.setenv(name, '-5')
    run = _run('check', 'app.py')
    assert run.returncode == 2 and name in run.stderr, (run.returncode, run.stderr[-400:])
    monkeypatch.setenv(name, '0')
    assert _run('check', 'app.py').returncode == 1


def test_a_variable_takes_what_the_rules_own_setting_takes():
    """One limit, two declarations: the variable's row and the rule's setting."""
    assert LIMITS
    for name in LIMITS:
        _rules, code, setting = ENV_VARS[name].config_key
        assert ENV_VARS[name].minimum == RuleRegistry.get_rule(code).settings[setting].minimum
