"""calls gains ?callers=, a callee walk at depth, --detail, a stated walk rule and its declines
(BACK-2066 slice C2; BACK-2102).

- ``?callers=NAME`` is the callers mode; ``?target=`` is the same mode under its older name and
  answers identically. ``callers=FILE:NAME`` and ``callers&detail`` are rejected (exit 2): the
  callers index has no file filter and no per-caller detail.
- ``?callees=NAME|FILE:NAME&depth=N``: depth 1 keeps the per-definition call lists; depth 2-5 walks
  level by level (``walk_callees``) under the same ``calls_callees`` type, with a ``walk_rule``
  in JSON and a ``Rule:`` line in text. ``detail`` adds params and effects.
- W-CALLS-9 declines callee walks beyond depth 1 and ``detail`` (no oracle scores them);
  a language with no recall snapshot gets ``confidence: null`` and is named (W-CALLS-10).
- A complete answer for a name with no definition exits 2; lost evidence exits 3.
- Callees text shows ``scope_hidden`` (it printed only required-loss warnings).
- ``path:name`` shorthand with an explicit mode exits 2 (it silently answered the mode, BACK-2102).

Asked as the noun's flags (D20): ``calls proj --callees main --depth 2 --detail full`` (a bare ``detail`` is
``--detail full``, ``rank=callers`` is ``--sort=-callers``, ``builtins=true`` is ``--builtins``). The calls:// URI and
``?target=`` retire at the cut: the tests about them carry ``until_cut``.
"""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from conftest import _run_reveal_direct as run
from conftest import without_request_notes

APP = '''\
import os
from pkg.util import fmt


def helper(x, y=1):
    return open(x)


def main(key):
    helper(key)
    run(key)


def run(key):
    helper(os.getenv(key))
    fmt(key)


def lonely():
    return 1
'''

UTIL = '''\
import requests


def fmt(x):
    leaf()
    return requests.get(str(x))


def leaf():
    return 0
'''

ELIXIR = '''\
defmodule M do
  def run(x) do
    helper(x)
  end

  def helper(y), do: y
end
'''

HINT = 'entries hidden by .gitignore (use --respect-gitignore off to show)'
NOT_MEASURED = 'not measured in any language'


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    root = tmp_path / 'proj'
    (root / 'pkg').mkdir(parents=True)
    (root / 'app.py').write_text(APP, encoding='utf-8')
    (root / 'pkg' / '__init__.py').write_text('', encoding='utf-8')
    (root / 'pkg' / 'util.py').write_text(UTIL, encoding='utf-8')
    return root


def jrun(*args):
    result = run(*args, '--format', 'json', '--respect-gitignore=off')
    return result, json.loads(result.stdout) if result.stdout.strip() else None


def warning_codes(answer):
    return [w.get('code') for w in answer['meta']['warnings']]


def edge_set(levels):
    return [(level['level'], edge['caller'], edge['callee'], edge['resolved'], edge.get('expanded'))
            for level in levels for edge in level['callees']]


# --- callers: the new name for target -------------------------------------------------------

@pytest.mark.until_cut
@pytest.mark.parametrize('extra', ['', '&depth=2'])
def test_callers_answers_exactly_like_target(project, extra):
    new, new_json = jrun(f'calls://proj?callers=helper{extra}')
    old, old_json = jrun(f'calls://proj?target=helper{extra}')
    assert new.returncode == old.returncode == 0, (new.stderr, old.stderr)
    # ?target= is retired (slice D), and a URI request says one request note (BACK-2716) that replaces its per-spelling note:
    # both spellings render the same canonical request, so the whole answers are equal.
    warnings = old_json['meta']['warnings']
    notes = [w for w in warnings if w.get('code') == 'retired_spelling']
    assert [w['field'] for w in notes] == ['request:calls']
    assert f'--callers helper' in notes[0]['message']
    assert new_json == old_json
    assert new_json['type'] == 'calls_query' and new_json['total_callers'] == 2
    assert old.stderr == new.stderr  # the JSON carries the note (BACK-2659)


def test_callers_subcommand_flag_equals_the_api_noun_form(project):
    from reveal import api
    cli, cli_json = jrun('calls', 'proj', '--callers', 'helper', '--provenance')
    assert cli.returncode == 0, cli.stderr
    assert cli_json['execution'].pop('command').startswith('reveal calls proj --callers helper')
    del cli_json['execution']
    assert cli_json['type'] == 'calls_query' and cli_json['total_callers'] == 2
    assert cli_json == api.query('calls', 'proj', callers='helper', respect_gitignore='off')


