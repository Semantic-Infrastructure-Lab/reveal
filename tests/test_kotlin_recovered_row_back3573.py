"""A Kotlin function found in a parse error has no measures: nothing measured it."""
import json

import pytest

from conftest import _run_reveal_direct

pytestmark = pytest.mark.cli


@pytest.mark.parametrize('request_', [('damaged.kt',), ('ast', 'damaged.kt', '--kind', 'function')], ids=['outline', 'ast'])
def test_a_recovered_function_has_no_measure_it_was_not_given(tmp_path, monkeypatch, request_):
    """Its row wrote ``nesting_depth: 0`` and ``complexity: 0`` by hand, a false zero beside measured ones (BACK-3573)."""
    (tmp_path / 'damaged.kt').write_text('fun healthy(a: Int): Int { if (a > 1) { return 1 }; return 2 }\n\nfun damaged(\n',
                                         encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    answer = json.loads(_run_reveal_direct(*request_, '--format', 'json').stdout)
    rows = {row['name']: row for row in answer.get('results') or answer['structure']['functions']}
    assert (rows['healthy']['nesting_depth'], rows['healthy']['complexity']) == (1, 2)  # what was measured stays
    assert 'nesting_depth' not in rows['damaged']
    if request_[0] != 'ast':  # ast gives every function its keyword estimate
        assert 'complexity' not in rows['damaged']
