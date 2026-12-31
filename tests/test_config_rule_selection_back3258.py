"""BACK-3258: a rule code or prefix means in the configuration what it means after ``--select`` and ``--ignore``.

Before, ``rules.select`` and ``rules.disable`` compared whole codes and the first letter. ``select: [B00]``,
``[b001]`` or a typo selected nothing, so check printed "No issues found" and exited 0; ``disable: [B00]`` or a typo
disabled nothing, in silence. The same in an override, a profile, ``REVEAL_RULES_SELECT`` and ``REVEAL_RULES_DISABLE``.
On the command line each of these was matched or refused.

Rulings (Scott, 2026-12-28): an unknown code exits 2 with the command line's sentence, except when the project's own
rules were not loaded (R1); a rule that is off by default comes from the configuration by its full code, never by a
prefix (R2: ``select: [L]`` would start network requests).
"""

import json
import os

import pytest

from reveal.rules import RuleRegistry
from reveal.rules.profiles import BUILTIN_PROFILES
from reveal.utils.request_cache import reset_request_caches

from conftest import _run_reveal_direct

BARE_EXCEPT = 'def f(a):\n    try:\n        return a\n    except:\n        return None\n'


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
    for name, text in {'a.py': BARE_EXCEPT, 'a.md': '---\ntitle: a\n---\n# A\n', 'site.conf': 'server {\n    listen 80;\n}\n',
                       'Dockerfile': 'FROM scratch\n'}.items():
        (root / name).write_text(text, encoding='utf-8')
    monkeypatch.chdir(root)
    reset_request_caches()
    yield root
    reset_request_caches()


def _run(*argv):
    reset_request_caches()
    run = _run_reveal_direct(*argv)
    assert 'Traceback' not in run.stderr, run.stderr[-900:]
    return run


def _configure(root, settings):
    (root / '.reveal.yaml').write_text(json.dumps({'root': True, **settings}), encoding='utf-8')


# --- every place a selection can be written -------------------------------------------------------------------

def _file_source(key, build, *flags):
    def write(root, monkeypatch, words):
        _configure(root, build(words))
        return (root / '.reveal.yaml').as_posix(), key, flags
    return write


def _variable(name):
    def write(root, monkeypatch, words):
        _configure(root, {})
        monkeypatch.setenv(name, ','.join(words))
        return name, '', ()
    return write


def _override(name):
    return lambda words: {'overrides': [{'files': '**/*', 'rules': {name: words}}]}


SELECTS = {
    'rules.select': _file_source('rules.select', lambda words: {'rules': {'select': words}}),
    'override select': _file_source('overrides.0.rules.select', _override('select')),
    'profile select': _file_source('profiles.mine.select', lambda words: {'profiles': {'mine': {'select': words}}},
                                   '--profile', 'mine'),
    'REVEAL_RULES_SELECT': _variable('REVEAL_RULES_SELECT'),
}
DISABLES = {
    'rules.disable': _file_source('rules.disable', lambda words: {'rules': {'disable': words}}),
    'override disable': _file_source('overrides.0.rules.disable', _override('disable')),
    'profile ignore': _file_source('profiles.mine.ignore',
                                   lambda words: {'profiles': {'mine': {'select': [], 'ignore': words}}}, '--profile', 'mine'),
    'REVEAL_RULES_DISABLE': _variable('REVEAL_RULES_DISABLE'),
}
SOURCES = {**SELECTS, **DISABLES}


@pytest.mark.parametrize('target', ['a.py', '.'], ids=['file', 'directory'])
@pytest.mark.parametrize('words', [['ZZZ'], ['b001'], ['B0O1'], ['B001', 'ZZZ']], ids=','.join)
@pytest.mark.parametrize('source', sorted(SOURCES))
def test_an_unknown_code_is_refused_as_the_command_line_refuses_it(project, monkeypatch, source, words, target):
    typed = _run('check', target, '--select', ','.join(words))
    assert typed.returncode == 2
    sentence = typed.stderr[typed.stderr.index('unknown rule code'):].splitlines()[0]
    where, key, flags = SOURCES[source](project, monkeypatch, words)
    run = _run('check', target, *flags)
    assert run.returncode == 2, (run.returncode, run.stdout[-400:], run.stderr[-400:])
    (line,) = [line for line in run.stderr.splitlines() if 'unknown rule code' in line]
    assert sentence in line and where in line and key in line, line
    assert 'No issues found' not in run.stdout


# --- a known one selects what the command line selects --------------------------------------------------------

def _patterns():
    """Every shorter spelling of a rule code, and one whole code of each letter."""
    codes = sorted(rule.code for rule in RuleRegistry.get_rules() + _opt_in())
    whole = {code[0]: code for code in reversed(codes)}
    return sorted({code[:length] for code in codes for length in range(1, len(code))} | set(whole.values()))


def _opt_in():
    RuleRegistry.discover()
    return [rule for rule in RuleRegistry._rules if not rule.enabled]