@pytest.mark.until_cut
def test_callers_subcommand_flag_equals_the_uri(project):
    cli, cli_json = jrun('calls', 'proj', '--callers', 'helper', '--provenance')
    uri, uri_json = jrun('calls://proj?callers=helper', '--provenance')
    assert cli.returncode == uri.returncode == 0, (cli.stderr, uri.stderr)
    assert cli_json['execution'].pop('command').startswith('reveal calls proj --callers helper')
    assert uri_json['execution'].pop('command').startswith('reveal calls://proj?callers=helper')
    assert cli_json == without_request_notes(uri_json)  # the URI request's own note (BACK-2716)


def test_callers_is_one_mode_selector(project):
    result, answer = jrun('calls', 'proj', '--callers', 'helper', '--callees', 'main')
    assert result.returncode == 2, result.stderr
    assert 'one answer per request' in answer['error'] and 'callers' in answer['error']  # BACK-2654 rule 17


@pytest.mark.until_cut
def test_target_is_callers_given_twice(project):
    """BACK-2654 rule 16: target translates to callers (the same answer), so beside an equal callers it is one value
    given twice (accepted once, noted) and beside a different one a conflict naming both (it was a second mode)."""
    once, answer = jrun('calls://proj?callers=helper&target=helper')
    alone, expected = jrun('calls://proj?callers=helper')
    assert once.returncode == alone.returncode == 0
    assert answer['total_callers'] == expected['total_callers'] and answer['target'] == expected['target']
    clash, rejected = jrun('calls://proj?callers=helper&target=main')
    assert clash.returncode == 2 and 'callers' in rejected['error'] and 'target' in rejected['error']


@pytest.mark.parametrize('argv', [('calls', 'proj', '--callers', 'app.py:helper'),
                                  pytest.param(('calls://proj?target=app.py:helper',), marks=pytest.mark.until_cut)])
def test_callers_rejects_a_file_selector(project, argv):
    result, answer = jrun(*argv)
    assert result.returncode == 2, result.stderr
    assert 'FILE:NAME' in answer['error']


@pytest.mark.parametrize('argv', [('calls', 'proj', '--callers', 'helper', '--detail', 'full'),
                                  pytest.param(('calls://proj?target=helper&detail=true',), marks=pytest.mark.until_cut),
                                  ('calls', 'proj', '--sort=-callers', '--detail', 'full')])
def test_detail_outside_callees_is_rejected(project, argv):
    # detail is declared read by the callees answer only (BACK-2656): the shared refusal names where it is read.
    result, answer = jrun(*argv)
    assert result.returncode == 2, result.stderr
    assert "control 'detail' is not read by this answer" in answer['error']
    assert 'detail is read by: calls_callees' in answer['error']


def test_callers_detail_subcommand_is_rejected(project):
    result = run('calls', 'proj', '--callers', 'helper', '--detail', 'full')
    assert result.returncode == 2, result.stderr
    assert "control 'detail' is not read by this answer" in result.stderr


# --- callees at depth -----------------------------------------------------------------------

def test_callees_depth_two_lists_the_walkers_edges(project):
    from reveal.adapters.calls.index import callee_levels, walk_callees
    result, answer = jrun('calls', 'proj', '--callees', 'main', '--depth', '2')
    assert result.returncode == 0, result.stderr
    assert answer['type'] == 'calls_callees'
    assert answer['depth'] == 2
    walk = callee_levels(walk_callees(str(project), 'main', depth=2))
    assert edge_set(answer['levels']) == edge_set(walk['levels'])
    assert edge_set(answer['levels']) == [
        (1, 'main', 'helper', True, True), (1, 'main', 'run', True, True),
        (2, 'run', 'helper', True, False), (2, 'run', 'os.getenv', False, False), (2, 'run', 'fmt', True, False)]
    for key in ('total_edges', 'total_resolved', 'total_unresolved', 'total_ambiguous'):
        assert answer[key] == walk[key], key
    assert (answer['total_edges'], answer['total_resolved'], answer['total_unresolved']) == (5, 4, 1)
    names = [(d['name'], d['level']) for d in answer['definitions']]
    assert names == [('main', 0), ('helper', 1), ('run', 1), ('fmt', 2)]
    # The per-definition call lists stay: the depth-1 view of the same answer.
    assert [(m['function'], m['calls']) for m in answer['matches']] == [('main', ['helper', 'run'])]
    assert answer['total_calls'] == 2
    assert 'applies to ?target and ?root only' not in result.stderr


