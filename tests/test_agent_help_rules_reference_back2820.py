"""AGENT_HELP's "Complete Rules Reference" names every public rule and no rule that is not registered (BACK-2820).

The V rules are reveal's own self-checks and the reference covers them in one paragraph. A rule that applies
only to reveal's own source (``internal``, such as B007) may have a heading but is not required to.
"""
import re
from pathlib import Path

from reveal.rules import RuleRegistry

_HELP = Path(__file__).resolve().parents[1] / 'reveal' / 'docs' / 'AGENT_HELP.md'


def _documented():
    text = _HELP.read_text(encoding='utf-8')
    section = text[text.index('## Complete Rules Reference'):]
    section = section[:section.index('\n## ', 5)]
    return {code for code in re.findall(r'^\*\*([A-Z]+\d{3})\b', section, re.M) if not code.startswith('V')}


def _public(include_internal=False):
    RuleRegistry.discover()
    rules = RuleRegistry.list_rules(include_internal=include_internal)
    return {rule['code'] for rule in rules if not rule['code'].startswith('V')}


def test_every_public_rule_has_a_heading():
    assert sorted(_public() - _documented()) == []


def test_every_heading_names_a_registered_rule():
    assert sorted(_documented() - _public(include_internal=True)) == []
    assert len(_documented()) > 50  # the section was found and read
