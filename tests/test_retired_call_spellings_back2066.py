"""The old call-graph spellings are refused with a "replaced by" text (BACK-2066 slice D).

Phase 2b merged trace into calls. The older spellings go through the one ``RETIREMENTS`` table:

- ``reveal trace`` and ``trace://`` (removed at the cut, BACK-2939) -> ``calls ?callees=FUNC&depth=N&detail`` (they kept their
  frames shape until the cut, decision c);
- ``calls ?root=`` / ``--root`` -> ``?callees=FUNC&depth=N``;
- ``calls ?target=`` / ``--target`` -> ``?callers=FUNC`` (an alias with a note, decision a);
- ``ast://?calls=``, ``?callee_of=`` and ``?show=calls`` -> calls ``?callers=`` / ``?callees=`` or
  ``--grep`` (decision e: retired, not kept as element filters);
- ``calls ?modules`` / ``--modules`` -> ``imports ?importers&scope=path`` (BACK-1054 slice S5: the module
  graph already answers from it, so the answer with and without the row is the same).

The MCP tool ``reveal_trace`` keeps its name and prints no note until Phase 7 (decision g);
``depends://?root=`` is another parameter and is untouched.

Each of them is refused with its row's text (``test_at_the_cut_each_spelling_exits_2_with_its_text``).
"""
import json
from dataclasses import replace

import pytest

from conftest import _run_reveal_direct as run
from conftest import invalid_request_document
from reveal.cli.invocation import RETIREMENTS, Retirement

APP = '''\
def helper(x):
    return x + 1


def run(v):
    print(v)
    return helper(v)


def main():
    run(1)
    return helper(2)
'''


@pytest.fixture
def project(tmp_path):
    proj = tmp_path / 'proj'
    proj.mkdir()
    (proj / 'app.py').write_text(APP, encoding='utf-8')
    return str(proj)


# case id -> (table key, argv builder, a substring the replacement must name)
CASES = {
    'reveal trace': ('subcommand:trace', lambda p: ['trace', p, '--from', 'main'], '--callees'),
    'trace://': ('scheme:trace', lambda p: [f'trace://{p}?from=main'], '--callees'),
    'calls ?root=': ('param:calls.root', lambda p: [f'calls://{p}?root=main'], '--callees'),
    'reveal calls --root': ('param:calls.root', lambda p: ['calls', p, '--root', 'main'], '--callees'),
    'calls ?target=': ('param:calls.target', lambda p: [f'calls://{p}?target=helper'], '--callers'),
    'reveal calls --target': ('param:calls.target', lambda p: ['calls', p, '--target', 'helper'], '--callers'),
    # BACK-1054 slice S5: the module graph answers from imports ?importers&scope=path (Q4/Q8).
    'calls ?modules': ('param:calls.modules', lambda p: [f'calls://{p}?modules'], '--importers --scope path'),
    'reveal calls --modules': ('param:calls.modules', lambda p: ['calls', p, '--modules'], '--importers'),
    'ast ?calls=': ('param:ast.calls', lambda p: [f'ast://{p}?calls=helper'], '--callers'),
    'ast ?callee_of=': ('param:ast.callee_of', lambda p: [f'ast://{p}?callee_of=main'], '--callees'),
    'ast ?show=calls': ('value:ast.show=calls', lambda p: [f'ast://{p}?show=calls'], '--callers'),
    'ast ?calls~=': ('param:ast.calls', lambda p: [f'ast://{p}?calls~=help'], '--callers'),
    'ast ?callee_of!=': ('param:ast.callee_of', lambda p: [f'ast://{p}?callee_of!=main'], '--callees'),
}

# The spellings that replace them, and siblings that share a parameter name: none notes.
CURRENT = {
    'reveal calls --callees --depth': lambda p: ['calls', p, '--callees', 'main', '--depth', '2'],
    'reveal calls --callers': lambda p: ['calls', p, '--callers', 'helper'],
    'reveal imports --importers --scope path': lambda p: ['imports', p, '--importers', '--scope', 'path'],
    'reveal ast --where callers>N': lambda p: ['ast', p, '--where', 'callers>0'],
    'reveal ast --view dict-heatmap': lambda p: ['ast', p, '--view', 'dict-heatmap'],
    'reveal ast --where name=': lambda p: ['ast', p, '--where', 'name=helper'],
}


def _retired(doc):
    return [w for w in (doc.get('meta') or {}).get('warnings') or [] if w.get('code') == 'retired_spelling']


@pytest.mark.parametrize('case', CASES)
def test_the_row_names_the_replacement(case):
    key, _, names = CASES[case]
    assert key in RETIREMENTS, key
    assert names in RETIREMENTS[key].replacement, RETIREMENTS[key].text


@pytest.mark.parametrize('key', ['param:ast.calls', 'value:ast.show=calls'])
def test_the_ast_call_filter_notes_point_at_grep_too(key):
    """Decision (e): calls= also matched globs; --grep is what answers a pattern now."""
    assert '--grep' in RETIREMENTS[key].replacement


@pytest.mark.parametrize('case', CURRENT)
def test_the_current_replacements_and_their_siblings_answer_with_no_note(project, case):
    result = run(*CURRENT[case](project), '--format', 'json')
    assert result.returncode == 0, result.stderr
    assert 'deprecated' not in result.stderr, result.stderr
    assert not _retired(json.loads(result.stdout))


# A spelling whose request also uses a broader retired row is refused by that row first: ?show= itself
# retires (to --view), so ?show=calls answers with param:ast.show's text, which names reveal calls too.
REFUSED_BY = {'ast ?show=calls': 'param:ast.show'}


@pytest.mark.expects_refusal
@pytest.mark.parametrize('case', CASES)
def test_at_the_cut_each_spelling_exits_2_with_its_text(monkeypatch, project, case):
    key, argv, _ = CASES[case]
    assert key in RETIREMENTS, key
    refused = REFUSED_BY.get(case, key)
    for row in {key, refused}:
        entry = RETIREMENTS[row]
        monkeypatch.setitem(RETIREMENTS, row, replace(entry, stage='error'))  # keeps `removed` (trace's rows are)
    result = run(*argv(project), '--format', 'json')
    assert result.returncode == 2
    assert f'error: {RETIREMENTS[refused].text}' in result.stderr  # the patched, error-stage row's wording
    assert (invalid_request_document(result) or {}).get('error') == RETIREMENTS[refused].text  # BACK-2627 item 3
    if refused != key:
        assert 'reveal calls' in RETIREMENTS[refused].text


# --- MCP: the note is in the tool result; reveal_trace keeps its name (decision g) -------------


def test_mcp_reveal_trace_and_the_server_instructions_point_at_calls():
    pytest.importorskip('mcp')
    from reveal.mcp_server import mcp, reveal_trace
    doc = reveal_trace.__doc__ or ''
    # BACK-2713: taught as the subcommand on reveal_run, the one spelling (D20), not as a calls:// query.
    assert "reveal_run(['calls'" in doc and "'--callees'" in doc, doc
    item6 = next(line for line in mcp.instructions.split('\n') if line.startswith('6. '))
    assert "reveal_run(['calls'" in item6 and "'--callees'" in item6, item6
