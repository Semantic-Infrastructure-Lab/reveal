"""``surface`` text prints 100 entries of a category and says how many more, as the other row lists do (BACK-3074: it
printed every entry, 1.1 MB on Discourse)."""
import json

import pytest

from conftest import _run_reveal_direct

pytestmark = pytest.mark.component


@pytest.fixture
def many(tmp_path, monkeypatch):
    (tmp_path / 'app.py').write_text('import os\n' + ''.join(f'os.getenv("KEY_{i}")\n' for i in range(130)),
                                     encoding='utf-8')
    monkeypatch.chdir(tmp_path)


def _keys(*options):
    run = _run_reveal_direct('surface', '.', *options)
    assert run.returncode == 0, run.stderr
    return run.stdout.count('KEY_'), run.stdout + run.stderr


def test_the_text_stops_at_100_and_says_how_to_see_more(many):
    shown, output = _keys()
    assert shown == 100
    assert 'showing 100 of 130' in output and '--limit' in output


@pytest.mark.parametrize('options,expected', [(('--limit', '0'), 130), (('--all',), 130), (('--limit', '120'), 120)])
def test_a_request_that_names_a_cap_gets_it(many, options, expected):
    assert _keys(*options)[0] == expected


def test_json_keeps_every_entry(many):
    run = _run_reveal_direct('surface', '.', '--format', 'json')
    assert len(json.loads(run.stdout)['surfaces']['env']) == 130
