"""``help://schemas/X`` lists no control a RETIREMENTS row retires (BACK-3018).

The schema printed ``top (integer) -- Legacy hotspot cap ... e.g. --view hotspots --top 25`` for metrics, and
``e.g. --top 20`` for surface: a reader who copied the example got exit 2 ("--top N was removed"). The one owner of a
schema's parameters is ``param_schema``; it leaves out the controls the refusal already leaves out of its supported list
(``retired_control_names``, BACK-2855).
"""
import json

import pytest

from conftest import _run_reveal_direct
from reveal.adapters.registry import get_adapter_class, list_supported_schemes
import reveal.cli.invocation as invocation  # noqa: F401 -- installs the retired-controls resolver, as the CLI does


def _declared(scheme):
    specs = getattr(get_adapter_class(scheme), 'PARAM_SPECS', None)
    return tuple(specs) if specs else None


SCHEMES = sorted(scheme for scheme in list_supported_schemes() if _declared(scheme))


@pytest.mark.parametrize('scheme', SCHEMES)
def test_a_schema_lists_no_retired_control(scheme):
    retired = invocation.retired_control_names(_declared(scheme))
    page = json.loads(_run_reveal_direct(f'help://schemas/{scheme}', '--format', 'json').stdout)
    listed = set(page.get('query_params') or {})
    assert listed.isdisjoint(retired), sorted(listed & retired)


def test_metrics_and_surface_schemas_teach_limit_not_top():
    for scheme in ('metrics', 'surface'):
        params = json.loads(_run_reveal_direct(f'help://schemas/{scheme}', '--format', 'json').stdout)['query_params']
        assert 'limit' in params and 'top' not in params, scheme
    assert 'hotspots' not in json.loads(
        _run_reveal_direct('help://schemas/metrics', '--format', 'json').stdout)['query_params']