def test_callees_depth_one_keeps_the_per_definition_answer(project):
    result, answer = jrun('calls', 'proj', '--callees', 'main')
    assert result.returncode == 0, result.stderr
    # The a7d949eb answer plus the walk_rule every callers/callees answer states (ground rule 4).
    assert set(answer) == {'contract_version', 'type', 'source', 'source_type', 'meta', 'target',
                           'matches', 'total_calls', '_builtins_hidden', 'path', 'walk_rule'}
    assert answer['walk_rule']['depth'] == 1
    explicit, explicit_answer = jrun('calls', 'proj', '--callees', 'main', '--depth', '1')
    assert explicit.returncode == 0 and explicit_answer == answer


def test_callees_builtins_toggle_reaches_the_walk(project):
    hidden = jrun('calls', 'proj', '--callees', 'main', '--depth', '2')[1]
    shown = jrun('calls', 'proj', '--callees', 'main', '--depth', '2', '--builtins')[1]
    assert ('helper', 'open') not in {(e['caller'], e['callee']) for lvl in hidden['levels'] for e in lvl['callees']}
    assert ('helper', 'open') in {(e['caller'], e['callee']) for lvl in shown['levels'] for e in lvl['callees']}
    assert shown['walk_rule']['builtins'] == 'included' and hidden['walk_rule']['builtins'] == 'hidden'


def test_callees_file_selector_picks_one_files_definitions(project):
    (project / 'other.py').write_text('def fmt(v):\n    return v.upper()\n', encoding='utf-8')
    result, answer = jrun('calls', 'proj', '--callees', 'pkg/util.py:fmt')
    assert result.returncode == 0, result.stderr
    assert answer['target'] == 'pkg/util.py:fmt'
    assert [(Path(m['file']).name, m['calls']) for m in answer['matches']] == [('util.py', ['leaf', 'requests.get'])]
    walked, walked_answer = jrun('calls', 'proj', '--callees', 'pkg/util.py:fmt', '--depth', '2')
    assert walked.returncode == 0, walked.stderr
    assert [Path(d['file']).name for d in walked_answer['definitions'] if d['level'] == 0] == ['util.py']


def test_callees_depth_text_is_a_tree_with_its_rule(project):
    result = run('calls', 'proj', '--callees', 'main', '--depth', '2', '--respect-gitignore=off')
    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    assert any(line.startswith('Rules: --format json (walk_rule.text, meta.warnings)') for line in lines), result.stdout
    assert any('helper' in line and '(expanded above)' in line for line in lines), result.stdout
    assert any('os.getenv' in line and '[external]' in line for line in lines), result.stdout
    walked = jrun('calls', 'proj', '--callees', 'main', '--depth', '2')[1]
    assert NOT_MEASURED in ' '.join(w['message'] for w in walked['meta']['warnings'])


# --- detail ---------------------------------------------------------------------------------

def test_detail_adds_params_and_effects(project):
    result, answer = jrun('calls', 'proj', '--callees', 'main', '--depth', '2', '--detail', 'full')
    assert result.returncode == 0, result.stderr
    by_name = {d['name']: d for d in answer['definitions']}
    assert by_name['main']['params'] == ['key']
    assert by_name['helper']['params'] == ['x', 'y']
    assert by_name['helper']['effects'] == ['file:open']
    assert by_name['run']['effects'] == ['env:getenv']
    plain = jrun('calls', 'proj', '--callees', 'main', '--depth', '2')[1]
    assert all('params' not in d and 'effects' not in d for d in plain['definitions'])


def test_detail_at_depth_one_walks_one_level(project):
    result, answer = jrun('calls', 'proj', '--callees', 'helper', '--detail', 'full')
    assert result.returncode == 0, result.stderr
    assert answer['depth'] == 1
    assert [(d['name'], d['params'], d['effects']) for d in answer['definitions']] == [('helper', ['x', 'y'], ['file:open'])]
    text = run('calls', 'proj', '--callees', 'helper', '--detail', 'full', '--respect-gitignore=off')
    assert text.returncode == 0, text.stderr
    assert 'params: x, y' in text.stdout and 'effects: file:open' in text.stdout


