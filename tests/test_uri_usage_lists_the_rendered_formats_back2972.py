"""A URI request's usage error lists the formats the noun renders, as its subcommand's does (BACK-2972).

``reveal git proj --max-items -1`` printed ``--format {text,json}``; ``reveal git://proj --max-items -1`` printed
``--format {text,json,grep}``, a value it refuses alike. Both parsers take the narrowed list from one owner.
"""
import pytest

from conftest import _run_reveal_direct
from reveal.adapters.base import get_adapter_class
from reveal.cli.invocation import COMMANDS
from reveal.cli.routing.declared import create_declared_parser
from reveal.cli.routing.formats import declared_output_formats

NOUNS = sorted(name for name, spec in COMMANDS.items() if spec.declared_adapter)


def _format_metavar(parser):
    return next(action.metavar for action in parser._actions if '--format' in action.option_strings)


def test_the_usage_error_of_a_uri_request_names_the_same_formats_as_the_subcommands(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    sub = _run_reveal_direct('git', '.', '--max-items', '-1')
    uri = _run_reveal_direct('git://.', '--max-items', '-1')
    assert sub.returncode == uri.returncode == 2
    line = [text for text in sub.stderr.splitlines() if '--format' in text][0]
    assert '{text,json}' in line and '{text,json}' in [t for t in uri.stderr.splitlines() if '--format' in t][0], (sub.stderr, uri.stderr)


@pytest.mark.parametrize('noun', NOUNS)
def test_both_parsers_of_a_noun_offer_the_formats_it_renders(noun):
    formats = declared_output_formats(get_adapter_class(noun))
    if formats is None:
        pytest.skip('the noun declares no format list')
    subcommand = create_declared_parser(noun)
    request = create_declared_parser(noun, uri_request=True)
    assert _format_metavar(request) == _format_metavar(subcommand) == '{' + ','.join(formats) + '}'