def _considered(*argv):
    """The rules one check of the project ran. (A rule that applies to none of its files is not told apart from one the
    config leaves out, so the project has a file of each kind most rules read.)"""
    run = _run('check', '.', *argv, '--format', 'json')
    assert run.returncode in (0, 1), (run.returncode, run.stderr[-600:])
    return {entry['rule'] for entry in json.loads(run.stdout)['coverage']['rules'] if entry['status'] != 'skipped'}


def test_the_project_has_files_for_most_kinds_of_rule(project):
    """Control for the comparisons below: they would hold of rules that never run."""
    assert {code[0] for code in _considered()} >= set('BCDEFILMNRSTU')


def _by_prefix_only(pattern):
    return {rule.code for rule in _opt_in() if rule.code.startswith(pattern) and rule.code != pattern}


@pytest.mark.parametrize('source', sorted(SELECTS))
def test_every_prefix_selects_what_select_selects(project, monkeypatch, source):
    wrong = {}
    for pattern in _patterns():
        typed = _considered('--select', pattern)
        _where, _key, flags = SELECTS[source](project, monkeypatch, [pattern])
        configured = _considered(*flags)
        monkeypatch.delenv('REVEAL_RULES_SELECT', raising=False)
        _configure(project, {})
        if configured != typed - _by_prefix_only(pattern):
            wrong[pattern] = configured ^ (typed - _by_prefix_only(pattern))
    assert wrong == {}


@pytest.mark.parametrize('source', sorted(DISABLES))
def test_every_prefix_disables_what_ignore_ignores(project, monkeypatch, source):
    wrong = {}
    for pattern in _patterns():
        typed = _considered('--ignore', pattern)
        _where, _key, flags = DISABLES[source](project, monkeypatch, [pattern])
        configured = _considered(*flags)
        monkeypatch.delenv('REVEAL_RULES_DISABLE', raising=False)
        _configure(project, {})
        if configured != typed:
            wrong[pattern] = configured ^ typed
    assert wrong == {}


@pytest.mark.parametrize('source', sorted(SELECTS))
def test_a_rule_that_is_off_by_default_comes_by_its_full_code_only(project, monkeypatch, source):
    codes = [rule.code for rule in _opt_in()]
    assert codes, 'nothing to prove'
    for code in codes:
        for words, expected in (([code], True), ([code[0]], False), ([code[0], code], True)):
            _where, _key, flags = SELECTS[source](project, monkeypatch, words)
            assert (code in _considered(*flags)) is expected, (source, words)


def test_disable_still_beats_select(project):
    _configure(project, {'rules': {'select': ['B00', 'D002'], 'disable': ['B001', 'D']}})
    considered = _considered()
    assert 'B002' in considered and not considered & {'B001', 'D002'}


# --- a selection that names nothing ---------------------------------------------------------------------------

@pytest.mark.parametrize('source', sorted(SELECTS))
def test_a_selection_of_blanks_is_refused_as_on_the_command_line(project, monkeypatch, source):
    where, _key, flags = SELECTS[source](project, monkeypatch, ['', ''])
    run = _run('check', 'a.py', *flags)
    assert run.returncode == 2 and 'names no rule code or prefix' in run.stderr and where in run.stderr, run.stderr[-400:]


@pytest.mark.parametrize('source', sorted(DISABLES))
def test_blanks_disable_nothing(project, monkeypatch, source):
    _where, _key, flags = DISABLES[source](project, monkeypatch, ['', ' B001 ', ''])
    assert 'B001' not in _considered(*flags) and 'B002' in _considered(*flags)


# --- a rule of the project's own that was not loaded ----------------------------------------------------------

_OWN_RULE = '''from reveal.rules.base import BaseRule, RulePrefix, Severity


class X900(BaseRule):
    code = 'X900'
    message = 'own rule'
    category = RulePrefix.B
    severity = Severity.HIGH
    file_patterns = ['.py']

    def check(self, file_path, structure, content):
        return [self.create_detection(file_path, 1)]
'''


def _own_rule(root, text=_OWN_RULE):
    folder = root / '.reveal' / 'rules' / 'custom'
    folder.mkdir(parents=True)
    (folder / 'X900.py').write_text(text, encoding='utf-8')


def _about_x900(run):
    return [entry for entry in json.loads(run.stdout)['meta']['warnings']
            if entry['type'] == 'config_warning' and 'X900' in entry['message']]


@pytest.mark.parametrize('source', sorted(SOURCES))
def test_an_untrusted_projects_own_code_is_a_warning(project, monkeypatch, source):
    _own_rule(project)
    where, key, flags = SOURCES[source](project, monkeypatch, ['X900', 'B001'])
    run = _run('check', 'a.py', *flags, '--format', 'json')
    assert run.returncode == (1 if source in SELECTS else 0), (run.returncode, run.stderr[-600:])
    (entry,) = _about_x900(run)
    assert entry['path'] == where and entry.get('key', '').endswith(key), entry


