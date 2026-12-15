"""BACK-1496 / BACK-1497: result-control flags that used to warn or silently do nothing.

BACK-1496: `--limit N` on hotspots://, calls://, depends:// and testability:// now becomes the
adapter's own `top=N` (declared in CLI_QUERY_FLAGS) instead of "Unknown query param 'limit'";
`--limit 0` means "no cap" everywhere (hotspots' own `top=0` means "nothing"). Adapters with no
natural cap (imports, architecture, deps, ...) keep the warning. Modes that ignore top= say so
(calls://?target=) or honor it (depends://<file>), rather than dropping --limit in silence.

BACK-1497: `--head/--tail/--range` sliced only a single-list result; on a result with several
lists (hotspots://, reveal://) they returned it unchanged in silence. Adapters now declare every
sliceable list in BUDGET_LIST_FIELD (a tuple); undeclared lists are never guessed at, and the
renderers count what they show.
"""
import json
import os
import subprocess
import sys
from argparse import Namespace

import pytest

import reveal.adapters  # noqa: F401  registers every adapter
from reveal.adapters.base import get_adapter_class
from reveal.cli.routing.flag_specs import inject_query_flags
from reveal.cli.routing.uri import _apply_budget_constraints, _apply_head_tail_range


def run_reveal(*args):
    return subprocess.run([sys.executable, '-m', 'reveal.main', *args], capture_output=True,
                          text=True, encoding='utf-8', env={**os.environ, 'REVEAL_DISK_CACHE': '0'})


def _args(**kw):
    base = dict(since=None, until=None, respect_gitignore=True, all=False, verbose=False,
                sort=None, desc=False, limit=None)
    return Namespace(**{**base, **kw})


def _nav(**kw):
    return Namespace(**{'head': None, 'tail': None, 'range': None, **kw})


NATIVE_CAP = ['hotspots', 'calls', 'depends', 'testability']


class TestLimitBecomesNativeTop:
    @pytest.mark.parametrize('scheme', NATIVE_CAP)
    def test_injects_top_not_limit(self, scheme):
        # Hotspots and Testability declare limit as their cap since BACK-2673 (top is its legacy word).
        key = 'limit' if scheme in ('calls', 'hotspots', 'testability') else 'top'
        assert inject_query_flags(f'{scheme}://x', scheme, _args(limit=3)) == f'{scheme}://x?{key}=3'

    @pytest.mark.parametrize('scheme', NATIVE_CAP)
    def test_zero_means_no_cap(self, scheme):
        expected = {'calls': 'limit=0', 'hotspots': 'limit=0', 'testability': 'limit=0'}.get(scheme, 'top=1000000')
        assert inject_query_flags(f'{scheme}://x', scheme, _args(limit=0)) == f'{scheme}://x?{expected}'

    def test_typed_top_and_a_different_limit_are_rejected(self):
        """BACK-2654 rule 1: the typed top used to win over --limit. Since BACK-2673 top is limit's legacy word, so
        the two spellings of the cap meet in the binder, which names both."""
        from reveal.adapters.testability import TestabilityAdapter
        from reveal.utils.query_binding import bind_declared_params
        query = inject_query_flags('testability://x?top=7', 'testability', _args(limit=3)).partition('?')[2]
        with pytest.raises(ValueError, match='top.*limit|limit.*top'):
            bind_declared_params(TestabilityAdapter.PARAM_SPECS, query, transport='uri')
        same = inject_query_flags('testability://x?top=7', 'testability', _args(limit=7)).partition('?')[2]
        assert bind_declared_params(TestabilityAdapter.PARAM_SPECS, same, transport='uri')['limit'] == 7

    @pytest.mark.parametrize('scheme', ['imports', 'architecture', 'deps', 'classify'])
    def test_adapters_without_a_cap_keep_the_universal_key(self, scheme):
        assert inject_query_flags(f'{scheme}://x', scheme, _args(limit=3)) == f'{scheme}://x?limit=3'

    def test_zero_is_left_alone_on_universal_adapters(self):
        assert inject_query_flags('ast://x', 'ast', _args(limit=0)) == 'ast://x?limit=0'

    def test_sort_is_still_universal(self):
        assert inject_query_flags('hotspots://x', 'hotspots', _args(sort='name')) == 'hotspots://x?sort=name'

    def test_all_and_limit_collide_as_an_invalid_request(self):
        """BACK-2654 rule 1: two flags setting top differently name both (--limit used to be dropped with a note)."""
        from reveal.errors import RequestValidationError
        with pytest.raises(RequestValidationError, match='--limit conflicts with --all'):
            inject_query_flags('testability://x', 'testability', _args(all=True, limit=2))

    def test_universal_limit_collision_is_rejected_too(self):
        # ast:// --all is limit=1000000: --all --limit 2 sets limit twice (BACK-2654 rule 1).
        from reveal.errors import RequestValidationError
        with pytest.raises(RequestValidationError, match='--limit conflicts with --all'):
            inject_query_flags('ast://x', 'ast', _args(all=True, limit=2))

    def test_distinct_keys_do_not_collide(self, capsys):
        uri = inject_query_flags('git://x', 'git', _args(since='2026-01-01', limit=2))
        assert uri == 'git://x?since=2026-01-01&limit=2'
        assert capsys.readouterr().err == ''


