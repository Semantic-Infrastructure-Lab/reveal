"""BACK-3510: ``qualified_name`` on an ``ast`` row is a name, ``Owner.name``, or it is absent.

Three functions named ``f`` had ``:1-2``, ``:4-5`` and ``:7-8`` there. That is an address, and ``line`` holds it already.
"""

import json
from pathlib import Path

import pytest
import yaml

from conftest import _run_reveal_direct
from reveal import api

CONFORMANCE_DIR = Path(__file__).parent / 'fixtures' / 'conformance'
LANGUAGES = sorted(yaml.safe_load((CONFORMANCE_DIR / 'expected.yaml').read_text(encoding='utf-8')))
SHADOWED = 'def f():\n    return 1\n\n\ndef f():\n    return 2\n\n\nclass Box:\n    def f(self):\n        return 3\n'


def _rows(name):
    result = _run_reveal_direct('ast', name, '--limit', '0', '--format', 'json')
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)['results']


@pytest.fixture
def shadowed(tmp_path, monkeypatch):
    (tmp_path / 's.py').write_text(SHADOWED, encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return 's.py'


def test_functions_that_share_a_name_have_no_address_for_one(shadowed):
    rows = [(row['line'], row.get('qualified_name')) for row in _rows(shadowed) if row['name'] == 'f']
    assert rows == [(1, None), (5, None), (10, 'Box.f')]


@pytest.mark.parametrize('language', LANGUAGES)
def test_only_a_member_has_one_in_every_language(monkeypatch, language):
    [sample] = (CONFORMANCE_DIR / language).glob('sample.*')
    monkeypatch.chdir(sample.parent)
    rows = _rows(sample.name)
    assert rows and all(('qualified_name' in row) is ('owner' in row) for row in rows)


def test_control_the_text_rows_and_the_line_address(shadowed):
    text = _run_reveal_direct('ast', shadowed).stdout
    assert ':   1  f [' in text and ':   5  f [' in text and ':  10  Box.f [' in text
    assert api.element(shadowed, ':5')['line_start'] == 5
