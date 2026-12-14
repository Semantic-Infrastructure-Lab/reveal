"""BACK-2942: ``patches --limit``/``--min`` rounded a non-integer through float and accepted it."""
import json

import pytest

from conftest import _run_reveal_direct


@pytest.fixture
def tests_tree(tmp_path):
    (tmp_path / 'test_a.py').write_text(
        "from unittest.mock import patch\n@patch('a.b')\ndef test_x(m):\n    pass\n", encoding='utf-8')
    return str(tmp_path)


@pytest.mark.parametrize('flag', ['--limit', '--min'])
@pytest.mark.parametrize('value', ['1.0000000000000000001', '9007199254740993.1', '3e0', '1.5', 'inf', 'nan', 'x'])
def test_a_value_that_is_not_a_whole_number_is_refused(tests_tree, flag, value):
    result = _run_reveal_direct('patches', tests_tree, f'{flag}={value}')
    assert result.returncode == 2, result.stdout


@pytest.mark.parametrize('value', ['1', '2.0', ' 3 '])
def test_whole_numbers_are_still_read(tests_tree, value):
    assert _run_reveal_direct('patches', tests_tree, f'--limit={value}').returncode == 0


def test_a_large_whole_number_is_not_rounded(tests_tree):
    result = _run_reveal_direct('patches', tests_tree, '--limit=9007199254740993.0', '--format', 'json')
    assert json.loads(result.stdout)['meta'] is not None
    assert '9007199254740992' not in result.stdout
