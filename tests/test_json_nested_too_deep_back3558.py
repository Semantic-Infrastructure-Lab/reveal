"""A JSON file nested deeper than reveal reads is the input's fault: ``analysis``, in reveal's words, on every view (BACK-3558)."""
import io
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
    # The parser reads these and no view walks an object's values to say its type: writing the answer ran out (BACK-3573).
    for name, depth in (('past.json', 990), ('first.json', 901), ('further.json', 2000), ('last.json', 800)):
        (root / name).write_text('{"a":' * depth + '1' + '}' * depth, encoding='utf-8')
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


def test_reveals_own_limit_is_named_and_is_not_called_pythons(deep, monkeypatch):
    """Python reads and writes 901 levels, which were refused as past its depth limit. A lower limit here, far from Python's."""
    monkeypatch.setattr('reveal.adapters.json.parsing._WRITABLE_DEPTH', 40)
    answer = json.loads(_run_reveal_direct('json', str(deep / 'nested.json'), '--format', 'json').stdout)
    assert answer['error'] == 'nested.json is nested too deep to read: it is nested more than 40 deep.'


@pytest.mark.parametrize('name', ['first.json', 'past.json', 'further.json'])
def test_an_answer_too_deep_to_write_says_the_same(deep, name):
    """It was exit 3 with nothing on stdout: ``Requested output failed: maximum recursion depth exceeded``."""
    done = _run_reveal_direct('json', str(deep / name), '--format', 'json')
    assert done.stdout, done.stderr
    payload = json.loads(done.stdout)
    assert (done.returncode, [entry['code'] for entry in payload['meta']['errors']]) == (3, ['analysis'])
    assert payload['error'].startswith(f'{name} is nested too deep to read')
    text = _run_reveal_direct('json', str(deep / name))
    assert (text.returncode, text.stdout) == (3, '') and f'{name} is nested too deep to read' in text.stderr
    with pytest.raises(InputParseError, match='nested too deep'):
        api.query('json', str(deep / name))


def test_one_such_line_of_a_batch_says_why_and_the_others_answer(deep, monkeypatch):
    monkeypatch.chdir(deep)
    monkeypatch.setattr('sys.stdin', io.StringIO('json://nested.json\njson://past.json\njson://last.json/a\n'))
    done = _run_reveal_direct('--stdin', '--format', 'json')
    batch = json.loads(done.stdout)
    assert [(row['request'], row['exit_code']) for row in batch['results']] == [
        ('json://nested.json', 0), ('json://past.json', 3), ('json://last.json/a', 0)]
    assert batch['results'][1]['data']['error'].startswith('past.json is nested too deep to read')


def test_what_is_not_too_deep_is_answered(deep):
    """Control: a deep value with room left for the test runner's own stack, a part of a deeper file, and the views that do not write the value."""
    assert _run_reveal_direct('json', str(deep / 'last.json'), '--format', 'json').returncode == 0
    part = _run_reveal_direct('json', f"{deep / 'first.json'}{'/a' * 890}", '--format', 'json')
    assert part.returncode == 0 and json.loads(part.stdout)['value_type'] == 'object'
    for view in ('schema', 'type', 'keys'):
        assert _run_reveal_direct('json', str(deep / 'first.json'), '--view', view, '--format', 'json').returncode == 0


def test_the_python_api_raises_the_input_error(deep):
    with pytest.raises(InputParseError, match='nested too deep'):
        api.query('json', str(deep / 'deep.json'))


def test_the_siblings_do_not_move(deep):
    broken = _run_reveal_direct('json', str(deep / 'broken.json'), '--format', 'json')
    assert broken.returncode == 3 and 'is not valid JSON' in json.loads(broken.stdout)['error']
    assert _run_reveal_direct('json', str(deep / 'nested.json'), '--format', 'json').returncode == 0
