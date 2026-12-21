"""BACK-3035: the ``--respect-gitignore off`` fragment has one home, ``respect_gitignore_flag()``. Each walking noun
spreads it into CLI_QUERY_FLAGS instead of typing ``'respect_gitignore': 'respect_gitignore=false'`` beside its other
flags (the BACK-2676 class: a hand-typed copy can drift from the walk's key)."""

import re
from pathlib import Path

import pytest

from reveal.adapters.base import get_adapter_class
from reveal.adapters.registry import BUILTIN_SCHEMES
from reveal.utils.query_parser import respect_gitignore_flag

REVEAL = Path(__file__).resolve().parent.parent / 'reveal'
WALKING_NOUNS = ('ast', 'calls', 'contracts', 'diff', 'imports', 'markdown', 'metrics', 'overview', 'pack', 'patches',
                 'surface')
HAND_TYPED = re.compile(r"""['"]respect_gitignore['"]\s*:\s*['"]respect_gitignore=false['"]""")


def test_the_fragment_is_typed_only_in_its_home():
    sites = [path.relative_to(REVEAL).as_posix() for path in REVEAL.rglob('*.py')
             if HAND_TYPED.search(path.read_text(encoding='utf-8'))]
    assert sites == ['utils/query_parser.py'], f'respect_gitignore fragment typed outside respect_gitignore_flag(): {sites}'


def test_every_noun_that_binds_the_flag_binds_the_shared_fragment():
    binding = {scheme for scheme in BUILTIN_SCHEMES
               if 'respect_gitignore' in (getattr(get_adapter_class(scheme), 'CLI_QUERY_FLAGS', None) or {})}
    assert binding == set(WALKING_NOUNS)


@pytest.mark.parametrize('scheme', WALKING_NOUNS)
def test_the_move_keeps_the_fragment_each_noun_always_sent(scheme):
    flags = get_adapter_class(scheme).CLI_QUERY_FLAGS
    assert flags['respect_gitignore'] == respect_gitignore_flag()['respect_gitignore'] == 'respect_gitignore=false'
