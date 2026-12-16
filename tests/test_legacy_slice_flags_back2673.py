"""--head/--tail/--range on a declared noun (Scott 2026-11-19, BACK-2706 and BACK-2708; COMMAND_MODEL "Flags after a
URI", BACK-2673). After a URI they sliced a noun's rows with no note while the subcommand exited 2. Where they slice
today they are a note-stage legacy modifier on both spellings, one RETIREMENTS row per flag per noun; an answer
that does not read them exits 2 on both, as applicability rules; a JSON value only the data shows is not a list
answers with the one shared warning. Claude --tail follows the same rules.

Three kinds of test (BACK-2967 note 1, BACK-2938). Lasting: each slice the flag performed is answered by the
replacement its row names (``test_the_replacement_...``), the refusal at the cut names the row's replacement
(``expects_refusal``, which sets the stage itself), and the controls that replace the flags refuse what they must.
``until_cut``: the note-stage behaviour of the flags themselves, deleted at the cut.
"""
import json

import pytest

import test_vocabulary_conformance_back2654 as C
from legacy_modifier_fixture import rich, workspace  # noqa: F401  (fixtures)
from reveal.cli.invocation import RETIREMENTS

SLICE = {'--head': (['--head', '1'], lambda rows: rows[:1]), '--tail': (['--tail', '1'], lambda rows: rows[-1:]),
         '--range': (['--range', '2-2'], lambda rows: rows[1:2])}
ALL = tuple(SLICE)
# (noun, URI, subcommand argv, the list it slices, flags that slice it)
SLICING = [
    ('ast', 'ast://proj', ['ast', 'proj'], 'results', ALL),
    ('calls', 'calls://proj?sort=-callers', ['calls', 'proj', '--sort=-callers'], 'entries', ALL),
    ('calls', 'calls://proj?callers=helper_c&depth=3', ['calls', 'proj', '--callers', 'helper_c', '--depth', '3'],
     'levels', ALL),
    ('claude', 'claude://sessions', ['claude', 'sessions'], 'recent_sessions', ('--head',)),
    ('claude', 'claude://session/my-session?view=messages', ['claude', 'session/my-session', '--view', 'messages'],
     'messages', ALL),
    ('claude', 'claude://session/my-session/workflow', ['claude', 'session/my-session/workflow'], 'workflow', ALL),
    ('git', 'git://proj', ['git', 'proj'], 'commits.recent', ALL),
    ('git', 'git://proj/mod_a.py?view=history', ['git', 'proj/mod_a.py', '--view', 'history'], 'commits', ALL),
    ('imports', 'imports://proj?sort=-fan-in', ['imports', 'proj', '--sort=-fan-in'], 'entries', ALL),
    ('imports', 'imports://proj?entrypoints', ['imports', 'proj', '--entrypoints'], 'entries', ALL),
    ('json', 'json://proj/rows.json', ['json', 'proj/rows.json'], 'value', ALL),
    ('markdown', 'markdown://proj', ['markdown', 'proj'], 'results', ALL),
    ('metrics', 'metrics://proj', ['metrics', 'proj'], 'files', ALL),
    ('pack', 'pack://proj', ['pack', 'proj'], 'files', ALL),
    ('patches', 'patches://proj', ['patches', 'proj'], 'groups', ALL),
    ('testability', 'testability://proj?min_patches=1&min_categories=1&include_unresolved=true',
     ['testability', 'proj', '--min-patches', '1', '--min-categories', '1', '--include-unresolved'],
     'patch_hotspots', ALL),
]
# (noun, URI, subcommand argv, flags): answers that never read the flags; they were noted unused or ignored in silence
NOT_READ = [
    ('git', 'git://proj/mod_a.py', ['git', 'proj/mod_a.py'], ALL),
    ('git', 'git://proj/mod_a.py?view=blame', ['git', 'proj/mod_a.py', '--view', 'blame'], ALL),
    ('git', 'git://proj?view=ownership', ['git', 'proj', '--view', 'ownership'], ALL),
    ('imports', 'imports://proj', ['imports', 'proj'], ALL),
    ('imports', 'imports://proj?unused', ['imports', 'proj', '--unused'], ALL),
    ('imports', 'imports://proj?circular', ['imports', 'proj', '--circular'], ALL),
    ('json', 'json://proj/rows.json?view=keys', ['json', 'proj/rows.json', '--view', 'keys'], ALL),
    ('json', 'json://proj/data.json?view=flatten', ['json', 'proj/data.json', '--view', 'flatten'], ALL),
    ('markdown', 'markdown://proj?view=links', ['markdown', 'proj', '--view', 'links'], ALL),
    ('markdown', 'markdown://proj?view=lint', ['markdown', 'proj', '--view', 'lint'], ALL),
    ('calls', 'calls://proj?modules', ['calls', 'proj', '--modules'], ALL),
    ('claude', 'claude://sessions', ['claude', 'sessions'], ('--range', '--tail')),
    ('claude', 'claude://session/my-session', ['claude', 'session/my-session'], ('--head', '--tail')),
]