@pytest.fixture
def tree(tmp_path):
    for name in 'abcd':
        body = 'def f(x):\n' + ''.join(f'    if x == {i}:\n        return {i}\n' for i in range(12))
        (tmp_path / f'{name}.py').write_text(body + '    return 0\n', encoding='utf-8')
    return tmp_path


@pytest.fixture
def imported(tmp_path):
    (tmp_path / 'lib.py').write_text('def helper():\n    return 1\n', encoding='utf-8')
    for name in 'abcde':
        (tmp_path / f'{name}.py').write_text(
            'from lib import helper\n\ndef run():\n    return helper()\n', encoding='utf-8')
    return tmp_path


def _json(stdout):
    return json.loads(stdout)


def _lists(stdout):
    return {k: len(v) for k, v in _json(stdout).items() if isinstance(v, list)}


class TestLimitLive:
    def test_metrics_hotspots_limit_caps_list_without_a_warning(self, tree):
        proc = run_reveal('metrics', str(tree), '--view', 'hotspots', '--limit', '2', '--format', 'json')
        assert proc.returncode == 0, proc.stderr
        assert 'Unknown query param' not in proc.stderr
        assert _lists(proc.stdout)['hotspots'] == 2

    def test_metrics_hotspots_limit_zero_is_uncapped_not_empty(self, tree):
        proc = run_reveal('metrics', str(tree), '--view', 'hotspots', '--limit', '0', '--format', 'json')
        assert proc.returncode == 0, proc.stderr
        assert _lists(proc.stdout)['hotspots'] == 4

    @pytest.mark.parametrize('output_format', ['text', 'json'])
    def test_imports_refuses_limit_on_the_default_view(self, tree, output_format):
        # BACK-2620: limit is a declared Imports control (it caps ?sort=-fan-in); BACK-2656: the default view
        # does not read it, so the request is refused (it was an unused-input note, exit 0).
        proc = run_reveal('imports', str(tree), '--limit', '2', '--format', output_format)
        assert proc.returncode == 2, proc.stderr
        assert "Unknown query param 'limit'" not in proc.stderr
        assert "control 'limit' is not read by this answer (imports, default)" in proc.stderr

    def test_calls_callers_mode_reads_limit(self, imported):
        # Refused until BACK-2986; the rows it keeps are pinned in test_calls_row_cap_back2986.py.
        proc = run_reveal('calls', str(imported), '--callers', 'helper', '--limit', '1', '--format', 'json')
        assert proc.returncode == 0, proc.stderr

    def test_calls_target_mode_all_is_quiet(self, imported):
        proc = run_reveal('calls', str(imported), '--callers', 'helper', '--all', '--format', 'json')
        assert proc.returncode == 0, proc.stderr
        assert "Query param 'top'" not in proc.stderr

    def test_importers_of_a_file_honor_limit_and_keep_the_total(self, imported):
        # depends:// FILE's replacement (BACK-2938): the importers of one file.
        argv = ('imports', str(imported), '--importers', str(imported / 'lib.py'), '--limit', '2')
        proc = run_reveal(*argv, '--format', 'json')
        assert proc.returncode == 0, proc.stderr
        data = _json(proc.stdout)
        assert len(data['importers']) == 2 and data['count'] == 5
        text = run_reveal(*argv).stdout
        assert 'Importers of lib.py: 5' in text and 'showing 2 of 5' in text

    def test_importer_summary_says_n_of_total(self, imported):
        (imported / 'm.py').write_text('import a\n', encoding='utf-8')
        argv = ('imports', str(imported), '--importers', '--limit', '1')
        data = _json(run_reveal(*argv, '--format', 'json').stdout)
        assert data['total'] == 2 and [entry['file'] for entry in data['entries']] == ['lib.py']
        text = run_reveal(*argv).stdout
        assert 'Modules with importers: 2' in text and 'showing 1 of 2' in text

    @pytest.mark.until_cut
    def test_depends_file_mode_honors_limit_and_keeps_the_total(self, imported):
        proc = run_reveal(f'depends://{imported}/lib.py', '--limit', '2', '--format', 'json')
        assert proc.returncode == 0, proc.stderr
        data = _json(proc.stdout)
        assert len(data['dependents']) == 2 and data['count'] == 5
        text = run_reveal(f'depends://{imported}/lib.py', '--limit', '2').stdout
        assert '5 file(s) import this module (showing 2)' in text

    @pytest.mark.until_cut
    def test_depends_summary_says_top_n_of_total(self, imported):
        (imported / 'm.py').write_text('import a\n', encoding='utf-8')
        text = run_reveal(f'depends://{imported}', '--limit', '1').stdout
        assert 'Top 1 of 2 module(s) imported internally' in text

    def test_a_negative_limit_is_rejected(self, tree):
        # A declared control's value (the cap since BACK-2673): the binder refuses it as an invalid request, exit 2.
        proc = run_reveal('metrics', str(tree), '--view', 'hotspots', '--limit', '-1')
        assert proc.returncode == 2
        assert 'limit must be >= 0' in proc.stderr

    @pytest.mark.until_cut
    @pytest.mark.parametrize('flag,said', [('--limit', 'limit must be >= 0'), ('--head', 'head must be >= 0'),
                                           ('--tail', 'tail must be >= 0')])
    def test_negative_counts_are_rejected(self, tree, flag, said):
        # A declared control's value (the cap since BACK-2673; --head/--tail as flag-only modifiers): the binder
        # refuses it as an invalid request, exit 2, on the URI form as on the subcommand.
        proc = run_reveal(f'metrics://{tree}?view=hotspots', flag, '-1')
        assert proc.returncode == 2
        assert said in proc.stderr


