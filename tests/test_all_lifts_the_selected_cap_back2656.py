"""``--all`` lifts the cap of the selected answer only (Scott 2026-11-18, COMMAND_MODEL "Applicability", BACK-2656).

On an answer with no row cap the request is already every row: ``--all`` is satisfied, so it answers exactly as
without it, exit 0 and no note (never exit 2, never an unused-flag note), on every declared noun, on the URI and the
subcommand. On an answer with a cap it lifts that cap. One shared rule: the cap ``--all`` binds is the selected
answer's, judged with the answer's own declarations (``ParamSpec.answers``), never a per-noun special case.
"""
import json

import pytest

from conftest import _run_reveal_direct
from reveal.cli.invocation import COMMANDS, RETIREMENTS
from reveal.utils.query_parser import query_key
from test_vocabulary_conformance_back2654 import (ANSWER_TARGETS, BASE, NOUNS, TARGETS, _answers, _run,  # noqa: F401
                                                  _spec_for, workspace)

_ALL_NOTES = ('unused_flag', 'unused_query_param', 'control_unread_by_data')


def _doc(run):
    return json.loads(run.out) if run.out.strip().startswith('{') else {}


def _all_noted(run):
    """Whether *run* says --all (or a control it injected) went unused."""
    warnings = (_doc(run).get('meta') or {}).get('warnings') or []
    if any((w.get('code') or w.get('type')) in _ALL_NOTES for w in warnings):
        return True
    return '--all' in run.err and ('no effect' in run.err or 'not read' in run.err)


def _without_volatile(doc):
    doc = json.loads(json.dumps(doc))
    for key in ('execution', 'timing', 'elapsed', 'generated_at'):
        doc.pop(key, None)
    meta = doc.get('meta') if isinstance(doc.get('meta'), dict) else {}
    meta.pop('timing', None)
    return doc


def _cases():
    for noun in sorted(set(NOUNS) - {'stats'}):
        for target in ANSWER_TARGETS.get(noun, (TARGETS.get(noun, 'proj'),)):
            for label, parts in _answers(noun):
                yield pytest.param(noun, target, parts, id=f'{noun}-{target or "root"}-{label}')


def _argv(noun, target, parts):
    """The answer in current spellings, flags read from the declarations; None where only a retiring spelling asks it
    (a retired twin, a legacy operation such as Claude search or Calls root)."""
    if f'scheme:{noun}' in RETIREMENTS or any(f'param:{noun}.{query_key(part)}' in RETIREMENTS for part in parts):
        return None
    if noun not in COMMANDS:  # a resource with no subcommand: its URI, which spells no query, is current
        assert not parts, (noun, parts)
        return (f'{noun}://{target}',)
    argv = [noun, target] if target else [noun]
    for part in parts:
        key, _, value = part.partition('=')
        spec = _spec_for(noun, key)
        flag = spec.cli.flags[0]
        argv += [flag] if spec.type == 'boolean' and value == 'true' else [f'{flag}={value}']
    return tuple(argv)


def _assert_all_is_quiet(*argv):
    plain = _run(*argv, '--format', 'json')
    if plain.rc not in (0, 1, 3):
        pytest.skip(f'not an answer on this resource: {plain.brief()}')
    lifted = _run(*argv, '--all', '--format', 'json')
    assert lifted.rc == plain.rc, (lifted.brief(), plain.brief())
    assert not _all_noted(lifted), lifted.brief()


@pytest.mark.parametrize('noun,target,parts', [case for case in _cases() if _argv(*case.values) is not None])
def test_all_never_refuses_or_notes_an_answer(workspace, noun, target, parts):  # noqa: F811
    """Every answer of every declared noun: --all answers (no exit 2) and says nothing about itself; where the answer
    has no cap it is the same answer as without --all."""
    _assert_all_is_quiet(*_argv(noun, target, parts))


@pytest.mark.until_cut
@pytest.mark.parametrize('noun,target,parts', list(_cases()))
def test_all_never_refuses_or_notes_a_query_string_answer(workspace, noun, target, parts):  # noqa: F811
    """The same on the retiring URI request, which is also the one spelling of the retiring answers."""
    _assert_all_is_quiet(f'{noun}://{target}' + (f"?{'&'.join(parts)}" if parts else ''))


# --- positive controls: a capped answer has its cap lifted ------------------------------------------------------

