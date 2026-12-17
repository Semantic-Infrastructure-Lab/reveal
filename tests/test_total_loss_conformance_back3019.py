"""COMMAND_MODEL 'Total loss' (Scott 2026-12-16, BACK-2960/3019): one rule on every walking noun.

Required evidence lost and nothing analyzed is FAILED; lost evidence with at least one required input analyzed is
INCOMPLETE, whatever that input holds (a read file with nothing in it is evidence, so the outcome never depends on
what the code contains); no loss is complete. Exit 3 either way. A failed answer carries the one shared ``error``
sentence (its noun's own detail stays in ``meta.errors``), says what was lost once, and is a public MCP tool error in
reveal's own words; an incomplete one is an answer that says so.

One case per walking declared noun (the Walk exclusion row's list) over the same two trees: ``total`` (the only
subdirectory cannot be listed) and ``partial`` (that, plus a readable file of the noun's required input that holds
nothing the noun reports). A noun added to the walking set without a case fails ``test_every_walking_noun_has_a_case``.
"""
import json
import os
import sys

import pytest

from conftest import _run_reveal_direct
from reveal import mcp_server
from reveal.utils.results import NOTHING_ANALYZED

pytestmark = pytest.mark.skipif(sys.platform == 'win32', reason='chmod 000 does not deny a directory listing on Windows')

# noun -> (extra argv, the readable file the partial tree holds: name, content). Each file is the noun's required input
# and holds nothing the noun reports.
CASES = {
    'ast': ((), ('plain.py', 'VALUE = 1\n')),
    'calls': (('--callers', 'nowhere'), ('plain.py', 'VALUE = 1\n')),
    'contracts': ((), ('plain.py', 'VALUE = 1\n')),
    'imports': ((), ('plain.py', 'VALUE = 1\n')),
    'markdown': (('--view', 'links'), ('plain.md', '# Plain\n')),
    'metrics': ((), ('plain.py', 'VALUE = 1\n')),
    'overview': ((), ('plain.py', 'VALUE = 1\n')),
    'pack': ((), ('plain.py', 'VALUE = 1\n')),
    'patches': ((), ('test_plain.py', 'VALUE = 1\n')),
    'surface': ((), ('plain.py', 'VALUE = 1\n')),
}
# The Walk exclusion row's walking nouns (COMMAND_MODEL): every one is held to the rule.
WALKING_NOUNS = {'ast', 'calls', 'contracts', 'imports', 'markdown', 'metrics', 'overview', 'pack', 'patches', 'surface'}


def test_every_walking_noun_has_a_case():
    assert set(CASES) == WALKING_NOUNS


@pytest.fixture
def trees(tmp_path):
    if hasattr(os, 'geteuid') and os.geteuid() == 0:
        pytest.skip('root lists a chmod 000 directory')
    made = {}
    for kind in ('total', 'partial'):
        root = tmp_path / kind
        (root / 'lost').mkdir(parents=True)
        (root / 'lost' / 'hidden.py').write_text('def hidden():\n    return 1\n', encoding='utf-8')
        made[kind] = root
    yield made
    for root in made.values():
        (root / 'lost').chmod(0o755)


def _lose(trees, noun):
    name, content = CASES[noun][1]
    (trees['partial'] / name).write_text(content, encoding='utf-8')
    for root in trees.values():
        (root / 'lost').chmod(0)


def _argv(noun, root):
    return [noun, str(root), *CASES[noun][0]]


@pytest.mark.parametrize('noun', sorted(CASES))
def test_total_loss_is_failed_with_the_shared_error_on_every_transport(trees, noun):
    _lose(trees, noun)
    argv = _argv(noun, trees['total'])
    machine = _run_reveal_direct(*argv, '--format', 'json')
    assert machine.returncode == 3, machine.stderr
    answer = json.loads(machine.stdout)
    assert answer.get('error') == NOTHING_ANALYZED, answer
    text = _run_reveal_direct(*argv)
    assert text.returncode == 3
    assert text.stderr.count(NOTHING_ANALYZED) == 1, text.stderr
    assert (text.stdout + text.stderr).count('PermissionError') >= 1, (text.stdout, text.stderr)
    tool = mcp_server.reveal_run(argv)
    assert isinstance(tool, mcp_server._ToolFailure) and tool.public, tool
    assert NOTHING_ANALYZED in tool and 'lost' in tool and 'Internal error' not in tool, tool


@pytest.mark.parametrize('noun', sorted(CASES))
def test_partial_loss_with_analyzed_input_is_an_incomplete_answer(trees, noun):
    _lose(trees, noun)
    argv = _argv(noun, trees['partial'])
    machine = _run_reveal_direct(*argv, '--format', 'json')
    assert machine.returncode == 3, machine.stderr
    answer = json.loads(machine.stdout)
    assert not answer.get('error'), answer
    assert any(w.get('type') == 'analysis_incomplete' for w in answer['meta']['warnings']), answer
    tool = mcp_server.reveal_run(argv)
    assert not isinstance(tool, mcp_server._ToolFailure), tool