class _TwoListAdapter:
    BUDGET_LIST_FIELD = ('file_hotspots', 'function_hotspots')


class TestHeadTailRangeOnSeveralLists:
    RESULT = {'file_hotspots': [{'n': i} for i in range(5)],
              'function_hotspots': [{'n': i} for i in range(6)],
              'risks': [{'r': i} for i in range(4)],
              'next_commands': ['a', 'b', 'c']}

    def _apply(self, capsys, adapter=None, **flags):
        result = json.loads(json.dumps(self.RESULT))
        adapter = adapter or _TwoListAdapter
        out = _apply_head_tail_range(result, _nav(**flags), adapter, scheme='two_list')
        return out, capsys.readouterr().err

    def test_head_slices_each_declared_list(self, capsys):
        out, err = self._apply(capsys, head=2)
        assert [len(out['file_hotspots']), len(out['function_hotspots'])] == [2, 2]
        assert 'applied to each of file_hotspots, function_hotspots' in err

    def test_undeclared_lists_are_never_guessed_at(self, capsys):
        out, _ = self._apply(capsys, head=1)
        assert len(out['risks']) == 4 and out['next_commands'] == ['a', 'b', 'c']

    def test_tail_and_range(self, capsys):
        out, _ = self._apply(capsys, tail=1)
        assert out['file_hotspots'] == [{'n': 4}] and out['function_hotspots'] == [{'n': 5}]
        out, _ = self._apply(capsys, range=(2, 3))
        assert out['file_hotspots'] == [{'n': 1}, {'n': 2}]

    def test_declared_field_absent_is_left_alone_silently(self, capsys):
        # calls:// declares 'levels'/'entries'; claude:// applies --head itself in post_process.
        # A declared adapter whose result lacks its fields is not second-guessed.
        result = {'other': [{'n': i} for i in range(5)]}
        out = _apply_head_tail_range(result, _nav(head=2), get_adapter_class('claude'), scheme='claude')
        assert len(out['other']) == 5 and capsys.readouterr().err == ''

    def test_undeclared_adapter_with_no_list_says_so(self, capsys):
        out = _apply_head_tail_range({'name': 'x'}, _nav(head=2), get_adapter_class('env'),
                                     scheme='env')
        assert out == {'name': 'x'}
        assert '--head has no effect on env://' in capsys.readouterr().err

    def test_single_list_is_silent_as_before(self, capsys):
        out = _apply_head_tail_range({'results': [{'n': i} for i in range(5)]}, _nav(head=2),
                                     get_adapter_class('ast'), scheme='ast')
        assert len(out['results']) == 2 and capsys.readouterr().err == ''

    def test_no_flag_no_note(self, capsys):
        _apply_head_tail_range({'name': 'x'}, _nav())
        assert capsys.readouterr().err == ''

    def test_max_items_cuts_each_list_like_head(self, capsys):
        """BACK-1498: --max-items left a several-list result whole, where --head cut each."""
        out = _apply_budget_constraints(
            {k: list(v) for k, v in self.RESULT.items()},
            Namespace(max_items=2, max_snippet_chars=None), _TwoListAdapter, 'two_list')
        assert (len(out['file_hotspots']), len(out['function_hotspots'])) == (2, 2)
        assert len(out['risks']) == 4  # not a declared list
        cuts = {w['field']: (w['shown'], w['total']) for w in out['meta']['warnings']}
        assert cuts == {'file_hotspots': (2, 5), 'function_hotspots': (2, 6)}
        assert 'budget' not in out['meta']  # a cursor is an offset into one list
        assert '--max-items applied to each of file_hotspots, function_hotspots' in capsys.readouterr().err

    def test_one_list_keeps_its_cursor(self):
        out = _apply_budget_constraints({'file_hotspots': [{'n': i} for i in range(5)]},
                                        Namespace(max_items=2, max_snippet_chars=None),
                                        _TwoListAdapter, 'two_list')
        assert out['meta']['budget']['next_cursor'] == 'offset=2'

    def test_live_ast_max_items(self, tree):
        proc = run_reveal('ast', str(tree), '--max-items', '1', '--format', 'json')
        assert proc.returncode == 0, proc.stderr
        assert _lists(proc.stdout)['results'] == 1
        assert 'has no effect' not in proc.stderr

    def test_live_ast_limit(self, tree):
        proc = run_reveal('ast', str(tree), '--limit', '1', '--format', 'json')
        assert proc.returncode == 0, proc.stderr
        assert _lists(proc.stdout)['results'] == 1

    @pytest.mark.until_cut
    def test_live_ast_head(self, tree):
        proc = run_reveal('ast', str(tree), '--head', '1', '--format', 'json')
        assert proc.returncode == 0, proc.stderr
        assert _lists(proc.stdout)['results'] == 1

    def test_live_calls_ranking_header_counts_what_a_limit_shows(self, imported):
        text = run_reveal('calls', str(imported), '--sort=-callers', '--limit', '1').stdout
        assert 'Showing:               1 of ' in text

    @pytest.mark.until_cut
    def test_live_calls_ranking_header_counts_what_it_shows(self, imported):
        text = run_reveal(f'calls://{imported}?rank=callers', '--head', '1').stdout
        assert 'Showing:               1 of ' in text
