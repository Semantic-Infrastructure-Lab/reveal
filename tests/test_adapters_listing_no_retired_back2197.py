"""BACK-2197, BACK-2939: --adapters, --discover and help://adapters list no retired scheme, and group the rest.

Every ``scheme:*`` row of RETIREMENTS is a removed scheme at the cut: it has no adapter, so no listing names it, there
is no "Retired adapters" group, and the hosting-ops family is still its own group. The refusal of each (exit 2 naming
the replacement) is tests/test_removed_help_topic_back2771.py's and tests/test_retirements_back2066.py's.
"""
import json

import pytest

from reveal.adapters.base import _ADAPTER_REGISTRY, list_public_schemes
from reveal.adapters.help import HelpAdapter
from reveal.cli.handlers.introspection import (
    OPS_SCHEMES, build_discover_payload, handle_adapters,
)
from reveal.cli.invocation import RETIREMENTS

RETIRED = {k.split(':', 1)[1]: v for k, v in RETIREMENTS.items() if k.startswith('scheme:')}
OPS_HEADING = 'Hosting and server operations'


def _text_listing(capsys, **kw):
    with pytest.raises(SystemExit):
        handle_adapters(**kw)
    return capsys.readouterr().out


def test_table_has_scheme_rows():
    """Positive control: the table this test reads names the removed nouns."""
    assert {'depends', 'deps', 'testability', 'stats', 'classify', 'trace', 'architecture'} <= set(RETIRED)
    assert all(row.removed for row in RETIRED.values())


def test_no_retired_scheme_is_registered():
    assert not set(RETIRED) & set(_ADAPTER_REGISTRY.keys() | set(list_public_schemes(include_internal=True)))


def test_text_listing_names_no_retired_scheme_and_has_no_retired_group(capsys):
    text = _text_listing(capsys)
    assert 'Retired' not in text and OPS_HEADING in text
    for scheme in RETIRED:
        assert f'  {scheme}://' not in text, scheme


def test_text_listing_groups_ops_family_apart(capsys):
    live, ops = _text_listing(capsys).split(OPS_HEADING)
    for scheme in OPS_SCHEMES:
        assert f'  {scheme}://' in ops, scheme
        assert f'  {scheme}://' not in live, scheme
    assert '  calls://' in live and '  calls://' not in ops


def test_ops_schemes_are_registered_and_not_retired():
    assert set(OPS_SCHEMES) <= set(_ADAPTER_REGISTRY)
    assert not set(OPS_SCHEMES) & set(RETIRED)


def test_discover_payload_lists_no_retired_scheme_and_marks_none():
    adapters = build_discover_payload()['adapters']
    assert not set(RETIRED) & set(adapters)
    for scheme, entry in adapters.items():
        assert 'retired' not in entry and 'replaced_by' not in entry, scheme


def test_json_listing_is_the_discover_payload(capsys):
    with pytest.raises(SystemExit):
        handle_adapters(fmt='json')
    assert json.loads(capsys.readouterr().out)['adapters'] == build_discover_payload()['adapters']


def test_help_adapters_groups_the_ops_family_and_lists_no_retired_scheme():
    data = HelpAdapter().get_element('adapters')
    assert not set(RETIRED) & set(data['adapters'])
    for scheme in OPS_SCHEMES:
        assert data['adapters'][scheme]['group'] == 'ops', scheme
    for scheme, info in data['adapters'].items():
        assert 'retired' not in info and 'replaced_by' not in info, scheme
        if scheme not in OPS_SCHEMES:
            assert info['group'] == 'code', scheme


def test_help_adapters_text_has_the_ops_group_and_no_retired_one(capsys):
    from reveal.rendering.adapters.help import _render_help_adapter_summary
    _render_help_adapter_summary(HelpAdapter().get_element('adapters'))
    out = capsys.readouterr().out
    assert OPS_HEADING in out and 'Retired' not in out
    for scheme in RETIRED:
        assert f'## {scheme}://' not in out, scheme