def _at(doc, dotted):
    for part in dotted.split('.'):
        doc = doc[part]
    return doc


def _retired(doc):
    return [w['message'] for w in doc['meta'].get('warnings', []) if w.get('code') == 'retired_spelling']


def _slice_cases():
    return [pytest.param(noun, uri, sub, field, flag, id=f'{uri} {flag}')
            for noun, uri, sub, field, flags in SLICING for flag in flags]


def _unread_cases():
    return [pytest.param(noun, uri, sub, flag, id=f'{uri} {flag}') for noun, uri, sub, flags in NOT_READ for flag in flags]


@pytest.mark.until_cut
@pytest.mark.parametrize('noun,uri,sub,field,flag', _slice_cases())
def test_a_slicing_flag_answers_alike_on_both_spellings_with_its_note(rich, noun, uri, sub, field, flag):  # noqa: F811
    argv, cut = SLICE[flag]
    base = json.loads(C._run(uri, '--format', 'json').out)
    after_uri = C._run(uri, *argv, '--format', 'json')
    on_sub = C._run(*sub, *argv, '--format', 'json')
    assert after_uri.rc == 0, after_uri.brief()
    assert on_sub.rc == 0, on_sub.brief()
    doc = json.loads(after_uri.out)
    assert _at(doc, field) == cut(_at(base, field))
    notes = [message for message in _retired(doc) if message.startswith(f'{noun} {flag} is deprecated')]
    assert len(notes) == 1, _retired(doc)
    assert C._answer(on_sub, noun) == C._answer(after_uri, noun)
    assert notes == [m for m in _retired(json.loads(on_sub.out)) if m.startswith(f'{noun} {flag} ')]


@pytest.mark.until_cut
@pytest.mark.parametrize('noun,uri,sub,field,flag', [case for case in _slice_cases() if case.values[0] in
                                                    ('ast', 'claude', 'json')])
def test_the_text_answer_prints_the_note_once_on_both_spellings(rich, noun, uri, sub, field, flag):  # noqa: F811
    argv, _ = SLICE[flag]
    for run in (C._run(uri, *argv), C._run(*sub, *argv)):
        assert run.rc == 0, run.brief()
        assert run.err.count(f'note: {noun} {flag} is deprecated') == 1, run.err


@pytest.mark.until_cut
@pytest.mark.parametrize('noun,uri,sub,flag', _unread_cases())
def test_an_answer_that_does_not_read_the_flag_exits_2_on_both_spellings(rich, noun, uri, sub, flag):  # noqa: F811
    argv, _ = SLICE[flag]
    for run in (C._run(uri, *argv, '--format', 'json'), C._run(*sub, *argv, '--format', 'json')):
        assert run.rc == 2, run.brief()
        # A flag-only modifier has no URI key: the refusal names it by its flag, the only way to spell it (BACK-2709)
        assert f"control '{flag}' is not read by this answer" in run.err + run.out, run.brief()


