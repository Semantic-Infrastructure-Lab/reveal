"""Outcome table: completed, failed, partial, unavailable and malformed answers."""
import json
import pytest
from reveal.cli.commands.health import _uri_health_result

pytestmark = pytest.mark.component


@pytest.mark.parametrize('data,code,expected', [
    ({}, 0, 'ok'),
    ({'error': 'cannot answer'}, 1, 'failed'),
    ({'applicable': False}, 0, 'not_applicable'),
    ({'meta': {'warnings': [{'type': 'parse_recovered'}]}}, 0, 'partial'),
    ({'meta': {'errors': ['broken']}}, 0, 'partial'),
    ({}, -9, 'failed'),
    ({}, 2, 'failed'),
    ([], 0, 'failed'),
])
def test_uri_outcome_table(data, code, expected):
    result = _uri_health_result('stats', code, json.dumps(data))
    assert result.outcome == expected
    assert (result.exit_code == 0) == (expected == 'ok')
