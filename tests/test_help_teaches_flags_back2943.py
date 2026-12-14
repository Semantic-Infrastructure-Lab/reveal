"""BACK-2943: what a surviving noun prints must still run after the cut, where a query string exits 2.

Help pages, hints and error texts that teach ``?key`` or a retired command send the reader into a refusal.
"""
import json
import re
import sys
from pathlib import Path

import pytest

from conftest import _run_reveal_direct

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
from check_retired_names import REPLACED_BY_CONTEXT, scan  # noqa: E402

# A line that says the spelling is on its way out may name it.
LEAVING = re.compile(r'legacy|removed|until 1\.0', re.IGNORECASE)

# The nouns that stay after the cut and are inside the frozen surface (not the retiring schemes, not reveal-ops).
NOUNS = ('ast', 'calls', 'claude', 'codex', 'contracts', 'diff', 'env', 'git', 'help', 'imports', 'json',
         'markdown', 'metrics', 'overview', 'pack', 'patches', 'sqlite', 'surface', 'xlsx')
QUERY_WORD = re.compile(r'(?<![\w?\\(])\?(?!:)[a-z_][\w-]*')


def _page(topic: str) -> str:
    return _run_reveal_direct(f'help://{topic}').stdout


@pytest.mark.parametrize('topic', [*NOUNS, *(f'schemas/{noun}' for noun in NOUNS)])
def test_help_teaches_no_retired_spelling(topic):
    text = _page(topic)
    assert text, topic
    teaching = [line.strip() for line in text.splitlines()
                if QUERY_WORD.search(line) and not (REPLACED_BY_CONTEXT.search(line) or LEAVING.search(line))]
    assert not teaching, teaching
    assert not scan(text), scan(text)
