"""BACK-2620 preservation pins and canonical Imports vocabulary regressions.

TestPreservation pins the Step 1 inventory: answers, diagnostics and exits that the
vocabulary migration must not change. Comparisons drop only spelling-specific
diagnostics: ``retired_spelling`` notes (as BACK-2619 does) and, where an input is
deliberately unread, the one unread-input warning, which names the spelling the
caller typed (``unused_flag`` ['--top'] on the subcommand, ``unused_query_param``
['top'] on the URI); each test asserts that warning separately.

The pins speak the current spellings: the subcommand's flags (``--sort=-fan-in``, ``--limit``,
``--detail full``, ``--scan-limit``), the noun form of the API (``query('imports', PATH, **keywords)``,
the subcommand's own answer) and MCP's ``reveal_run``. The ``imports://`` URI, its query string, the URI form
of the API, ``reveal_query`` and the legacy words (``rank``, ``top``, ``verbose``, ``max_files``) retire at the
cut (BACK-2938): every test that runs one carries until_cut and compares it with the current spelling's answer.

``source`` echoes the caller's spelling of the target (BACK-1366): the subcommand gets the native
``str(project)`` (``C:\\...`` on Windows) and the URI, API and MCP addresses ``project.as_posix()``,
so comparisons normalize ``source`` with ``to_posix`` and still compare the path itself.
"""
import copy
import json
import re
import subprocess

import pytest

from conftest import _run_reveal_direct as run
from conftest import is_request_note
from reveal.api import query
from reveal.utils.path_utils import to_posix


FILES = {
    '.reveal.yaml': 'root: true\n',
    'pkg/__init__.py': '',
    'pkg/a.py': 'from pkg import b\nfrom pkg import c\nimport os\n\n\ndef fa():\n    return b.fb()\n',
    'pkg/b.py': 'from pkg import a\nimport json\n\n\ndef fb():\n    return 1\n',
    'pkg/c.py': 'import requests\n\n\ndef fc():\n    from pkg import a\n    return a\n',
    'pkg/d.py': 'def fd():\n    return 2\n',
    'tests/test_a.py': 'from pkg import a\n',
    'main.py': 'from pkg import a\nfrom pkg import d\n',
}
# The full fan-in ranking of FILES: (file, fan_in), most imported first.
RANKING = [('pkg/__init__.py', 5), ('pkg/a.py', 4), ('pkg/b.py', 1), ('pkg/c.py', 1), ('pkg/d.py', 1),
           ('main.py', 0), ('tests/test_a.py', 0)]
# The scan budget of a walk cut at 3 files (the 4th file is the proof there was more).
CAPPED_SCAN = {'scope': 'scan', 'limit': 3, 'total': 4, 'returned': 3, 'exact': False, 'capped': True}
SPELLING_WARNINGS = ('retired_spelling',)
UNREAD_WARNINGS = ('unused_flag', 'unused_query_param')


@pytest.fixture
def project(tmp_path, monkeypatch):
    # A subdirectory with its own root marker: nothing from pytest's shared basetemp is scanned.
    root = tmp_path / 'proj'
    for rel, text in FILES.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
    monkeypatch.chdir(root)
    monkeypatch.setenv('REVEAL_MAX_WORKERS', '1')
    return root


def uri(project, controls='', sub=''):
    """The retiring ``imports://`` spelling; only until_cut tests build one."""
    base = f'imports://{(project / sub if sub else project).as_posix()}'
    return f'{base}?{controls}' if controls else base


def api(project, sub='', **keywords):
    """The noun form of the API: ``reveal imports PATH --flag ... --format json``, returned."""
    return query('imports', str(project / sub if sub else project), **keywords)


def cli_json(*args):
    result = run(*args, '--format', 'json')
    return result, json.loads(result.stdout) if result.stdout.strip() else None


def _without(answer, types):
    result = copy.deepcopy(answer)
    if isinstance(result.get('source'), str):
        result['source'] = to_posix(result['source'])
    # Imports keeps the additive-stage `metadata` alias of `meta`; JSON makes it a second copy.
    for key in ('meta', 'metadata'):
        if isinstance(result.get(key), dict) and 'warnings' in result[key]:
            result[key]['warnings'] = [w for w in result[key]['warnings'] if w.get('type') not in types]
    return result


def without_retirement(answer):
    """Only spelling-specific retirement warnings may differ across aliases."""
    return _without(answer, SPELLING_WARNINGS)


def assert_equal_answer(actual, expected):
    assert without_retirement(actual) == without_retirement(expected), 'canonical answer differs'


def unread(answer):
    return [w for w in answer['meta']['warnings'] if w.get('type') in UNREAD_WARNINGS]


def ranking(answer):
    return [(e['file'], e['fan_in']) for e in answer['entries']]


def assert_usage(result, answer, replacement):
    assert result.returncode == 2, f'expected usage exit 2, got {result.returncode}'
    assert isinstance(answer, dict), 'usage rejection must retain parsed JSON'
    assert replacement in answer['error'], f'error must name {replacement}: {answer["error"]}'
    assert replacement in result.stderr, f'stderr must name {replacement}: {result.stderr}'


def mcp_json(*args):
    """MCP's reveal_run on the subcommand line: ``reveal_run(['imports', *args, '--format', 'json'])``."""
    from reveal.mcp_server import _ToolFailure, reveal_run
    result = reveal_run(['imports', *args, '--format', 'json', '--provenance'])
    assert not isinstance(result, _ToolFailure), f'MCP unexpectedly failed: {result}'
    answer = json.loads(result)
    answer.pop('execution', None)
    return answer


def mcp_uri_json(address):
    """The retiring reveal_query tool on a URI; only until_cut tests call it."""
    from reveal.mcp_server import _ToolFailure, reveal_query
    result = reveal_query(address, provenance=True)
    assert not isinstance(result, _ToolFailure), f'MCP unexpectedly failed: {result}'
    answer = json.loads(result)
    # Provenance is requested only because this tool has no JSON-format argument.
    answer.pop('execution', None)
    return answer


