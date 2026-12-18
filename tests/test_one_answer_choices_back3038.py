"""The one-answer refusal names only choices that answer, each by its flag (BACK-3038).

``reveal calls P --callers a --callees b`` said "give one of callers, callees, root, sort, modules": ``root`` and
``modules`` exit 2 since the cut, and none of the names was spelled as the flag a reader types.
"""
import pytest

import reveal.cli.invocation  # noqa: F401 -- installs the RETIREMENTS resolver the choices consult
from conftest import _run_reveal_direct
from reveal.adapters.registry import get_adapter_class, list_supported_schemes
from reveal.cli.invocation import RETIREMENTS
from reveal.utils.query_binding import answer_choices

pytestmark = pytest.mark.expects_refusal  # the in-process guard: these requests are refused on purpose


def _declared():
    for scheme in list_supported_schemes():
        specs = tuple(getattr(get_adapter_class(scheme), 'PARAM_SPECS', None) or ())
        if specs:
            yield scheme, specs


def test_calls_names_its_live_modes_by_flag():
    result = _run_reveal_direct('calls', '.', '--callers', 'a', '--callees', 'b')
    assert result.returncode == 2
    assert result.stderr.rstrip().endswith('give one of --callers, --callees, --sort'), result.stderr


@pytest.mark.parametrize('scheme,specs', list(_declared()), ids=lambda value: value if isinstance(value, str) else '')
def test_no_noun_offers_a_retired_or_unspelled_choice(scheme, specs):
    for flag in answer_choices(specs):
        assert flag.startswith('--'), (scheme, flag)
        row = RETIREMENTS.get(f'param:{scheme}.{flag[2:].replace("-", "_")}') or \
            RETIREMENTS.get(f'param:{scheme}.{flag[2:]}')
        assert row is None or row.stage not in ('note', 'error'), (scheme, flag, row)


def test_the_negative_control_a_retired_operation_is_left_out():
    calls = dict(_declared())['calls']
    assert {'root', 'modules'} <= {spec.name for spec in calls if spec.role == 'operation'}  # still declared
    assert not {'--root', '--modules'} & set(answer_choices(calls))
