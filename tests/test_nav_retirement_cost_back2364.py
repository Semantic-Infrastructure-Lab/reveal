"""Retirement lookup is an exact key lookup: it builds no parser (BACK-2705; it once built one to resolve a prefix)."""

import pytest

from reveal.cli import parser
from reveal.cli.invocation import retired_flag_key

pytestmark = pytest.mark.component


def _count_builds(monkeypatch):
    builds = []
    original = parser.create_argument_parser

    def counted(*args, **kwargs):
        builds.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(parser, 'create_argument_parser', counted)
    return builds


@pytest.mark.parametrize('option,expected', [
    ('--view', None), ('--format', None), ('--depth', None), ('--returns', 'flag:--returns'),
    ('--exits', 'flag:--exits'),
    ('--flow', 'flag:--flow'),  # its own row (BACK-2627), never a prefix match of the retired --flowto
    ('--flowt', None),   # nor is a prefix of a retired flag: it is an unknown option to the parser
])
def test_retired_flag_lookup_is_exact_and_builds_no_parser(monkeypatch, option, expected):
    observed = _count_builds(monkeypatch)
    assert retired_flag_key(option) == expected
    assert not observed
