"""BACK-3262: a config file in a folder above a project moves where patterns match from (ruling R10), not where the project's own
plugins are found.

With no git and no ``root: true``, ``W/.reveal.yaml`` made ``W`` the folder ``.reveal/rules`` was taken from, so the rules of
``W/proj`` no longer ran, nothing said so, and a config that named one was refused.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from reveal.core.treesitter_parse import cache_dir
from reveal.utils.request_cache import reset_request_caches

from conftest import _run_reveal_direct

pytestmark = pytest.mark.untrusted_plugins

RULE = '''from reveal.rules.base import BaseRule, RulePrefix, Severity


class X001(BaseRule):
    code = "X001"
    message = "the project's own"
    category = RulePrefix.B
    severity = Severity.HIGH
    file_patterns = [".py"]

    def check(self, file_path, structure, content):
        return [self.create_detection(file_path, 1)]
'''
MARK = 'open("LOADED_{}", "w", encoding="utf-8").close()\n'

ABOVE = [False, True]
ABOVE_IDS = ['alone', 'a config above']


@pytest.fixture
def proj(tmp_path, monkeypatch):
    """``W/proj`` with its own rule and config, no git; the run starts there."""
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'xdg'))
    for name in ('REVEAL_NO_CONFIG', 'REVEAL_CONFIG'):
        monkeypatch.delenv(name, raising=False)
    proj = tmp_path / 'W' / 'proj'
    (proj / 'src').mkdir(parents=True)
    for rel in ('a.py', 'src/b.py'):
        (proj / rel).write_text('x = 1\n', encoding='utf-8')
    (proj / '.reveal' / 'rules' / 'custom').mkdir(parents=True)
    (proj / '.reveal' / 'rules' / 'custom' / 'X001.py').write_text(RULE, encoding='utf-8')
    (proj / '.reveal.yaml').write_text('ignore: [zz]\n', encoding='utf-8')
    monkeypatch.chdir(proj)
    yield proj
    reset_request_caches()


def _above(proj, there):
    if there:
        (proj.parent / '.reveal.yaml').write_text('ignore: [zzz]\n', encoding='utf-8')


def _trust(proj, monkeypatch):
    monkeypatch.setenv('REVEAL_TRUST_PROJECT_PLUGINS', str(proj))


def _check(target):
    """(exit code, the rules that found something, the codes of the warnings)."""
    reset_request_caches()
    run = _run_reveal_direct('check', target, '--format', 'json')
    answer = json.loads(run.stdout)
    found = {finding['rule_code'] for part in answer.get('files', []) for finding in part['detections']}
    return run.returncode, found, {entry.get('code') for entry in answer.get('meta', {}).get('warnings', [])}


@pytest.mark.parametrize('target', ['a.py', '.', 'src/b.py'])
@pytest.mark.parametrize('above', ABOVE, ids=ABOVE_IDS)
def test_a_trusted_projects_own_rule_runs(proj, monkeypatch, above, target):
    _above(proj, above)
    _trust(proj, monkeypatch)
    code, found, _warnings = _check(target)
    assert (code, 'X001' in found) == (1, True)


@pytest.mark.parametrize('target', ['a.py', '.', 'src/b.py'])
@pytest.mark.parametrize('above', ABOVE, ids=ABOVE_IDS)
def test_a_config_may_select_a_trusted_projects_own_rule(proj, monkeypatch, above, target):
    _above(proj, above)
    _trust(proj, monkeypatch)
    (proj / '.reveal.yaml').write_text('rules: {select: [X001]}\n', encoding='utf-8')
    assert _check(target)[:2] == (1, {'X001'})


@pytest.mark.parametrize('above', ABOVE, ids=ABOVE_IDS)
def test_an_untrusted_projects_rules_are_named_as_not_loaded(proj, above):
    _above(proj, above)
    code, found, warnings = _check('a.py')
    assert (code, found) == (0, set()) and 'project_plugins_untrusted' in warnings


@pytest.mark.parametrize('target', ['a.py', '.', 'src/b.py'])
@pytest.mark.parametrize('above', ABOVE, ids=ABOVE_IDS)
def test_an_untrusted_project_that_selects_its_own_rule_is_still_checkable(proj, above, target):
    _above(proj, above)
    (proj / '.reveal.yaml').write_text('rules: {select: [B, X001]}\n', encoding='utf-8')
    code, _found, warnings = _check(target)
    assert code == 0 and 'config_schema_invalid' in warnings


@pytest.mark.parametrize('above', ABOVE, ids=ABOVE_IDS)
def test_a_code_no_rule_has_is_still_refused_when_the_projects_rules_are_loaded(proj, monkeypatch, above):
    _above(proj, above)
    _trust(proj, monkeypatch)
    (proj / '.reveal.yaml').write_text('rules: {select: [X002]}\n', encoding='utf-8')
    assert _check('a.py')[0] == 2


@pytest.mark.cli
@pytest.mark.parametrize('above', ABOVE, ids=ABOVE_IDS)
def test_the_three_kinds_of_plugin_come_from_one_folder(proj, tmp_path, above):
    """An analyzer, an adapter and a rule in ``proj/.reveal``, each leaving a file when it loads."""
    _above(proj, above)
    for kind, rel in (('analyzer', 'analyzers/x_analyzer.py'), ('adapter', 'adapters/p/__init__.py'), ('rule', 'rules/custom/X001.py')):
        path = proj / '.reveal' / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(MARK.format(kind) + (RULE if kind == 'rule' else ''), encoding='utf-8')
    home = tmp_path / 'home'
    env = {**os.environ, 'HOME': str(home), 'USERPROFILE': str(home), 'PYTHONPATH': str(Path(__file__).resolve().parent.parent),
           'XDG_CACHE_HOME': str(Path(cache_dir()).parents[1]), 'REVEAL_NO_UPDATE_CHECK': '1',
           'REVEAL_TRUST_PROJECT_PLUGINS': str(proj)}
    for argv in (('check', 'a.py'), ('help://adapters',)):
        subprocess.run([sys.executable, '-m', 'reveal', *argv], cwd=proj, env=env, capture_output=True, timeout=120)
    assert sorted(path.name for path in proj.glob('LOADED_*')) == ['LOADED_adapter', 'LOADED_analyzer', 'LOADED_rule']