# --- the rule and the declines ---------------------------------------------------------------

def test_walk_rule_states_the_callee_walk(project):
    answer = jrun('calls', 'proj', '--callees', 'main', '--depth', '3')[1]
    rule = answer['walk_rule']
    assert rule['direction'] == 'callees'
    assert rule['expansion'] == 'by_definition_shallowest'
    assert rule['edges'] == 'every_call_site_per_definition'
    assert rule['resolution'] == ['language_family', 'same_file_or_import', 'ambiguous']
    assert rule['depth'] == 3 and rule['builtins'] == 'hidden'
    assert rule['measured'] == {'depth_1': True, 'beyond_depth_1': False, 'detail': False}
    assert rule['unmeasured_languages'] == []
    assert rule['text'].startswith('Rule: callees')


@pytest.mark.parametrize('flags', [('--callees', 'main', '--depth', '2'), ('--callees', 'helper', '--detail', 'full')])
def test_w_calls_9_declines_unmeasured_walks(project, flags):
    result, answer = jrun('calls', 'proj', *flags)
    assert result.returncode == 0, result.stderr
    declines = [w for w in answer['meta']['warnings'] if w.get('code') == 'W-CALLS-9']
    assert len(declines) == 1 and NOT_MEASURED in declines[0]['message']
    text = run('calls', 'proj', *flags, '--respect-gitignore=off')
    assert text.stdout.count(NOT_MEASURED) == (1 if '--detail' in flags else 0)
    assert 'meta.warnings' in text.stdout


@pytest.mark.parametrize('flags', [('--callees', 'main'), ('--callers', 'helper'), ('--callers', 'helper', '--depth', '2')])
def test_measured_answers_carry_no_decline(project, flags):
    result, answer = jrun('calls', 'proj', *flags)
    assert result.returncode == 0, result.stderr
    assert 'W-CALLS-9' not in warning_codes(answer) and 'W-CALLS-10' not in warning_codes(answer)
    assert isinstance(answer['meta']['confidence'], float)


@pytest.mark.parametrize('with_python', [False, True])
def test_unmeasured_language_gets_null_confidence_and_is_named(project, with_python):
    root = project / 'ex'
    root.mkdir()
    (root / 'm.ex').write_text(ELIXIR, encoding='utf-8')
    if with_python:
        (root / 'p.py').write_text('def run():\n    return 1\n', encoding='utf-8')
    result, answer = jrun('calls', 'proj/ex', '--callees', 'run')
    assert result.returncode == 0, result.stderr
    # The envelope omits a None confidence (ResultBuilder.create_meta), as for known loss.
    assert 'confidence' not in answer['meta']
    declines = [w for w in answer['meta']['warnings'] if w.get('code') == 'W-CALLS-10']
    assert len(declines) == 1 and declines[0]['languages'] == ['elixir']
    assert 'elixir' in declines[0]['message']
    text = run('calls', 'proj/ex', '--callees', 'run', '--respect-gitignore=off')
    assert 'elixir' in text.stdout and 'no recall snapshot' in text.stdout
    walked = jrun('calls', 'proj/ex', '--callees', 'run', '--depth', '2')[1]
    assert walked['walk_rule']['unmeasured_languages'] == ['elixir']


def test_the_snapshot_languages_are_the_confidence_table():
    from reveal.adapters.calls.confidence import SNAPSHOT_LANGUAGES
    from reveal.defaults import CALL_GRAPH_EXTRACTION_CONFIDENCE
    assert SNAPSHOT_LANGUAGES == frozenset(CALL_GRAPH_EXTRACTION_CONFIDENCE)


# --- absent names ---------------------------------------------------------------------------

@pytest.mark.parametrize('flags', [('--callees', 'nothere'), ('--callees', 'nothere', '--depth', '2'), ('--callers', 'nothere'),
                                   ('--callers', 'nothere', '--depth', '2'), ('--callees', 'app.py:fmt')])
