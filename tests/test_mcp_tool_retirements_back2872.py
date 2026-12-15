"""The MCP tools reveal_run replaces say so until 1.0, and the replacement they name runs (BACK-2872).

Before: reveal_trace consulted a RETIREMENTS row that did not exist, reveal_review and reveal_query consulted none, so
an MCP client heard nothing before the cut removes the tools.
"""
import json
import subprocess

import pytest

pytest.importorskip('mcp')

from reveal.cli import invocation  # noqa: E402
from reveal.mcp_server import mcp, reveal_query, reveal_review, reveal_run, reveal_trace  # noqa: E402

pytestmark = pytest.mark.component

TOOLS = ('reveal_query', 'reveal_trace', 'reveal_review')


def _git(root, *args):
    return subprocess.run(['git', '-c', 'user.name=Reveal fixture', '-c', 'user.email=fixture@example.invalid', *args],
                          cwd=root, capture_output=True, text=True, encoding='utf-8', timeout=15, check=True)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    root = tmp_path / 'repo'
    root.mkdir()
    _git(root, 'init', '-q')
    (root / 'app.py').write_text('def helper():\n    return 1\n\n\ndef main():\n    return helper()\n', encoding='utf-8')
    _git(root, 'add', '.')
    _git(root, 'commit', '-qm', 'one')
    (root / 'app.py').write_text('def helper():\n    return 2\n\n\ndef main():\n    return helper()\n', encoding='utf-8')
    _git(root, 'commit', '-qam', 'two')
    monkeypatch.chdir(root)
    return root


def _call(tool):
    if tool == 'reveal_query':
        return reveal_query('help://quick')
    if tool == 'reveal_trace':
        return reveal_trace('.', 'main')
    return reveal_review('HEAD~1..HEAD')


@pytest.mark.until_cut
@pytest.mark.parametrize('tool', TOOLS)
def test_a_replaced_tool_answers_with_one_note_naming_reveal_run(repo, tool):
    row = invocation.RETIREMENTS[f'mcp:{tool}']
    assert row.stage == 'note' and 'reveal_run(' in row.replacement
    shown = str(_call(tool))
    assert shown.count(row.text) == 1, shown[-600:]
    assert len(shown) > len(row.text) + 100  # the answer is still there


@pytest.mark.expects_refusal
@pytest.mark.parametrize('tool', TOOLS)
def test_at_the_error_stage_the_tool_refuses_with_the_same_text(repo, monkeypatch, tool):
    from dataclasses import replace
    row = replace(invocation.RETIREMENTS[f'mcp:{tool}'], stage='error')
    assert 'reveal_run(' in row.replacement
    monkeypatch.setitem(invocation.RETIREMENTS, f'mcp:{tool}', row)
    shown = _call(tool)
    assert row.text in shown and len(shown) < len(row.text) + 40, shown[:600]


@pytest.mark.until_cut
def test_a_json_answer_carries_the_note_in_meta_warnings(repo):
    document = json.loads(reveal_query('help://quick', provenance=True))
    fields = [w.get('field') for w in document['meta']['warnings'] if w.get('type') == 'retired_spelling']
    assert fields == ['mcp:reveal_query']


@pytest.mark.parametrize('args', [
    ['help://quick'],
    ['calls', '.', '--callees', 'main', '--depth', '2', '--detail', 'full'],
    ['check', '.', '--select', 'B,S,I,C,M'],
    ['check', '--changed', 'HEAD~1..HEAD'],
    ['diff', 'git://HEAD~1/.', 'git://HEAD/.'],
])
def test_each_named_replacement_runs_and_says_nothing(repo, args):
    shown = str(reveal_run(args))
    assert shown.strip() and 'deprecated' not in shown, shown[-600:]


def test_reveal_run_itself_is_not_retired():
    assert 'mcp:reveal_run' not in invocation.RETIREMENTS


def test_the_server_instructions_teach_reveal_run_not_the_replaced_tools():
    taught = [line for line in mcp.instructions.splitlines()
              if any(f'{tool}(' in line for tool in TOOLS)]
    assert not taught, taught
