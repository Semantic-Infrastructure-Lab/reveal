"""BACK-3311: ``reveal://config`` and ``dev inspect-config`` answer on a ``test_layout`` or an ``architecture`` no command can use, and list it.

The readers of those two blocks judge them. The view called the first and failed with it, exit 2 and no view; it never asked the
second, so an ``architecture`` that makes ``check`` and ``imports --violations`` exit 2 was shown as if nothing were wrong.
"""
import json

import pytest

from reveal.utils.request_cache import reset_request_caches

from conftest import _run_reveal_direct

BAD = {
    'test_layout is no mapping': ('test_layout', 5),
    'test_layout has another key': ('test_layout', {'x': 1}),
    'test_layout leaves the project': ('test_layout', {'additional_paths': ['../x']}),
    'architecture is no mapping': ('architecture', 5),
    'architecture has an unknown key': ('architecture', {'layerz': []}),
    'layers is no list': ('architecture', {'layers': 5}),
    'a layer that enforces nothing': ('architecture', {'layers': [{'name': 'a', 'paths': ['x']}]}),
    'a layer with an unknown key': ('architecture', {'layers': [{'name': 'a', 'paths': ['x'], 'deny_imports': ['y'], 'zz': 1}]}),
}


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'xdg'))
    for name in ('REVEAL_NO_CONFIG', 'REVEAL_CONFIG'):
        monkeypatch.delenv(name, raising=False)
    root = tmp_path / 'proj'
    root.mkdir()
    (root / 'a.py').write_text('x = 1\n', encoding='utf-8')
    monkeypatch.chdir(root)
    yield root
    reset_request_caches()


def _run(*argv):
    reset_request_caches()
    run = _run_reveal_direct(*argv)
    assert 'Traceback' not in run.stderr, run.stderr[-900:]
    return run


def _write(root, monkeypatch, settings, kind='.reveal.yaml'):
    path = root / ('ci.yaml' if kind == 'REVEAL_CONFIG' else kind)
    path.write_text(json.dumps({'root': True, **settings}), encoding='utf-8')
    if kind == 'REVEAL_CONFIG':
        monkeypatch.setenv('REVEAL_CONFIG', str(path))
    return path.as_posix()


@pytest.mark.parametrize('kind', ['.reveal.yaml', 'REVEAL_CONFIG'])
@pytest.mark.parametrize('case', sorted(BAD))
def test_both_views_answer_and_list_it(project, monkeypatch, case, kind):
    key, value = BAD[case]
    path = _write(project, monkeypatch, {key: value, 'rules': {'disable': ['B001']}}, kind)
    refused = _run('imports', '.', '--violations')  # it reads both blocks
    assert refused.returncode == 2
    run = _run('reveal://config', '--format', 'json')
    assert run.returncode == 0, run.stderr[-300:]
    view = json.loads(run.stdout)
    (entry,) = view['sources']['invalid_values']
    assert (entry['source'], entry['key']) == (path, key)
    assert entry['message'].removeprefix(f'config {path}: ') in refused.stderr, (entry['message'], refused.stderr)
    assert path in entry['message']
    assert view['active_config']['rules'] == {'disable': ['B001']}
    for argv in (('reveal://config',), ('dev', 'inspect-config')):
        text = _run(*argv)
        assert text.returncode == 0 and entry['message'] in text.stdout and 'B001' in text.stdout, (argv, text.stdout, text.stderr[-300:])


def test_both_blocks_and_a_schema_failure_are_all_listed(project, monkeypatch):
    _write(project, monkeypatch, {'ignore': 5, 'test_layout': 5, 'architecture': 5})
    listed = json.loads(_run('reveal://config', '--format', 'json').stdout)['sources']['invalid_values']
    assert sorted(entry['key'] for entry in listed) == ['architecture', 'ignore', 'test_layout']


# --- controls -------------------------------------------------------------------------------------------------

def test_blocks_a_command_can_use_are_not_listed(project, monkeypatch):
    _write(project, monkeypatch, {'test_layout': {'additional_paths': ['checks']},
                                  'architecture': {'layers': [{'name': 'a', 'paths': ['x'], 'deny_imports': ['y']}]}})
    view = json.loads(_run('reveal://config', '--format', 'json').stdout)
    assert view['sources']['invalid_values'] == [] and view['test_layout']['effective']['additional_paths'] == ['checks']


def test_a_missing_reveal_config_file_still_fails_the_view(project, monkeypatch):
    monkeypatch.setenv('REVEAL_CONFIG', str(project / 'nope.yaml'))
    assert _run('reveal://config').returncode == 2