def test_absent_name_exits_two_and_keeps_the_answer(project, flags):
    result, answer = jrun('calls', 'proj', *flags)
    assert result.returncode == 2, result.stderr
    assert answer['type'] in ('calls_query', 'calls_callees')
    assert 'not found in' in answer['error'] and 'not found in' in result.stderr
    assert 'Traceback' not in result.stderr


@pytest.mark.parametrize('name', ['lonely', 'getenv'])
def test_a_defined_or_called_name_is_not_absent(project, name):
    # lonely is defined and never called; getenv has a call site and no definition here.
    result, answer = jrun('calls', 'proj', '--callers', name)
    assert result.returncode == 0, result.stderr
    assert 'error' not in answer


def test_absent_name_with_lost_evidence_exits_three(project, monkeypatch):
    lost = project / 'lost'
    lost.mkdir()
    (lost / 'gone.py').write_text('def nothere():\n    return 1\n', encoding='utf-8')
    real = os.scandir

    def scandir(path='.'):
        if Path(path).resolve() == lost.resolve():
            raise PermissionError(13, 'denied for the test', str(path))
        return real(path)

    monkeypatch.setattr(os, 'scandir', scandir)
    for mode in ('--callees', '--callers'):
        result, answer = jrun('calls', 'proj', mode, 'nothere')
        assert result.returncode == 3, (mode, result.stderr)
        assert 'error' not in answer


def test_mcp_run_answers_an_absent_name_as_the_cli_does_and_a_present_one_answers(project):
    """reveal_run has the CLI's exit meaning: an absent name (exit 2) is a tool error carrying the CLI's message."""
    pytest.importorskip('mcp')
    from reveal.mcp_server import _ToolFailure, reveal_run
    absent = reveal_run(['calls', project.as_posix(), '--callees', 'nothere'])
    assert isinstance(absent, _ToolFailure) and "Function 'nothere' not found in" in str(absent), str(absent)
    as_json = reveal_run(['calls', project.as_posix(), '--callers', 'nothere', '--format', 'json', '--provenance'])
    assert isinstance(as_json, _ToolFailure)
    assert f'"error": "Function \'nothere\' not found in {project.as_posix()}"' in str(as_json), str(as_json)
    usage = reveal_run(['calls', project.as_posix(), '--callers', 'helper', '--detail', 'full'])
    assert isinstance(usage, _ToolFailure) and "control 'detail' is not read by this answer" in str(usage)
    present = reveal_run(['calls', project.as_posix(), '--callers', 'helper'])
    assert not isinstance(present, _ToolFailure)
    assert 'Callers of: helper' in present


@pytest.mark.until_cut
def test_mcp_absent_name_keeps_its_empty_answer_and_a_present_one_answers(project):
    # reveal_query returned the empty answer for an absent name before exit 2 existed; the same
    # compatibility trace's absence has keeps it (mcp_server._trace_absence_compatibility).
    pytest.importorskip('mcp')
    from reveal.mcp_server import _ToolFailure, reveal_query
    absent = reveal_query(f'calls://{project.as_posix()}?callees=nothere')
    assert not isinstance(absent, _ToolFailure)
    assert "No definition of 'nothere' found" in absent
    as_json = json.loads(reveal_query(f'calls://{project.as_posix()}?callers=nothere', provenance=True))
    assert as_json['error'] == f"Function 'nothere' not found in {project.as_posix()}"
    usage = reveal_query(f'calls://{project.as_posix()}?callers=helper&detail')
    assert isinstance(usage, _ToolFailure) and "control 'detail' is not read by this answer" in str(usage)
    present = reveal_query(f'calls://{project.as_posix()}?callers=helper')
    assert not isinstance(present, _ToolFailure)
    assert 'Callers of: helper' in present


# --- callees text shows every disclosure ----------------------------------------------------

@pytest.mark.skipif(shutil.which('git') is None, reason='git not installed')
def test_callees_text_says_what_gitignore_hid(tmp_path, monkeypatch):
    monkeypatch.setenv('GIT_CONFIG_GLOBAL', os.devnull)
    root = tmp_path / 'repo'
    (root / 'gen').mkdir(parents=True)
    subprocess.run(['git', '-C', str(root), 'init', '-q'], check=True, capture_output=True, timeout=30)
    (root / '.gitignore').write_text('gen/\n', encoding='utf-8')
    (root / 'gen' / 'a.py').write_text(APP, encoding='utf-8')
    for depth in ('1', '2'):
        result = run('calls', (root / 'gen').as_posix(), '--callees', 'main', '--depth', depth)
        assert result.returncode == 0, result.stderr  # hidden is not absent
        assert result.stdout.count(HINT) == 1, result.stdout


