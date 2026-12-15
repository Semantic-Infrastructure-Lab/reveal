"""The old call-graph spellings print a "replaced by" note and keep their answer (BACK-2066 slice D).

Phase 2b merged trace into calls. The older spellings stay for the note period (release strategy D5)
and go through the one ``RETIREMENTS`` table:

- ``reveal trace`` and ``trace://`` -> ``calls ?callees=FUNC&depth=N&detail`` (trace keeps its
  frames shape until the cut, decision c);
- ``calls ?root=`` / ``--root`` -> ``?callees=FUNC&depth=N``;
- ``calls ?target=`` / ``--target`` -> ``?callers=FUNC`` (an alias with a note, decision a);
- ``ast://?calls=``, ``?callee_of=`` and ``?show=calls`` -> calls ``?callers=`` / ``?callees=`` or
  ``--grep`` (decision e: retired, not kept as element filters);
- ``calls ?modules`` / ``--modules`` -> ``imports ?importers&scope=path`` (BACK-1054 slice S5: the module
  graph already answers from it, so the answer with and without the row is the same).

Each prints one note on stderr, answers exactly as with the row removed, and carries one
``retired_spelling`` warning in JSON and MCP. The MCP tool ``reveal_trace`` keeps its name and
prints no note until Phase 7 (decision g); ``depends://?root=`` is another parameter and is
untouched.

At the cut each of them is refused with its row's text (``test_at_the_cut_each_spelling_exits_2_with_its_text``); what
they answer until then is checked under ``until_cut``.
"""
import json

import pytest

from conftest import _run_reveal_direct as run, is_tool_note, without_mcp_tool_note
from conftest import invalid_request_document, is_request_note, without_mcp_request_note, without_request_note_lines
from reveal.cli.invocation import RETIREMENTS, Retirement, request_note_covers, request_noted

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
# The URI spellings of the same, which retire with their schemes' URIs at the cut.
NOT_RETIRED = {
    'calls ?callees=&depth=': lambda p: [f'calls://{p}?callees=main&depth=2'],
    'calls ?callers=': lambda p: [f'calls://{p}?callers=helper'],
    'reveal calls --callers': lambda p: ['calls', p, '--callers', 'helper'],
    'reveal calls --callees --depth': lambda p: ['calls', p, '--callees', 'main', '--depth', '2'],
    'imports ?importers&scope=path': lambda p: [f'imports://{p}?importers&scope=path'],
    'ast ?callers>N': lambda p: [f'ast://{p}?callers>0'],
    'ast ?show=dict-heatmap': lambda p: [f'ast://{p}?show=dict-heatmap'],
    'ast ?name=': lambda p: [f'ast://{p}?name=helper'],
}


def _retired(doc):
    return [w for w in (doc.get('meta') or {}).get('warnings') or [] if w.get('code') == 'retired_spelling']


def _own_retired(doc):
    """The retirement warnings without the URI request's one note (BACK-2716)."""
    return [w for w in _retired(doc) if not is_request_note(w)]


def _request_scheme(uri):
    """The scheme whose request note a URI request says (a retired twin's own row is its note), else None. A request
    with no canonical form says none (a retired field or value has none, BACK-2613): each spelling says its own row."""
    from test_retirements_back2066 import _renders
    scheme, sep, rest = uri.partition('://')
    return scheme if sep and request_noted(scheme) and _renders(scheme, rest) else None


def _says_own_note(key, argv):
    """Whether the spelling's own note is said: a URI request's note replaces a covered per-key row (BACK-2716)."""
    return not (_request_scheme(argv[0]) and request_note_covers(key))


def _also_said(key, uri):
    """The other covered rows a URI with no canonical form says beside *key* (?show=calls also spells show)."""
    from reveal.cli.invocation import uri_retirement_keys
    scheme, sep, _ = uri.partition('://')
    if not sep or not request_noted(scheme) or _request_scheme(uri):
        return []
    return [other for other in uri_retirement_keys(uri) if other != key and other in RETIREMENTS
            and request_note_covers(other)]


def _without_retirement(doc):
    """The answer minus the retirement fact, an emptied warnings list or meta dropped; applied to both
    sides, since some answers carry an empty warnings list of their own."""
    meta = doc.get('meta')
    if isinstance(meta, dict) and 'warnings' in meta:
        meta['warnings'] = [w for w in meta['warnings'] if w.get('code') != 'retired_spelling']
        if not meta['warnings']:
            del meta['warnings']
        if not meta:
            del doc['meta']
    return doc


def _unretired(monkeypatch, key):
    """What the spelling answered before its row existed."""
    monkeypatch.delitem(RETIREMENTS, key, raising=False)


@pytest.mark.until_cut  # every case is a retiring spelling
@pytest.mark.parametrize('case', CASES)
def test_a_retired_call_spelling_prints_one_note_and_keeps_its_answer(monkeypatch, project, case):
    key, argv, _ = CASES[case]
    argv = argv(project)
    text_run = run(*argv)
    json_run = run(*argv, '--format', 'json')
    text = RETIREMENTS[key].text if key in RETIREMENTS else f'<no {key} row>'

    # One note and nothing else deprecated: reveal trace is not also noted as trace://. A URI request to a noted
    # scheme adds its one request note, which replaces the note of a spelling it covers (BACK-2716).
    scheme, own = _request_scheme(argv[0]), _says_own_note(key, argv)
    also = _also_said(key, argv[0])
    assert text_run.stderr.count(f'note: {text}') == int(own), text_run.stderr
    assert text_run.stderr.count('deprecated') == int(own) + int(bool(scheme)) + len(also), text_run.stderr
    assert json_run.stderr.count('deprecated') == 0, json_run.stderr  # the JSON carries it (BACK-2659)
    assert sorted(w['field'] for w in _retired(json.loads(json_run.stdout))) == \
        sorted([key] * own + [f'request:{scheme}'] * bool(scheme) + also)

    with monkeypatch.context() as m:
        for retired in (key, *also):
            _unretired(m, retired)
        base_text = run(*argv)
        base_json = run(*argv, '--format', 'json')
    assert 'deprecated' not in without_request_note_lines(base_text.stderr)
    assert text_run.returncode == base_text.returncode == 0
    assert json_run.returncode == base_json.returncode == 0
    assert text_run.stdout == base_text.stdout
    assert _without_retirement(json.loads(json_run.stdout)) == _without_retirement(json.loads(base_json.stdout))


