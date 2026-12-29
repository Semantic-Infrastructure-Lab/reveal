"""AGENT_HELP's "Complete Rules Reference" names every public rule and no rule that is not registered (BACK-2820).

The V rules are reveal's own self-checks and the reference covers them in one paragraph. A rule that applies
only to reveal's own source (``internal``, such as B007) may have a heading but is not required to.
"""
import re
from pathlib import Path

import pytest

from conftest import _run_reveal_direct
from reveal.rules import RuleRegistry
from reveal.rules.profiles import BUILTIN_PROFILES

_HELP = Path(__file__).resolve().parents[1] / 'reveal' / 'docs' / 'AGENT_HELP.md'


def _reference():
    text = _HELP.read_text(encoding='utf-8')
    section = text[text.index('## Complete Rules Reference'):]
    return section[:section.index('\n## ', 5)]


def _documented():
    return {code for code in re.findall(r'^\*\*([A-Z]+\d{3})\b', _reference(), re.M) if not code.startswith('V')}


def _public(include_internal=False):
    RuleRegistry.discover()
    rules = RuleRegistry.list_rules(include_internal=include_internal)
    return {rule['code'] for rule in rules if not rule['code'].startswith('V')}


def test_every_public_rule_has_a_heading():
    assert sorted(_public() - _documented()) == []


def test_every_heading_names_a_registered_rule():
    assert sorted(_documented() - _public(include_internal=True)) == []
    assert len(_documented()) > 50  # the section was found and read


# --- which rules run: profiles, off by default, front matter (BACK-3259) --------------------------------------------------

def test_each_profile_is_described_by_what_it_selects():
    """``maintenance`` was "complexity, duplication, structure" beside a selection of L001, F001 and M101."""
    text = _HELP.read_text(encoding='utf-8')
    said = {name: codes.split(', ') for name, codes in re.findall(r'^reveal check \S+ --profile (\S+) +# ([A-Z][A-Z0-9, ]*):', text, re.M)}
    assert said == {name: profile['select'] for name, profile in BUILTIN_PROFILES.items()}
    assert len(re.findall(r'^reveal check \S+ --profile ', text, re.M)) == len(said), 'a profile line that names no codes'


def test_a_rule_is_called_opt_in_when_it_is_off_by_default_and_only_then():
    """D005, which every check runs, was "Opt-in: --select D005 or --profile maintenance"; that profile does not select it."""
    RuleRegistry.discover()
    blocks = re.split(r'^(?=\*\*[A-Z]+\d{3}\b)', _reference(), flags=re.M)[1:]
    opt_in = {block[2:6] for block in blocks if re.search(r'opt-in|disabled by default', block, re.I)}
    assert opt_in == {rule.code for rule in RuleRegistry._rules if not rule.enabled} == {'D002', 'L002'}


@pytest.mark.parametrize('text,found', [('# T\n', ['F001']), ('---\n---\n# T\n', []), ('---\ntags: 3\n---\n# T\n', [])],
                         ids=['none', 'empty', 'a wrong type'])
def test_check_runs_the_front_matter_rules_the_reference_says(tmp_path, text, found):
    """It said that all five need ``--validate-schema``; F001 reports in a plain check, as a low finding."""
    (tmp_path / '.reveal.yaml').write_text('root: true\n', encoding='utf-8')
    (tmp_path / 'a.md').write_text(text, encoding='utf-8')
    run = _run_reveal_direct('check', tmp_path / 'a.md', '--select', 'F', '--severity', 'low', '--format', 'grep')
    assert run.returncode == 0 and re.findall(r':(F\d{3}):', run.stdout) == found
    intro = _reference().split('### Frontmatter (F)')[1].split('**F001')[0]
    assert '`reveal check` runs F001' in intro and 'F002 to F005 run only with `--validate-schema NAME`' in intro