@pytest.mark.until_cut
@pytest.mark.parametrize('flag', ALL)
def test_a_json_value_that_is_not_a_list_is_the_shared_data_warning(rich, flag):  # noqa: F811
    argv, _ = SLICE[flag]
    for run in (C._run('json://proj/data.json', *argv, '--format', 'json'),
                C._run('json', 'proj/data.json', *argv, '--format', 'json')):
        assert run.rc == 0, run.brief()
        warnings = json.loads(run.out)['meta']['warnings']
        assert [w['fields'] for w in warnings if w.get('code') == 'control_unread_by_data'] == [[flag[2:]]]
        assert not [w for w in warnings if w.get('code') in ('unused_flag', 'unused_query_param')]


@pytest.mark.until_cut
@pytest.mark.parametrize('argv', [('--head', '1', '--tail', '1'), ('--range', '2-1'), ('--head', '-1')])
def test_a_bad_slice_exits_2_on_both_spellings(rich, argv):  # noqa: F811
    for run in (C._run('ast://proj', *argv), C._run('ast', 'proj', *argv)):
        assert run.rc == 2, run.brief()


@pytest.mark.until_cut
def test_no_transport_gains_a_spelling(rich):  # noqa: F811  (negative controls)
    from reveal import query
    from reveal.errors import UnsupportedOverrideError
    from reveal.mcp_server import reveal_query
    # (AST's open field set folds a bare head=1 into where, as any element key: testability has no field filter)
    run = C._run('testability://proj?head=1')
    assert run.rc == 2 and "unsupported control 'head'" in run.err
    with pytest.raises(UnsupportedOverrideError, match="unsupported control 'head'"):
        query('ast://proj', head=1)
    assert "unsupported control 'head'" in reveal_query('testability://proj?head=1')


@pytest.mark.until_cut
def test_a_noun_that_never_sliced_still_refuses_the_flags(rich):  # noqa: F811  (negative control)
    for run in (C._run('overview://proj', '--head', '1'), C._run('overview', 'proj', '--head', '1')):
        assert run.rc == 2 and "unsupported control '--head'" in run.err


@pytest.mark.until_cut
def test_claude_tail_reads_like_every_nouns_tail(rich):  # noqa: F811
    """Scott 2026-11-19 (BACK-2709): claude --tail follows ruling 1, as on every other noun. It was held on the main
    parser's route, where --view after the URI was refused and sessions and the overview ignored it in silence."""
    query = C._run('claude://session/my-session?view=messages', '--tail', '1', '--format', 'json')
    flag = C._run('claude://session/my-session', '--view', 'messages', '--tail', '1', '--format', 'json')
    assert query.rc == flag.rc == 0, (query.err, flag.err)
    assert json.loads(query.out)['messages'] == json.loads(flag.out)['messages'] and len(json.loads(flag.out)['messages']) == 1
    assert [m for m in _retired(json.loads(flag.out)) if 'claude --tail' in m]


# ---------------------------------------------------------------------------------------------------------------------
# Lasting: the replacements the RETIREMENTS rows name (BACK-2967 note 1). Each case takes the replacement from the
# flag's row: a control the row's text does not name is not used, and where the row says "no offset" or "no row slice"
# the test asserts what the row says the replacement does, not the old slice.
# ---------------------------------------------------------------------------------------------------------------------
PRESSURE = ['patches', 'proj', '--view', 'pressure', '--where', 'patches>=1', '--where', 'categories>=1',
            '--include-unresolved']
# The noun testability retires into patches --view pressure (its rows name it): the same request on the replacement.
CURRENT_SUB = {'testability': PRESSURE}
# Answers whose URI form is not an analysis-only scheme's: it keeps answering at the cut, flags after it (the query
# string retires, so the spelling is the URI of the resource and its --view). uri -> argv head of that form.
URI_THAT_STAYS = {
    'claude://sessions': ['claude://sessions'],
    'claude://session/my-session?view=messages': ['claude://session/my-session', '--view', 'messages'],
    'claude://session/my-session/workflow': ['claude://session/my-session/workflow'],
    'git://proj': ['git://proj'],
    'git://proj/mod_a.py?view=history': ['git://proj/mod_a.py', '--view', 'history'],
    'json://proj/rows.json': ['json://proj/rows.json'],
}
# A descending sort for --tail, where the row names one and the answer has a key to give it. EXACT: its first row is
# the last row of the default order, as --tail 1 gave (measured: for the rest, the descending sort answers the other
# end or an unrelated row, which is the row's own "the last N rows have no spelling of their own").
TAIL_SORT = {
    'ast://proj': '--sort=-lines',
    'claude://session/my-session?view=messages': '--sort=-message_index',
    'claude://session/my-session/workflow': '--sort=-detail',
    'git://proj': '--sort=-date',
    'git://proj/mod_a.py?view=history': '--sort=-date',
    'json://proj/rows.json': '--sort=-n',
    'markdown://proj': '--sort=-path',
    'metrics://proj': '--sort=-file',
}
EXACT_TAIL = {'claude://session/my-session?view=messages', 'git://proj/mod_a.py?view=history', 'json://proj/rows.json',
              'markdown://proj', 'metrics://proj'}


