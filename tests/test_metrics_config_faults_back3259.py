"""BACK-3259: ``metrics`` judges a rule's settings as ``check`` does, by the rules it runs on each file.

A bad setting of D002, which is off by default, failed every file of ``metrics DIR`` one by one: exit 3, "no required input could be
analyzed", naming neither the file nor the key. ``check`` exits 2 naming both. A nested config's bad setting lost its folder's files.
"""
import json

import pytest

from reveal.utils.request_cache import reset_request_caches

from conftest import _run_reveal_direct

BRANCHY = 'def f(a):\n    if a:\n        return 1\n    return 2\n'


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'xdg'))
    for name in ('REVEAL_NO_CONFIG', 'REVEAL_CONFIG'):
        monkeypatch.delenv(name, raising=False)
    root = tmp_path / 'proj'
    (root / 'sub').mkdir(parents=True)
    for rel in ('a.py', 'b.py', 'sub/n.py'):
        (root / rel).write_text(BRANCHY, encoding='utf-8')
    monkeypatch.chdir(root)
    yield root
    reset_request_caches()


def _configure(root, rules, **settings):
    (root / '.reveal.yaml').write_text(json.dumps({'root': True, 'rules': rules, **settings}), encoding='utf-8')


def _run(*argv):
    reset_request_caches()
    run = _run_reveal_direct(*argv)
    assert 'Traceback' not in run.stderr, run.stderr[-900:]
    return run


TARGETS = [('.',), ('a.py',), ('.', '--view', 'hotspots')]
# Rules and overrides whose bad value a rule that is run, or may be, would read.
BAD = {
    'off by default': ({'D002': {'severity': 'x'}, 'select': ['D002', 'B']}, {}, 'rules.D002.severity'),
    'off by default, turned on': ({'D002': {'severity': 'x', 'enabled': True}}, {}, 'rules.D002.severity'),
    'on by default': ({'C901': {'threshold': 'high'}}, {}, 'rules.C901.threshold'),
    'an override turns it on': ({'C901': {'enabled': False, 'threshold': 'high'}},
                                {'overrides': [{'files': '**/*.py', 'rules': {'C901': {'enabled': True}}}]}, 'rules.C901.threshold'),
}


@pytest.mark.parametrize('argv', TARGETS, ids=' '.join)
@pytest.mark.parametrize('case', sorted(BAD))
def test_a_setting_a_rule_cannot_use_exits_2_naming_file_and_key(project, case, argv):
    rules, settings, key = BAD[case]
    _configure(project, rules, **settings)
    checked, counted = _run('check', argv[0]), _run('metrics', *argv)
    where = f"config {(project / '.reveal.yaml').as_posix()}: {key}: "
    assert (checked.returncode, counted.returncode) == (2, 2), (checked.stderr[-300:], counted.stderr[-300:])
    assert where in checked.stderr and where in counted.stderr, counted.stderr


@pytest.mark.parametrize('workers', ['1', '2'])
def test_so_does_one_in_a_nested_config(project, monkeypatch, workers):
    monkeypatch.setenv('REVEAL_MAX_WORKERS', workers)
    for number in range(24):
        (project / f'm{number}.py').write_text(BRANCHY, encoding='utf-8')
    (project / 'sub' / '.reveal.yaml').write_text('rules: {C901: {threshold: high}}\n', encoding='utf-8')
    for command in ('check', 'metrics'):
        run = _run(command, '.')
        assert run.returncode == 2, (command, run.stderr[-300:])
        assert f"config {(project / 'sub' / '.reveal.yaml').as_posix()}: rules.C901.threshold: " in run.stderr


@pytest.mark.parametrize('rules', [{'disable': ['C901'], 'C901': {'threshold': 'high'}},
                                   {'C901': {'enabled': False, 'threshold': 'high'}}], ids=['disable', 'enabled'])
@pytest.mark.parametrize('argv', [*TARGETS, ('.', '--view', 'provenance')], ids=' '.join)
def test_a_setting_of_a_rule_the_config_turns_off_fails_neither(project, rules, argv):
    _configure(project, rules)
    assert (_run('check', argv[0]).returncode, _run('metrics', *argv).returncode) == (0, 0)


# --- controls -------------------------------------------------------------------------------------------------

def test_a_threshold_metrics_reads_itself_fails_it_whether_or_not_the_rule_runs(project):
    """The nesting limit of the answer's own deep_nesting column is C905's."""
    _configure(project, {'disable': ['C905'], 'C905': {'max_depth': 'high'}})
    assert (_run('check', '.').returncode, _run('metrics', '.').returncode) == (0, 2)


def test_a_setting_of_a_rule_metrics_never_runs_does_not_fail_it(project):
    _configure(project, {'I002': {'severity': 'x'}})
    assert (_run('check', '.').returncode, _run('metrics', '.').returncode) == (2, 0)


@pytest.mark.parametrize('command', ['check', 'metrics'])
def test_a_config_that_does_not_parse_is_still_lost_evidence(project, command):
    (project / '.reveal.yaml').write_text('rules: [\n', encoding='utf-8')
    assert _run(command, '.').returncode == 3
