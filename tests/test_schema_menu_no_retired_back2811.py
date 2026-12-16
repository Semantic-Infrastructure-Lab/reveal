"""BACK-2811, BACK-2939: help://schemas and help://schemas/index list no removed scheme.

The bare menu listed the eight retired schemes (architecture, classify, depends, deps, hotspots, stats, testability,
trace) among the available adapters, then apart as retired; at the cut they are removed, so neither page names them.
The RETIREMENTS table still holds each as a removed row, and asking for one is refused with its replacement.
"""
from conftest import _run_reveal_direct
from reveal.adapters.help import HelpAdapter
from reveal.cli.invocation import RETIREMENTS

REMOVED = sorted(key.split(':', 1)[1] for key in RETIREMENTS if key.startswith('scheme:'))


def test_the_menu_lists_no_removed_scheme():
    menu = HelpAdapter().get_element('schemas')
    assert {'deps', 'stats', 'trace'} <= set(REMOVED), 'positive control: the table removes schemes'
    assert not set(menu['available_adapters']) & set(REMOVED)
    assert 'retired_adapters' not in menu
    assert 'ast' in menu['available_adapters']


def test_the_index_lists_no_removed_scheme():
    index = HelpAdapter().get_element('schemas/index')
    assert not set(index['adapters']) & set(REMOVED)
    assert 'retired' not in index['adapters']['ast']


def test_menu_and_index_text_name_no_removed_scheme_and_have_no_retired_heading():
    for page in ('help://schemas', 'help://schemas/index'):
        out = _run_reveal_direct(page).stdout
        assert '## Retired' not in out and 'retired' not in out.lower(), page
        assert '  ast' in out, page
        for scheme in REMOVED:
            assert f'\n  {scheme} ' not in out and f'\n  {scheme}\n' not in out, (page, scheme)
