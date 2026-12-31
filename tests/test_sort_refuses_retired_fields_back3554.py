"""BACK-3554: a field word ``--where`` refuses as retired is refused by ``--sort`` too, on every noun that has both.

``ast --sort=callee_of`` exited 0 with the rows unsorted while ``--where callee_of=f`` exited 2. The refusal in ``--sort`` is
each noun's own call of ``current_sort_field``, so the test takes the nouns from the registry: the next one that retires a
field is held to it.
"""

import json

import pytest

from conftest import _run_reveal_direct
from reveal import api
from reveal.adapters.registry import get_adapter_class, list_supported_schemes
from reveal.cli.retirements import RETIREMENTS

# Retired in --where only: the filter went to the calls noun, and the rows still hold the list, by which they sort.
STILL_A_ROW_KEY = {('ast', 'calls')}


def _retired():
    """``(noun, field, current field or None)`` for each retired field of a noun that sorts."""
    for noun in list_supported_schemes():
        controls = {spec.name: spec for spec in getattr(get_adapter_class(noun), 'PARAM_SPECS', None) or ()}
        where = controls.get('where')
        if where is not None and 'sort' in controls:
            words = dict(where.field_words)
            yield from ((noun, field, words.get(field)) for field in dict.fromkeys((*where.retired_fields, *words)))


CASES = sorted((noun, field, current or '') for noun, field, current in _retired() if (noun, field) not in STILL_A_ROW_KEY)


@pytest.fixture(autouse=True)
def project(tmp_path, monkeypatch):
    (tmp_path / 'a.py').write_text('def f():\n    return g()\n\n\ndef e():\n    return a(b())\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)


def test_the_nouns_that_retired_a_field_are_found():
    assert {('ast', 'callee_of', ''), ('ast', 'depth', 'nesting_depth')} <= set(CASES)
    assert 'metrics' in {noun for noun, _, _ in CASES}
    assert STILL_A_ROW_KEY <= {(noun, field) for noun, field, _ in _retired()}


@pytest.mark.expects_refusal
@pytest.mark.parametrize('sign', ['', '-'])
@pytest.mark.parametrize('noun, field, current', CASES)
def test_sort_refuses_it_and_says_what_to_use(noun, field, current, sign):
    advice = f'--sort={sign}{current}' if current else RETIREMENTS[f'param:{noun}.{field}'].replacement
    run = _run_reveal_direct(noun, '.', f'--sort={sign}{field}', '--format', 'json')
    assert run.returncode == 2, run.stdout[:300]
    assert f"'{field}' was removed" in run.stderr and advice in run.stderr
    assert advice in json.loads(run.stdout)['error']
    with pytest.raises(ValueError, match='was removed'):
        api.query(noun, '.', sort=f'{sign}{field}')


def test_control_a_key_the_rows_still_hold_sorts():
    run = _run_reveal_direct('ast', 'a.py', '--sort=calls', '--format', 'json')
    answer = json.loads(run.stdout)
    assert run.returncode == 0 and [row['name'] for row in answer['results']] == ['e', 'f']  # a, then g
    assert 'unknown_sort_field' not in [warning['type'] for warning in answer['meta']['warnings']]
