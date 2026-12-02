"""BACK-2811: help://schemas and help://schemas/index list a retired scheme as retired, naming its replacement.

The bare menu listed the eight retired schemes (architecture, classify, depends, deps, hotspots, stats, testability,
trace) among the available adapters, and the index printed their retiring query-string syntax as if current. The
RETIREMENTS table is the one place a scheme is called retired (``retired_schemes``); both pages read it, as
``--adapters`` and ``--discover`` do.
"""
from conftest import _run_reveal_direct
from reveal.adapters.help import HelpAdapter
from reveal.cli.handlers.introspection import retired_schemes


def test_the_menu_lists_no_retired_scheme_as_available():
    menu = HelpAdapter().get_element('schemas')
    retired = retired_schemes()
    assert retired, 'positive control: the table retires schemes'
    assert not set(menu['available_adapters']) & set(retired)
    assert menu['retired_adapters'] == {scheme: retired[scheme].replacement
                                        for scheme in sorted(menu['retired_adapters'])}
    assert 'deps' in menu['retired_adapters'] and 'stats' in menu['retired_adapters']


def test_the_index_marks_a_retired_scheme_with_its_replacement():
    index = HelpAdapter().get_element('schemas/index')
    deps = index['adapters']['deps']
    assert deps['retired'] is True
    assert deps['replaced_by'] == retired_schemes()['deps'].replacement
    assert 'retired' not in index['adapters']['ast']


def test_menu_text_puts_retired_schemes_under_their_own_heading_with_the_replacement():
    out = _run_reveal_direct('help://schemas').stdout
    available, _, rest = out.partition('## Retired')
    assert '  deps\n' not in available and '  stats\n' not in available
    assert '  ast\n' in available
    assert 'deps' in rest and 'reveal imports <path>' in rest


def test_index_text_names_the_replacement_not_the_retiring_syntax():
    out = _run_reveal_direct('help://schemas/index').stdout
    deps_line = next(line for line in out.splitlines() if line.lstrip().startswith('deps '))
    assert 'deps://' not in deps_line and 'reveal imports <path>' in deps_line, deps_line
