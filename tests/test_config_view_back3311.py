"""BACK-3311: ``reveal://config`` answers for the configuration it is there to diagnose.

The configuration guide sends a reader whose config does not load to ``reveal reveal://config``, which lists the file
under "Could Not Load". It exited 3 with the load error and no view, and 2 for a value of the wrong type: every
dispatch read the config's ``ignore`` patterns for a walk, and this view walks nothing. ``reveal dev inspect-config``,
the same view, did the same.
"""

import json

import pytest

from reveal.config import _REQUIRED_KEYS, CONFIG_SCHEMA
from reveal.utils.request_cache import reset_request_caches

from conftest import _run_reveal_direct

VIEWS = {'reveal://config': ('reveal://config',), 'dev inspect-config': ('dev', 'inspect-config')}
UNPARSEABLE = 'root: true\nrules: [unclosed\n'
# A config no answer that reads the key can use -> what the view says about it. (`architecture` and `test_layout` are
# judged by their own readers, which the view calls or shows as written.)
UNUSABLE = {f'{key}: 5': (f'root: true\n{key}: 5\n', f'{key}: ') for key in sorted(_REQUIRED_KEYS - {'architecture', 'test_layout'})}
UNUSABLE['an unknown rule'] = ('root: true\nrules:\n  select: [ZZZ]\n', 'rules.select: unknown rule code or prefix: ZZZ')
UNUSABLE['an unknown rule in a profile'] = ('root: true\nprofiles:\n  mine:\n    ignore: [ZZZ]\n',
                                            'profiles.mine.ignore: unknown rule code or prefix: ZZZ')


@pytest.fixture
def project(tmp_path, monkeypatch):
    for name in ('REVEAL_CONFIG', 'REVEAL_NO_CONFIG', 'REVEAL_FORMAT', 'REVEAL_RULES_SELECT'):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'xdg'))
    root = tmp_path / 'proj'
    (root / 'config').mkdir(parents=True)  # a folder named like the view is not what the view is asked about
    (root / 'a.py').write_text('def ok():\n    return 1\n', encoding='utf-8')
    monkeypatch.chdir(root)
    reset_request_caches()
    yield root
    reset_request_caches()


def _run(root, text, *argv):
    (root / '.reveal.yaml').write_text(text, encoding='utf-8')
    reset_request_caches()
    return _run_reveal_direct(*argv)


def _sources(root, text):
    run = _run(root, text, 'reveal://config', '--format', 'json')
    assert run.returncode == 0, (run.returncode, run.stderr[-600:])
    return json.loads(run.stdout)['sources']


@pytest.mark.parametrize('view', sorted(VIEWS))
def test_a_file_that_does_not_load_is_listed(project, view):
    run = _run(project, UNPARSEABLE, *VIEWS[view])
    assert run.returncode == 0, (run.returncode, run.stderr[-600:])
    (line,) = [line for line in run.stdout.splitlines() if (project / '.reveal.yaml').as_posix() in line]
    assert 'ParserError' in line and 'could not load' in run.stdout.lower(), run.stdout


def test_a_file_that_does_not_load_is_in_the_json(project):
    (failure,) = _sources(project, UNPARSEABLE)['load_failures']
    assert failure['path'] == (project / '.reveal.yaml').as_posix() and 'ParserError' in failure['reason']


@pytest.mark.parametrize('view', sorted(VIEWS))
@pytest.mark.parametrize('case', sorted(UNUSABLE))
def test_a_value_no_answer_can_use_is_listed(project, view, case):
    text, said = UNUSABLE[case]
    run = _run(project, text, *VIEWS[view])
    assert run.returncode == 0, (run.returncode, run.stderr[-600:])
    assert f"config {(project / '.reveal.yaml').as_posix()}: {said}" in run.stdout, run.stdout


@pytest.mark.parametrize('case', sorted(UNUSABLE))
def test_a_value_no_answer_can_use_is_in_the_json(project, case):
    text, said = UNUSABLE[case]
    (invalid,) = _sources(project, text)['invalid_values']
    assert invalid['source'] == (project / '.reveal.yaml').as_posix() and said in invalid['message']
    assert invalid['key'] == said.partition('.')[0].partition(':')[0]


def test_an_unknown_rule_in_a_variable_is_listed(project, monkeypatch):
    monkeypatch.setenv('REVEAL_RULES_SELECT', 'ZZZ')
    (invalid,) = _sources(project, 'root: true\n')['invalid_values']
    assert (invalid['source'], invalid['key']) == ('REVEAL_RULES_SELECT', 'rules')


@pytest.mark.parametrize('text', ['root: true\n', 'root: true\nadapters: {mysql: {timeout: 3}}\n'], ids=['none set', 'one set'])
def test_the_merged_config_holds_settings_only(project, text):
    """``active_config.adapters`` named a setting that no longer exists (BACK-3514)."""
    run = _run(project, text, 'reveal://config', '--format', 'json')
    active = json.loads(run.stdout)['active_config']
    assert set(active) <= set(CONFIG_SCHEMA['properties']), sorted(active)
    assert active['root'] is True and {'rules', 'ignore', 'overrides', 'architecture'} <= set(active)


# --- controls -------------------------------------------------------------------------------------------------

@pytest.mark.parametrize('text,code', [(UNPARSEABLE, 3), ('root: true\nignore: 5\n', 2)], ids=['unparseable', 'wrong type'])
@pytest.mark.parametrize('argv', [('check', '.'), ('ast', '.')], ids=' '.join)
def test_an_answer_that_reads_the_setting_still_fails(project, text, code, argv):
    assert _run(project, text, *argv).returncode == code


def test_a_selected_file_that_does_not_exist_is_still_an_invalid_request(project, monkeypatch):
    monkeypatch.setenv('REVEAL_CONFIG', str(project / 'nope.yaml'))
    assert _run(project, 'root: true\n', 'reveal://config').returncode == 2


def test_an_ignored_path_is_still_left_out_of_a_walk(project):
    run = _run(project, 'root: true\nignore: ["a.py"]\n', 'ast', '.', '--format', 'json')
    assert run.returncode == 0 and 'a.py' not in run.stdout


@pytest.mark.parametrize('view', sorted(VIEWS))
def test_a_usable_config_lists_no_problem(project, view):
    run = _run(project, 'root: true\nrules:\n  select: [B]\n', *VIEWS[view])
    assert run.returncode == 0 and run.stderr == ''
    assert 'not load' not in run.stdout and 'Cannot Be Used' not in run.stdout and 'cannot be used' not in run.stdout
