"""What reveal teaches an adapter author gives an answer with ``meta``: ``ResultBuilder`` or ``CONTRACT_VERSION``, not the
literal ``'1.0'``, which has none (BACK-3493)."""

import re
from pathlib import Path

from reveal.rules.validation.V023 import V023

ROOT = Path(__file__).resolve().parent.parent
OLD = re.compile(r"""['"]contract_version['"]\s*:\s*['"]1\.0['"]""")


def _suggestion():
    [finding] = V023()._check_required_contract_fields("return {'items': []}", 'get_structure', 'adapter.py', 1)
    return finding.suggestion


def test_the_rule_suggests_the_builder():
    suggestion = _suggestion()
    assert 'ResultBuilder.create(' in suggestion and 'reveal.utils.results' in suggestion
    assert not OLD.search(suggestion)


def test_a_method_that_follows_the_suggestion_passes_the_rule():
    """The control: the rule accepts the advice it gives."""
    assert V023()._check_required_contract_fields(_suggestion(), 'get_structure', 'adapter.py', 1) == []


def test_the_contributing_guide_does_not_teach_the_old_version():
    assert OLD.findall((ROOT / 'CONTRIBUTING.md').read_text(encoding='utf-8')) == []
