"""Truncation as an outcome (BACK-1059): one marker for a cut list, one place it is printed.

Raw lists disclose cuts through ``reveal.utils.results.note_truncation``: a
``meta.warnings`` entry ``{'type': 'truncated', 'field', 'shown', 'total', 'cause',
'message'}``. ``outcome_of`` reads it as ``truncated``, which exits 0.
``cli/routing/uri._emit_result`` prints it after the render: on stdout for text, on
stderr for grep, and not at all for JSON, which already carries it.

Before, truncation was spelled six ways, and text renderers that didn't know a given
spelling showed a cut list as complete. ``ast://DIR --max-items 3`` printed "Results: 45"
above 3 results, and its JSON ``displayed_results`` said 45. ``stats://DIR?limit=2`` and
``markdown://DIR?limit=2`` rendered 2 entries with nothing saying there were more.
Overview's bounded map pages instead carry intrinsic rows/total/returned/omitted
records; text presents those same bounds without duplicating raw-list cut notes.
"""

import json

import pytest

from conftest import _run_reveal_direct, without_request_notes
from reveal.utils.results import (
    note_truncation, outcome_of, relabel_truncations, truncations_of,
)
from reveal.utils.warning_render import render_meta_warnings


# -- the marker --------------------------------------------------------------------------

def test_note_truncation_records_one_entry():
    result = {'type': 't', 'results': [1, 2]}
    note_truncation(result, 'results', 2, 9, 'limit')
    [cut] = truncations_of(result)
    assert cut == {
        'type': 'truncated', 'field': 'results', 'shown': 2, 'total': 9, 'exact': True,
        'cause': 'limit',
        'message': 'results: showing 2 of 9 — raise --limit N or page with --offset N',
    }


def test_a_walk_that_stopped_early_records_a_lower_bound():
    """BACK-1547: git:// stops one commit past ?limit, so it knows more exist, not how
    many. total stays an int for JSON readers; exact says it is a floor."""
    result = {'type': 't'}
    note_truncation(result, 'commits', 50, 51, 'limit', exact=False)
    [cut] = truncations_of(result)
    assert (cut['shown'], cut['total'], cut['exact']) == (50, 51, False)
    assert cut['message'] == 'commits: showing 50 of 51+ — raise --limit N or page with --offset N'
    assert outcome_of(result) == 'truncated'


@pytest.mark.parametrize('first, second, expected', [
    # the router's --max-items 3 after a walk's lower bound: still a floor
    ((50, 51, False), (3, 50, True), (3, 51, False)),
    # a larger exact total beats a smaller floor
    ((50, 51, False), (3, 90, True), (3, 90, True)),
    # a tie: the exact one says more
    ((50, 51, False), (3, 51, True), (3, 51, True)),
])
def test_merging_a_lower_bound_keeps_the_larger_total(first, second, expected):
    result = {'type': 't'}
    for shown, total, exact in (first, second):
        note_truncation(result, 'commits', shown, total, 'limit', exact=exact)
    [cut] = truncations_of(result)
    assert (cut['shown'], cut['total'], cut['exact']) == expected
    assert cut['message'].startswith(f"commits: showing {expected[0]} of {expected[1]}"
                                     f"{'' if expected[2] else '+'} ")


def test_relabel_keeps_a_lower_bound():
    child = {'type': 'git_file_history'}
    note_truncation(child, 'commits', 5, 6, 'limit', exact=False)
    relabel_truncations(child, 'git_log', 'raise ?top=N')
    assert truncations_of(child)[0]['message'] == 'git_log: showing 5 of 6+ — raise ?top=N'


@pytest.mark.parametrize('shown, total', [(9, 9), (10, 9), (0, 0)])
def test_nothing_is_recorded_when_nothing_was_cut(shown, total):
    result = {'type': 't'}
    note_truncation(result, 'results', shown, total, 'limit')
    assert result == {'type': 't'}


@pytest.mark.parametrize('meta', [None, {}, {'warnings': None}])
def test_note_truncation_creates_what_meta_lacks(meta):
    result = {'type': 't', 'meta': meta}
    note_truncation(result, 'results', 1, 2, 'limit')
    assert len(truncations_of(result)) == 1


