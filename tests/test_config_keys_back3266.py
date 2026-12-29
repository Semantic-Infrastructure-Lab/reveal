"""BACK-3266: every key the config schema declares is read by something, and every other key says so.

Before, ``extends``, ``include``, ``imports``, ``output``, ``cache``, ``adapters`` and ``plugins`` were declared and read
by nothing: a well-typed value was accepted without a word, so a project whose ``.reveal.yaml`` said
``extends: base.yaml`` believed its base was applied. A misspelled key inside ``rules``, an override, an override's
``rules`` or ``health`` was silent too (``rules: {disabel: [B001]}`` disabled nothing), and the warning for a
misspelled top-level key had an empty ``key``.

The two halves are one rule: the schema is what is read. The first test holds it to that, and the second takes every
level of it, in every kind of config file.
"""

import json
import os

import pytest

from reveal.config import CONFIG_SCHEMA
from reveal.utils.request_cache import reset_request_caches

from conftest import _run_reveal_direct

BARE_EXCEPT = 'def f(a):\n    try:\n        return a\n    except:\n        return "' + 'x' * 100 + '"\n'
UNREAD = {'extends': 'base.yaml', 'include': ['*.py'], 'imports': {'a': 'b'}, 'output': {'format': 'json'},
          'cache': {'x': 1}, 'adapters': {'mysql': {'timeout': 3}}, 'plugins': {'mine': {'on': True}}}


@pytest.fixture
def project(tmp_path, monkeypatch):
    """``outer/pkg`` inside a larger git repository, with no other config and no variable set."""
    for name in list(os.environ):
        if name.startswith('REVEAL_') and name not in ('REVEAL_MAX_WORKERS', 'REVEAL_DISK_CACHE'):
            monkeypatch.delenv(name)
    monkeypatch.setenv('REVEAL_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'xdg'))
    (tmp_path / 'outer' / '.git').mkdir(parents=True)
    root = tmp_path / 'outer' / 'pkg'
    for rel, text in {'a.py': BARE_EXCEPT, 'low/m.py': 'import high\n', 'high/__init__.py': '',
                      'checks/c.py': 'import high\n'}.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding='utf-8')
    monkeypatch.chdir(root)
    reset_request_caches()
    yield root
    reset_request_caches()


# --- the config file kinds ------------------------------------------------------------------------------------

def _toml(value):
    if isinstance(value, dict):
        return '{' + ', '.join(f'{json.dumps(key)} = {_toml(item)}' for key, item in value.items()) + '}'
    if isinstance(value, list):
        return '[' + ', '.join(map(_toml, value)) + ']'
    return json.dumps(value)


def _write_yaml(path, settings):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(settings), encoding='utf-8')  # JSON is YAML
    return path


def _reveal_yaml(root, monkeypatch, settings):
    return _write_yaml(root / '.reveal.yaml', settings)


def _pyproject(root, monkeypatch, settings):
    path = root / 'pyproject.toml'
    path.write_text('[tool.reveal]\n' + ''.join(f'{key} = {_toml(value)}\n' for key, value in settings.items()),
                    encoding='utf-8')
    return path


def _selected(root, monkeypatch, settings):
    path = _write_yaml(root / 'ci.yaml', settings)
    monkeypatch.setenv('REVEAL_CONFIG', str(path))
    return path


def _user(root, monkeypatch, settings):
    return _write_yaml(root.parent.parent / 'xdg' / 'reveal' / 'config.yaml', settings)


KINDS = {'reveal_yaml': _reveal_yaml, 'pyproject': _pyproject, 'selected': _selected, 'user': _user}


@pytest.fixture(params=sorted(KINDS))
def kind(request):
    return request.param


def _config_warnings(*argv):
    reset_request_caches()
    run = _run_reveal_direct(*argv, '--format', 'json')
    assert run.returncode in (0, 1), (run.returncode, run.stdout[-600:], run.stderr[-600:])
    return [entry for entry in json.loads(run.stdout)['meta']['warnings'] if entry['type'] == 'config_warning']


