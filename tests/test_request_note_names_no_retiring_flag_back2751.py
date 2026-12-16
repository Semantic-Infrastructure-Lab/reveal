"""A URI request's note never recommends a spelling that itself retires (BACK-2751, COMMAND_MODEL "Retirement notes").

``overview://.?top=3`` was told ``use reveal overview . --top 3`` beside the row saying ``--top`` retires; ``calls ?root=f``
was told ``--root f``. Where the row's replacement is a flag of the same noun that answers the same (overview ``top``), the request is
recommended in it; every other standalone legacy word has no canonical form, so the request says no note and each retired
spelling says its own row.
"""
import re

import pytest

from reveal.cli.invocation import RETIREMENTS
from reveal.cli.routing import canonical

pytestmark = pytest.mark.component


def test_the_table_lists_exactly_the_standalone_words_a_flag_spells():
    """Every standalone retiring word of a declared noun that a flag spells is decided in the table, and nothing else is."""
    from reveal.cli.routing.declared import create_declared_parser, declared_adapter_class
    expected = set()
    for key, row in RETIREMENTS.items():
        match = re.match(r'param:([^.]+)\.(.+)$', key)
        if not match or not row.standalone:
            continue
        noun, word = match.groups()
        try:
            adapter, parser = declared_adapter_class(noun), create_declared_parser(noun)
        except Exception:  # noqa: BLE001 - not a declared noun (claude, codex, ast...): no request note to render
            continue
        if any(spec.name in (word, word.replace('-', '_')) and canonical.spec_flag(spec, parser, adapter)
               for spec in adapter.PARAM_SPECS):
            expected.add((noun, word.replace('-', '_')))
    assert set(canonical._LEGACY_REQUEST) == expected
