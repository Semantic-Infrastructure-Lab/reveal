"""BACK-3100: an element read from a recovered parse says so, as the outline does."""
import json

import pytest

from conftest import _run_reveal_direct
from reveal import api

BROKEN = 'def ok():\n    return 1\n\ndef broken():\n    x = (1,\n    return x\n'
CLEAN = 'def ok():\n    return 1\n'


@pytest.fixture
def broken(tmp_path):
    path = tmp_path / 'broken.py'
    path.write_text(BROKEN, encoding='utf-8')
    return path


def _types(document) -> list:
    return [warning['type'] for warning in document['meta'].get('warnings', [])]


@pytest.mark.parametrize('name, kwargs', [('broken', {}), ('ok', {}), (':2', {}),
                                          ('ok', {'view': 'exits'})])
def test_the_document_says_the_parse_was_recovered(broken, name, kwargs):
    document = api.element(str(broken), name, **kwargs)

    assert document['meta']['parse_recovered'] is True
    assert _types(document) == ['parse_recovered']


def test_a_clean_file_says_nothing(tmp_path):
    path = tmp_path / 'clean.py'
    path.write_text(CLEAN, encoding='utf-8')

    document = api.element(str(path), 'ok')

    assert 'parse_recovered' not in document['meta'] and _types(document) == []


@pytest.mark.parametrize('extra', [[], ['--view', 'exits'], ['--format', 'json']])
def test_the_command_warns_and_still_answers(broken, extra):
    result = _run_reveal_direct(str(broken), 'broken', *extra)

    assert result.returncode == 0
    if '--format' in extra:
        assert json.loads(result.stdout)['meta']['parse_recovered'] is True
    else:
        assert 'Parse recovered' in result.stderr and 'Parse recovered' not in result.stdout