# --- BACK-2102: path:name shorthand with an explicit mode -----------------------------------

@pytest.mark.parametrize('flags', [('--callees', 'helper'), ('--callers', 'helper'), ('--sort=-callers',)])
def test_shorthand_with_an_explicit_mode_is_rejected(project, flags):
    result, answer = jrun('calls', 'proj/app.py:main', *flags)
    assert result.returncode == 2, result.stderr
    assert 'app.py:main' in answer['error'] and 'one mode per request' in answer['error']


def test_shorthand_alone_still_selects_callers(project):
    result, answer = jrun('calls', 'proj/app.py:helper')
    assert result.returncode == 0, result.stderr
    assert (answer['type'], answer['target'], answer['total_callers']) == ('calls_query', 'helper', 2)


# --- depth on a mode that takes none (BACK-1504 warned; BACK-2656 refuses it) ----------------

def test_depth_with_a_mode_that_takes_none_is_refused(project):
    result = run('calls', 'proj', '--sort=-callers', '--depth', '2', '--respect-gitignore=off')
    assert result.returncode == 2, result.stderr
    assert "control 'depth' is not read by this answer (calls_ranking" in result.stderr
    assert 'depth is read by: calls_query, calls_callees, calls_callees_recursive' in result.stderr


# --- the preferred option: a rule on every callers and callees answer ------------------------

@pytest.mark.parametrize('flags', [('--callers', 'helper'), ('--callers', 'helper', '--depth', '2')])
def test_walk_rule_states_the_callers_walk(project, flags):
    answer = jrun('calls', 'proj', *flags)[1]
    rule = answer['walk_rule']
    assert rule['direction'] == 'callers' and rule['match'] == 'bare_name_or_import_alias'
    assert rule['measured'] == {'depth_1': True, 'depth_2': True, 'beyond_depth_2': False}
    assert rule['text'].startswith('Rule: callers whose body calls helper by bare name or import alias')
    text = run('calls', 'proj', *flags, '--respect-gitignore=off')
    assert [line for line in text.stdout.splitlines() if line.startswith('Rules: ')] == ['Rules: --format json (walk_rule.text, meta.warnings)']


def test_depth_one_callees_text_states_its_rule_and_every_warning(project):
    text = run('calls', 'proj', '--callees', 'main', '--respect-gitignore=off')
    assert any(line.startswith('Rules: --format json (walk_rule.text, meta.warnings)') for line in text.stdout.splitlines())
    assert 'meta.warnings' in text.stdout  # W-CALLS-1 stays in JSON at the named location


# --- W-CALLS-10 names only languages that produce call sources ------------------------------
# A .sh, .sql, .graphql or .proto file yields no call edge, so it must not withhold the
# confidence of a TypeScript answer; an Elixir file yields call sources nothing has measured.

TS_APP = 'export function run(x: number) {\n  return helper(x);\n}\n\nfunction helper(y: number) {\n  return y;\n}\n'
NO_CALL_FILES = {'build.sh': 'f() {\n  g\n}\ng() {\n  ls\n}\n', 'schema.sql': 'SELECT count(*) FROM t;\n',
                 'api.graphql': 'type Q { a: Int }\n', 'msg.proto': 'syntax = "proto3";\nmessage M { int32 a = 1; }\n'}


def _ts_project(root, extra):
    root.mkdir()
    (root / 'app.ts').write_text(TS_APP, encoding='utf-8')
    for name, text in extra.items():
        (root / name).write_text(text, encoding='utf-8')
    return root


@pytest.mark.parametrize('name', sorted(NO_CALL_FILES))
def test_a_language_without_call_sources_keeps_the_confidence(project, name):
    _ts_project(project / 'ts', {name: NO_CALL_FILES[name]})
    result, answer = jrun('calls', 'proj/ts', '--callees', 'run')
    assert result.returncode == 0, result.stderr
    assert 'W-CALLS-10' not in warning_codes(answer)
    assert isinstance(answer['meta'].get('confidence'), float)