def test_a_trusted_projects_own_code_runs(project, monkeypatch):
    _own_rule(project)
    monkeypatch.setenv('REVEAL_TRUST_PROJECT_PLUGINS', str(project))
    _configure(project, {'rules': {'select': ['X900']}})
    run = _run('check', 'a.py', '--format', 'json')
    assert _about_x900(run) == [] and [d['rule_code'] for d in json.loads(run.stdout)['files'][0]['detections']] == ['X900']


def test_an_own_rule_that_does_not_load_is_not_blamed_on_the_config(project, monkeypatch):
    _own_rule(project, 'raise RuntimeError("broken")\n')
    monkeypatch.setenv('REVEAL_TRUST_PROJECT_PLUGINS', str(project))
    _configure(project, {'rules': {'disable': ['X900']}})
    run = _run('check', 'a.py', '--format', 'json')
    assert run.returncode == 3 and len(_about_x900(run)) == 1, (run.returncode, run.stderr[-600:])


def test_the_own_rules_of_a_project_checked_from_elsewhere(project, tmp_path, monkeypatch):
    """Rules are discovered from the current folder, so another project's are not loaded, trusted or not."""
    _own_rule(project)
    _configure(project, {'rules': {'disable': ['X900']}})
    monkeypatch.setenv('REVEAL_TRUST_PROJECT_PLUGINS', str(project))
    monkeypatch.chdir(tmp_path)
    run = _run('check', (project / 'a.py').as_posix(), '--format', 'json')
    assert run.returncode == 1 and len(_about_x900(run)) == 1, (run.returncode, run.stderr[-600:])


# --- a rule's own block ---------------------------------------------------------------------------------------

@pytest.mark.parametrize('build,key', [(lambda block: {'rules': block}, 'rules.ZZ99'),
                                       (lambda block: {'overrides': [{'files': '*.py', 'rules': block}]}, 'overrides.0.rules.ZZ99')],
                         ids=['rules', 'override'])
def test_settings_for_a_rule_that_does_not_exist_warn(project, build, key):
    _configure(project, build({'ZZ99': {'threshold': 3}, 'C901': {'threshold': 30}}))
    run = _run('check', 'a.py', '--format', 'json')
    assert run.returncode == 1
    (entry,) = [e for e in json.loads(run.stdout)['meta']['warnings'] if e['type'] == 'config_warning']
    assert (entry['code'], entry['key'], entry['path']) == (
        'config_schema_invalid', key, (project / '.reveal.yaml').as_posix())


# --- the other ways in, and controls --------------------------------------------------------------------------

def test_a_pooled_directory_check_refuses_it(project, monkeypatch):
    monkeypatch.setenv('REVEAL_MAX_WORKERS', '4')
    for number in range(40):
        (project / f'm{number}.py').write_text(BARE_EXCEPT, encoding='utf-8')
    _configure(project, {'rules': {'select': ['ZZZ']}})
    run = _run('check', '.')
    assert run.returncode == 2 and 'unknown rule code or prefix: ZZZ' in run.stderr, (run.returncode, run.stderr[-600:])


def test_the_library_raises_it(project):
    from reveal import api
    from reveal.errors import ConfigValidationError
    _configure(project, {'rules': {'select': ['ZZZ']}})
    with pytest.raises(ConfigValidationError, match='unknown rule code or prefix: ZZZ'):
        api.check(str(project / 'a.py'))


@pytest.mark.parametrize('argv', [('metrics', 'a.py'), ('metrics', '.')], ids=' '.join)
def test_metrics_which_counts_issues_refuses_it_too(project, monkeypatch, argv):
    """It runs the configured rules on each file, in a pool for a directory: a typo is no lost file there."""
    monkeypatch.setenv('REVEAL_MAX_WORKERS', '4')
    for number in range(40):
        (project / f'm{number}.py').write_text(BARE_EXCEPT, encoding='utf-8')
    _configure(project, {'rules': {'select': ['ZZZ']}})
    run = _run(*argv)
    assert run.returncode == 2 and 'unknown rule code or prefix: ZZZ' in run.stderr, (run.returncode, run.stderr[-600:])


@pytest.mark.parametrize('argv,code', [(('check', 'a.py', '--select', 'B001'), 1), (('ast', 'a.py'), 0), (('overview', '.'), 0)],
                         ids=['check --select', 'ast', 'overview'])
def test_an_answer_that_does_not_read_the_selection_is_unaffected(project, argv, code):
    _configure(project, {'rules': {'select': ['ZZZ']}, 'profiles': {'other': {'select': ['ZZZ']}}})
    assert _run(*argv).returncode == code


def test_a_profile_that_is_not_the_one_named_is_not_judged(project):
    _configure(project, {'profiles': {'mine': {'select': ['B001']}, 'other': {'select': ['ZZZ']}}})
    assert _run('check', 'a.py', '--profile', 'mine').returncode == 1


@pytest.mark.parametrize('name', sorted(BUILTIN_PROFILES))
def test_the_built_in_profiles_name_rules_that_exist(name):
    profile = BUILTIN_PROFILES[name]
    assert RuleRegistry.unknown_patterns(profile['select'] + profile['ignore']) == []