def _row(noun, flag):
    return RETIREMENTS[f'flag:{noun}.{flag}']


def _rows(run, field):
    assert run.rc == 0, run.brief()
    doc = json.loads(run.out)
    assert 'error' not in doc, run.brief()
    return _at(doc, field)


def _with_depth(sub, depth):
    argv = list(sub)
    argv[argv.index('--depth') + 1] = str(depth)
    return argv


def _first_rows(levels, count):
    """What --limit COUNT keeps of a callers walk: the first COUNT caller rows counted across the levels, in order
    (a walk's levels are not its rows: --limit 2 on three levels of 1, 2 and 3 callers answers levels of 1 and 1)."""
    kept = []
    for level in levels:
        take = level['callers'][:count - sum(len(entry['callers']) for entry in kept)]
        if not take:
            break
        kept.append({**level, 'callers': take})
    return kept


def _replacement(noun, uri, flag, field):
    """(the current request the flag sliced, the uncut request to compare with, the replacement request, the rows it
    must answer from the uncut rows, whether those are the rows the flag returned). The controls come from the row."""
    sub = list(CURRENT_SUB.get(noun) or next(case[2] for case in SLICING if case[1] == uri))
    text = _row(noun, flag).replacement
    if flag == '--head':
        if field == 'levels':  # a callers walk: its row names --depth N, not --limit
            assert '--depth' in text, text
            return sub, sub, _with_depth(sub, 1), lambda rows: rows[:1], True
        assert '--limit' in text, text
        return sub, sub, sub + ['--limit', '1'], lambda rows: rows[:1], True
    if field == 'levels':  # --tail/--range: the rows name a ranking only; --limit on a walk caps its caller rows
        assert '--limit' in text, text
        count = 1 if flag == '--tail' else 2
        return sub, sub, sub + ['--limit', str(count)], lambda levels: _first_rows(levels, count), False
    if flag == '--range':
        if '--offset' in text:
            assert '--limit' in text, text
            return sub, sub, sub + ['--offset', '1', '--limit', '1'], lambda rows: rows[1:2], True
        assert '--limit' in text and 'no offset' in text, text  # the row says what it does: caps at the first END rows
        return sub, sub, sub + ['--limit', '2'], lambda rows: rows[:2], False
    key = TAIL_SORT.get(uri)  # --tail
    if '--sort' in text and key:
        return sub, sub + [key], sub + [key, '--limit', '1'], lambda rows: rows[:1], uri in EXACT_TAIL
    assert '--limit' in text, text  # an already ranked list: the first N, which is what --head gave
    return sub, sub, sub + ['--limit', '1'], lambda rows: rows[:1], False


def _lasting_cases(skip=()):
    return [pytest.param(noun, uri, field, flag, id=f'{uri} {flag}') for noun, uri, _, field, flags in SLICING
            for flag in flags if noun not in skip]


