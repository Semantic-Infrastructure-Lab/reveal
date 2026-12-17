"""``help://schemas/X`` labels a control a RETIREMENTS row retires as removed, with no example (BACK-3018).

The schema printed ``top (integer) -- Legacy hotspot cap ... e.g. --view hotspots --top 25`` for metrics, and
``e.g. --top 20`` for surface: a reader who copied the example got exit 2 ("--top N was removed"). The one owner of a
schema's parameters is ``param_schema``: a retired control stays listed (an old guide names it) as ``Removed: use
<replacement>``, with no example.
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
def test_a_retired_control_is_listed_as_removed_with_no_example(scheme):
    retired = invocation.retired_control_rows(_declared(scheme))
    params = json.loads(_run_reveal_direct(f'help://schemas/{scheme}', '--format', 'json').stdout).get('query_params') or {}
    for name, row in retired.items():
        if name not in params:
            continue  # a flag-only modifier is no query parameter
        assert params[name]['description'] == f'Removed: use {row.replacement}', (scheme, name, params[name])
        assert 'examples' not in params[name], (scheme, name)


def test_metrics_and_surface_schemas_teach_limit_and_remove_top():
    for scheme in ('metrics', 'surface'):
        params = json.loads(_run_reveal_direct(f'help://schemas/{scheme}', '--format', 'json').stdout)['query_params']
        assert 'limit' in params and params['top']['description'].startswith('Removed: use'), scheme
        assert 'examples' not in params['top'], scheme
    metrics = json.loads(_run_reveal_direct('help://schemas/metrics', '--format', 'json').stdout)['query_params']
    assert metrics['hotspots']['description'].startswith('Removed: use --view hotspots'), metrics['hotspots']


def test_the_text_schema_prints_no_example_for_a_removed_control():
    text = _run_reveal_direct('help://schemas/surface').stdout
    assert '--top 20' not in text, text
