"""What reveal teaches an adapter author gives an answer with ``meta``: ``ResultBuilder`` or ``CONTRACT_VERSION``, not the
literal ``'1.0'``, which has none (BACK-3493)."""

import ast
import re
import textwrap
from pathlib import Path

import pytest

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


@pytest.mark.parametrize('guide', ['CONTRIBUTING.md', 'reveal/docs/development/OUTPUT_CONTRACT.md'])
def test_a_guide_does_not_teach_the_old_version(guide):
    assert OLD.findall((ROOT / guide).read_text(encoding='utf-8')) == []


CONTRACT = (ROOT / 'reveal/docs/development/OUTPUT_CONTRACT.md').read_text(encoding='utf-8')


def _example(heading):
    """The first python block under *heading* of the contract."""
    return textwrap.dedent(re.search(rf'^### {heading}$.*?^```python\n(.*?)^```', CONTRACT, re.S | re.M).group(1))


def test_every_answer_the_contract_shows_has_meta():
    blocks = re.findall(r'^```python\n(.*?)^```', CONTRACT, re.S | re.M)
    answers = [block for block in blocks if re.search(r"^\s*'contract_version':", block, re.M)]
    assert len(answers) >= 5
    assert [block for block in answers if "'meta'" not in block] == []


def test_the_minimal_answer_has_the_whole_envelope():
    answer = ast.literal_eval(_example('Minimal Compliant Output'))
    assert set(answer) == {'contract_version', 'type', 'source', 'source_type', 'meta'}
    assert answer['contract_version'] == '1.1' and answer['meta'] == {'warnings': [], 'errors': []}


def test_the_checklist_adds_the_fields_with_the_builder():
    """Step 1 as printed, run: what an author copies answers the current contract."""
    scope = {}
    exec(_example('Step 1: Add Required Fields'), scope)
    adapter = type('Adapter', (), {'source_path': 'a.txt', 'get_structure': scope['get_structure']})()
    answer = adapter.get_structure()
    assert answer['contract_version'] == '1.1' and answer['meta'] == {'warnings': [], 'errors': []}
    assert (answer['type'], answer['source'], answer['source_type']) == ('my_adapter_type', 'a.txt', 'file')


def test_an_example_type_is_one_an_answer_has():
    """``python_structure`` left the answers when every outline became ``file_structure`` (BACK-3499)."""
    assert 'python_structure' not in CONTRACT