@pytest.mark.parametrize('noun,uri,field,flag', _lasting_cases(skip=('pack',)))
def test_the_replacement_the_row_names_answers_the_rows_the_flag_sliced(rich, noun, uri, field, flag):  # noqa: F811
    sub, uncut_argv, argv, expect, exact = _replacement(noun, uri, flag, field)
    uncut = _rows(C._run(*uncut_argv, '--format', 'json'), field)
    answer = C._run(*argv, '--format', 'json')
    assert _rows(answer, field) == expect(uncut), answer.brief()
    assert not _retired(json.loads(answer.out)), answer.brief()  # a current spelling answers with no note
    sliced = SLICE[flag][1](_rows(C._run(*sub, '--format', 'json'), field))
    if exact:  # the same rows the flag returned
        assert _rows(answer, field) == sliced
    else:  # the row says it cannot: what it answers is what the row says, and the fixture list shows the difference
        assert _rows(answer, field) != sliced or len(uncut) <= 1, 'the replacement now answers the flag\'s rows'
    if uri in URI_THAT_STAYS and argv[:len(sub)] == sub:  # the resource's own URI answers as its subcommand does
        on_uri = C._run(*URI_THAT_STAYS[uri], *argv[len(sub):], '--format', 'json')
        assert C._answer(on_uri, noun) == C._answer(answer, noun), on_uri.brief()


def test_pack_has_no_row_slice_its_row_says_the_budget_sizes_the_pack(rich):  # noqa: F811
    """pack's three rows name --budget N, "which sizes the pack (it has no row slice)": the budget keeps whole files
    (fewer than the default budget answers, each one of them) and no row control is read."""
    for flag in ALL:
        assert '--budget' in _row('pack', flag).replacement and 'no row slice' in _row('pack', flag).replacement
    uncut = json.loads(C._run('pack', 'proj', '--format', 'json').out)
    run = C._run('pack', 'proj', '--budget', '50', '--format', 'json')
    assert run.rc == 0, run.brief()
    doc = json.loads(run.out)
    paths = [row['path'] for row in doc['files']]
    assert paths and len(paths) < len(uncut['files']) and set(paths) <= {row['path'] for row in uncut['files']}
    assert doc['meta']['budget_tokens'] == 50 and doc['meta']['used_tokens_approx'] <= 50
    assert doc['meta']['selected'] == len(paths) and doc['meta']['total_candidates'] == len(uncut['files'])
    for control in ('--limit', '--offset'):  # the controls the flags would have been spelt with are not pack's
        refused = C._run('pack', 'proj', control, '1', '--format', 'json')
        assert refused.rc == 2 and f"unsupported control '{control}'" in refused.err, refused.brief()


@pytest.mark.parametrize('noun', ['calls', 'imports', 'patches', 'testability'])
def test_a_noun_whose_range_row_says_no_offset_refuses_offset(rich, noun):  # noqa: F811
    """--range's replacement on these is --limit N alone ("has no offset"); a request that asks for the offset the
    flag could not give is refused, so the replacement is never silently the wrong slice."""
    assert 'no offset' in _row(noun, '--range').replacement
    sub = CURRENT_SUB.get(noun) or next(case[2] for case in SLICING if case[0] == noun)
    run = C._run(*sub, '--offset', '1', '--limit', '1', '--format', 'json')
    assert run.rc == 2 and "unsupported control '--offset'" in run.err, run.brief()


# Which NOT_READ answers read the controls that replace the flags today (measured at 4f3b57974): the flags were
# refused there as unread (applicability rules), and --limit/--offset are read by more answers than the flags were.
READS_LIMIT = {'git://proj?view=ownership', 'imports://proj?unused', 'imports://proj?circular', 'markdown://proj?view=lint',
               'markdown://proj?view=links', 'claude://sessions'}
READS_OFFSET = {'git://proj?view=ownership', 'claude://sessions'}


LINKS_EXITS_3 = 'markdown://proj?view=links'  # `reveal markdown proj --view links --limit 1` exits 3 (unfiled finding)


def _not_read_cases():
    cases = []
    for noun, uri, sub, flags in NOT_READ:
        if uri == 'calls://proj?modules':  # retires itself (its row names imports --importers); no slice to compare
            continue
        for control in ('limit', 'offset'):
            marks = [pytest.mark.xfail(strict=True, reason="markdown --view links --limit 1 exits 3, 'Markdown answer "
                                       "missing consistent observations and match count' (unfiled)")] \
                if uri == LINKS_EXITS_3 and control == 'limit' else []
            cases.append(pytest.param(noun, uri, sub, control, id=f'{uri} {control}', marks=marks))
    return cases