def test_other_warnings_are_kept():
    result = {'type': 't', 'meta': {'warnings': [{'type': 'unknown_sort_field', 'message': 'x'}]}}
    note_truncation(result, 'results', 1, 2, 'limit')
    assert [w['type'] for w in result['meta']['warnings']] == ['unknown_sort_field', 'truncated']


def test_a_second_cut_of_one_field_updates_its_entry():
    """The adapter's ?limit=10, then the router's --max-items 3: one disclosure, of 3
    against the adapter's total."""
    result = {'type': 't'}
    note_truncation(result, 'results', 10, 45, 'limit')
    note_truncation(result, 'results', 3, 10, 'max_items')
    [cut] = truncations_of(result)
    assert (cut['shown'], cut['total'], cut['cause']) == (3, 45, 'max_items')
    # Both cuts are named, the binding one first (BACK-2653): raising --max-items alone reaches 10.
    assert cut['causes'] == ['max_items', 'limit']
    assert cut['message'] == 'results: showing 3 of 45 — raise --max-items; raise --limit N or page with --offset N'


def test_cuts_of_different_fields_are_separate():
    result = {'type': 't'}
    note_truncation(result, 'files', 1, 5, 'limit')
    note_truncation(result, 'hotspots', 2, 7, 'limit')
    assert [c['field'] for c in truncations_of(result)] == ['files', 'hotspots']


def test_a_cut_without_a_known_cause_has_no_hint():
    result = {'type': 't'}
    note_truncation(result, 'results', 1, 5, 'head')
    assert truncations_of(result)[0]['message'] == 'results: showing 1 of 5'


def test_relabel_restates_a_childs_cut_as_the_parents():
    child = {'type': 'ast_query'}
    note_truncation(child, 'results', 5, 97, 'limit')
    relabel_truncations(child, 'complex_functions', 'raise ?top=N')
    [cut] = truncations_of(child)
    assert cut['field'] == 'complex_functions'
    assert cut['message'] == 'complex_functions: showing 5 of 97 — raise ?top=N'


@pytest.mark.parametrize('result, expected', [
    ({'type': 't', 'meta': {'warnings': [{'type': 'truncated', 'field': 'r', 'shown': 1,
                                          'total': 2, 'message': 'm'}]}}, 'truncated'),
    # Failure wins over truncation.
    ({'type': 't', 'error': 'boom',
      'meta': {'warnings': [{'type': 'truncated', 'message': 'm'}]}}, 'failed'),
    # Other warnings are not a cut.
    ({'type': 't', 'meta': {'warnings': [{'type': 'unknown_sort_field'}]}}, 'ok'),
])
def test_outcome_of_reads_the_marker(result, expected):
    assert outcome_of(result) == expected


def test_renderers_leave_truncation_to_the_router(capsys):
    result = {'meta': {'warnings': [{'type': 'truncated', 'message': 'results: showing 1 of 2'},
                                    {'type': 'other', 'message': 'kept'}]}}
    render_meta_warnings(result)
    out = capsys.readouterr().out
    assert 'kept' in out
    assert 'showing 1 of 2' not in out


# -- the seam, end to end ----------------------------------------------------------------