def test_a_call_source_language_without_a_snapshot_withholds_it(project):
    _ts_project(project / 'ts', {'m.ex': ELIXIR})
    result, answer = jrun('calls', 'proj/ts', '--callees', 'run')
    assert result.returncode == 0, result.stderr
    assert 'confidence' not in answer['meta']
    declines = [w for w in answer['meta']['warnings'] if w.get('code') == 'W-CALLS-10']
    assert len(declines) == 1 and declines[0]['languages'] == ['elixir']


# Each registered language without a snapshot whose grammar has a call node kind, written as a
# function calling another: the declared set is exactly those whose extractor then yields a call.
CALL_GRAMMAR_FIXTURES = {
    'elixir': ('m.ex', ELIXIR),
    'objc': ('m.m', 'int helper(int x) { return x; }\nint run(int x) { return helper(x); }\n'),
    'erlang': ('m.erl', '-module(m).\nrun(X) -> helper(X).\nhelper(Y) -> Y.\n'),
    'ocaml': ('m.ml', 'let helper x = x\nlet run x = helper x\n'),
    'r': ('m.r', 'helper <- function(x) { x }\nrun <- function(x) { helper(x) }\n'),
    'verilog': ('m.sv', 'module top;\n  function int helper(int x); return x; endfunction\n'
                        '  function int run(int x); return helper(x); endfunction\nendmodule\n'),
    'hcl': ('main.tf', 'locals {\n  a = upper("x")\n}\n'),
}


def _registered_languages():
    from reveal.registry import TREESITTER_EXTENSION_MAP, get_analyzer_mapping, language_for_extension
    exts = set(get_analyzer_mapping()) | set(TREESITTER_EXTENSION_MAP)
    return {lang for lang in map(language_for_extension, exts) if lang}


def _grammar_has_call_nodes(language):
    from tree_sitter_language_pack import get_language  # Parser.language is missing on the 1.8.1 floor
    from reveal.treesitter import CALL_NODE_TYPES
    lang = get_language(language)
    kinds = {lang.node_kind_for_id(i) for i in range(lang.node_kind_count) if lang.node_kind_is_named(i)}
    return bool(kinds & CALL_NODE_TYPES)


def test_unmeasured_call_source_languages_are_pinned_against_the_extractors(tmp_path):
    from reveal.adapters.ast.analysis import call_sources, collect_structures
    from reveal.adapters.calls.confidence import SNAPSHOT_LANGUAGES, UNMEASURED_CALL_SOURCE_LANGUAGES
    from reveal.core import treesitter_parse
    # Only kotlin and zig fill calls outside the CALL_NODE_TYPES walk; both have a snapshot.
    candidates = sorted(lang for lang in _registered_languages() - SNAPSHOT_LANGUAGES
                        if treesitter_parse.is_downloaded(lang) and _grammar_has_call_nodes(lang))
    assert set(candidates) <= set(CALL_GRAMMAR_FIXTURES), 'a new call grammar needs a fixture here'
    producing = set()
    for lang in candidates:
        name, text = CALL_GRAMMAR_FIXTURES[lang]
        path = tmp_path / lang / name
        path.parent.mkdir()
        path.write_text(text, encoding='utf-8')
        if any(elem.get('calls') for s in collect_structures(str(path)) for elem in call_sources(s)
               if elem.get('category') in ('functions', 'methods', 'tests', 'modules')):
            producing.add(lang)
    assert 'elixir' in candidates  # positive control: the grammar check sees Elixir's `call`
    assert producing == UNMEASURED_CALL_SOURCE_LANGUAGES & set(candidates)
    # candidates only holds downloaded grammars, which differ between machines: pin against the registry
    assert UNMEASURED_CALL_SOURCE_LANGUAGES <= _registered_languages() - SNAPSHOT_LANGUAGES


def test_unmeasured_languages_pin_holds_when_a_grammar_is_not_downloaded(tmp_path, monkeypatch):
    """CI downloads fewer grammars than a dev machine: the pin must not need objc's grammar present."""
    from reveal.core import treesitter_parse
    real = treesitter_parse.is_downloaded
    monkeypatch.setattr(treesitter_parse, 'is_downloaded', lambda lang: lang != 'objc' and real(lang))
    test_unmeasured_call_source_languages_are_pinned_against_the_extractors(tmp_path)
