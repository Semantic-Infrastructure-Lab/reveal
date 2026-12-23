"""STABILITY.md is the 1.0 promise, so its lists are checked against the code that keeps it (BACK-3071).

Before 1.0 it still said the freeze was blocked, called S701 a password rule and gave every beta adapter the stable
guarantee: nothing compared it with anything.
"""
import re
from pathlib import Path

import pytest

import reveal
from reveal.adapters.base import _ADAPTER_REGISTRY, is_internal_scheme, list_public_schemes
from reveal.adapters.registry import OPS_SCHEMES

pytestmark = pytest.mark.component

TEXT = (Path(__file__).resolve().parent.parent / 'STABILITY.md').read_text(encoding='utf-8')
FROZEN, _, REST = TEXT.partition('## Free to change in a minor release')
OUTSIDE = REST.partition('## Outside the freeze')[2]


def _bullet(section, title):
    return re.search(rf'^- \*\*{title}:\*\*(.*?)(?=^- \*\*|^## |^---)', section, re.S | re.M).group(1)


def _schemes(text):
    return set(re.findall(r'`(\w+)://`', text))


def test_the_frozen_uris_are_the_resource_uris_that_stay():
    """Not an analysis noun (its URI is retired, markdown:// included), not a scheme that leaves with reveal-ops."""
    staying = {s for s in list_public_schemes()
               if s not in OPS_SCHEMES and not getattr(_ADAPTER_REGISTRY[s], 'ANALYSIS_ONLY', False)}
    assert _schemes(_bullet(FROZEN, 'Resource URIs')) == staying


def test_the_schemes_outside_the_freeze_are_the_ones_that_move():
    assert _schemes(_bullet(OUTSIDE, 'Hosting-operations schemes')) - {'nginx'} == set(OPS_SCHEMES) - {'nginx'}


def test_internal_schemes_are_outside_the_freeze():
    named = _schemes(_bullet(OUTSIDE, 'Internal checks'))
    assert named and all(is_internal_scheme(scheme) for scheme in named)


def test_the_python_api_it_promises_exists():
    names = re.findall(r'`(\w+)`', _bullet(FROZEN, 'Python API').split(' from ')[0])
    assert names and all(callable(getattr(reveal, name)) for name in names)


def test_the_contract_it_names_is_the_one_answers_carry():
    from reveal.adapters.env import EnvAdapter
    named = set(re.findall(r'`(\w+)`', re.search(r'envelope \((.*?)\)', FROZEN, re.S).group(1)))
    assert named == {'contract_version', 'type', 'source', 'source_type', 'meta'}
    assert named - {'meta'} <= set(EnvAdapter('', None).get_structure())


def test_the_hosting_options_it_names_exist_and_no_frozen_target_is_among_the_moving_ones():
    from reveal.cli.parser import create_argument_parser
    moving = _bullet(OUTSIDE, 'The hosting side of `reveal health`, and options only those schemes read')
    options = set(re.findall(r'`(--[\w-]+)`', moving))
    known = {spelling for action in create_argument_parser('0')._actions for spelling in action.option_strings}
    assert options and options <= known
    assert _schemes(moving) <= set(OPS_SCHEMES)


def test_the_transcript_exception_covers_exactly_the_transcript_schemes():
    """Their payload mirrors another program's files; the commands themselves stay frozen (named in both places)."""
    exception = re.search(r'^- \*\*What (.*?) read out of a transcript:', OUTSIDE, re.M).group(1)
    assert _schemes(exception) == {'claude', 'codex'} <= _schemes(_bullet(FROZEN, 'Resource URIs'))


def test_check_gates_on_high_by_default_as_it_says():
    assert '`reveal check` gates on high severity' in _bullet(FROZEN, 'Exit codes').replace('\n  ', ' ')
    from reveal.cli.commands.check import create_check_parser
    help_text = ' '.join(create_check_parser().format_help().split())
    assert 'Exit 1 at or above this severity (default: high)' in help_text


def test_the_readme_links_it():
    readme = (Path(__file__).resolve().parent.parent / 'README.md').read_text(encoding='utf-8')
    assert '/STABILITY.md)' in readme


def test_it_no_longer_describes_a_time_before_1_0():
    assert not re.search(r'pre-v?1\.0|path to v1|not met|v0\.\d', TEXT, re.I)
