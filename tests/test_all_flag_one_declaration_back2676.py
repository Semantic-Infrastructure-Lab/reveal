"""BACK-2676: a declared noun's --all has one home, the cap's own ParamSpec (``cli_flags``). CLI_QUERY_FLAGS derives
its ``all`` fragment from PARAM_SPECS (``param_cli_flags``) instead of a hand-typed copy beside the declaration, so the
two cannot drift (one home per fact; ast and git were the pattern)."""

import pytest

from reveal.adapters.base import get_adapter_class
from reveal.adapters.registry import BUILTIN_SCHEMES
from reveal.utils.query_parser import param_cli_flags


def _declared_nouns():
    for scheme in BUILTIN_SCHEMES:
        adapter = get_adapter_class(scheme)
        if adapter is not None and getattr(adapter, 'PARAM_SPECS', None) is not None:
            yield scheme, adapter


def test_every_declared_all_fragment_comes_from_a_param_spec():
    hand_typed = {scheme: adapter.CLI_QUERY_FLAGS['all'] for scheme, adapter in _declared_nouns()
                  if 'all' in (getattr(adapter, 'CLI_QUERY_FLAGS', None) or {})
                  and 'all' not in param_cli_flags(adapter.PARAM_SPECS)}
    assert hand_typed == {}, f'--all typed in CLI_QUERY_FLAGS, not declared on a ParamSpec: {hand_typed}'


@pytest.mark.parametrize('scheme, fragment', [
    ('ast', 'limit=1000000'), ('git', 'limit=1000000'), ('calls', 'limit=1000000'), ('surface', 'limit=1000000'),
    ('patches', 'limit=1000000'), ('xlsx', 'limit=1000000'), ('metrics', 'limit=1000000'), ('help', 'limit=0'),
    ('overview', 'all=true'),
])
def test_the_derived_fragment_is_the_one_the_flag_always_bound(scheme, fragment):
    """The move is not a behavior change: each noun's --all still reaches the same fragment."""
    assert get_adapter_class(scheme).CLI_QUERY_FLAGS['all'] == fragment