# --- every declared key has a reader --------------------------------------------------------------------------

def _leaves(schema, where=''):
    """The settings a schema declares: ``rules.disable``, ``overrides[].files``, ``profiles.*.select``."""
    if isinstance(schema.get('items'), dict) and 'properties' in schema['items']:
        yield from _leaves(schema['items'], where + '[]')
        return
    children = dict(schema.get('properties', {}))
    if isinstance(schema.get('additionalProperties'), dict):
        children['*'] = schema['additionalProperties']
    if not children:
        yield where
    for name, child in children.items():
        yield from _leaves(child, f'{where}.{name}' if where else name)


def _layers(**changes):
    layer = {'name': 'low', 'paths': ['low'], 'deny_imports': ['high'], **changes}
    return {'architecture': {'layers': [layer]}}


def _override(rules, files='a.py'):
    return {'root': True, 'overrides': [{'files': files, 'rules': rules}]}


CHECK = ('check', 'a.py', '--format', 'grep')
PROFILE = CHECK + ('--profile', 'mine')
VIOLATIONS = ('imports', '.', '--violations')
# setting -> (command, two configs that differ in it alone); its reader makes the two answers differ.
OBSERVED = {
    'root': (CHECK, {**_override({'disable': ['B001']}), 'root': False}, _override({'disable': ['B001']})),
    'ignore': (('check', '.', '--format', 'grep'), {'ignore': []}, {'ignore': ['a.py']}),
    'rules.enabled': (CHECK, {'rules': {'enabled': True}}, {'rules': {'enabled': False}}),
    'rules.disable': (CHECK, {'rules': {'disable': []}}, {'rules': {'disable': ['B001']}}),
    'rules.select': (CHECK, {'rules': {'select': []}}, {'rules': {'select': ['E501']}}),
    # What each rule's block may hold is the rule's declaration: tests/test_rule_settings_back3259.py.
    'rules.*': (CHECK, {'rules': {'B001': {}}}, {'rules': {'B001': {'enabled': False}}}),
    'overrides[].files': (CHECK, _override({'disable': ['B001']}, 'b.py'), _override({'disable': ['B001']})),
    'overrides[].rules.enabled': (CHECK, _override({'enabled': True}), _override({'enabled': False})),
    'overrides[].rules.disable': (CHECK, _override({'disable': []}), _override({'disable': ['B001']})),
    'overrides[].rules.select': (CHECK, _override({'select': []}), _override({'select': ['E501']})),
    'overrides[].rules.*': (CHECK, _override({'B001': {}}), _override({'B001': {'enabled': False}})),
    'architecture.layers[].name': (VIOLATIONS, _layers(), _layers(name='base')),
    'architecture.layers[].paths': (VIOLATIONS, _layers(), _layers(paths=['checks'])),
    'architecture.layers[].allow_imports': (VIOLATIONS, _layers(deny_imports=[]),
                                            _layers(deny_imports=[], allow_imports=['checks'])),
    'architecture.layers[].deny_imports': (VIOLATIONS, _layers(), _layers(deny_imports=[])),
    'test_layout.additional_paths': (('overview', '.', '--format', 'json'), {'root': True},
                                     {'root': True, 'test_layout': {'additional_paths': ['checks']}}),
    'health.targets': (('health', '--all'), {'health': {'targets': ['sqlite://./one.db']}},
                       {'health': {'targets': ['sqlite://./two.db']}}),
    'display.breadcrumbs': (('a.py',), {'display': {'breadcrumbs': False}}, {'display': {'breadcrumbs': True}}),
    'profiles.*.select': (PROFILE, {'profiles': {'mine': {'select': ['B001']}}}, {'profiles': {'mine': {'select': ['E501']}}}),
    'profiles.*.ignore': (PROFILE, {'profiles': {'mine': {'select': ['B', 'E'], 'ignore': []}}},
                          {'profiles': {'mine': {'select': ['B', 'E'], 'ignore': ['B001']}}}),
}
# A label for the person who reads the file, like a comment; nothing it says can go unapplied.
LABELS = {'profiles.*.description'}
# Read from the user's own file only, before any answer; see the test of it below.
USER_ONLY = {'network.no_update_check'}