@pytest.mark.parametrize('case', CASES)
def test_the_row_names_the_replacement(case):
    key, _, names = CASES[case]
    assert key in RETIREMENTS, key
    assert names in RETIREMENTS[key].replacement, RETIREMENTS[key].text


@pytest.mark.until_cut
@pytest.mark.parametrize('case', CASES)
def test_the_row_is_a_note_until_the_cut(case):
    assert RETIREMENTS[CASES[case][0]].stage == 'note'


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


@pytest.mark.until_cut  # the calls://, imports:// and ast:// URIs retire
@pytest.mark.parametrize('case', NOT_RETIRED)
def test_the_replacements_and_their_siblings_print_no_note(project, case):
    result = run(*NOT_RETIRED[case](project), '--format', 'json')
    assert 'deprecated' not in without_request_note_lines(result.stderr), result.stderr
    assert not _own_retired(json.loads(result.stdout))


@pytest.mark.until_cut  # depends:// retires
def test_depends_root_notes_its_own_scheme_not_the_calls_parameter(project):
    """depends:// is retired itself (BACK-1054 S6), but its ?root= is not calls' ?root=: the one
    note is the scheme's."""
    result = run(f'depends://{project}?root={project}', '--format', 'json')
    assert [w['field'] for w in _retired(json.loads(result.stdout))] == ['scheme:depends']
    assert 'deprecated' not in result.stderr  # the JSON carries the one note (BACK-2659)


# A spelling whose request also uses a broader retired row is refused by that row first at the cut: ?show= itself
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
        monkeypatch.setitem(RETIREMENTS, row, Retirement(entry.old, entry.replacement, 'error'))
    result = run(*argv(project), '--format', 'json')
    assert result.returncode == 2
    assert f'error: {RETIREMENTS[refused].text}' in result.stderr  # the patched, error-stage row's wording
    assert (invalid_request_document(result) or {}).get('error') == RETIREMENTS[refused].text  # BACK-2627 item 3
    if refused != key:
        assert 'reveal calls' in RETIREMENTS[refused].text


# --- MCP: the note is in the tool result; reveal_trace keeps its name (decision g) -------------

MCP_CASES = {
    'trace://': ('scheme:trace', lambda p: f'trace://{p}?from=main'),
    'calls ?root=': ('param:calls.root', lambda p: f'calls://{p}?root=main'),
    'calls ?target=': ('param:calls.target', lambda p: f'calls://{p}?target=helper'),
    'calls ?modules': ('param:calls.modules', lambda p: f'calls://{p}?modules'),
    'ast ?calls=': ('param:ast.calls', lambda p: f'ast://{p}?calls=helper'),
}


@pytest.mark.until_cut  # reveal_query and these spellings retire
@pytest.mark.parametrize('case', MCP_CASES)
def test_mcp_reveal_query_returns_the_note_with_the_answer(monkeypatch, project, case, capsys):
    pytest.importorskip('mcp')
    from reveal.mcp_server import reveal_query
    key, uri = MCP_CASES[case]
    uri = uri(project)
    capsys.readouterr()
    out = reveal_query(uri)
    assert capsys.readouterr().err == ''
    text = RETIREMENTS[key].text if key in RETIREMENTS else f'<no {key} row>'
    scheme, own = _request_scheme(uri), _says_own_note(key, [uri])
    assert out.count(f'[note: {text}]') == int(own), out
    assert (without_mcp_request_note(out) != without_mcp_tool_note(out)) is bool(scheme), out
    doc = json.loads(reveal_query(uri, provenance=True))
    assert [w['field'] for w in _retired(doc) if not is_tool_note(w)] == [key] * own + [f'request:{scheme}'] * bool(scheme)
    with monkeypatch.context() as m:
        _unretired(m, key)
        base = reveal_query(uri)
    assert out.startswith(without_mcp_request_note(base).rstrip('\n'))


@pytest.mark.until_cut  # mcp:reveal_trace retires
def test_mcp_reveal_trace_answers_with_the_note_naming_reveal_run(project):
    pytest.importorskip('mcp')
    from reveal.mcp_server import reveal_trace
    out = reveal_trace(project, 'main')
    assert out.startswith('Trace: main')
    assert out.count('[note: ') == 1 and f"[note: {RETIREMENTS['mcp:reveal_trace'].text}]" in out


def test_mcp_reveal_trace_and_the_server_instructions_point_at_calls():
    pytest.importorskip('mcp')
    from reveal.mcp_server import mcp, reveal_trace
    doc = reveal_trace.__doc__ or ''
    # BACK-2713: taught as the subcommand on reveal_run, the one spelling (D20), not as a calls:// query.
    assert "reveal_run(['calls'" in doc and "'--callees'" in doc, doc
    item6 = next(line for line in mcp.instructions.split('\n') if line.startswith('6. '))
    assert "reveal_run(['calls'" in item6 and "'--callees'" in item6, item6
