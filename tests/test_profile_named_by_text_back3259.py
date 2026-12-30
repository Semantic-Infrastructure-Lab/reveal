"""BACK-3259: a profile whose name YAML reads as something else than text is a config fault, exit 2 naming the file and key.

``profiles: {2024: {select: [B]}}`` ended ``check --profile ANY`` in a traceback, exit 1, which reads as findings.
"""
import json

import pytest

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


def _run(root, names, *argv):
    lines = ''.join(f'  {name}: {{select: [B]}}\n' for name in names)
    (root / '.reveal.yaml').write_text(f'root: true\nprofiles:\n{lines}', encoding='utf-8')
    reset_request_caches()
    return _run_reveal_direct(*argv)


@pytest.mark.parametrize('asked', ['2024', 'mine', 'nope', 'security'])
@pytest.mark.parametrize('names,key', [(['2024'], '2024'), (['mine', '2024'], '2024'), (['yes'], 'True'), (['2024-01-02'], '2024-01-02'),
                                       (['1.5', 'null', '2024-01-02'], '')],
                         ids=['a number', 'beside a text', 'a switch', 'a date', 'several kinds'])
def test_it_is_refused_naming_the_file_and_key(project, names, key, asked):
    run = _run(project, names, 'check', 'a.py', '--profile', asked)
    assert run.returncode == 2 and 'Traceback' not in run.stderr, (run.returncode, run.stderr[-300:])
    assert f"config {(project / '.reveal.yaml').as_posix()}: profiles.{key}" in run.stderr


def test_the_config_view_lists_it_and_keeps_the_others(project):
    run = _run(project, ['mine', '2024'], 'reveal://config', '--format', 'json')
    (entry,) = json.loads(run.stdout)['sources']['invalid_values']
    assert entry['key'] == 'profiles' and 'profiles.2024: ' in entry['message']


# --- controls -------------------------------------------------------------------------------------------------

def test_a_quoted_name_works(project):
    assert _run(project, ['"2024"'], 'check', 'a.py', '--profile', '2024').returncode == 1


def test_an_answer_that_reads_no_profile_is_unaffected(project):
    assert _run(project, ['2024'], 'check', 'a.py').returncode == 1