@pytest.fixture
def many(tmp_path, monkeypatch):
    """Twelve functions each called once, and twelve modules each imported once: more rows than any default cap."""
    names = [f'f{index:02d}' for index in range(12)]
    body = ''.join(f'def {name}():\n    return 1\n\n\n' for name in names)
    body += 'def main():\n' + ''.join(f'    {name}()\n' for name in names)
    (tmp_path / 'app.py').write_text(body, encoding='utf-8')
    for name in names:
        (tmp_path / f'm{name}.py').write_text('X = 1\n', encoding='utf-8')
    (tmp_path / 'hub.py').write_text(''.join(f'import m{name}\n' for name in names), encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _rows(*argv):
    run = _run_reveal_direct(*argv, '--format', 'json')
    assert run.returncode == 0, (argv, run.stderr)
    doc = json.loads(run.stdout)
    assert not [w for w in doc['meta'].get('warnings', []) if w.get('code') in _ALL_NOTES], doc['meta']
    return doc


def _assert_lifts_the_ranking_cap(*form):
    capped, lifted = _rows(*form), _rows(*form, '--all')
    assert len(capped['entries']) == 10 < len(lifted['entries'])  # the ranking's default cap is 10


def _assert_same_answer_with_all(*form):
    plain, lifted = _rows(*form), _rows(*form, '--all')
    assert _without_volatile(lifted) == _without_volatile(plain)


def test_all_lifts_the_calls_ranking_cap(many):
    _assert_lifts_the_ranking_cap('calls', '.', '--sort=-callers')


@pytest.mark.until_cut
def test_all_lifts_the_calls_ranking_cap_of_the_query_string(many):
    _assert_lifts_the_ranking_cap('calls://.?sort=-callers')


@pytest.mark.parametrize('form', [('calls', '.', '--callers', 'f01'), ('calls', '.', '--callees', 'main')])
def test_all_is_quiet_on_a_short_calls_answer(many, form):
    _assert_same_answer_with_all(*form)


@pytest.mark.until_cut
@pytest.mark.parametrize('form, rows', [('calls://.?callers=f01', 'levels'), ('calls://.?callees=main', 'matches'),
                                        ('calls://.?modules', None)])
def test_all_is_quiet_on_a_short_query_string_calls_answer(many, form, rows):
    """Callers and callees read --limit (BACK-2986), so their request note names the --limit 0 that --all binds: their
    rows are compared. The module graph has no cap: the whole answer is."""
    if rows is None:
        _assert_same_answer_with_all(form)
    else:
        assert _rows(form, '--all')[rows] == _rows(form)[rows] != []


def _assert_all_on_imports(*form):
    """The fan-in ranking shows every row unless limit caps it: --all answers that, with no note (it was noted
    unused); the other views have no row cap."""
    plain, lifted = _rows(*form), _rows(*form, '--all')
    assert _without_volatile(lifted) == _without_volatile(plain)
    if 'fan' in ' '.join(form):
        assert len(lifted['entries']) == lifted['total'] > 10


@pytest.mark.parametrize('form', [('imports', '.', '--sort=-fan-in'), ('imports', '.'), ('imports', '.', '--circular')])
def test_all_on_imports_answers_every_row_quietly(many, form):
    _assert_all_on_imports(*form)


@pytest.mark.until_cut
@pytest.mark.parametrize('form', [('imports://.?sort=-fan-in',), ('imports://.',)])
def test_all_on_a_query_string_imports_answers_every_row_quietly(many, form):
    _assert_all_on_imports(*form)


@pytest.fixture
def json_files(tmp_path, monkeypatch):
    (tmp_path / 'data.json').write_text('{"a": 1}', encoding='utf-8')
    (tmp_path / 'rows.json').write_text('[{"n": 1}, {"n": 2}]', encoding='utf-8')
    monkeypatch.chdir(tmp_path)


@pytest.mark.parametrize('form', [('json', 'data.json'), ('json://data.json',), ('json://rows.json',),
                                  ('json', 'rows.json', '--view', 'keys')])
def test_all_is_quiet_on_json(json_files, form):
    _assert_same_answer_with_all(*form)


@pytest.mark.until_cut
def test_all_is_quiet_on_a_query_string_json_answer(json_files):
    _assert_same_answer_with_all('json://rows.json?view=keys')


def test_all_beside_a_different_cap_still_conflicts(many):
    run = _run_reveal_direct('calls', '.', '--sort=-callers', '--limit', '3', '--all', '--format', 'json')
    assert run.returncode == 2 and '--all' in run.stderr, run.stderr
