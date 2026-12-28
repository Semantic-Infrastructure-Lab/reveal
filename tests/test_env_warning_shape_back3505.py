"""BACK-3505: a ``REVEAL_*`` value that cannot be used and falls back to a default is a ``config_warning``, like every
other configuration problem that leaves the answer standing, and is said once.

Before, the entry had a type of its own, ``config_env_invalid``, and named the variable in ``source``, where
OUTPUT_CONTRACT documents only ``config_warning`` with ``path``: a script that filters ``meta.warnings`` by that type
missed it. A bad ``REVEAL_MAX_WORKERS`` was listed twice by one ``check``, because each pool's own size was in the text.
"""

import json

import pytest

from reveal.utils.env_settings import ENV_VARS, WARNS, env_on, read_env_int
from reveal.utils.invocation_log import invocation_warnings, log_scope

from conftest import _run_reveal_direct

FALLS_BACK = sorted(name for name, row in ENV_VARS.items() if row.bad_value == WARNS)


def _read(name):
    return env_on(name) if ENV_VARS[name].kind == 'switch' else read_env_int(name, ENV_VARS[name].default or 7)


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'xdg'))
    root = tmp_path / 'proj'
    root.mkdir()
    (root / '.reveal.yaml').write_text('root: true\n', encoding='utf-8')
    for number in range(5):  # enough files for check to size a pool of its own
        (root / f'm{number}.py').write_text('def ok():\n    return 1\n', encoding='utf-8')
    monkeypatch.chdir(root)
    return root


def _about(document, name):
    return [entry for entry in document['meta']['warnings'] if name in entry['message']]


@pytest.mark.parametrize('name', FALLS_BACK)
def test_every_variable_that_falls_back_gives_a_config_warning_naming_it(monkeypatch, name):
    monkeypatch.setenv(name, 'bogus')
    with log_scope(to_stderr=False):
        _read(name)
        (entry,) = invocation_warnings()
    assert (entry['type'], entry['code'], entry.get('path')) == ('config_warning', 'config_env_invalid', name)
    assert set(entry) == {'type', 'code', 'message', 'path'}


@pytest.mark.parametrize('name', FALLS_BACK)
def test_a_usable_value_says_nothing(monkeypatch, name):
    monkeypatch.setenv(name, '1')
    with log_scope(to_stderr=False):
        _read(name)
        assert invocation_warnings() == []


def test_check_lists_a_bad_worker_count_once(project, monkeypatch):
    monkeypatch.setenv('REVEAL_MAX_WORKERS', 'abc')
    run = _run_reveal_direct('check', '.', '--format', 'json')
    assert run.returncode == 0, run.stderr[-600:]
    assert len(_about(json.loads(run.stdout), 'REVEAL_MAX_WORKERS')) == 1, _about(json.loads(run.stdout), 'REVEAL_MAX_WORKERS')


def test_the_config_file_warning_already_had_this_shape(project):
    """The sibling: a problem in a config file."""
    (project / '.reveal.yaml').write_text('root: true\nbogus: 1\n', encoding='utf-8')
    run = _run_reveal_direct('check', '.', '--format', 'json')
    (entry,) = _about(json.loads(run.stdout), 'bogus')
    assert (entry['type'], entry['path']) == ('config_warning', (project / '.reveal.yaml').as_posix())