@pytest.mark.parametrize('noun,uri,sub,control', _not_read_cases())
def test_an_answer_that_never_read_the_flags_refuses_the_controls_it_does_not_read(rich, noun, uri, sub, control):  # noqa: F811
    """The flags were refused on these answers as unread (applicability rules). Their replacements are read by more
    answers than the flags were: where one reads the control it answers, elsewhere it is refused (exit 2) naming it."""
    argv = ['--limit', '1'] if control == 'limit' else ['--offset', '1', '--limit', '1']
    reads = READS_LIMIT if control == 'limit' else READS_OFFSET
    spellings = [sub] + ([[uri]] if '?' not in uri and noun in ('git', 'json', 'claude') else [])
    for spelling in spellings:
        run = C._run(*spelling, *argv, '--format', 'json')
        if uri in reads:
            assert run.rc == 0 and 'error' not in json.loads(run.out), run.brief()
        else:
            assert run.rc == 2 and f"'{control}'" in run.err.replace('--', ''), run.brief()


@pytest.mark.parametrize('flag,argv', [('--head', ['--limit', '1']), ('--tail', ['--sort=-n', '--limit', '1']),
                                       ('--range', ['--offset', '1', '--limit', '1'])])
def test_a_json_value_that_is_not_a_list_answers_the_replacements_with_the_shared_data_warning(rich, flag, argv):  # noqa: F811
    controls = [word[2:].partition('=')[0] for word in argv if word.startswith('--')]
    for words in (['json://proj/data.json'], ['json', 'proj/data.json']):
        run = C._run(*words, *argv, '--format', 'json')
        assert run.rc == 0, run.brief()
        warnings = json.loads(run.out)['meta']['warnings']
        assert [sorted(w['fields']) for w in warnings if w.get('code') == 'control_unread_by_data'] == [sorted(controls)]
        assert not [w for w in warnings if w.get('code') in ('unused_flag', 'unused_query_param', 'retired_spelling')]


@pytest.mark.parametrize('argv', [('--limit', '-1'), ('--offset', '-1'), ('--limit', 'x'), ('--offset', 'x', '--limit', '1'),
                                  ('--limit', '1', '--limit', '2')])
@pytest.mark.parametrize('words', [('ast', 'proj'), ('markdown', 'proj'), ('git', 'proj'), ('json', 'proj/rows.json'),
                                   ('json://proj/rows.json',)])
def test_a_bad_slice_exits_2_with_the_replacements(rich, words, argv):  # noqa: F811
    """What --head -1, --range 2-1 and --head with --tail were: a negative or non-integer count, and one control given
    two values (the replacement for two slices at once is one --limit, so two --limit values conflict)."""
    run = C._run(*words, *argv, '--format', 'json')
    assert run.rc == 2, run.brief()
    assert argv[0][2:] in run.err, run.brief()


def test_no_transport_gains_a_spelling_of_the_flags_as_a_key(rich):  # noqa: F811  (negative controls)
    """`head` is not a URI key, an API keyword on a resource URI or an MCP URI key: the flags are CLI flags only."""
    from reveal import query
    from reveal.errors import UnsupportedOverrideError
    from reveal.mcp_server import reveal_run
    run = C._run('patches://proj?view=pressure&head=1')
    assert run.rc == 2 and "unsupported control 'head'" in run.err
    with pytest.raises(UnsupportedOverrideError, match="unsupported control 'head'"):
        query('ast://proj', head=1)
    assert "unsupported control 'head'" in reveal_run(['patches://proj?view=pressure&head=1'])


def test_a_noun_that_never_sliced_still_refuses_the_flags_and_reads_its_own_cap(rich):  # noqa: F811  (negative control)
    for run in (C._run('overview', 'proj', '--head', '1'), C._run('overview', 'proj', '--tail', '1'),
                C._run('overview', 'proj', '--range', '2-2')):
        assert run.rc == 2 and "unsupported control '--" in run.err, run.brief()
    assert C._run('overview', 'proj', '--limit', '1', '--format', 'json').rc == 0
    assert not [key for key in RETIREMENTS if key.startswith('flag:overview.')]  # it has no row: it was never a flag


