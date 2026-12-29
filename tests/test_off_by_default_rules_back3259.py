"""BACK-3259 (ruled by Scott, 2026-12-28, BACK-3519 point 4): a rule's own ``enabled: true`` runs it wherever the selection in
effect covers it.

``rules.D002.enabled: true`` beside ``rules.select: [D]`` ran D002, and beside a profile that selects ``D`` it did not: the
profile's prefix took the rule out of the whole request. A prefix alone still turns on no rule that is off by default.
"""
import io
import json
import os

import pytest

from reveal.rules import RuleRegistry
from reveal.utils.request_cache import reset_request_caches

from conftest import _run_reveal_direct

FILES = {'a.py': 'def f(a):\n    b = a + 1\n    return b\n', 'a.md': '# T\n\nNo links.\n'}
LIST = '--stdin'  # a target: the files as a list on stdin
EVERY = {'files': '**/*'}


def _by_config(config, words):
    config['rules']['select'] = words
    return ()


def _by_override(config, words):
    config['overrides'].append({**EVERY, 'rules': {'select': words}})
    return ()


def _by_profile(config, words):
    config['profiles'] = {'mine': {'select': words}}
    return '--profile', 'mine'


SELECTIONS = {'rules': _by_config, 'override': _by_override, 'profile': _by_profile}


def _off_by_default():
    RuleRegistry.discover()
    return sorted(rule.code for rule in RuleRegistry._rules if not rule.enabled)


