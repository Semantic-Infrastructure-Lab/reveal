"""BACK-3259: ``meta.issue_count`` of a ``metrics`` answer names the rules it counted: those the config of the path runs.

With ``rules.D002.enabled: true`` the count included D002 while ``rules`` did not list it, and a rule the config disables was listed.
``rule_set_id`` is there to tell whether two counts compare, so it was the same for two different sets.
"""
import hashlib
import json

import pytest

from reveal.rules import RuleRegistry, RuleScope
from reveal.utils.request_cache import reset_request_caches

from conftest import _run_reveal_direct

BARE_EXCEPT = 'def f(a):\n    try:\n        return a\n    except:\n        return None\n'


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'xdg'))
    for name in ('REVEAL_NO_CONFIG', 'REVEAL_CONFIG'):
        monkeypatch.delenv(name, raising=False)
    root = tmp_path / 'proj'
    root.mkdir()
    (root / 'a.py').write_text(BARE_EXCEPT, encoding='utf-8')
    monkeypatch.chdir(root)
    yield root
    reset_request_caches()


def _basis(root, target, settings=None):
    if settings is not None:
        (root / '.reveal.yaml').write_text(json.dumps({'root': True, **settings}), encoding='utf-8')
    reset_request_caches()
    run = _run_reveal_direct('metrics', target, '--format', 'json')
    assert run.returncode == 0, run.stderr[-400:]
    answer = json.loads(run.stdout)
    basis = answer['meta']['issue_count']
    assert basis['rule_count'] == len(basis['rules'])
    assert basis['rule_set_id'] == hashlib.sha256(','.join(basis['rules']).encode('utf-8')).hexdigest()[:8]
    return basis, next(row for row in answer['files'] if row['file'] == 'a.py')['quality']['local_check_issues']


def _default():
    reset_request_caches()
    return set(RuleRegistry.codes_in_scope(RuleScope.FILE))


CASES = {
    'one turned on': ({'rules': {'D002': {'enabled': True}}}, lambda codes: codes | {'D002'}),
    'one disabled': ({'rules': {'disable': ['B001']}}, lambda codes: codes - {'B001'}),
    'one turned off': ({'rules': {'B001': {'enabled': False}}}, lambda codes: codes - {'B001'}),
    'a selection': ({'rules': {'select': ['B']}}, lambda codes: {code for code in codes if code.startswith('B')}),
    'none': ({'rules': {'enabled': False}}, lambda codes: set()),
}


@pytest.mark.parametrize('target', ['.', 'a.py'])
@pytest.mark.parametrize('case', sorted(CASES))
def test_it_lists_the_rules_the_config_runs(project, case, target):
    settings, expected = CASES[case]
    before, _count = _basis(project, target)
    after, count = _basis(project, target, settings)
    assert set(after['rules']) == expected(_default())
    assert after['rule_set_id'] != before['rule_set_id']
    assert count == (1 if 'B001' in after['rules'] else 0)


def test_for_one_file_its_overrides_count(project):
    settings = {'overrides': [{'files': 'a.py', 'rules': {'disable': ['B001']}}]}
    assert set(_basis(project, 'a.py', settings)[0]['rules']) == _default() - {'B001'}


# --- controls -------------------------------------------------------------------------------------------------

@pytest.mark.parametrize('settings', [None, {}, {'rules': {'C901': {'threshold': 3}, 'B001': {'severity': 'low'}}},
                                      {'rules': {'disable': ['I002']}}],
                         ids=['no config', 'an empty one', 'settings', 'a rule metrics never counts'])
def test_a_config_that_moves_no_rule_leaves_the_set_as_it_was(project, settings):
    default = sorted(_default())
    basis, _count = _basis(project, '.', settings)
    assert basis['rules'] == default