def test_every_declared_key_has_a_reader():
    assert set(_leaves(CONFIG_SCHEMA)) - LABELS - USER_ONLY == set(OBSERVED)


@pytest.mark.parametrize('setting', sorted(OBSERVED))
def test_the_reader_of_each_key_changes_the_answer(project, monkeypatch, setting):
    argv, one, other = OBSERVED[setting]
    answers = []
    for settings in (one, other):
        _reveal_yaml(project, monkeypatch, settings)
        reset_request_caches()
        run = _run_reveal_direct(*argv)
        assert 'Traceback' not in run.stderr, run.stderr
        answers.append((run.returncode, run.stdout))
    assert answers[0] != answers[1], answers[0]


@pytest.mark.parametrize('off', [False, True])
def test_the_update_check_setting_is_read_from_the_user_file(project, monkeypatch, off):
    asked = []

    def urlopen(request, timeout=None):
        asked.append(request.full_url)
        raise OSError('no network in a test')
    monkeypatch.setattr('urllib.request.urlopen', urlopen)
    monkeypatch.setattr('reveal.config.get_cache_path', lambda name: project.parent / name)
    monkeypatch.delenv('REVEAL_NO_UPDATE_CHECK')
    _user(project, monkeypatch, {'network': {'no_update_check': off}})
    _run_reveal_direct('a.py')
    assert (asked == []) is off


# --- every other key says so ----------------------------------------------------------------------------------

@pytest.mark.parametrize('key', sorted(UNREAD))
def test_a_key_nothing_reads_warns_with_its_name(project, monkeypatch, kind, key):
    path = KINDS[kind](project, monkeypatch, {key: UNREAD[key]})
    (entry,) = _config_warnings('ast', 'a.py')
    assert (entry['code'], entry['path'], entry['key']) == ('config_schema_invalid', path.as_posix(), key)
    assert f': {key}: ' in entry['message']


# where -> (the rest of the config, a misspelling, the key meant); one row per level of the schema.
LEVELS = {
    '': (lambda extra: extra, 'ignroe', 'ignore'),
    'rules': (lambda extra: {'rules': extra}, 'disabel', 'disable'),
    'overrides.0': (lambda extra: {'overrides': [{'files': 'x/**', **extra}]}, 'ruls', 'rules'),
    'overrides.0.rules': (lambda extra: {'overrides': [{'files': 'x/**', 'rules': extra}]}, 'selct', 'select'),
    'health': (lambda extra: {'health': extra}, 'target', 'targets'),
    'test_layout': (lambda extra: {'test_layout': {'additional_paths': [], **extra}}, 'additional_path', 'additional_paths'),
    'display': (lambda extra: {'display': extra}, 'breadcrumb', 'breadcrumbs'),
    'network': (lambda extra: {'network': extra}, 'no_update_chek', 'no_update_check'),
    'profiles.mine': (lambda extra: {'profiles': {'mine': extra}}, 'selct', 'select'),
}
# These answer an unknown key themselves, by failing the commands that read them (BACK-2258).
SELF_JUDGED = {'architecture', 'architecture.layers.0'}


def _levels(schema, where=''):
    """Every mapping with named settings in the schema, spelled as a warning's ``key`` spells it."""
    if 'properties' in schema:
        yield where
    for name, child in schema.get('properties', {}).items():
        yield from _levels(child, f'{where}.{name}' if where else name)
    if isinstance(schema.get('items'), dict):
        yield from _levels(schema['items'], where + '.0')
    if isinstance(schema.get('additionalProperties'), dict):
        yield from _levels(schema['additionalProperties'], where + '.mine')


