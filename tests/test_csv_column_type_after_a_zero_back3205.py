"""A column of a .csv is typed by every value read, the ones after a 0 too (BACK-3205): the check for a number stopped at the first
0, so ``word, 0, apple`` was a column of integers when the text came after it."""

import json

import pytest

from conftest import _run_reveal_in


@pytest.mark.parametrize('values, word', [
    (['0', 'apple'], 'string'),
    (['3', '0', 'apple'], 'string'),
    (['0', '1.5'], 'number'),
    (['0.0', 'apple'], 'string'),
    (['0', 'no'], 'boolean'),
    # The controls.
    (['apple', '0'], 'string'),
    (['1', 'apple'], 'string'),
    (['0', '0'], 'integer'),
    (['0', '1'], 'integer'),
    (['0', '-7'], 'integer'),
    (['0.0', '2'], 'number'),
])
def test_a_column_is_typed_by_the_values_after_a_zero_too(tmp_path, values, word):
    (tmp_path / 't.csv').write_text('id,v\n' + ''.join(f'{n},{value}\n' for n, value in enumerate(values, 1)), encoding='utf-8')
    schema = json.loads(_run_reveal_in(tmp_path, 't.csv', '--format', 'json').stdout)['structure']['schema']
    assert {column['name']: column['type'] for column in schema} == {'id': 'integer', 'v': word}