def test_claude_tail_reads_the_same_on_the_session_uri_and_the_subcommand(rich):  # noqa: F811
    """Scott 2026-11-19 (BACK-2709): claude --tail follows ruling 1, as on every other noun. Its replacement is the
    row's descending sort with --limit, the same on the resource's URI as on the subcommand; --view after the URI
    is read, and the session list reads --limit as well."""
    sort = ['--sort=-message_index', '--limit', '1']
    on_uri = C._run('claude://session/my-session', '--view', 'messages', *sort, '--format', 'json')
    on_sub = C._run('claude', 'session/my-session', '--view', 'messages', *sort, '--format', 'json')
    assert on_uri.rc == on_sub.rc == 0, (on_uri.err, on_sub.err)
    messages = json.loads(on_sub.out)['messages']
    assert json.loads(on_uri.out)['messages'] == messages and len(messages) == 1
    every = json.loads(C._run('claude', 'session/my-session', '--view', 'messages', '--format', 'json').out)['messages']
    assert messages == every[-1:]  # the last message, which --tail 1 gave
    assert not _retired(json.loads(on_sub.out)) and not _retired(json.loads(on_uri.out))
    assert len(json.loads(C._run('claude://sessions', '--limit', '1', '--format', 'json').out)['recent_sessions']) == 1


# ---------------------------------------------------------------------------------------------------------------------
# The refusal at the cut: each flag, on every spelling and transport, exits 2 and names the row's replacement. These
# set the stage themselves (every row and the request stage), so they hold on and off tests/cut_pending.txt.
# ---------------------------------------------------------------------------------------------------------------------
# Rows that are refused before the flag's own: the noun or the earlier flag the answer was spelled with retires itself.
REFUSED_FIRST = {'testability': 'reveal patches <path> --view pressure',
                 'calls://proj?modules': 'reveal imports <path> --importers --scope path'}


@pytest.fixture
def at_the_cut(monkeypatch):
    """Every row and the request stage as the cut leaves them, set by the test."""
    from dataclasses import replace
    from reveal.cli import invocation
    monkeypatch.setattr(invocation, 'REQUEST_STAGE', 'error')
    for key, row in list(invocation.RETIREMENTS.items()):
        monkeypatch.setitem(invocation.RETIREMENTS, key, replace(row, stage='error'))


def _refusal_cases():
    cases = [(noun, uri, sub, flag) for noun, uri, sub, _, flags in SLICING for flag in flags]
    cases += [(noun, uri, sub, flag) for noun, uri, sub, flags in NOT_READ for flag in flags]
    return [pytest.param(*case, id=f'{case[1]} {case[3]}') for case in cases]


@pytest.mark.expects_refusal
@pytest.mark.parametrize('noun,uri,sub,flag', _refusal_cases())
def test_at_the_cut_each_flag_exits_2_naming_its_replacement_on_both_spellings(rich, at_the_cut, noun, uri, sub, flag):  # noqa: F811
    argv, _ = SLICE[flag]
    row = _row(noun, flag)
    named = REFUSED_FIRST.get(uri) or REFUSED_FIRST.get(noun)
    for words in ([uri], sub):  # the URI spelling, then the subcommand's
        run = C._run(*words, *argv, '--format', 'json')
        assert run.rc == 2, run.brief()
        assert (named in run.err) if named else (f'error: {row.text}' in run.err), run.brief()
        document = json.loads(run.out)  # the JSON error document says it too
        assert document['error'] in run.err and 'deprecated' in document['error'], document


@pytest.mark.expects_refusal
@pytest.mark.parametrize('flag,keyword', [('--head', {'head': 1}), ('--tail', {'tail': 1}), ('--range', {'range': '2-2'})])
def test_at_the_cut_the_api_and_the_mcp_tool_refuse_the_flag_as_the_cli_does(rich, at_the_cut, flag, keyword):  # noqa: F811
    from reveal import query
    from reveal.errors import RequestValidationError
    from reveal.mcp_server import reveal_run
    text = _row('ast', flag).text
    with pytest.raises(RequestValidationError) as raised:
        query('ast', 'proj', **keyword)
    assert str(raised.value) == text
    assert text in reveal_run(['ast', 'proj', flag, '1' if flag != '--range' else '2-2'])
