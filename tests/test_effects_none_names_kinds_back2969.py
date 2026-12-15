"""BACK-2969 part 1 (Scott 2026-12-15): an effects answer with no classified effect names the kinds it checked and
counts the calls it did not classify, in text and JSON, so a function that starts a process never reads as one with no
side effects. Part 2 (a process kind from surface's subprocess table) is after 1.0."""
import json

import pytest

from conftest import _run_reveal_direct as run
from reveal.adapters.ast.nav_effects import effect_kinds

PY_KINDS = 'cache, db, env, file, hard_stop, http, log, sleep'


@pytest.fixture
def source(tmp_path):
    path = tmp_path / 'p.py'
    path.write_text('import subprocess, logging\n\n'
                    'def launch(cmd):\n    return subprocess.run(cmd)\n\n'
                    'def pure(x):\n    return x + 1\n\n'
                    'def logs(m):\n    logging.info(m)\n', encoding='utf-8')
    return str(path)


@pytest.mark.parametrize('view,prefix', [('boundary', 'EFFECTS:\n  '), ('effects', 'Side effects: ')])
def test_a_process_start_is_not_reported_as_no_effects(source, view, prefix):
    text = run(source, 'launch', '--view', view).stdout
    assert f'{prefix}none of the classified kinds ({PY_KINDS}) in ' in text, text
    assert text.rstrip().endswith('; 1 other call not classified'), text
    meta = json.loads(run(source, 'launch', '--view', view, '--format', 'json').stdout)['meta']
    assert meta['effect_kinds'] == PY_KINDS.split(', ') and meta['unclassified_calls'] == 1


@pytest.mark.parametrize('view', ['boundary', 'effects'])
def test_a_function_with_no_call_counts_none(source, view):
    text = run(source, 'pure', '--view', view).stdout
    assert 'none of the classified kinds' in text and 'not classified' not in text, text
    assert json.loads(run(source, 'pure', '--view', view, '--format', 'json').stdout)['meta']['unclassified_calls'] == 0


@pytest.mark.parametrize('view', ['boundary', 'effects'])
def test_a_classified_effect_still_lists_and_json_keeps_the_kinds(source, view):
    """Control: a classified effect is listed as before, and JSON says what was checked on every answer."""
    text = run(source, 'logs', '--view', view).stdout
    assert 'logging.info' in text and 'none of the classified kinds' not in text
    assert json.loads(run(source, 'logs', '--view', view, '--format', 'json').stdout)['meta']['effect_kinds']


def test_the_transitive_walk_names_the_kinds(source):
    text = run(source, 'launch', '--view', 'effects', '--transitive').stdout
    assert f'none of the classified kinds ({PY_KINDS}) in launch or its callees' in text, text
    meta = json.loads(run(source, 'launch', '--view', 'effects', '--transitive', '--format', 'json').stdout)['meta']
    assert meta['effect_kinds'] == PY_KINDS.split(', ') and 'unclassified_calls' not in meta


def test_the_kinds_follow_the_language():
    assert 'cache' not in effect_kinds('elixir') and 'session' in effect_kinds('php')
    assert 'process' not in effect_kinds('python')  # part 2, after 1.0: this assert moves then
