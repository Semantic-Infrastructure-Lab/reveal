"""The callers answer is typed ``calls_callers``, beside ``calls_callees`` (BACK-3390, row L10).

It was ``calls_query``, the one calls type that did not say which question it answers.
"""
import json

import pytest

import reveal.api
from conftest import _run_reveal_direct as run

pytestmark = pytest.mark.component


@pytest.fixture
def root(tmp_path):
    (tmp_path / 'm.py').write_text('def main():\n    helper()\n\n\ndef helper():\n    return 1\n', encoding='utf-8')
    return tmp_path.as_posix()


@pytest.mark.parametrize('flags, code, expected', [
    (['--callers', 'helper'], 0, 'calls_callers'),
    (['--callers', 'helper', '--depth', '2'], 0, 'calls_callers'),
    (['--callers', 'main'], 0, 'calls_callers'),       # no caller
    (['--callers', 'nowhere'], 2, 'calls_callers'),    # names nothing
    ([], 2, 'calls_callers'),                          # no mode: the document is typed by the noun's own type
    # The controls: the other answers keep their types.
    (['--callees', 'main'], 0, 'calls_callees'),
    (['--callees', 'main', '--depth', '2'], 0, 'calls_callees'),
    (['--sort=-callers'], 0, 'calls_ranking'),
], ids=lambda value: ' '.join(value) or 'no mode' if isinstance(value, list) else None)
def test_the_type_says_which_question_was_answered(root, flags, code, expected):
    result = run('calls', root, *flags, '--format', 'json')
    assert (result.returncode, json.loads(result.stdout)['type']) == (code, expected)


def test_the_python_api_gives_the_same_type(root):
    assert reveal.api.query('calls', root, callers='helper')['type'] == 'calls_callers'


def test_the_published_schema_names_it_and_no_answer_is_called_a_query():
    text = run('help://schemas/calls', '--format', 'json').stdout
    assert '"calls_callers"' in text and 'calls_query' not in text