class TestPreservation:
    @pytest.mark.parametrize('cap', [0, 1, 3])
    def test_rank_population_and_row_cap(self, project, cap):
        full = api(project, sort='-fan-in')
        assert full['type'] == 'fan_in_ranking' and ranking(full) == RANKING and full['total'] == 7
        expected = api(project, sort='-fan-in', limit=cap)
        assert expected['entries'] == (full['entries'] if cap == 0 else full['entries'][:cap])
        assert expected['total'] == 7
        cuts = [w for w in expected['meta']['warnings'] if w['type'] == 'truncated']
        if cap == 0:
            assert cuts == []
        else:
            assert len(cuts) == 1
            assert {k: cuts[0][k] for k in ('field', 'shown', 'total', 'exact', 'cause')} == {
                'field': 'entries', 'shown': cap, 'total': 7, 'exact': True, 'cause': 'limit'}
        result, answer = cli_json('imports', str(project), '--sort=-fan-in', '--limit', str(cap))
        assert result.returncode == 0, result.stderr
        assert_equal_answer(answer, expected)

    @pytest.mark.until_cut
    @pytest.mark.parametrize('cap', [0, 1, 3])
    def test_legacy_row_cap_spellings_answer_like_limit(self, project, cap):
        expected = api(project, sort='-fan-in', limit=cap)
        result, answer = cli_json('imports', str(project), '--rank', 'fan-in', '--top', str(cap))
        assert result.returncode == 0, result.stderr
        assert_equal_answer(answer, expected)
        result, answer = cli_json(uri(project, f'rank=fan-in&top={cap}'))
        assert result.returncode == 0, result.stderr
        assert_equal_answer(answer, expected)
        assert_equal_answer(query(uri(project, f'rank=fan-in&top={cap}')), expected)

    def test_row_cap_is_not_an_input_budget(self, project):
        result, cut = cli_json('imports', str(project), '--sort=-fan-in', '--limit', '1')
        assert result.returncode == 0
        assert cut['total'] == 7 and cut['meta']['errors'] == []
        assert cut['meta']['scan_budget']['capped'] is False
        assert not [w for w in cut['meta']['warnings'] if w['type'] in ('scan_capped', 'analysis_incomplete')]

    @pytest.mark.parametrize('value,needle', [('-1', '>= 0'), ('abc', 'whole number'), ('2.5', 'whole number')])
    def test_invalid_row_cap_rejects_with_json(self, project, value, needle):
        result, answer = cli_json('imports', str(project), '--sort=-fan-in', '--limit', value)
        assert result.returncode == 2, result.stderr
        assert needle in answer['error']
        with pytest.raises(ValueError, match=re.escape(needle)):
            api(project, sort='-fan-in', limit=value)

    @pytest.mark.until_cut
    @pytest.mark.parametrize('value,needle', [('-1', '>= 0'), ('abc', 'whole number'), ('2.5', 'whole number')])
    def test_legacy_invalid_row_cap_rejects_with_json(self, project, value, needle):
        for result, answer in (cli_json('imports', str(project), '--rank', 'fan-in', '--top', value),
                               cli_json(uri(project, f'rank=fan-in&top={value}'))):
            assert result.returncode == 2, result.stderr
            assert needle in answer['error']

    @pytest.mark.parametrize('view', ['entrypoints', 'components'])
    def test_row_cap_on_unranked_views_is_refused_on_both_forms(self, project, view):
        # A view with no capped list refuses the row cap (BACK-2656); the importers views take it (BACK-2944).
        result, answer = cli_json('imports', str(project), f'--{view}', '--limit', '1')
        assert result.returncode == 2, result.stderr
        assert "control 'limit' is not read by this answer" in answer['error']
        assert not unread(answer)
        with pytest.raises(ValueError, match="control 'limit' is not read by this answer"):
            api(project, **{view: True}, limit=1)

    @pytest.mark.until_cut
    @pytest.mark.parametrize('view', ['entrypoints', 'components'])
    def test_legacy_row_cap_on_unranked_views_is_refused(self, project, view):
        for result, answer in (cli_json('imports', str(project), f'--{view}', '--top', '1'),
                               cli_json(uri(project, f'{view}&top=1'))):
            assert result.returncode == 2, result.stderr
            assert "control 'limit' is not read by this answer" in answer['error']
            assert not unread(answer)

    def test_scan_budget_cut_is_incomplete_exit_three(self, project):
        typed_result, typed = cli_json('imports', str(project), '--sort=-fan-in', '--scan-limit', '3')
        assert typed_result.returncode == 3, typed_result.stderr
        keyword = api(project, sort='-fan-in', scan_limit=3)
        for answer in (typed, keyword):
            assert answer['meta']['scan_budget'] == CAPPED_SCAN
            capped = [w for w in answer['meta']['warnings'] if w['type'] == 'scan_capped']
            assert len(capped) == 1 and capped[0]['limit'] == 3
            # Which 3 files the walk keeps follows the filesystem's listing order, so the row count
            # (kept files plus their import targets) is platform-dependent; 3 scanned files are not.
            assert answer['meta']['scanned_files'] == 3
            assert 3 <= len(answer['entries']) <= len(RANKING)
        assert_equal_answer(typed, keyword)

    @pytest.mark.until_cut
    def test_legacy_scan_budget_spellings_answer_like_scan_limit(self, project):
        _, expected = cli_json('imports', str(project), '--sort=-fan-in', '--scan-limit', '3')
        for result, answer in (cli_json('imports', str(project), '--rank', 'fan-in', '--max-files', '3'),
                               cli_json(uri(project, 'rank=fan-in&max_files=3'))):
            assert result.returncode == 3, result.stderr
            assert answer['meta']['scan_budget'] == CAPPED_SCAN
            assert_equal_answer(answer, expected)

    # --scan-limit's zero and negative are test_canonical_scan_limit_zero_and_negative_reject.
    @pytest.mark.until_cut
    @pytest.mark.parametrize('value', ['0', '-1'])
    def test_scan_budget_zero_and_negative_reject(self, project, value):
        for result, answer in (cli_json('imports', str(project), '--rank', 'fan-in', '--max-files', value),
                               cli_json(uri(project, f'rank=fan-in&max_files={value}')),
                               cli_json(uri(project, f'rank=fan-in&scan-limit={value}'))):
            assert result.returncode == 2, result.stderr
            assert '>= 1' in answer['error']

    def test_scan_budget_requests_do_not_share_answers(self, project):
        # A capped walk may keep files whose targets already cover every row (macOS: 7 rows from 3
        # files), so the row count cannot tell the answers apart; the scan does.
        answers = [api(project, sort='-fan-in', **budget)
                   for budget in ({'scan_limit': 3}, {}, {'scan_limit': 3}, {})]
        assert [(a['meta']['scan_budget']['capped'], a['meta']['scanned_files']) for a in answers] == [
            (True, 3), (False, 7), (True, 3), (False, 7)]
        assert answers[0]['entries'] == answers[2]['entries']
        assert ranking(answers[1]) == ranking(answers[3]) == RANKING

    @pytest.mark.parametrize('view', ['circular', 'unused', 'external', 'importers', 'violations'])
    def test_detail_full_marks_json_and_changes_nothing_else(self, project, view):
        plain = api(project, **{view: True})
        expanded = api(project, **{view: True}, detail='full')
        assert 'verbose' not in plain and expanded.pop('verbose') is True
        assert_equal_answer(expanded, plain)
        expected = api(project, **{view: True}, detail='full')
        result, answer = cli_json('imports', str(project), f'--{view}', '--detail', 'full')
        assert result.returncode == 0, result.stderr
        assert_equal_answer(answer, expected)
        result, answer = cli_json('imports', str(project), f'--{view}', '--detail', 'normal')
        assert result.returncode == 0 and 'verbose' not in answer
        assert_equal_answer(answer, plain)

    @pytest.mark.until_cut
    @pytest.mark.parametrize('view', ['circular', 'unused', 'external', 'importers', 'violations'])
    def test_legacy_verbose_answers_like_detail_full(self, project, view):
        expected = api(project, **{view: True}, detail='full')
        assert_equal_answer(query(uri(project, f'{view}&verbose')), expected)
        for args in (('imports', str(project), f'--{view}', '--verbose'), (uri(project, view), '--verbose')):
            result, answer = cli_json(*args)
            assert result.returncode == 0, result.stderr
            assert_equal_answer(answer, expected)
        result, answer = cli_json(uri(project, f'{view}&verbose=false'))
        assert result.returncode == 0 and 'verbose' not in answer

    def test_detail_full_expands_text_and_is_unread_on_rank(self, project):
        plain = run('imports', str(project), '--circular')
        expanded = run('imports', str(project), '--circular', '--detail', 'full')
        assert plain.returncode == expanded.returncode == 0
        # Cycle members print relative to the group's directory.
        assert 'cycle: a.py → b.py → a.py' not in plain.stdout
        assert 'cycle: a.py → b.py → a.py' in expanded.stdout
        result, answer = cli_json('imports', str(project), '--sort=-fan-in', '--detail', 'full')  # not the ranking's
        assert result.returncode == 2 and "control 'detail' is not read by this answer (fan_in_ranking" in answer['error']

    def test_lazy_tests_scope_and_root_keep_their_answers(self, project):
        assert api(project, circular=True)['cycles'] == [['pkg/a.py', 'pkg/b.py']]
        assert api(project, circular=True, lazy='include')['cycles'] == [['pkg/a.py', 'pkg/b.py', 'pkg/c.py']]
        assert dict(ranking(api(project, sort='-fan-in', tests='exclude')))['pkg/a.py'] == 3
        rooted = api(project, 'pkg', sort='-fan-in')
        scoped = api(project, 'pkg', sort='-fan-in', scope='path')
        assert dict(ranking(rooted))['a.py'] == 4 and dict(ranking(scoped))['a.py'] == 0
        result, refused = cli_json('imports', str(project), '--sort=-fan-in', '--root', '/')
        assert result.returncode == 0
        # The current spelling keeps its answer and carries no retirement note.
        assert [w['type'] for w in refused['meta']['warnings']] == ['root_rejected']
        assert ranking(refused) == RANKING

    @pytest.mark.until_cut
    def test_legacy_uri_root_rejection_carries_one_request_note(self, project):
        result, refused = cli_json(uri(project, 'rank=fan-in&root=/'))
        assert result.returncode == 0
        # Decision 7 (D5): the legacy rank spelling keeps its answer and adds its one retirement note.
        assert [w['type'] for w in without_retirement(refused)['meta']['warnings']] == ['root_rejected']
        # On the URI the request's one note replaces the per-spelling note and spells the canonical sort (BACK-2716).
        assert [w['field'] for w in refused['meta']['warnings'] if w['type'] in SPELLING_WARNINGS] == ['request:imports']
        assert ranking(refused) == RANKING

    @pytest.mark.parametrize('flags,keywords,needle', [
        (('--sort=-fan-in', '--lazy', 'bogus'), {'sort': '-fan-in', 'lazy': 'bogus'}, "one of include, exclude, only,"),
        (('--sort=-fan-in', '--tests', 'only'), {'sort': '-fan-in', 'tests': 'only'}, "one of include, exclude,"),
        (('--sort=-fan-in', '--scope', 'bogus'), {'sort': '-fan-in', 'scope': 'bogus'}, "one of root, path,"),
        (('--sort', 'callers'), {'sort': 'callers'}, "one of -fan-in,"),
    ])
    def test_invalid_request_values_reject_with_json(self, project, flags, keywords, needle):
        result, answer = cli_json('imports', str(project), *flags)
        assert result.returncode == 2, result.stderr
        assert needle in answer['error']
        with pytest.raises(ValueError, match=re.escape(needle)):
            api(project, **keywords)

    @pytest.mark.until_cut
    @pytest.mark.parametrize('controls,needle', [
        ('lazy=bogus', "one of include, exclude, only,"), ('lazy', 'valid string'),
        ('tests=only', "one of include, exclude,"), ('scope=bogus', "one of root, path,"), ('scope', 'valid string'),
        ('root', 'valid string'), ('rank=callers', "one of fan-in,"), ('rank', 'valid string'),
        ('unused=banana', 'valid boolean'), ('format=yaml', "one of text, json, dot,"),
    ])
    def test_invalid_query_values_reject_with_json(self, project, controls, needle):
        result, answer = cli_json(uri(project, f'rank=fan-in&{controls}' if 'rank' not in controls else controls))
        assert result.returncode == 2, result.stderr
        assert needle in answer['error']

    def test_importers_targets_and_no_match_exit_two(self, project):
        named = api(project, importers='pkg/b.py')
        assert named['type'] == 'module_importers'
        assert [(r['file'], r['line']) for r in named['importers']] == [('pkg/a.py', 1)]
        # A file target spells its importers relative to the requested file's directory.
        on_file = api(project, 'pkg/b.py', importers=True)
        assert [(r['file'], r['line']) for r in on_file['importers']] == [('a.py', 1)]
        result, answer = cli_json('imports', str(project), '--importers', 'nope.py')
        assert result.returncode == 2
        assert 'importers=nope.py matched no file under requested directory' in answer['error']
        with pytest.raises(ValueError, match='importers=nope.py matched no file under requested directory'):
            api(project, importers='nope.py')
        result, answer = cli_json('imports', str(project / 'pkg' / 'nope.py'), '--importers')
        assert result.returncode == 2 and 'Path not found' in answer['error']
        result, answer = cli_json('imports', str(project), '--importers=')
        assert result.returncode == 2 and 'importers' in answer['error']

    @pytest.mark.until_cut
    def test_legacy_uri_importers_no_match_exit_two(self, project):
        result, answer = cli_json(uri(project, 'importers=nope.py'))
        assert result.returncode == 2
        assert 'importers=nope.py matched no file under requested directory' in answer['error']
        result, answer = cli_json(uri(project, 'importers', sub='pkg/nope.py'))
        assert result.returncode == 2 and 'Path not found' in answer['error']
        result, answer = cli_json(uri(project, 'importers='))
        assert result.returncode == 2 and 'importers' in answer['error']

    def test_dot_format_answers_importers_and_is_unread_on_rank(self, project):
        dot = run('imports', str(project), '--importers', '--format', 'dot')  # its flag form (BACK-2722)
        assert dot.returncode == 0 and dot.stdout.startswith('digraph modules')
        assert '"pkg/a.py" -> "pkg/b.py";' in dot.stdout
        ranked = run('imports', str(project), '--sort=-fan-in', '--format', 'dot')  # format is --importers' (BACK-2656)
        assert ranked.returncode == 2 and "control 'format' is not read by this answer (fan_in_ranking" in ranked.stderr

    @pytest.mark.until_cut
    def test_uri_dot_is_retained_and_text_json_follow_global_format(self, project):
        dot = run(uri(project, 'importers&format=dot'))
        assert dot.returncode == 0 and dot.stdout.startswith('digraph modules')
        assert '"pkg/a.py" -> "pkg/b.py";' in dot.stdout
        _, plain = cli_json(uri(project, 'importers'))
        for value in ('text', 'json'):
            result, answer = cli_json(uri(project, f'importers&format={value}'))
            assert result.returncode == 0 and answer == plain
        subcommand = run('imports', str(project), '--importers', '--format', 'dot')  # its flag form (BACK-2722)
        assert (subcommand.returncode, subcommand.stdout) == (0, dot.stdout)
        result, answer = cli_json(uri(project, 'rank=fan-in&format=dot'))  # format is ?importers' (BACK-2656)
        assert result.returncode == 2 and "control 'format' is not read by this answer (fan_in_ranking" in answer['error']

    def test_findings_gate_only_on_findings_views(self, project):
        result, answer = cli_json('imports', str(project), '--entrypoints', '--fail-on', 'findings')
        assert result.returncode == 2 and 'imports gates --circular, --unused and --violations' in answer['error']
        result, answer = cli_json('imports', str(project), '--circular', '--fail-on', 'findings')
        assert result.returncode == 1 and answer['count'] == 1

    @pytest.mark.until_cut
    def test_cli_equal_cap_aliases_accepted_conflicts_rejected(self, project):
        result, answer = cli_json('imports', str(project), '--rank', 'fan-in', '--top', '2', '--limit', '2')
        assert result.returncode == 0 and len(answer['entries']) == 2
        bad = run('imports', str(project), '--rank', 'fan-in', '--top', '1', '--limit', '2')
        assert bad.returncode == 2
        assert 'conflicting spellings' in bad.stderr and '--top' in bad.stderr and '--limit' in bad.stderr

    def test_same_key_repetition_last_value_wins(self, project):
        expected = api(project, sort='-fan-in', limit=3)
        result, answer = cli_json('imports', str(project), '--sort=-fan-in', '--limit', '3', '--limit', '3')
        assert result.returncode == 0, result.stderr
        assert_equal_answer(answer, expected)
        # BACK-2654 rule 1: one setting, two values is an invalid request (it was last-wins).
        result, _answer = cli_json('imports', str(project), '--sort=-fan-in', '--limit', '2', '--limit', '3')
        assert result.returncode == 2 and '--limit 2 and --limit 3' in result.stderr

    @pytest.mark.until_cut
    def test_legacy_query_key_repetition(self, project):
        expected = api(project, sort='-fan-in', limit=3)
        assert_equal_answer(query(uri(project, 'rank=fan-in&top=3&top=3')), expected)
        with pytest.raises(ValueError, match='top is given twice with different values'):
            query(uri(project, 'rank=fan-in&top=2&top=3'))
        result, _answer = cli_json('imports', str(project), '--rank', 'fan-in', '--top', '2', '--top', '3')
        assert result.returncode == 2 and '--top 2 and --top 3' in result.stderr

    def test_max_items_zero_is_an_empty_output_page_not_a_row_cap(self, project):
        full = api(project, sort='-fan-in')
        for cap in (0, 2):
            result, cut = cli_json('imports', str(project), '--sort=-fan-in', '--max-items', str(cap))
            assert result.returncode == 0
            assert cut['entries'] == full['entries'][:cap] and cut['total'] == 7
            cuts = [w for w in cut['meta']['warnings'] if w['type'] == 'truncated']
            assert len(cuts) == 1 and cuts[0]['shown'] == cap and cuts[0]['total'] == 7

    def test_required_output_failure_beats_success_and_recovers(self, project):
        good, full = cli_json('imports', str(project), '--sort=-fan-in', '--limit', '1')
        assert good.returncode == 0 and len(full['entries']) == 1
        failed, kept = cli_json('imports', str(project), '--sort=-fan-in', '--limit', '1',
                                '--output', f'json={project.as_posix()}')
        assert failed.returncode == 3, failed.stderr
        assert kept['entries'] == full['entries']
        assert 'artifact failed' in failed.stderr
        recovered, answer = cli_json('imports', str(project), '--sort=-fan-in', '--limit', '1')
        assert recovered.returncode == 0
        assert_equal_answer(answer, full)

    def test_api_honours_current_mode_keywords(self, project):
        for keywords, flags, kind in (
                ({'unused': True}, ('--unused',), 'unused_imports'),
                ({'circular': True}, ('--circular',), 'circular_dependencies'),
                ({'violations': True}, ('--violations',), 'layer_violations'),
                ({'circular': True, 'detail': 'full'}, ('--circular', '--detail', 'full'), 'circular_dependencies')):
            result, expected = cli_json('imports', str(project), *flags)
            assert result.returncode == 0, result.stderr
            assert expected['type'] == kind
            assert_equal_answer(api(project, **keywords), expected)

    @pytest.mark.until_cut
    def test_legacy_uri_api_honours_mode_keywords(self, project):
        for keywords, controls in (({'unused': True}, 'unused'), ({'circular': True}, 'circular'),
                                   ({'violations': True}, 'violations'),
                                   ({'circular': True, 'verbose': True}, 'circular&verbose')):
            assert_equal_answer(query(uri(project), **keywords), query(uri(project, controls)))

    def test_mcp_answers_and_rejections_match_the_api(self, project):
        from reveal.mcp_server import _ToolFailure, reveal_run
        expected = api(project, sort='-fan-in', limit=2)
        assert ranking(expected) == RANKING[:2]
        assert_equal_answer(mcp_json(str(project), '--sort=-fan-in', '--limit', '2'), expected)
        # MCP has no exit code: an incomplete answer (CLI exit 3) carries one analysis_incomplete warning.
        result, cli_capped = cli_json('imports', str(project), '--sort=-fan-in', '--scan-limit', '3')
        assert result.returncode == 3
        mcp_capped = mcp_json(str(project), '--sort=-fan-in', '--scan-limit', '3')
        outcome = [w for w in mcp_capped['meta']['warnings'] if w['type'] == 'analysis_incomplete']
        assert len(outcome) == 1
        assert_equal_answer(mcp_capped, cli_capped)  # the incomplete marker is on both now (BACK-2650)
        missing = reveal_run(['imports', str(project), '--importers', 'nope.py', '--format', 'json'])
        assert isinstance(missing, _ToolFailure) and 'matched no file' in str(missing)

    @pytest.mark.until_cut
    def test_legacy_mcp_reveal_query_answers_like_the_api(self, project):
        from reveal.mcp_server import _ToolFailure, reveal_query
        assert_equal_answer(mcp_uri_json(uri(project, 'rank=fan-in&top=2')), api(project, sort='-fan-in', limit=2))
        _, cli_capped = cli_json('imports', str(project), '--sort=-fan-in', '--scan-limit', '3')
        assert_equal_answer(mcp_uri_json(uri(project, 'rank=fan-in&max_files=3')), cli_capped)
        missing = reveal_query(uri(project, 'importers=nope.py'))
        assert isinstance(missing, _ToolFailure) and 'matched no file' in str(missing)

    def test_global_gitignore_and_exclusion_reach_the_walk(self, project):
        subprocess.run(['git', 'init', '-q', str(project)], check=True, capture_output=True, timeout=60)
        (project / '.gitignore').write_text('gen/\n', encoding='utf-8')
        (project / 'gen').mkdir()
        (project / 'gen' / 'g.py').write_text('from pkg import d\n', encoding='utf-8')
        base = api(project, sort='-fan-in')
        included = api(project, sort='-fan-in', respect_gitignore='off')
        assert base['total'] == 7 and included['total'] == 8
        result, answer = cli_json('imports', str(project), '--sort=-fan-in', '--respect-gitignore=off')
        assert result.returncode == 0
        assert_equal_answer(answer, included)
        result, answer = cli_json('imports', str(project), '--sort=-fan-in', '--exclude', 'tests')
        assert result.returncode == 0 and answer['total'] == 6

    @pytest.mark.until_cut
    def test_legacy_gitignore_and_exclusion_spellings_reach_the_walk(self, project):
        subprocess.run(['git', 'init', '-q', str(project)], check=True, capture_output=True, timeout=60)
        (project / '.gitignore').write_text('gen/\n', encoding='utf-8')
        (project / 'gen').mkdir()
        (project / 'gen' / 'g.py').write_text('from pkg import d\n', encoding='utf-8')
        included = api(project, sort='-fan-in', respect_gitignore='off')
        assert included['total'] == 8
        assert_equal_answer(query(uri(project, 'rank=fan-in&respect_gitignore=false')), included)
        for args in (('imports', str(project), '--rank', 'fan-in', '--no-gitignore'),
                     (uri(project, 'rank=fan-in'), '--no-gitignore')):
            result, answer = cli_json(*args)
            assert result.returncode == 0
            assert_equal_answer(answer, included)
        result, answer = cli_json(uri(project, 'rank=fan-in'), '--exclude', 'tests')
        assert result.returncode == 0 and answer['total'] == 6

    def test_answer_and_usage_guards_detect_wrong_results(self, project):
        expected = api(project, sort='-fan-in')
        wrong = copy.deepcopy(expected)
        wrong['entries'] = wrong['entries'][:1]
        assert_equal_answer(expected, expected)
        with pytest.raises(AssertionError, match='canonical answer differs'):
            assert_equal_answer(wrong, expected)
        noted = copy.deepcopy(expected)
        noted['meta']['warnings'].append({'type': 'retired_spelling', 'message': 'x is deprecated; use y.'})
        assert_equal_answer(noted, expected)
        # The native Windows spelling of the same target is the same answer; another target is not.
        native, posix = copy.deepcopy(expected), copy.deepcopy(expected)
        native['source'], posix['source'] = 'C:\\work\\proj', 'C:/work/proj'
        assert_equal_answer(native, posix)
        posix['source'] = 'C:/work/other'
        with pytest.raises(AssertionError, match='canonical answer differs'):
            assert_equal_answer(native, posix)
        bad, answer = cli_json('imports', str(project), '--sort', 'callers')
        assert_usage(bad, answer, '-fan-in')
        good, successful = cli_json('imports', str(project), '--sort=-fan-in')
        with pytest.raises(AssertionError, match='expected usage exit 2'):
            assert_usage(good, successful, '-fan-in')
        with pytest.raises(AssertionError, match='error must name'):
            assert_usage(bad, answer, 'nonexistent-replacement')

    def test_edit_between_api_requests_is_seen(self, project):
        before = dict(ranking(api(project, sort='-fan-in')))
        (project / 'pkg' / 'd.py').write_text('from pkg import b\n\n\ndef fd():\n    return 2\n', encoding='utf-8')
        after = dict(ranking(api(project, sort='-fan-in')))
        assert before['pkg/b.py'] == 1 and after['pkg/b.py'] == 2


