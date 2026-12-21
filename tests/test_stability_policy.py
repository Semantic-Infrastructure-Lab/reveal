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


def test_it_no_longer_describes_a_time_before_1_0():
    assert not re.search(r'pre-v?1\.0|path to v1|not met|v0\.\d', TEXT, re.I)
