"""BACK-3259: each rule declares its settings, and a value it cannot use fails the request naming the file and key.

Before, one hand-typed list said which keys any rule could have. ``severity`` crashed check (exit 1, a traceback), ``C901: 15``
crashed the rule or the run, ``enabled`` did nothing, ``B003.max_lines`` was taught by ``help://rules/B003`` and refused, and
``E501.ignore_urls`` was applied while the warning said it was ignored.

Rulings (Scott, 2026-12-28): ``enabled`` and ``severity`` work for every rule, ``disable`` beats ``enabled: true``; ``message`` and
``description`` go; ``RULE: false`` exits 2 naming ``rules.disable`` (R3); ``MAX_DEPTH`` and ``MAX_ARGS`` are ``max_depth`` and
``max_args`` (R4); a rule its config crashed, and M501 with unusable ``ignore_patterns``, exit 2 and not 3 (R9).
"""

import json
import os

import pytest

from reveal.rules import RuleRegistry
from reveal.rules.base import Detection, Severity
from reveal.utils.request_cache import reset_request_caches

from conftest import _run_reveal_direct

BRANCHY = 'def f(a):\n    if a:\n        for b in a:\n            if b:\n                return b\n    return None\n'
BARE_EXCEPT = 'def f(a):\n    try:\n        return a\n    except:\n        return None\n'
LONG = 'x' * 130

# Every setting a rule declares for itself: a file, and a value that changes what the rule finds in it.
SETTINGS = {
    ('B003', 'max_lines'): ('p.py', 'class A:\n    @property\n    def b(self):\n        c = 1\n        return c\n', 1),
    ('C901', 'threshold'): ('p.py', BRANCHY, 1),
    ('C905', 'max_depth'): ('p.py', BRANCHY, 1),
    ('E501', 'ignore_urls'): ('p.py', f'# https://example.com/{LONG}\n', False),
    ('E501', 'max_length'): ('p.py', 'a = 12345\n', 5),
    ('E501', 'skip_categories'): ('p.md', f'# T\n\n{LONG}\n', []),
    ('L005', 'min_cross_refs'): ('docs/p.md', '# T\n\nNo links.\n', 0),
    ('M501', 'ignore_patterns'): ('p.py', '# TODO: remove later\n', ['later']),
    ('R913', 'max_args'): ('p.py', 'def f(a):\n    return a\n', 0),
}
NOT_A_BLOCK = [False, True, 15, 'low', [1], None]


def _wrong_values(good):
    """Values of every type but *good*'s, and those of its type that mean nothing."""
    if isinstance(good, bool):
        return ['yes', 1, None, [True]]
    if isinstance(good, int):
        return ['15', 1.5, True, -1, None, [3]]
    return ['later', 5, True, None, [3], ['']]


WRONG = [(code, name, wrong) for (code, name), (_file, _text, good) in SETTINGS.items() for wrong in _wrong_values(good)]
WRONG += [('B001', 'severity', wrong) for wrong in ('bogus', 'HIGHEST', '', 3, True, None, ['high'])]
WRONG += [('B001', 'enabled', wrong) for wrong in ('yes', 1, None, [])]
WRONG += [('E501', 'skip_categories', ['cod'])]