MODES = ('unused', 'circular', 'violations', 'entrypoints', 'components', 'external')


class TestProposedChanges:
    @pytest.mark.parametrize('mode', MODES)
    def test_false_mode_keyword_is_not_selected(self, project, mode):
        """B1: a mode keyword bound False is not selected: the default view."""
        expected = api(project)
        assert expected['type'] == 'imports'
        assert api(project, **{mode: True})['type'] != 'imports'  # positive control: True selects the mode
        assert_equal_answer(api(project, **{mode: False}), expected)

    @pytest.mark.until_cut
    @pytest.mark.parametrize('mode', MODES)
    @pytest.mark.parametrize('value', ['false', '0'])
    def test_false_mode_is_not_selected_on_every_transport(self, project, mode, value):
        """B1: ?MODE=false means the mode is not selected: the default view, exit 0, on every transport."""
        from reveal.mcp_server import _ToolFailure, reveal_query
        expected = api(project)
        assert expected['type'] == 'imports'
        result, cli = cli_json(uri(project, f'{mode}={value}'))
        mcp = reveal_query(uri(project, f'{mode}={value}'), provenance=True)
        answers = {
            'cli-uri': cli,
            'api-uri': query(uri(project, f'{mode}={value}')),
            'api-keyword': query(uri(project), **{mode: False}),
            'mcp': None if isinstance(mcp, _ToolFailure) else {k: v for k, v in json.loads(mcp).items()
                                                              if k != 'execution'},
        }
        problems = [] if result.returncode == 0 else [f'cli-uri exit {result.returncode}: {result.stderr.strip()}']
        if isinstance(mcp, _ToolFailure):
            problems.append(f'mcp failed: {mcp}')
        problems += [f'{name} answered {answer.get("type")}' for name, answer in answers.items()
                     if answer is not None and without_retirement(answer) != without_retirement(expected)]
        assert not problems, f'{mode}={value} must answer the default view everywhere: {problems}'

    @pytest.mark.parametrize('transport', [
        'api', 'mcp', pytest.param('uri', marks=pytest.mark.until_cut),
        pytest.param('uri-global', marks=pytest.mark.until_cut)])
    def test_canonical_limit_cuts_rank_rows_and_zero_is_uncapped(self, project, transport):
        for cap in (1, 0):
            result, expected = cli_json('imports', str(project), '--sort=-fan-in', '--limit', str(cap))
            assert result.returncode == 0, result.stderr
            assert ranking(expected) == (RANKING if cap == 0 else RANKING[:cap]) and expected['total'] == 7
            if transport == 'api':
                actual = api(project, sort='-fan-in', limit=cap)
            elif transport == 'mcp':
                actual = mcp_json(str(project), '--sort=-fan-in', '--limit', str(cap))
            else:
                result, actual = (cli_json(uri(project, f'rank=fan-in&limit={cap}')) if transport == 'uri'
                                  else cli_json(uri(project, 'rank=fan-in'), '--limit', str(cap)))
                assert result.returncode == 0, result.stderr
            assert not [w for w in actual['meta']['warnings'] if w['type'] == 'unknown_query_param'], \
                f'limit={cap} must be a declared Imports control'
            assert_equal_answer(actual, expected)

    def test_uri_global_zero_limit_binds_exactly_not_a_sentinel(self, project):
        from reveal.adapters.imports import ImportsAdapter
        from reveal.cli.defaults import _default_args
        from reveal.cli.routing.flag_specs import inject_query_flags
        from reveal.utils.query_binding import bind_declared_params
        for submitted in (1, 0):
            fragment = inject_query_flags('', 'imports', _default_args(limit=submitted))
            bound = bind_declared_params(ImportsAdapter.PARAM_SPECS, fragment.lstrip('?'), transport='uri')
            cap = next((s.read(bound) for s in ImportsAdapter.PARAM_SPECS
                        if s.name == 'limit' and s.name in bound), None)
            assert cap == submitted, f'global --limit {submitted} must bind limit exactly, got {cap} from {fragment!r}'

    @pytest.mark.parametrize('transport', [
        'api', 'mcp', pytest.param('uri', marks=pytest.mark.until_cut),
        pytest.param('uri-global', marks=pytest.mark.until_cut)])
    def test_canonical_sort_selects_the_fan_in_ranking(self, project, transport):
        result, expected = cli_json('imports', str(project), '--sort=-fan-in', '--limit', '2')
        assert result.returncode == 0, result.stderr
        assert expected['type'] == 'fan_in_ranking' and ranking(expected) == RANKING[:2]
        if transport == 'api':
            actual = api(project, sort='-fan-in', limit=2)
        elif transport == 'mcp':
            actual = mcp_json(str(project), '--sort=-fan-in', '--limit', '2')
        else:
            result, actual = {
                'uri': lambda: cli_json(uri(project, 'sort=-fan-in&limit=2')),
                'uri-global': lambda: cli_json(uri(project, 'limit=2'), '--sort=-fan-in'),
            }[transport]()
            assert result.returncode == 0, result.stderr
        assert_equal_answer(actual, expected)

    @pytest.mark.parametrize('transport', ['cli', 'api', 'mcp', pytest.param('uri', marks=pytest.mark.until_cut)])
    def test_canonical_detail_levels_equal_verbose_and_plain(self, project, transport):
        """detail=full is the plain answer marked ``"verbose": true`` and nothing else; normal is the plain answer."""
        plain = api(project, circular=True)
        assert 'verbose' not in plain
        for level in ('full', 'normal'):
            expected = dict(copy.deepcopy(plain), verbose=True) if level == 'full' else plain
            if transport == 'api':
                actual = api(project, circular=True, detail=level)
            elif transport == 'mcp':
                actual = mcp_json(str(project), '--circular', '--detail', level)
            else:
                result, actual = (cli_json('imports', str(project), '--circular', '--detail', level)
                                  if transport == 'cli' else cli_json(uri(project, f'circular&detail={level}')))
                assert result.returncode == 0, result.stderr
            assert_equal_answer(actual, expected)

    @pytest.mark.until_cut
    def test_canonical_detail_full_expands_text_like_verbose(self, project):
        expected = run(uri(project, 'circular&verbose'))
        actual = run('imports', str(project), '--circular', '--detail', 'full')
        assert actual.returncode == expected.returncode == 0
        assert actual.stdout == expected.stdout
        result, answer = cli_json(uri(project, 'rank=fan-in&verbose'))  # verbose is detail's word; not the ranking's
        assert result.returncode == 2 and "control 'detail' is not read by this answer (fan_in_ranking" in answer['error']

    @pytest.mark.parametrize('transport', [
        'api', 'mcp', pytest.param('uri', marks=pytest.mark.until_cut),
        pytest.param('uri-alias', marks=pytest.mark.until_cut)])
    def test_canonical_scan_limit_is_the_incomplete_input_budget(self, project, transport):
        result, expected = cli_json('imports', str(project), '--sort=-fan-in', '--scan-limit', '3')
        assert result.returncode == 3, f'a cut input budget is incomplete (exit 3), got {result.returncode}'
        assert expected['meta']['scan_budget'] == CAPPED_SCAN
        if transport == 'api':
            actual = api(project, sort='-fan-in', scan_limit=3)
        elif transport == 'mcp':
            actual = mcp_json(str(project), '--sort=-fan-in', '--scan-limit', '3')  # same marker as the CLI (BACK-2650)
        else:
            result, actual = {
                'uri': lambda: cli_json(uri(project, 'sort=-fan-in&scan-limit=3')),
                'uri-alias': lambda: cli_json(uri(project, 'sort=-fan-in&scan_limit=3')),
            }[transport]()
            assert result.returncode == 3, f'a cut input budget is incomplete (exit 3), got {result.returncode}'
        assert actual['meta']['scan_budget']['capped'] is True, 'scan-limit=3 must cut the walk'
        assert_equal_answer(actual, expected)

    def test_scan_capped_warning_names_the_canonical_control(self, project):
        """The scan_capped warning names the control to raise, scan-limit, whichever spelling cut the walk
        (manager decision 2026-11-14; a Behavior-changes CHANGELOG line)."""
        result, answer = cli_json('imports', str(project), '--sort=-fan-in', '--scan-limit', '3')
        assert result.returncode == 3, result.stderr
        capped = [w for w in answer['meta']['warnings'] if w['type'] == 'scan_capped']
        assert [w['field'] for w in capped] == ['scan-limit'], capped
        assert 'scan-limit' in capped[0]['message']
        keyword = api(project, sort='-fan-in', scan_limit=3)
        assert [w['field'] for w in keyword['meta']['warnings'] if w['type'] == 'scan_capped'] == ['scan-limit']

    @pytest.mark.until_cut
    def test_scan_capped_warning_names_scan_limit_on_legacy_spellings(self, project):
        for result, answer in (cli_json(uri(project, 'sort=-fan-in&scan-limit=3')),
                               cli_json(uri(project, 'sort=-fan-in&max_files=3')),
                               cli_json('imports', str(project), '--sort=-fan-in', '--max-files', '3')):
            assert result.returncode == 3, result.stderr
            capped = [w for w in answer['meta']['warnings'] if w['type'] == 'scan_capped']
            assert [w['field'] for w in capped] == ['scan-limit'], capped
            assert 'scan-limit' in capped[0]['message']
        api_uri = query(uri(project, 'sort=-fan-in'), **{'scan-limit': 3})
        assert [w['field'] for w in api_uri['meta']['warnings'] if w['type'] == 'scan_capped'] == ['scan-limit']

    @pytest.mark.parametrize('value', ['0', '-1'])
    def test_canonical_scan_limit_zero_and_negative_reject(self, project, value):
        result, answer = cli_json('imports', str(project), '--sort=-fan-in', '--scan-limit', value)
        assert result.returncode == 2, f'scan-limit={value} must reject, got {result.returncode}'
        assert answer is not None, f'scan-limit must be declared, not an unknown flag: {result.stderr[-120:]}'
        assert '>= 1' in answer['error']
        with pytest.raises(ValueError, match='scan-limit must be >= 1'):
            api(project, sort='-fan-in', scan_limit=int(value))

    def test_canonical_requests_have_no_retirement_notes(self, project):
        result, answer = cli_json('imports', str(project), '--sort=-fan-in', '--limit', '1', '--scan-limit', '100')
        assert result.returncode == 0, result.stderr
        assert len(answer['entries']) == 1
        assert not [w for w in answer['meta']['warnings'] if w.get('type') == 'retired_spelling']
        assert 'deprecated' not in result.stderr
        result, answer = cli_json('imports', str(project), '--circular', '--detail', 'full')
        assert result.returncode == 0 and answer.get('verbose') is True
        assert not [w for w in answer['meta']['warnings'] if w.get('type') == 'retired_spelling']

    @pytest.mark.until_cut
    @pytest.mark.parametrize('transport', ['cli', 'uri', 'api-uri', 'api-keyword'])
    @pytest.mark.parametrize('old,new,controls,flags,keywords,current', [
        ('rank', 'sort', 'rank=fan-in', ('--rank', 'fan-in'), {'rank': 'fan-in'}, {'sort': '-fan-in'}),
        ('top', 'limit', 'rank=fan-in&top=2', ('--rank', 'fan-in', '--top', '2'), {'rank': 'fan-in', 'top': 2},
         {'sort': '-fan-in', 'limit': 2}),
        ('verbose', 'detail', 'circular&verbose', ('--circular', '--verbose'), {'circular': True, 'verbose': True},
         {'circular': True, 'detail': 'full'}),
        ('max_files', 'scan-limit', 'rank=fan-in&max_files=100', ('--rank', 'fan-in', '--max-files', '100'),
         {'rank': 'fan-in', 'max_files': 100}, {'sort': '-fan-in', 'scan_limit': 100}),
    ])
    def test_legacy_vocabulary_keeps_answer_and_names_replacement(self, project, transport, old, new,
                                                                  controls, flags, keywords, current):
        expected = api(project, **current)
        if transport == 'cli':
            result, answer = cli_json('imports', str(project), *flags)
        elif transport == 'uri':
            result, answer = cli_json(uri(project, controls))
        else:
            result, answer = None, (query(uri(project, controls)) if transport == 'api-uri'
                                    else query(uri(project), **keywords))
        if result is not None:
            assert result.returncode == 0, result.stderr
        assert_equal_answer(answer, expected)
        notes = [w for w in answer['meta']['warnings'] if w.get('type') == 'retired_spelling']
        if transport == 'cli':
            assert any(old in w.get('message', '') and new in w.get('message', '') for w in notes), \
                f'legacy {old} must keep working with a retirement note naming {new}: {notes}'
        else:  # the URI request's one note replaces the per-spelling note and spells the canonical control (BACK-2716)
            assert [w['field'] for w in notes] == ['request:imports'] and is_request_note(notes[0]), notes
            assert new in notes[0]['message'] or new.replace('-', '_') in notes[0]['message'], \
                f'legacy {old} must keep working with a request note naming {new}: {notes}'

    @pytest.mark.parametrize('flags,keywords,replacement', [
        (('--sort=fan-in',), {'sort': 'fan-in'}, '-fan-in'),
        (('--circular', '--detail', 'summary'), {'circular': True, 'detail': 'summary'}, 'full'),
    ])
    def test_unsupported_values_reject_with_guidance(self, project, flags, keywords, replacement):
        result, answer = cli_json('imports', str(project), *flags)
        assert_usage(result, answer, replacement)
        with pytest.raises(ValueError, match=re.escape(replacement)):
            api(project, **keywords)

    @pytest.mark.until_cut
    @pytest.mark.parametrize('controls,replacement', [
        ('rank=fan-in&top=1&limit=2', 'limit'),
        ('rank=fan-in&max_files=3&scan-limit=4', 'scan-limit'),
        ('circular&verbose&detail=normal', 'detail'),
        ('sort=fan-in', '-fan-in'),
        ('rank=fan-in&sort=-fan-out', '-fan-in'),
        ('circular&detail=summary', 'full'),
    ])
    def test_conflicts_and_unsupported_values_reject_with_guidance(self, project, controls, replacement):
        result, answer = cli_json(uri(project, controls))
        assert_usage(result, answer, replacement)

    @pytest.mark.until_cut
    def test_subcommand_global_verbose_conflicting_with_detail_rejects(self, project):
        """--verbose (legacy detail=full) beside --detail normal is a conflicting old/new pair: exit 2
        naming detail, not an unused --verbose; beside --detail full it is accepted once."""
        result, answer = cli_json('imports', str(project), '--circular', '--verbose', '--detail', 'normal')
        assert_usage(result, answer, 'detail')
        expected = api(project, circular=True, detail='full')
        result, answer = cli_json('imports', str(project), '--circular', '--verbose', '--detail', 'full')
        assert result.returncode == 0, result.stderr
        assert not unread(answer), unread(answer)
        assert_equal_answer(answer, expected)

    @pytest.mark.until_cut
    def test_equal_old_and_new_spellings_are_accepted_once(self, project):
        expected = api(project, sort='-fan-in', limit=2)
        result, answer = cli_json(uri(project, 'rank=fan-in&sort=-fan-in&top=2&limit=2'))
        assert result.returncode == 0, result.stderr
        assert not [w for w in answer['meta']['warnings'] if w['type'] in ('unknown_query_param',) + UNREAD_WARNINGS]
        assert_equal_answer(answer, expected)
        assert 'ignored' not in result.stderr

    @pytest.mark.parametrize('control', ['offset', 'where', 'match', 'kind', 'depth'])
    def test_unsupported_shared_controls_reject(self, project, control):
        result, answer = cli_json('imports', str(project), '--sort=-fan-in', f'--{control}', '1')
        assert result.returncode == 2, f'{control} is not an Imports control and must exit 2, got {result.returncode}'
        assert control in answer['error']
        with pytest.raises((TypeError, ValueError), match=control):
            api(project, sort='-fan-in', **{control: '1'})

    @pytest.mark.until_cut
    @pytest.mark.parametrize('control', ['offset', 'where', 'match', 'kind', 'depth'])
    def test_unsupported_shared_query_controls_reject(self, project, control):
        result, answer = cli_json(uri(project, f'rank=fan-in&{control}=1'))
        assert result.returncode == 2, f'{control} is not an Imports control and must exit 2, got {result.returncode}'
        assert control in answer['error']
        with pytest.raises((TypeError, ValueError), match=control):
            query(uri(project, 'rank=fan-in'), **{control: '1'})

    @pytest.mark.parametrize('base,base_keywords,flags,keywords,sub', [
        ((), {}, ('--sort=-fan-in',), {'sort': '-fan-in'}, ''),
        (('--sort=-fan-in',), {'sort': '-fan-in'}, ('--limit', '2'), {'limit': 2}, ''),
        (('--sort=-fan-in',), {'sort': '-fan-in'}, ('--scan-limit', '3'), {'scan_limit': 3}, ''),
        ((), {}, ('--importers',), {'importers': True}, ''),
        ((), {}, ('--importers', 'pkg/b.py'), {'importers': 'pkg/b.py'}, ''),
        (('--circular',), {'circular': True}, ('--lazy', 'include'), {'lazy': 'include'}, ''),
        (('--sort=-fan-in',), {'sort': '-fan-in'}, ('--tests', 'exclude'), {'tests': 'exclude'}, ''),
        (('--sort=-fan-in',), {'sort': '-fan-in'}, ('--scope', 'path'), {'scope': 'path'}, 'pkg'),
        (('--sort=-fan-in',), {'sort': '-fan-in'}, ('--root', '/'), {'root': '/'}, ''),
        ((), {}, ('--entrypoints',), {'entrypoints': True}, ''),
        ((), {}, ('--components',), {'components': True}, ''),
        ((), {}, ('--external',), {'external': True}, ''),
    ])
    def test_typed_api_keyword_answers_like_its_flag(self, project, base, base_keywords, flags, keywords, sub):
        """B2: every declared keyword of the noun form reaches the answer, as its flag does."""
        target = str(project / sub if sub else project)
        _, plain = cli_json('imports', target, *base)
        result, expected = cli_json('imports', target, *base, *flags)
        assert result.returncode == (3 if 'scan_limit' in keywords else 0), result.stderr
        assert without_retirement(expected) != without_retirement(plain), 'fixture must make the control observable'
        assert_equal_answer(api(project, sub, **base_keywords, **keywords), expected)

    @pytest.mark.until_cut
    @pytest.mark.parametrize('base,keywords,controls,sub', [
        ('', {'rank': 'fan-in'}, 'rank=fan-in', ''),
        ('rank=fan-in', {'top': 2}, 'rank=fan-in&top=2', ''),
        ('rank=fan-in', {'max_files': 3}, 'rank=fan-in&max_files=3', ''),
        ('', {'importers': True}, 'importers', ''),
        ('', {'importers': 'pkg/b.py'}, 'importers=pkg/b.py', ''),
        ('circular', {'lazy': 'include'}, 'circular&lazy=include', ''),
        ('rank=fan-in', {'tests': 'exclude'}, 'rank=fan-in&tests=exclude', ''),
        ('rank=fan-in', {'scope': 'path'}, 'rank=fan-in&scope=path', 'pkg'),
        ('rank=fan-in', {'root': '/'}, 'rank=fan-in&root=/', ''),
        ('importers', {'format': 'dot'}, 'importers&format=dot', ''),
        ('', {'entrypoints': True}, 'entrypoints', ''),
        ('', {'components': True}, 'components', ''),
        ('', {'external': True}, 'external', ''),
    ])
    def test_typed_api_keyword_answers_like_its_uri_spelling(self, project, base, keywords, controls, sub):
        """B2: every declared typed keyword reaches the answer, as its URI spelling does."""
        expected = query(uri(project, controls, sub=sub))
        assert expected != query(uri(project, base, sub=sub)), 'fixture must make the control observable'
        assert_equal_answer(query(uri(project, base, sub=sub), **keywords), expected)

    def test_typed_api_none_importers_is_the_default_view(self, project):
        """None selects the declared default for importers as for every typed keyword (no view); a bare
        --importers on the subcommand still asks for the importer summary of the directory."""
        default = api(project)
        assert default['type'] == 'imports'
        assert_equal_answer(api(project, importers=None), default)
        result, answer = cli_json('imports', str(project), '--importers')
        assert result.returncode == 0, result.stderr
        assert answer['type'] == 'importer_summary'
        assert_equal_answer(answer, api(project, importers=True))

    @pytest.mark.until_cut
    def test_typed_none_clears_the_uri_importers_view(self, project):
        assert_equal_answer(query(uri(project, 'importers'), importers=None), api(project))

    @pytest.mark.parametrize('keywords,needle', [
        ({'sort': 'callers'}, 'sort must be one of -fan-in'), ({'sort': '-fan-in', 'limit': -1}, 'limit must be >= 0'),
        ({'sort': '-fan-in', 'scan_limit': 0}, 'scan-limit must be >= 1'),
        ({'circular': True, 'lazy': 'bogus'}, 'lazy must be one of'), ({'tests': 'only'}, 'tests must be one of'),
        ({'bogus': 1}, "unsupported control 'bogus'"),
    ])
    def test_typed_api_invalid_or_unknown_keyword_rejects(self, project, keywords, needle):
        with pytest.raises((TypeError, ValueError), match=re.escape(needle)):
            api(project, **keywords)

    @pytest.mark.until_cut
    @pytest.mark.parametrize('keywords', [
        {'rank': 'callers'}, {'rank': 'fan-in', 'top': -1}, {'rank': 'fan-in', 'max_files': 0},
        {'circular': True, 'lazy': 'bogus'}, {'tests': 'only'}, {'bogus': 1},
    ])
    def test_typed_uri_api_invalid_or_unknown_keyword_rejects(self, project, keywords):
        with pytest.raises((TypeError, ValueError)):
            query(uri(project), **keywords)

    @pytest.mark.parametrize('first,second', [
        ('importers', 'circular'), ('unused', 'circular'), ('circular', 'violations'),
        ('rank=fan-in', 'entrypoints'), ('components', 'external'),
    ])
    def test_two_view_modes_reject_naming_both(self, project, first, second):
        """D18 (Scott 2026-11-14): two view modes in one request exit 2 naming both, as Calls does;
        today the first in precedence answers and the other is only warned unread."""
        from reveal.mcp_server import _ToolFailure, reveal_run
        names = [mode.partition('=')[0] for mode in (first, second)]

        def names_both(text):
            # rank's canonical spelling is sort; either names the ranking mode.
            return all(n in text or (n == 'rank' and 'sort' in text) for n in names)

        flags = [arg for mode in (first, second) for arg in (
            ('--sort=-fan-in',) if mode.startswith('rank') else (f'--{mode}',))]
        keywords = {('sort' if n == 'rank' else n): ('-fan-in' if n == 'rank' else True) for n in names}
        result, answer = cli_json('imports', str(project), *flags)
        assert result.returncode == 2, f'{first}&{second} must exit 2, got {result.returncode}'
        assert names_both(answer['error']), f'the error must name both modes: {answer["error"]}'
        mcp = reveal_run(['imports', str(project), *flags, '--format', 'json'])
        assert isinstance(mcp, _ToolFailure) and names_both(str(mcp)), f'MCP must reject: {str(mcp)[:200]}'
        with pytest.raises(ValueError) as rejected:
            api(project, **keywords)
        assert names_both(str(rejected.value)), str(rejected.value)

    @pytest.mark.until_cut
    @pytest.mark.parametrize('first,second', [
        ('importers', 'circular'), ('unused', 'circular'), ('circular', 'violations'),
        ('rank=fan-in', 'entrypoints'), ('components', 'external'),
    ])
    def test_two_view_modes_reject_naming_both_on_legacy_spellings(self, project, first, second):
        from reveal.mcp_server import _ToolFailure, reveal_query
        names = [mode.partition('=')[0] for mode in (first, second)]

        def names_both(text):
            return all(n in text or (n == 'rank' and 'sort' in text) for n in names)

        flags = [arg for mode in (first, second) for arg in (
            ('--rank', 'fan-in') if mode.startswith('rank') else (f'--{mode}',))]
        keywords = {n: ('fan-in' if n == 'rank' else True) for n in names}
        for result, answer in (cli_json(uri(project, f'{first}&{second}')),
                               cli_json('imports', str(project), *flags)):
            assert result.returncode == 2, f'{first}&{second} must exit 2, got {result.returncode}'
            assert names_both(answer['error']), f'the error must name both modes: {answer["error"]}'
        mcp = reveal_query(uri(project, f'{first}&{second}'))
        assert isinstance(mcp, _ToolFailure) and names_both(str(mcp)), f'MCP must reject: {str(mcp)[:200]}'
        for request in (lambda: query(uri(project, f'{first}&{second}')), lambda: query(uri(project), **keywords)):
            with pytest.raises(ValueError) as rejected:
                request()
            assert names_both(str(rejected.value)), str(rejected.value)

    @pytest.mark.until_cut
    @pytest.mark.parametrize('controls', ['circular=false', 'entrypoints&unused=0', 'violations=no&components'])
    def test_a_false_findings_mode_does_not_satisfy_the_gate(self, project, controls):
        """B1 at the gate: --fail-on findings needs a selected findings view; a false one is not selected."""
        result, answer = cli_json(uri(project, controls), '--fail-on', 'findings')
        assert result.returncode == 2, f'{controls} has no findings verdict: exit 2, got {result.returncode}'
        assert 'imports gates --circular, --unused and --violations' in answer['error']
        # Positive control: the same false modes beside one selected findings view (no second view).
        false_only = '&'.join(part for part in controls.split('&') if '=' in part)
        # A view other than the false one: circular=false beside a bare circular is one setting twice (BACK-2654).
        view, kind = ('unused', 'unused_imports') if 'circular' in false_only else ('circular', 'circular_dependencies')
        control, gated = cli_json(uri(project, f'{false_only}&{view}'), '--fail-on', 'findings')
        assert control.returncode == 1 and gated['type'] == kind, control.stderr

    @pytest.mark.parametrize('mode', MODES)
    def test_direct_construction_reads_a_false_mode_as_not_selected(self, project, mode):
        """B1 at the owner: the raw-query constructor (deps, calls ?modules, library callers) reads the
        bound value, not key presence; detail=normal does not expand either."""
        from reveal.adapters.imports import ImportsAdapter
        expected = ImportsAdapter(str(project)).get_structure()
        for value in ('false', '0', 'no'):
            assert ImportsAdapter(str(project), f'{mode}={value}').get_structure() == expected
        assert 'verbose' not in ImportsAdapter(str(project), 'circular&detail=normal').get_structure()
        assert ImportsAdapter(str(project), 'circular&detail=full').get_structure()['verbose'] is True

    def test_direct_construction_and_get_view_bind_the_canonical_controls(self, project):
        """The raw-query constructor (deps, calls ?modules, library callers) and get_view bind through
        the same declarations as the URI: canonical names answer, and a value the URI rejects is
        rejected at construction."""
        from reveal.adapters.imports import ImportsAdapter
        expected = RANKING[:2]
        for controls in ('sort=-fan-in&limit=2', 'sort=-fan-in&limit=2&scan-limit=100'):
            got = ImportsAdapter(str(project), controls).get_structure()
            assert (ranking(got), got['total']) == (expected, 7), controls
        adapter = ImportsAdapter(str(project))
        adapter.get_structure()
        assert ranking(adapter.get_view('sort=-fan-in&limit=2')) == expected
        assert adapter.get_view('circular&detail=full')['verbose'] is True
        with pytest.raises(ValueError, match='unused'):
            ImportsAdapter(str(project), 'unused=banana')

    @pytest.mark.until_cut
    def test_direct_construction_binds_the_legacy_controls(self, project):
        from reveal.adapters.imports import ImportsAdapter
        for controls in ('rank=fan-in&top=2', 'sort=-fan-in&top=2&scan-limit=100'):
            got = ImportsAdapter(str(project), controls).get_structure()
            assert (ranking(got), got['total']) == (RANKING[:2], 7), controls
        assert 'verbose' not in ImportsAdapter(str(project), 'circular&verbose=false').get_structure()
        assert ImportsAdapter(str(project), 'circular&verbose').get_structure()['verbose'] is True

    def test_a_false_mode_keyword_is_not_a_second_mode(self, project):
        """Negative control for the two-mode rule: a mode keyword bound False is not selected (B1)."""
        expected = api(project, circular=True)
        assert expected['type'] == 'circular_dependencies'
        for keywords in ({'circular': True, 'unused': False}, {'unused': False, 'circular': True}):
            assert_equal_answer(api(project, **keywords), expected)

    @pytest.mark.until_cut
    @pytest.mark.parametrize('controls', ['circular&unused=false', 'unused=0&circular'])
    def test_a_false_mode_is_not_a_second_mode(self, project, controls):
        """Negative control for the two-mode rule: a mode bound False is not selected (B1)."""
        expected = api(project, circular=True)
        result, answer = cli_json(uri(project, controls))
        assert result.returncode == 0, result.stderr
        assert answer['type'] == 'circular_dependencies'
        assert_equal_answer(_without(answer, UNREAD_WARNINGS), _without(expected, UNREAD_WARNINGS))
        api_uri = query(uri(project, controls))
        assert_equal_answer(_without(api_uri, UNREAD_WARNINGS), _without(expected, UNREAD_WARNINGS))