@pytest.fixture
def project(tmp_path, monkeypatch):
    for name in list(os.environ):
        if name.startswith('REVEAL_') and name not in ('REVEAL_MAX_WORKERS', 'REVEAL_DISK_CACHE'):
            monkeypatch.delenv(name)
    monkeypatch.setenv('REVEAL_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'xdg'))
    monkeypatch.setenv('XDG_DATA_HOME', str(tmp_path / 'data'))
    for name, text in FILES.items():
        (tmp_path / name).write_text(text, encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    reset_request_caches()
    yield tmp_path
    reset_request_caches()


def _ran(project, selection, words, settings=None, where='rules', targets=('.', *FILES, LIST), flags=(), **rules):
    """``{target: the rules that ran}`` under a config whose *selection* names *words*; *settings* maps each rule to its own
    block, written in ``rules`` or in an override."""
    config = {'root': True, 'rules': dict(rules), 'overrides': []}
    if where == 'rules':
        config['rules'].update(settings or {})
    else:
        config['overrides'].append({**EVERY, 'rules': settings})
    argv = (*SELECTIONS[selection](config, words), *flags)
    (project / '.reveal.yaml').write_text(json.dumps(config), encoding='utf-8')
    ran = {}
    for target in targets:
        reset_request_caches()
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr('sys.stdin', io.StringIO('\n'.join(FILES)))
            run = _run_reveal_direct('check', target, *argv, '--format', 'json')
        assert run.returncode in (0, 1), (run.returncode, run.stderr[-600:])
        answer = json.loads(run.stdout)
        records = [part['coverage'] for part in answer['files']] if target == LIST else [answer['coverage']]
        ran[target] = {row['rule'] for record in records for row in record['rules'] if row['files']['run']}
    return ran


def _in_the_folder_its_file_and_the_list(ran, code):
    return code in ran['.'] and code in ran[LIST] and any(code in ran[name] for name in FILES)


def test_there_are_such_rules():
    assert _off_by_default()


# --- the test of the rule: every rule off by default, each selection --------------------------------------------

@pytest.mark.parametrize('where', ['rules', 'override'])
@pytest.mark.parametrize('selection', sorted(SELECTIONS))
def test_its_own_enabled_runs_it_where_the_selection_covers_it(project, selection, where):
    for code in _off_by_default():
        for words in ([code[0]], [code[:-1]]):
            ran = _ran(project, selection, words, {code: {'enabled': True}}, where)
            assert _in_the_folder_its_file_and_the_list(ran, code), (code, words, ran)


@pytest.mark.parametrize('settings', [{}, {'enabled': False}, {'severity': 'low'}], ids=json.dumps)
@pytest.mark.parametrize('selection', sorted(SELECTIONS))
def test_a_prefix_alone_turns_none_on(project, selection, settings):
    for code in _off_by_default():
        ran = _ran(project, selection, [code[0]], {code: settings})
        assert not any(code in rules for rules in ran.values()), (code, ran)


@pytest.mark.parametrize('selection', sorted(SELECTIONS))
def test_a_selection_that_does_not_cover_it_leaves_it_off(project, selection):
    codes = _off_by_default()
    ran = _ran(project, selection, ['B'], {code: {'enabled': True} for code in codes})
    assert not any(rules & set(codes) for rules in ran.values()), ran
    assert ran['.'] and all(rule.startswith('B') for rule in ran['.'])


@pytest.mark.parametrize('selection', sorted(SELECTIONS))
def test_its_full_code_turns_it_on(project, selection):
    for code in _off_by_default():
        assert _in_the_folder_its_file_and_the_list(_ran(project, selection, [code]), code), code


# --- what wins over enabled: true -------------------------------------------------------------------------------

@pytest.mark.parametrize('selection', sorted(SELECTIONS))
def test_disable_wins_over_its_own_enabled(project, selection):
    for code in _off_by_default():
        ran = _ran(project, selection, [code[0]], {code: {'enabled': True}}, disable=[code])
        assert not any(code in rules for rules in ran.values()), (code, ran)


def test_a_typed_ignore_wins_over_its_own_enabled(project):
    for code in _off_by_default():
        ran = _ran(project, 'profile', [code[0]], {code: {'enabled': True}}, flags=('--ignore', code))
        assert not any(code in rules for rules in ran.values()), (code, ran)


def test_a_profile_replaces_the_configured_selection(project):
    for code in _off_by_default():
        ran = _ran(project, 'profile', [code[0]], {code: {'enabled': True}}, select=['B'])
        assert _in_the_folder_its_file_and_the_list(ran, code) and not any(rule.startswith('B') for rule in ran['.']), ran


def test_an_override_turns_it_on_for_its_own_files_only(project):
    """The profile is the request's, ``enabled`` each file's."""
    (project / 'b.py').write_text(FILES['a.py'], encoding='utf-8')
    config = {'root': True, 'profiles': {'mine': {'select': ['D']}},
              'overrides': [{'files': 'b.py', 'rules': {'D002': {'enabled': True}}}]}
    (project / '.reveal.yaml').write_text(json.dumps(config), encoding='utf-8')
    run = _run_reveal_direct('check', '.', '--profile', 'mine', '--format', 'json')
    (row,) = [row for row in json.loads(run.stdout)['coverage']['rules'] if row['rule'] == 'D002']
    assert row['files']['run'] == 1


def test_the_pools_workers_read_it_too(project, monkeypatch):
    for index in range(8):
        (project / f'm{index}.py').write_text(FILES['a.py'], encoding='utf-8')
    monkeypatch.setenv('REVEAL_MAX_WORKERS', '2')
    assert 'D002' in _ran(project, 'profile', ['D'], {'D002': {'enabled': True}}, targets=('.',))['.']
    assert 'D002' not in _ran(project, 'profile', ['D'], targets=('.',))['.']
    # What the config turns off stays off there too, and the other rules run (BACK-3523).
    for settings, disable in (({'B001': {'enabled': False}}, []), ({}, ['B001'])):
        ran = _ran(project, 'profile', ['B'], settings, targets=('.',), disable=disable)['.']
        assert 'B001' not in ran and 'B003' in ran, ran
    assert 'B001' in _ran(project, 'profile', ['B'], targets=('.',))['.']


def test_a_setting_the_profile_covers_is_judged(project):
    config = {'root': True, 'profiles': {'mine': {'select': ['D']}}, 'rules': {'D002': {'enabled': 'yes'}}}
    (project / '.reveal.yaml').write_text(json.dumps(config), encoding='utf-8')
    run = _run_reveal_direct('check', 'a.py', '--profile', 'mine')
    assert run.returncode == 2 and 'rules.D002.enabled' in run.stderr, (run.returncode, run.stderr[-400:])


def test_the_command_lines_own_prefix_still_runs_it(project):
    """Control: a typed selection reads no ``enabled``."""
    run = _run_reveal_direct('check', 'a.py', '--select', 'D', '--format', 'json')
    assert 'D002' in {row['rule'] for row in json.loads(run.stdout)['coverage']['rules'] if row['files']['run']}
