"""A JSON file nested deeper than reveal reads is the input's fault: ``analysis``, in reveal's words, on every view (BACK-3558)."""
import json

import pytest

from conftest import _run_reveal_direct
from reveal import api
from reveal.errors import InputParseError

# Far past any interpreter's limit: 3.12 and later stop the C scanner at their own depth, whatever the recursion limit.
DEPTH = 200_000


@pytest.fixture(scope='module')
def deep(tmp_path_factory):
    root = tmp_path_factory.mktemp('deep')
    (root / 'deep.json').write_text('[' * DEPTH + ']' * DEPTH, encoding='utf-8')
    (root / 'objects.json').write_text('{"a":' * DEPTH + '1' + '}' * DEPTH, encoding='utf-8')
    # The parser of 3.12 and later reads this one; a view that walks it does not.
    (root / 'view.json').write_text('[' * 3000 + ']' * 3000, encoding='utf-8')
    (root / 'broken.json').write_text('{"a": 1', encoding='utf-8')
    (root / 'nested.json').write_text('[' * 50 + ']' * 50, encoding='utf-8')
    return root


@pytest.mark.parametrize('name', ['deep.json', 'objects.json'])
@pytest.mark.parametrize('flags', [(), ('--view', 'schema'), ('--view', 'flatten'), ('--view', 'type'), ('--view', 'keys')])
def test_nesting_past_the_limit_is_the_inputs_fault(deep, name, flags):
    done = _run_reveal_direct('json', str(deep / name), *flags, '--format', 'json')
    payload = json.loads(done.stdout)
    assert done.returncode == 3
    assert [entry['code'] for entry in payload['meta']['errors']] == ['analysis']
    assert payload['error'].startswith(f'{name} is nested too deep to read')


@pytest.mark.parametrize('flags', [(), ('--view', 'flatten'), ('--view', 'type')])
def test_a_view_that_runs_out_of_depth_says_the_same(deep, flags):
    done = _run_reveal_direct('json', str(deep / 'view.json'), *flags, '--format', 'json')
    payload = json.loads(done.stdout)
    assert (done.returncode, [entry['code'] for entry in payload['meta']['errors']]) == (3, ['analysis'])
    assert payload['error'].startswith('view.json is nested too deep to read')


def test_the_python_api_raises_the_input_error(deep):
    with pytest.raises(InputParseError, match='nested too deep'):
        api.query('json', str(deep / 'deep.json'))


def test_the_siblings_do_not_move(deep):
    broken = _run_reveal_direct('json', str(deep / 'broken.json'), '--format', 'json')
    assert broken.returncode == 3 and 'is not valid JSON' in json.loads(broken.stdout)['error']
    assert _run_reveal_direct('json', str(deep / 'nested.json'), '--format', 'json').returncode == 0