@pytest.fixture
def proj(tmp_path, monkeypatch):
    for i in range(3):
        (tmp_path / f'mod{i}.py').write_text(
            ''.join(f'def f{i}_{j}():\n    return {j}\n' for j in range(3)), encoding='utf-8')
        (tmp_path / f'doc{i}.md').write_text(f'# Doc {i}\n', encoding='utf-8')
    (tmp_path / 'data.json').write_text(json.dumps([{'n': i} for i in range(4)]),
                                        encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return tmp_path


# (argv, field, shown, total): each was a silent cut in text before BACK-1059's slice 2. The URI and legacy-flag
# spellings of the same requests answer until the cut.
CUTS = [
    (['ast', '.', '--kind', 'function', '--max-items', '2'], 'results', 2, 9),
    (['ast', '.', '--kind', 'function', '--limit', '2'], 'results', 2, 9),
    (['ast', '.', '--kind', 'function', '--limit', '1'], 'results', 1, 9),
    (['metrics', '.', '--limit', '1'], 'files', 1, 7),
    (['markdown', '.', '--limit', '1'], 'results', 1, 3),
    (['json', 'data.json', '--limit', '1'], 'value', 1, 4),
] + [pytest.param(*case, marks=pytest.mark.until_cut) for case in [
    (['ast://.?type=function', '--max-items', '2'], 'results', 2, 9),
    (['ast://.?type=function&limit=2'], 'results', 2, 9),
    (['ast://.?type=function', '--head', '1'], 'results', 1, 9),
    (['stats://.?limit=1'], 'files', 1, 7),
    (['markdown://.?limit=1'], 'results', 1, 3),
    (['json://data.json?limit=1'], 'value', 1, 4),
]]


@pytest.mark.parametrize('argv, field, shown, total', CUTS)
def test_text_says_what_was_cut_once(proj, argv, field, shown, total):
    r = _run_reveal_direct(*argv)
    assert r.returncode == 0, r.stderr
    line = f'⚠ Truncated {field}: showing {shown} of {total}'
    assert r.stdout.count(line) == 1, r.stdout
    assert r.stdout.count('showing') == 1, r.stdout


@pytest.mark.parametrize('argv, field, shown, total', CUTS)
def test_json_carries_the_cut_and_prints_nothing_else(proj, argv, field, shown, total):
    r = _run_reveal_direct(*argv, '--format', 'json')
    assert r.returncode == 0, r.stderr
    payload = json.loads(r.stdout)
    assert outcome_of(payload) == 'truncated'
    [cut] = truncations_of(payload)
    assert (cut['field'], cut['shown'], cut['total']) == (field, shown, total)
    assert len(payload[field]) == shown
    if 'displayed_results' in payload:
        assert payload['displayed_results'] == shown


def test_max_items_keeps_the_documented_budget_block(proj):
    """meta.budget (FIELD_SELECTION_GUIDE's agent loop) is still there, and now under
    meta.budget even when the result had no meta of its own."""
    r = _run_reveal_direct('markdown', '.', '--max-items', '1', '--format', 'json')
    payload = json.loads(r.stdout)
    budget = payload['meta']['budget']
    assert (budget['truncated'], budget['returned'], budget['total_available']) == (True, 1, 3)


def test_grep_output_stays_parseable(proj):
    r = _run_reveal_direct('ast', '.', '--kind', 'function', '--max-items', '2', '--format', 'grep')
    assert r.returncode == 0
    assert len(r.stdout.splitlines()) == 2
    assert 'Truncated' not in r.stdout
    assert '⚠ Truncated results: showing 2 of 9' in r.stderr


@pytest.mark.parametrize('argv', [
    ['ast', '.', '--kind', 'function'],
    ['ast', '.', '--kind', 'function', '--max-items', '50'],
    ['metrics', '.'],
    ['markdown', '.'],
    ['json', 'data.json'],
] + [pytest.param(argv, marks=pytest.mark.until_cut) for argv in [
    ['ast://.?type=function'],
    ['ast://.?type=function', '--max-items', '50'],
    ['stats://.'],
    ['markdown://.'],
    ['json://data.json'],
]])
def test_an_uncut_answer_says_nothing(proj, argv):
    """Positive control: no cut, no line, outcome ok."""
    r = _run_reveal_direct(*argv)
    assert r.returncode == 0, r.stderr
    assert 'Truncated' not in r.stdout + r.stderr
    payload = json.loads(_run_reveal_direct(*argv, '--format', 'json').stdout)
    assert outcome_of(payload) == 'ok'


def _two_cycle_groups(proj):
    """Four importable files in two independent SCCs, beside the three fixture modules."""
    for package in ('first', 'second'):
        directory = proj / package
        directory.mkdir()
        (directory / 'a.py').write_text('from .b import value\nvalue = 1\n', encoding='utf-8')
        (directory / 'b.py').write_text('from .a import value\nvalue = 1\n', encoding='utf-8')


def test_overview_nested_cut_is_intrinsic_without_duplicate_raw_list_notes(proj):
    _two_cycle_groups(proj)
    r = _run_reveal_direct('overview', '.', '--limit', '1')
    encoded = _run_reveal_direct('overview', '.', '--limit', '1', '--format', 'json')
    assert r.returncode == encoded.returncode == 0, (r.stderr, encoded.stderr)
    payload = json.loads(encoded.stdout)
    cycles = payload['map']['cycles']
    assert (cycles['total'], cycles['returned'], cycles['omitted']) == (2, 1, 1)
    [cycle] = cycles['rows']
    assert cycle['members'] == {'rows': ['first/a.py'], 'total': 2, 'returned': 1, 'omitted': 1}
    assert cycle['path'] == {'rows': ['first/a.py'], 'total': 3, 'returned': 1, 'omitted': 2}
    assert r.stdout.count('Cycle groups  (showing 1 of 2 observed)') == 1
    assert r.stdout.count('showing 1 of 2 members') == 1
    assert r.stdout.count('showing 1 of 3 nodes') == 1
    assert truncations_of(payload) == []
    assert 'Truncated' not in r.stdout + r.stderr + encoded.stderr


# -- the subcommand forms (BACK-1544) -----------------------------------------------------

def _two_complex_functions(proj, branches=12):
    branches = ''.join(f'    if x == {i}:\n        return {i}\n' for i in range(branches))
    for name in ('a', 'b'):
        (proj / f'cx_{name}.py').write_text(f'def {name}(x):\n{branches}    return -1\n',
                                            encoding='utf-8')


def test_the_subcommand_states_its_bounded_map(proj):
    _two_cycle_groups(proj)
    r = _run_reveal_direct('overview', '.', '--limit', '1')
    assert r.returncode == 0, r.stderr
    assert r.stdout.count('Most imported files  (showing 1 of 4 observed)') == 1
    fan_in = json.loads(_run_reveal_direct('overview', '.', '--limit', '1', '--format', 'json').stdout)['map']['fan_in']
    assert (fan_in['total'], fan_in['returned'], fan_in['omitted']) == (4, 1, 3)


@pytest.mark.until_cut
def test_the_subcommand_says_what_its_uri_form_says(proj):
    """Both spellings print the same bounded map and expose the same JSON counts."""
    _two_cycle_groups(proj)
    command = ['overview', '.', '--top', '1']
    uri = ['overview://.?top=1']
    r, u = _run_reveal_direct(*command), _run_reveal_direct(*uri)
    assert r.returncode == u.returncode == 0, (r.stderr, u.stderr)
    assert r.stdout == u.stdout
    assert r.stdout.count('Most imported files  (showing 1 of 4 observed)') == 1
    assert json.loads(_run_reveal_direct(*command, '--format', 'json').stdout) == without_request_notes(json.loads(
        _run_reveal_direct(*uri, '--format', 'json').stdout))  # the URI request's own note (BACK-2716)


def test_a_subcommand_cut_is_printed_before_its_findings_exit(proj):
    """metrics --view hotspots exits 1 on findings when asked (--fail-on findings; default none); the cut line still
    prints first."""
    _two_complex_functions(proj, branches=24)  # average complexity makes both files hotspots, one a finding
    argv = ['metrics', '.', '--view', 'hotspots', '--limit', '1']
    r = _run_reveal_direct(*argv, '--fail-on', 'findings')
    assert r.returncode == 1
    assert '⚠ Truncated hotspots: showing 1 of 2' in r.stdout, r.stdout
    payload = json.loads(_run_reveal_direct(*argv, '--format', 'json').stdout)
    assert [c['field'] for c in truncations_of(payload)] == ['hotspots']


def test_an_uncut_subcommand_says_nothing(proj):
    """Negative control: an uncut map retains zero omissions and no raw-list note."""
    _two_cycle_groups(proj)
    r = _run_reveal_direct('overview', '.', '--limit', '20')
    assert r.returncode == 0, r.stderr
    assert 'Truncated' not in r.stdout + r.stderr
    payload = json.loads(_run_reveal_direct('overview', '.', '--limit', '20', '--format', 'json').stdout)
    assert truncations_of(payload) == []
    for page in payload['map'].values():
        if isinstance(page, dict) and 'rows' in page:
            assert page['omitted'] == 0 and page['returned'] == page['total'] == len(page['rows'])
    for cycle in payload['map']['cycles']['rows']:
        assert cycle['members']['omitted'] == cycle['path']['omitted'] == 0


# -- an adapter's own cap (BACK-1543) -------------------------------------------------------

def _two_hotspot_files(proj):
    """Two files deep nesting alone makes hotspots of (no churn: tmp_path is no git repo)."""
    nested = 'def f(x):\n' + ''.join('    ' * (i + 1) + f'if x > {i}:\n' for i in range(6)) \
        + '    ' * 7 + 'return x\n    return 0\n'
    for name in ('a', 'b'):
        (proj / f'deep_{name}.py').write_text(nested, encoding='utf-8')


# (argv, field): stats ranked every hotspot file, then kept ?top=N and dropped the total.
OWN_CAPS = [
    pytest.param(['stats://.?hotspots=true&top=1'], 'hotspots', marks=pytest.mark.until_cut),
    (['metrics', '.', '--view', 'hotspots', '--limit', '1'], 'hotspots'),
]


@pytest.mark.parametrize('argv, field', OWN_CAPS)
def test_an_adapters_own_cap_is_disclosed(proj, argv, field):
    _two_hotspot_files(proj)
    r = _run_reveal_direct(*argv)
    raise_with = 'raise --limit N' if argv[0] == 'metrics' else 'raise ?top=N'
    assert f'⚠ Truncated {field}: showing 1 of 2 — {raise_with}' in r.stdout, r.stdout
    payload = json.loads(_run_reveal_direct(*argv, '--format', 'json').stdout)
    cuts = {c['field']: (c['shown'], c['total']) for c in truncations_of(payload)}
    assert cuts[field] == (1, 2)


@pytest.mark.parametrize('argv', [
    pytest.param(['stats://.?hotspots=true&top=0'], marks=pytest.mark.until_cut),
    ['metrics', '.', '--view', 'hotspots', '--limit', '0'],
])
def test_top_zero_lists_every_hotspot(proj, argv):
    """0 means no cap (BACK-1505); stats:// gave [:0], an empty list that reads as clean."""
    _two_hotspot_files(proj)
    payload = json.loads(_run_reveal_direct(*argv, '--format', 'json').stdout)
    field = 'hotspots' if 'hotspots' in payload else 'file_hotspots'
    assert len(payload[field]) == 2
    assert truncations_of(payload) == []


# The overview cap is --limit; the URI's ?top= and the legacy --top answer the same until the cut.
OVERVIEW_CAPS = {'cli': lambda n: ['overview', '.', '--limit', str(n)], 'uri': lambda n: [f'overview://.?top={n}'],
                 'top': lambda n: ['overview', '.', '--top', str(n)]}
OVERVIEW_SPELLINGS = ['cli', pytest.param('uri', marks=pytest.mark.until_cut),
                      pytest.param('top', marks=pytest.mark.until_cut)]


@pytest.mark.parametrize('spelling', OVERVIEW_SPELLINGS)
@pytest.mark.parametrize('top', [0, 1])
def test_overview_pages_keep_observed_totals_at_zero_and_one(proj, spelling, top):
    _two_cycle_groups(proj)
    argv = OVERVIEW_CAPS[spelling](top)
    r = _run_reveal_direct(*argv, '--format', 'json')
    assert r.returncode == 0, r.stderr
    payload = json.loads(r.stdout)
    assert payload['scope']['total_code_files'] == 7
    for name, total in {'fan_in': 4, 'entrypoints': 0, 'components': 3, 'cycles': 2}.items():
        page = payload['map'][name]
        # --limit 0 is no cap (the Caps row, BACK-2654); the retired ?top=0 / --top 0 showed no rows.
        shown = total if (top, spelling) == (0, 'cli') else min(top, total)
        assert (page['total'], page['returned'], page['omitted']) == (total, shown, total - shown)
        assert len(page['rows']) == shown
    assert truncations_of(payload) == []
    assert not {'stats', 'hotspots', 'complex_functions', 'git_log'} & payload.keys()


@pytest.mark.parametrize('spelling', OVERVIEW_SPELLINGS)
@pytest.mark.parametrize('flag', ['--all', pytest.param('--verbose', marks=pytest.mark.until_cut)])  # --verbose: --all
def test_expansion_reaches_nested_overview_data(proj, spelling, flag):
    _two_cycle_groups(proj)
    # A cap the flag must lift: --limit 1 (--limit 0 is uncapped already); the retired ?top=0 / --top 0 showed no rows.
    argv = OVERVIEW_CAPS[spelling](1 if spelling == 'cli' else 0)
    r = _run_reveal_direct(*argv, flag, '--format', 'json')
    assert r.returncode == 0, r.stderr
    payload = json.loads(r.stdout)
    for name, total in {'fan_in': 4, 'entrypoints': 0, 'components': 3, 'cycles': 2}.items():
        assert payload['map'][name]['returned'] == total
        assert payload['map'][name]['omitted'] == 0
    for cycle in payload['map']['cycles']['rows']:
        assert cycle['members']['returned'] == cycle['members']['total'] == 2
        assert cycle['path']['returned'] == cycle['path']['total'] == 3
    assert truncations_of(payload) == []


@pytest.mark.parametrize('argv', [['overview', '.', '--limit', '0', '--imports', 'off'],
                                  pytest.param(['overview://.?top=0&no_imports=true'], marks=pytest.mark.until_cut)])
def test_scope_only_overview_does_not_manufacture_graph_cut_records(proj, argv):
    r = _run_reveal_direct(*argv, '--format', 'json')
    assert r.returncode == 0, r.stderr
    payload = json.loads(r.stdout)
    assert payload['map_status'] == 'not_requested' and payload['map'] is None
    assert payload['scope']['total_code_files'] == 3
    assert truncations_of(payload) == []


class _Args:
    def __init__(self, fmt):
        self.format = fmt


def _emit(result, fmt, capsys):
    from reveal.cli.routing.subcommand import emit_subcommand_result
    rendered = []
    code = 0
    try:
        emit_subcommand_result(result, _Args(fmt), name='demo', source='/src',
                               render=rendered.append)
    except SystemExit as exc:
        code = exc.code
    out, err = capsys.readouterr()
    return code, out, err, rendered


def test_emit_subcommand_result_prints_a_cut_after_the_render(capsys):
    result = {'items': [1]}
    note_truncation(result, 'items', 1, 5, 'limit')
    code, out, err, rendered = _emit(result, 'text', capsys)
    assert (code, rendered) == (0, [result])
    assert out.strip().startswith('⚠ Truncated items: showing 1 of 5 — raise --limit N or page with --offset N')
    code, out, err, rendered = _emit(result, 'grep', capsys)
    assert (code, out.strip()) == (0, '')
    assert '⚠ Truncated items: showing 1 of 5' in err


def test_emit_subcommand_result_json_is_the_subcommands_envelope(capsys):
    result = {'contract_version': '1.1', 'type': 'demo_scan', 'source': 'rel', 'items': [1]}
    note_truncation(result, 'items', 1, 5, 'limit')
    code, out, err, rendered = _emit(result, 'json', capsys)
    payload = json.loads(out)
    assert (code, rendered, err) == (0, [], '')
    assert (payload['contract_version'], payload['type'], payload['source']) == ('1.1', 'demo', '/src')
    assert truncations_of(payload)[0]['field'] == 'items'


@pytest.mark.parametrize('fmt', ['text', 'json'])
def test_emit_subcommand_result_fails_a_failed_result(fmt, capsys):
    """A top-level error exits 1 after the output, as the URI form does (BACK-1059)."""
    code, out, err, rendered = _emit({'error': 'boom'}, fmt, capsys)
    assert code == 1
    assert 'Error (reveal demo): boom' in err
    if fmt == 'json':
        assert json.loads(out)['error'] == 'boom'
    else:
        assert rendered == [{'error': 'boom'}]
