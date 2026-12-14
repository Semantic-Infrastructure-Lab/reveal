"""The calls URI answer carries no renderer key (BACK-2723); a fixed-format mode says --format did nothing
(BACK-2821)."""
import json

import pytest

from conftest import _run_reveal_direct as run

pytestmark = pytest.mark.component


def _source(tmp_path):
    (tmp_path / 'm.py').write_text('def t():\n    pass\n\ndef u():\n    t()\n', encoding='utf-8')
    return tmp_path.as_posix()


def test_the_calls_json_has_no_renderer_steering_key(tmp_path):
    result = run('calls', _source(tmp_path), '--callers', 't', '--format', 'json')
    assert result.returncode == 0, result.stderr
    assert '_query_format' not in json.loads(result.stdout)


def test_the_calls_dot_format_still_draws(tmp_path):
    result = run('calls', _source(tmp_path), '--callers', 't', '--format', 'dot')
    assert result.returncode == 0 and 'digraph' in result.stdout, result.stderr


@pytest.mark.until_cut
def test_the_calls_uri_json_has_no_renderer_steering_key(tmp_path):
    result = run(f'calls://{_source(tmp_path)}?callers=t&format=json')
    assert result.returncode == 0, result.stderr
    assert '_query_format' not in json.loads(result.stdout)


@pytest.mark.until_cut
def test_the_calls_uri_dot_format_still_draws(tmp_path):
    result = run(f'calls://{_source(tmp_path)}?callers=t&format=dot')
    assert result.returncode == 0 and 'digraph' in result.stdout, result.stderr


@pytest.mark.until_cut
@pytest.mark.parametrize('argv,mode', [
    (('--discover', '--format', 'text'), '--discover'),
    (('--help-all', '--format', 'json'), '--help-all'),
    (('--format=json', '--help-all'), '--help-all'),
])
def test_a_fixed_format_mode_names_the_dropped_format(argv, mode):
    result = run(*argv)
    assert result.returncode == 0, result.stderr
    assert f'Note: --format has no effect on {mode}' in result.stderr


@pytest.mark.until_cut
@pytest.mark.parametrize('argv', [('--discover',), ('--discover', '--format', 'json'), ('--help-all',),
                                  ('--help-all', '--format', 'text')])
def test_a_format_the_mode_prints_draws_no_note(argv):
    assert 'has no effect' not in run(*argv).stderr
