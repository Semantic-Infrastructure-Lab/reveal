"""Two shared note paths a legacy spelling must reach (BACK-2616; COMMAND_MODEL "Retirement notes", D5).

1. A retired *value* of a declared control typed as its flag (``--detail summary``) notes its ``value:<noun>.<name>=<v>``
   row on the subcommand route, as the URI spelling ``?detail=summary`` does on the URI route.
2. A legacy keyword given to ``api.query`` on a resource URI with no query string (``api.query("git://f", raw=True)``)
   notes its own row: no request note will be said for that request, so the per-key note it would cover is said itself.
"""
import pytest

from reveal.cli import invocation
from reveal.cli.invocation import Invocation, Retirement, invocation_scope, noted_retirements
from reveal.cli.routing.declared import _note_retired_flags
from reveal.utils.query_parser import CliBinding, LegacySpelling, ParamSpec

DETAIL = ParamSpec('detail', 'string', 'How much', None, str, choices=('normal', 'full'),
                   legacy=(LegacySpelling('detail', value='summary'),), cli=CliBinding(('--detail',)))


class Demo:
    PARAM_SPECS = (DETAIL,)


@pytest.fixture
def value_row(monkeypatch):
    monkeypatch.setitem(invocation.RETIREMENTS, 'value:demo.detail=summary',
                        Retirement('demo --detail summary', '--detail normal', stage='note'))


def flags_noted(*argv):
    with invocation_scope(Invocation.parse(['reveal', 'demo', '.', *argv]), retirements_to_stderr=False):
        _note_retired_flags('demo', Demo)
        return sorted(noted_retirements())


@pytest.mark.parametrize('argv', [('--detail', 'summary'), ('--detail=summary',)])
def test_a_retired_value_typed_as_its_flag_notes_its_value_row(value_row, argv):
    assert flags_noted(*argv) == ['value:demo.detail=summary']


def test_another_value_of_the_same_flag_notes_nothing(value_row):
    """Negative control: only the retired value has a row."""
    assert flags_noted('--detail', 'full') == []
    assert flags_noted('--detail', 'normal', 'summary') == []  # a later positional is not the flag's value