@pytest.fixture
def project(tmp_path, monkeypatch):
    for name in list(os.environ):
        if name.startswith('REVEAL_') and name not in ('REVEAL_MAX_WORKERS', 'REVEAL_DISK_CACHE'):
            monkeypatch.delenv(name)
    monkeypatch.setenv('REVEAL_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'xdg'))
    monkeypatch.setenv('XDG_DATA_HOME', str(tmp_path / 'data'))
    root = tmp_path / 'proj'
    root.mkdir()
    (root / 'a.py').write_text(BARE_EXCEPT, encoding='utf-8')
    monkeypatch.chdir(root)
    reset_request_caches()
    yield root
    reset_request_caches()


def _write(root, name, text):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')


def _configure(root, rules, **settings):
    _write(root, '.reveal.yaml', json.dumps({'root': True, 'rules': rules, **settings}))
    return (root / '.reveal.yaml').as_posix()


def _run(*argv):
    reset_request_caches()
    run = _run_reveal_direct(*argv)
    assert 'Traceback' not in run.stderr, run.stderr[-900:]
    return run


def _findings(answer):
    """Every finding of a check answer: a path's, listed by file, or reveal://'s."""
    return [finding for part in answer.get('files', [answer]) for finding in part['detections']]


def _check(*argv):
    """``(the answer, {rule: its severities})`` of one check in JSON."""
    run = _run('check', *argv, '--format', 'json', '--severity', 'low')
    assert run.returncode in (0, 1), (run.returncode, run.stderr[-600:])
    answer = json.loads(run.stdout)
    found = {}
    for finding in _findings(answer):
        found.setdefault(finding['rule_code'], set()).add(finding['severity'])
    return answer, found


def _refused(run, path, key):
    assert run.returncode == 2, (run.returncode, run.stdout[-400:], run.stderr[-600:])
    assert f'config {path}: {key}: ' in run.stderr, run.stderr[-600:]


# --- the test of the rule: every rule, every setting -----------------------------------------------------------

def test_every_setting_a_rule_declares_has_a_case_here():
    RuleRegistry.discover()
    declared = {(rule.code, name) for rule in RuleRegistry._rules for name in rule.settings}
    assert declared | {('E501', 'skip_categories')} == set(SETTINGS)


@pytest.mark.parametrize('where', ['rules', 'override'])
@pytest.mark.parametrize('code,name', sorted(SETTINGS))
def test_a_good_value_changes_what_the_rule_finds(project, code, name, where):
    file, text, good = SETTINGS[code, name]
    _write(project, file, text)
    _configure(project, {})
    _, before = _check(file, '--select', code)
    if where == 'rules':
        _configure(project, {code: {name: good}})
    else:
        _configure(project, {}, overrides=[{'files': file, 'rules': {code: {name: good}}}])
    answer, after = _check(file, '--select', code)
    assert (code in before) != (code in after), (before, after)
    assert answer['meta']['warnings'] == []


@pytest.mark.parametrize('flags', [(), None], ids=['configured', 'selected'])
@pytest.mark.parametrize('code,name,wrong', WRONG, ids=lambda value: json.dumps(value) if not isinstance(value, str) else value)
def test_a_wrong_value_is_refused_naming_the_file_and_key(project, code, name, wrong, flags):
    path = _configure(project, {code: {name: wrong}})
    _refused(_run('check', 'a.py', *(('--select', code) if flags is None else flags)), path, f'rules.{code}.{name}')


@pytest.mark.parametrize('wrong', NOT_A_BLOCK, ids=json.dumps)
@pytest.mark.parametrize('argv', [('check', 'a.py'), ('check', '.'), ('metrics', '.')], ids=' '.join)
def test_a_rule_set_to_something_else_than_its_settings_is_refused(project, argv, wrong):
    path = _configure(project, {'E501': wrong})
    run = _run(*argv)
    _refused(run, path, 'rules.E501')
    assert ('rules.disable' in run.stderr) == (wrong is False), run.stderr


def test_every_rule_refuses_a_wrong_severity_and_enabled(project):
    """One view lists them all; ``check`` fails on the first."""
    RuleRegistry.discover()
    codes = {rule.code for rule in RuleRegistry._rules}
    path = _configure(project, {code: {'severity': 'bogus', 'enabled': 'yes'} for code in sorted(codes)})
    listed = json.loads(_run('reveal://config', '--format', 'json').stdout)['sources']['invalid_values']
    said = {entry['message'].split(': ')[1] for entry in listed}
    assert said == {f'rules.{code}.{name}' for code in codes for name in ('severity', 'enabled')}
    assert {(entry['source'], entry['key']) for entry in listed} == {(path, 'rules')}


# V009 matches *.md and answers for reveal:// only, so no run reaches it.
NEVER_RUNS = {'V009'}
TARGETS = ('a.py', '__init__.py', 'reveal/cli/handlers_x.py', 'nginx.conf', 'a.md', 'Cargo.toml', 'Dockerfile')


@pytest.fixture
def every_rule_finds_one(project, monkeypatch):
    """Every rule reports one low finding, its severity given outright, on a file it reads; the codes, by how they are run."""
    for name in TARGETS:
        _write(project, name, 'server {}\n' if name == 'nginx.conf' else 'x = 1\n')
    RuleRegistry.discover()

    def finds(self, file_path, structure, content):
        return [Detection(file_path, 1, self.code, 'made up', severity=Severity.LOW)]

    on_files, on_reveal = ('check', '.', '--severity', 'low'), ('reveal://', '--check')
    runs = {on_files: set(), on_reveal: set()}
    for rule in RuleRegistry._rules:
        if rule.code in NEVER_RUNS:
            continue
        monkeypatch.setattr(rule, 'check', finds)
        runs[on_reveal if rule.reveal_only() else on_files].add(rule.code)
    return runs


def _found(argv):
    run = _run(*argv, '--format', 'json')
    return {finding['rule_code']: finding['severity'] for finding in _findings(json.loads(run.stdout))}


@pytest.mark.parametrize('severity', ['low', 'medium', 'high', 'critical'])
def test_severity_sets_every_finding_of_every_rule(project, every_rule_finds_one, severity):
    codes = set().union(*every_rule_finds_one.values())
    _configure(project, {code: {'severity': severity, 'enabled': True} for code in codes})
    for argv, expected in every_rule_finds_one.items():
        found = _found(argv)
        assert {code: found.get(code) for code in expected} == dict.fromkeys(expected, severity)


@pytest.mark.parametrize('half', [0, 1])
def test_enabled_turns_every_rule_off_and_on(project, every_rule_finds_one, half):
    codes = sorted(set().union(*every_rule_finds_one.values()))
    on = set(codes[half::2])
    _configure(project, {code: {'enabled': code in on} for code in codes})
    for argv, expected in every_rule_finds_one.items():
        assert set(_found(argv)) & expected == expected & on


# --- enabled and severity beside the other settings -------------------------------------------------------------

def test_severity_moves_the_gate(project):
    assert _run('check', 'a.py').returncode == 1
    _configure(project, {'B001': {'severity': 'medium'}})
    assert _run('check', 'a.py').returncode == 0
    _write(project, 'a.py', '# TODO: x\n')
    assert _run('check', 'a.py').returncode == 0
    _configure(project, {'M501': {'severity': 'critical'}})
    for target in ('a.py', '.'):
        assert _run('check', target).returncode == 1


@pytest.mark.parametrize('rules,runs', [
    ({'B001': {'enabled': True}, 'disable': ['B001']}, False),
    ({'B001': {'enabled': False}, 'select': ['B001']}, False),
    ({'B001': {'enabled': True}, 'select': ['C']}, False),
    ({'B001': {'enabled': True}, 'enabled': False}, False),
    ({'B001': {'enabled': True}}, True),
], ids=json.dumps)
def test_enabled_beside_select_and_disable(project, rules, runs):
    _configure(project, rules)
    assert ('B001' in _check('a.py')[1]) == runs


def test_the_command_line_selects_a_rule_the_config_turned_off(project):
    _configure(project, {'B001': {'enabled': False}})
    assert 'B001' in _check('a.py', '--select', 'B001')[1]


@pytest.mark.parametrize('rules,runs', [
    ({}, False), ({'D002': {'enabled': True}}, True), ({'D002': {'enabled': True}, 'disable': ['D']}, False),
    ({'D002': {'enabled': True}, 'select': ['D']}, True), ({'D002': {'threshold': 1}}, False),
], ids=json.dumps)
def test_enabled_turns_on_a_rule_that_is_off_by_default(project, rules, runs):
    _configure(project, rules)
    answer, _ = _check('a.py')
    ran = {entry['rule'] for entry in answer['coverage']['rules'] if entry['files']['run']}
    assert ('D002' in ran) == runs
    assert ('B001' in ran) == ('select' not in rules), 'the other rules run as before'


# --- a profile obeys the config (BACK-3523, ruled by Scott 2026-12-28) -------------------------------------------
# A rule that ``rules.disable`` names, or whose own ``enabled`` is false, stays off under ``check --profile`` as it does
# under ``rules.select``. Only a selection typed on the command line runs it.

EVERY = {'files': '**/*'}
SELECTIONS = {
    'rules': lambda words, off: ({'rules': {'select': words, **off}}, ()),
    'override': lambda words, off: ({'rules': off, 'overrides': [{**EVERY, 'rules': {'select': words}}]}, ()),
    'profile': lambda words, off: ({'rules': off, 'profiles': {'mine': {'select': words}}}, ('--profile', 'mine')),
    'profile, off in an override': lambda words, off: (
        {'rules': {}, 'overrides': [{**EVERY, 'rules': off}], 'profiles': {'mine': {'select': words}}}, ('--profile', 'mine')),
}
TURNED_OFF = {
    'disable': lambda codes, off: {'disable': sorted(off)},
    'enabled: false': lambda codes, off: {code: {'enabled': False} for code in sorted(off)},
    'disable beside enabled: true': lambda codes, off: {'disable': sorted(off), **{code: {'enabled': True} for code in codes}},
}


def _found_on(target, *flags):
    """The rules that find something in the project's folder, or in its files checked one by one."""
    names = ('.',) if target == 'directory' else TARGETS
    return set().union(*(_found(('check', name, '--severity', 'low', *flags)) for name in names))


@pytest.mark.parametrize('target', ['directory', 'file'])
@pytest.mark.parametrize('spelled', ['full code', 'prefix'])
@pytest.mark.parametrize('way', sorted(TURNED_OFF))
@pytest.mark.parametrize('selection', sorted(SELECTIONS))
def test_every_rule_the_config_turns_off_stays_off_under_each_selection(
        project, every_rule_finds_one, selection, way, spelled, target):
    codes = sorted(every_rule_finds_one[('check', '.', '--severity', 'low')])
    words = codes if spelled == 'full code' else sorted({code[0] for code in codes})
    off_by_default = {code for code in codes if not RuleRegistry.get_rule(code).enabled}
    _configure(project, {})
    reached = _found_on(target, '--select', ','.join(codes))
    if target == 'directory':
        assert reached == set(codes)
    if spelled == 'prefix' and 'enabled: true' not in way:
        reached -= off_by_default
    if target == 'file' and not selection.startswith('profile'):
        reached -= {'I002'}  # whole-project: one file runs it only when the request selects it (BACK-2853)
    for half in (0, 1):
        off = set(codes[half::2])
        settings, flags = SELECTIONS[selection](words, TURNED_OFF[way](codes, off))
        _configure(project, **settings)
        found = _found_on(target, *flags)
        assert not found & off, 'a rule the config turns off ran'
        assert found == reached - off, 'the other rules run as before'
        # Control: what is typed wins over the config, and over the profile.
        assert _found_on(target, *flags, '--select', ','.join(sorted(off))) == _found_on(
            target, '--select', ','.join(sorted(off))) != set()


@pytest.mark.parametrize('rules', [{'disable': ['B']}, {'disable': ['B001']}, {'B001': {'enabled': False}}, {'enabled': False}],
                         ids=json.dumps)
@pytest.mark.parametrize('target', ['a.py', '.'])
def test_a_profile_and_a_configured_selection_give_one_answer(project, target, rules):
    """The exit code and the record of every rule, with nothing patched."""
    def answer(settings, *flags):
        _configure(project, **settings)
        run = _run('check', target, *flags, '--format', 'json')
        return run.returncode, {row['rule']: row for row in json.loads(run.stdout)['coverage']['rules'] if row['rule'][0] == 'B'}

    profile = {'profiles': {'mine': {'select': ['B']}}}
    configured, by_profile = answer({'rules': {**rules, 'select': ['B']}}), answer({'rules': rules, **profile}, '--profile', 'mine')
    assert by_profile == configured
    assert (by_profile[0], by_profile[1]['B001']['files']['run']) == (0, 0)
    code, rows = answer({'rules': {}, **profile}, '--profile', 'mine')
    assert code == 1 and rows['B001']['files']['run'] == 1


@pytest.mark.parametrize('rules', [{'disable': ['B001']}, {'B001': {'enabled': False}}], ids=json.dumps)
def test_a_pools_workers_obey_it_too(project, monkeypatch, rules):
    for index in range(8):
        _write(project, f'm{index}.py', BARE_EXCEPT)
    monkeypatch.setenv('REVEAL_MAX_WORKERS', '2')
    for settings, runs in ((rules, 0), ({}, 9)):
        _configure(project, settings, profiles={'mine': {'select': ['B']}})
        run = _run('check', '.', '--profile', 'mine', '--format', 'json')
        files = {row['rule']: row['files']['run'] for row in json.loads(run.stdout)['coverage']['rules']}
        assert (run.returncode, files['B001'], files['B003']) == (1 if runs else 0, runs, 9)


@pytest.mark.parametrize('where', ['rules', 'override', 'variable'])
@pytest.mark.parametrize('target', ['a.py', '.'])
def test_a_misspelled_disable_is_refused_under_a_profile_that_now_reads_it(project, monkeypatch, target, where):
    """It would leave the rule on in silence. ``rules.select``, which the profile replaces, is not read."""
    off, profile = {'disable': ['B0O1']}, {'profiles': {'mine': {'select': ['B']}}}
    _configure(project, off if where == 'rules' else {}, overrides=[{**EVERY, 'rules': off}] if where == 'override' else [],
               **profile)
    if where == 'variable':
        monkeypatch.setenv('REVEAL_RULES_DISABLE', 'B0O1')
    run = _run('check', target, '--profile', 'mine')
    assert run.returncode == 2 and 'unknown rule code or prefix: B0O1' in run.stderr, (run.returncode, run.stderr[-400:])
    monkeypatch.delenv('REVEAL_RULES_DISABLE', raising=False)
    _configure(project, {'select': ['B0O1']}, **profile)
    assert _run('check', target, '--profile', 'mine').returncode == 1


# --- an unusable setting of a rule the config turns off ----------------------------------------------------------

UNUSABLE = {'severity': {'severity': 'bogus'}, 'threshold': {'threshold': '15'}, 'old name': {'MAX_DEPTH': 6}}
CHECKS = {'every rule': (None, ()), 'rules.select': (['C'], ()), 'profile': (None, ('--profile', 'mine'))}


@pytest.mark.parametrize('target', ['a.py', '.'])
@pytest.mark.parametrize('check', sorted(CHECKS))
@pytest.mark.parametrize('block', sorted(UNUSABLE))
def test_it_does_not_fail_an_answer_that_does_not_run_the_rule(project, block, check, target):
    code = 'C905' if block == 'old name' else 'C901'
    selected, flags = CHECKS[check]
    others = {'profiles': {'mine': {'select': ['C']}}}

    def run(rules, *more):
        path = _configure(project, {**rules, **({'select': selected} if selected else {})}, **others)
        return path, _run('check', target, '--severity', 'low', *flags, *more)

    off = {'disable': {code: UNUSABLE[block], 'disable': [code]}, 'enabled': {code: {**UNUSABLE[block], 'enabled': False}}}
    for rules in off.values():
        _path, answer = run(rules)
        assert answer.returncode in (0, 1) and 'rules.' not in answer.stderr, (answer.returncode, answer.stderr[-400:])
        path, answer = run(rules, '--select', code)
        _refused(answer, path, f'rules.{code}.{next(iter(UNUSABLE[block]))}')  # typed: the rule runs
        listed = json.loads(_run('reveal://config', '--format', 'json').stdout)['sources']['invalid_values']
        assert any(f'rules.{code}.' in entry['message'] for entry in listed)
    path, answer = run({code: UNUSABLE[block]})
    _refused(answer, path, f'rules.{code}.{next(iter(UNUSABLE[block]))}')


@pytest.mark.parametrize('flags', [(), ('--profile', 'mine')], ids=['every rule', 'profile'])
def test_what_does_not_turn_a_rule_off_still_fails(project, flags):
    """An ``enabled`` that is no true or false, a rule set to false, and an override that turns it off for other files."""
    profile = {'profiles': {'mine': {'select': ['C', 'D']}}}
    _write(project, 'b.py', BARE_EXCEPT)
    for rules, key in (({'D002': {'enabled': 0}}, 'rules.D002.enabled'), ({'C901': False}, 'rules.C901'),
                       ({'C901': False, 'disable': ['C901']}, 'rules.C901')):  # no settings: the file is malformed
        path = _configure(project, rules, **profile)
        _refused(_run('check', 'a.py', *flags), path, key)
    path = _configure(project, {'C901': {'threshold': 'x'}}, **profile,
                      overrides=[{'files': 'b.py', 'rules': {'disable': ['C901']}}])
    for target in ('a.py', '.'):
        _refused(_run('check', target, *flags), path, 'rules.C901.threshold')


@pytest.mark.parametrize('flags', [(), ('--profile', 'mine')], ids=['every rule', 'profile'])
def test_an_override_that_turns_it_off_for_this_file_is_enough(project, flags):
    _configure(project, {'C901': {'threshold': 'x'}}, profiles={'mine': {'select': ['C', 'B']}},
               overrides=[{'files': 'a.py', 'rules': {'disable': ['C901']}}])
    assert set(_check('a.py', *flags)[1]) == {'B001'}


def test_a_name_a_disabled_rule_does_not_have_still_warns(project):
    _configure(project, {'C901': {'treshold': 5}, 'disable': ['C901']})
    (entry,) = _check('a.py')[0]['meta']['warnings']
    assert (entry['code'], entry['rule'], entry['key']) == ('config_key_unknown', 'C901', 'treshold')


# --- names --------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize('where', ['rules', 'override'])
@pytest.mark.parametrize('code,old,new', [('C905', 'MAX_DEPTH', 'max_depth'), ('R913', 'MAX_ARGS', 'max_args')])
def test_an_old_name_is_refused_with_the_new_one(project, code, old, new, where):
    block = {code: {old: 6}}
    path = _configure(project, block) if where == 'rules' else _configure(
        project, {}, overrides=[{'files': 'b.py', 'rules': block}])
    key = f'rules.{code}.{old}' if where == 'rules' else f'overrides.0.rules.{code}.{old}'
    for argv in (('check', 'a.py'), ('check', '.'), ('metrics', '.')):
        run = _run(*argv)
        _refused(run, path, key)
        assert new in run.stderr


@pytest.mark.parametrize('name', ['message', 'description', 'threshold', 'skip_categories'])
def test_a_name_the_rule_does_not_have_is_ignored_with_one_warning(project, name):
    path = _configure(project, {'B001': {name: 'low'}})
    answer, found = _check('.')
    (entry,) = answer['meta']['warnings']
    assert (entry['type'], entry['code'], entry['rule'], entry['key']) == ('config_warning', 'config_key_unknown', 'B001', name)
    assert f'config {path}: rules.B001.{name}: ' in entry['message']
    assert found['B001'] == {'high'}
    assert all(finding['message'] != 'low' for finding in _findings(answer))


def test_a_setting_of_a_rule_the_command_did_not_select_is_not_read(project):
    _configure(project, {'C901': {'threshold': 'x'}})
    assert _check('a.py', '--select', 'B001')[1] == {'B001': {'high'}}


def test_help_shows_what_the_rule_declares(project):
    for (code, name), _case in SETTINGS.items():
        shown = json.loads(_run(f'help://rules/{code}', '--format', 'json').stdout)
        assert name in shown['rule']['settings'], (code, name)
        assert 'thresholds' not in shown['rule'], 'lists and switches are no thresholds (BACK-3519)'
        assert f'{name}: ' in _run(f'help://rules/{code}').stdout


# --- a rule of the user's own -------------------------------------------------------------------------------------

USER_RULE = '''
from reveal.rules.base import BaseRule, RulePrefix, RuleScope, RuleSetting, Severity


class {code}(BaseRule):
    code = "{code}"
    scope = RuleScope.FILE
    message = "mine"
    category = RulePrefix.B
    severity = Severity.LOW
    file_patterns = ['.py']
    settings = {{'depth': RuleSetting('integer', 3, minimum=1)}}

    def check(self, file_path, structure, content):
        return [self.create_detection(file_path, 1, message=f"mine {{self.get_threshold('depth')}}")]
'''


def _messages(*argv):
    return sorted(finding['message'] for finding in _findings(_check(*argv)[0]) if finding['rule_code'] == argv[-1])


def test_a_users_rule_declares_its_settings_too(project, tmp_path):
    _write(tmp_path, 'data/reveal/rules/bugs/B901.py', USER_RULE.format(code='B901'))
    assert _messages('a.py', '--select', 'B901') == ['mine 3']
    _configure(project, {'B901': {'depth': 7}})
    assert _messages('a.py', '--select', 'B901') == ['mine 7']
    path = _configure(project, {'B901': {'depth': 0}})
    _refused(_run('check', 'a.py'), path, 'rules.B901.depth')


def test_two_rules_of_one_code_both_take_its_block(project, tmp_path):
    """A user rule with a built-in code runs beside it (BACK-3427, undecided); each reads what it declares."""
    _write(tmp_path, 'data/reveal/rules/bugs/B001.py', USER_RULE.format(code='B001'))
    _configure(project, {'B001': {'depth': 7, 'severity': 'medium'}})
    answer, found = _check('a.py', '--select', 'B001')
    assert found == {'B001': {'medium'}} and answer['meta']['warnings'] == []
    messages = _messages('a.py', '--select', 'B001')
    assert len(messages) == 2 and 'mine 7' in messages
