"""An env read with a computed key is not an environment variable of that name (BACK-2858).

``os.getenv(key)`` is still a read site, named by the key's source text (BACK-2285), but the answer listed it exactly
as it lists ``os.getenv("KEY")``: celery's ``os.environ.get(variable_name)`` read as a variable ``variable_name``.
"""
import json
import re

import pytest

from conftest import _run_reveal_direct as run

pytestmark = pytest.mark.component

SOURCE = '''import os


def f(key):
    os.environ.get(key)
    os.getenv(f"P_{key}")
    os.environ[key]
    os.getenv("LITERAL")
    os.environ["SUBSCRIPT"]
'''


@pytest.fixture
def module(tmp_path):
    path = tmp_path / 'm.py'
    path.write_text(SOURCE, encoding='utf-8')
    return path


def test_json_marks_computed_keys_and_only_them(module):
    answer = run('surface', str(module), '--kind', 'env', '--format', 'json')
    assert answer.returncode == 0, answer.stderr
    rows = {row['line']: row for row in json.loads(answer.stdout)['surfaces']['env']}
    assert [rows[line]['name'] for line in (5, 6, 7)] == ['key', "f'P_{key}'", 'key']  # sites and names unchanged
    assert [rows[line].get('computed_key', False) for line in (5, 6, 7, 8, 9)] == [True, True, True, False, False]


def test_text_says_the_name_is_not_a_variable_name(module):
    answer = run('surface', str(module), '--kind', 'env')
    assert answer.returncode == 0, answer.stderr
    lines = {match[1]: line for line in answer.stdout.splitlines() if (match := re.search(r'm\.py:(\d+)', line))}
    assert all('[computed key: variable name unknown]' in lines[number] for number in ('5', '6', '7'))
    assert all('computed' not in lines[number] for number in ('8', '9'))