def test_every_level_of_the_schema_is_tried():
    assert set(_levels(CONFIG_SCHEMA)) - SELF_JUDGED == set(LEVELS)


@pytest.mark.parametrize('level', sorted(LEVELS))
def test_a_misspelled_key_warns_with_its_name_and_the_one_meant(project, monkeypatch, kind, level):
    if level == 'network' and kind != 'user':
        pytest.skip('the whole block is unread there: the next test')
    build, misspelled, meant = LEVELS[level]
    path = KINDS[kind](project, monkeypatch, build({misspelled: ['x']}))
    (entry,) = _config_warnings('ast', 'a.py')
    key = f'{level}.{misspelled}' if level else misspelled
    assert (entry['code'], entry['path'], entry['key']) == ('config_schema_invalid', path.as_posix(), key)
    assert f"did you mean '{meant}'?" in entry['message']


def test_network_settings_outside_the_user_file_warn(project, monkeypatch, kind):
    path = KINDS[kind](project, monkeypatch, {'network': {'no_update_check': True}})
    found = [(entry['path'], entry['key']) for entry in _config_warnings('ast', 'a.py')]
    assert found == ([] if kind == 'user' else [(path.as_posix(), 'network')])


def test_several_unknown_keys_are_one_warning_each(project, monkeypatch, kind):
    KINDS[kind](project, monkeypatch, {'bogus': 1, 'other': 2, 'rules': {'zz': 1, 'disabel': []}})
    assert sorted(entry['key'] for entry in _config_warnings('ast', 'a.py')) == ['bogus', 'other', 'rules.disabel', 'rules.zz']


def test_a_name_that_is_no_text_warns_too(project):
    """YAML allows a number as a name; it is one more unknown key, not a crash."""
    (project / '.reveal.yaml').write_text('404: x\nrules:\n  404: x\n', encoding='utf-8')
    assert sorted(entry['key'] for entry in _config_warnings('ast', 'a.py')) == ['404', 'rules.404']


def test_a_wrong_type_inside_an_overrides_rules_is_an_invalid_request(project, monkeypatch, kind):
    """An override's ``rules`` holds what ``rules`` holds, so ``select: 5`` there fails check as it does there."""
    KINDS[kind](project, monkeypatch, _override({'select': 5}))
    reset_request_caches()
    run = _run_reveal_direct('check', 'a.py')
    assert run.returncode == 2 and 'overrides.0.rules.select' in run.stderr, (run.returncode, run.stderr[-600:])


# --- controls: what already answered --------------------------------------------------------------------------

def test_a_rules_own_block_already_warned(project, monkeypatch, kind):
    KINDS[kind](project, monkeypatch, {'rules': {'C901': {'threshhold': 3}}})
    (entry,) = _config_warnings('check', 'a.py')
    assert (entry['code'], entry['rule'], entry['key']) == ('config_key_unknown', 'C901', 'threshhold')


def test_a_config_that_uses_every_declared_key_says_nothing(project, monkeypatch, kind):
    everything = {
        'root': True, 'ignore': ['x.py'],
        'rules': {'enabled': True, 'disable': ['C901'], 'select': ['B', 'E'], 'E501': {'max_length': 90}},
        'overrides': [{'files': 'x/**', 'rules': {'enabled': True, 'disable': ['B001'], 'select': ['C'],
                                                  'C901': {'threshold': 3}}}],
        'architecture': {'layers': [{'name': 'low', 'paths': ['low'], 'allow_imports': [], 'deny_imports': ['high']}]},
        'health': {'targets': []}, 'display': {'breadcrumbs': False},
        'profiles': {'mine': {'description': 'd', 'select': ['B'], 'ignore': ['E501']}},
    }
    if kind == 'user':
        everything['network'] = {'no_update_check': True}
    KINDS[kind](project, monkeypatch, everything)
    assert _config_warnings('ast', 'a.py') == []
    assert _config_warnings('check', 'a.py') == []
