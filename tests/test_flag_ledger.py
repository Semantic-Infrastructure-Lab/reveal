"""Flag ledger (BACK-1514): a flag or query key the user sets is used, refused by name, or named by a note.

Four layers:

1. Unit tests of ``reveal/cli/routing/ledger.py``: what counts as set, used, carried into the
   query, and what the note says.
2. Regressions for flags that used to vanish silently (``sqlite:// --limit``, unknown controls,
   ``--check`` and ``--exclude`` where they cannot apply), on the command lines that answer at the cut.
3. The ratchet: every adapter's default request in the contract harness's ``FIXTURE_REQUESTS`` (each form, the
   subcommand and the URI) runs through ``main`` with each flag in ``PROBES``. The flag is honored (exit 0, the
   answer changed), refused by name (exit 2: an unsupported control, a control this answer does not read, or a value
   the control refuses), or satisfied (``--all`` on an answer with no cap). A retired spelling's refusal never counts:
   its replacement text echoes the flag. On a declared noun the ledger's "has no effect" note is a wrong declaration
   (COMMAND_MODEL "Applicability"), except for the exempt presentation flags; undeclared adapters and ``reveal://``
   keep the note as their outcome. Today's silent pairs would be ``KNOWN_SILENT`` strict xfails, each naming its task.

The fixture is the contract harness's tree plus ``_enrich``, so lists have more than one
item and the git file has two commits.

4. Subcommands (BACK-1539): ``reveal <name>`` runs through ``cli/routing/subcommand.py``,
   which gives it the same ledger (judged against the subcommand's own parser) and the same
   ``--exclude``/REVEAL_IGNORE walk scope. Every subcommand that walks a tree, and each view a retired walker moved
   to, must declare ``--exclude`` and honor both it and REVEAL_IGNORE, or name the flag.
"""

import json
import os
import re
import sqlite3
import subprocess
import sys
from argparse import Namespace
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from unittest.mock import MagicMock

import pytest

from conftest import _run_reveal_direct, _run_reveal_in, production_schemes, without_request_notes
from undeclared_plugin import undeclared_plugin  # noqa: F401  (a fixture: the plugin that declares nothing)
from reveal.cli.defaults import _default_args
from reveal.cli.routing.ledger import FlagLedger, TrackedArgs, delegate, mark, peek
from reveal.utils.query_control import parse_result_control
from reveal.utils.query_parser import (
    collect_query_keys, parse_query_filters, parse_query_params, query_key,
    warn_unknown_query_params)
import test_output_contract_compliance as harness_module

# ---------------------------------------------------------------------------
# 1. Ledger units
# ---------------------------------------------------------------------------


def _ledger(**flags):
    return FlagLedger(_default_args(**flags))


def test_set_flags_are_the_ones_that_differ_from_the_parser_default():
    ledger = _ledger(limit=2, head=None, depth=0)
    assert set(ledger.set_flags) == {'limit', 'depth'}  # --depth 0 is set, not falsy


def test_process_global_flags_are_never_reported():
    """--respect-gitignore is applied process-wide too but is judged, like --exclude, by whether the answer read the
    walk policy (BACK-2721)."""
    ledger = _ledger(respect_gitignore=False, provenance=True, copy=True)
    assert ledger.set_flags == {'respect_gitignore': False}


def test_a_read_through_tracked_args_counts_as_used_and_peek_does_not():
    ledger = _ledger(limit=2, head=3)
    args = ledger.track(_default_args(limit=2, head=3))
    assert isinstance(args, TrackedArgs)
    assert peek(args, 'head') == 3
    assert args.limit == 2
    assert ledger.unused_flags() == ['head']
    mark(args, 'head')
    assert ledger.unused_flags() == []


def test_a_flag_carried_into_the_query_is_judged_by_its_key():
    ledger = _ledger(limit=2)
    args = ledger.track(_default_args(limit=2))
    delegate(args, 'limit', 'top')
    with ledger.dispatching('x?top=2'):
        pass
    assert ledger.unused_flags() == ['limit']  # nobody parsed top=
    with ledger.dispatching('x?top=2'):
        parse_query_params('top=2')
    assert ledger.unused_flags() == ['limit']  # parsed, never read (BACK-1537)
    with ledger.dispatching('x?top=2'):
        parse_query_params('top=2').get('top')
    assert ledger.unused_flags() == []


def test_a_flag_whose_value_is_already_in_the_query_is_carried():
    """reveal f.py --type function routes as ast://f.py?type=function."""
    ledger = _ledger(type='function')
    with ledger.dispatching('f.py?type=function'):
        assert parse_query_params('type=function')['type'] == 'function'
    assert ledger.unused_flags() == []


@pytest.mark.parametrize('query', ['name~=load', 'name=load', '!name=load', 'name~=lo%20ad'])
def test_a_flag_carried_as_a_filter_is_matched_by_its_parsed_key(query):
    """reveal f.py --name load routes as ast://f.py?name~=load; parse_qs read the key as
    'name~', so the flag never matched and drew a false "no effect" note (BACK-1604)."""
    value = 'lo ad' if '%20' in query else 'load'
    ledger = _ledger(name=value)
    with ledger.dispatching(f'f.py?{query}'):
        assert parse_query_filters(query)
    assert ledger.unused_flags() == []


def test_a_flag_whose_value_differs_from_the_filter_is_still_unused():
    ledger = _ledger(name='load')
    with ledger.dispatching('f.py?name~=save'):
        pass
    assert ledger.unused_flags() == ['name']


def test_a_query_key_no_parser_saw_is_reported_once():
    ledger = _ledger()
    with ledger.dispatching('t.db?bogus=1&name>2&bogus=3'):
        parse_query_filters('name>2')  # a filter parser uses every key it parses
    assert ledger.unused_query_keys() == ['bogus']


def test_query_key_normalizes_filters_and_negation():
    assert [query_key(p) for p in ('limit=2', 'lines>50', '!draft', 'name~=x', 'show')] == \
        ['limit', 'lines', 'draft', 'name', 'show']


def test_query_keys_are_collected_only_inside_a_dispatch():
    parse_query_params('outside=1').get('outside')
    with collect_query_keys() as log:
        parse_query_filters('x>1')
        params = parse_query_params('a=1&b')
    assert log.seen == {'x', 'a', 'b'} and log.used == {'x'}
    params.get('a')  # bound at parse time: a read after the block still lands in its log
    assert log.used == {'x', 'a'}


# BACK-1537: a dict parser's key is used when the adapter reads it, not when it is parsed.

def test_query_params_record_reads_and_peeks_do_not():
    with collect_query_keys() as log:
        params = parse_query_params('limit=2&content~=x&sort=name&flag')
        assert list(params.peek_items()) == [('limit', '2'), ('content~', 'x'), ('sort', 'name'),
                                             ('flag', True)]
        assert log.used == set()
        params.get('content~')
        assert 'sort' in params
        params['flag']
        params.get('absent')
    assert log.used == {'content', 'sort', 'flag', 'absent'}  # normalized like the ledger's keys


@pytest.mark.parametrize('walk', [list, lambda p: p.items(), lambda p: dict(p), lambda p: {**p},
                                  lambda p: p.copy(), lambda p: (lambda **kw: kw)(**p)])
def test_walking_a_whole_query_counts_every_key(walk):
    """A consumer this class cannot see into (a helper handed the dict) never gets a false note."""
    with collect_query_keys() as log:
        walk(parse_query_params('a=1&b=2'))
    assert log.used == {'a', 'b'}


def test_result_control_counts_a_key_when_a_field_is_read():
    with collect_query_keys() as log:
        rest, control = parse_result_control('limit=2&sort=-name&type=x')
    assert rest == 'type=x' and log.seen == {'limit', 'sort'} and log.used == set()
    assert control.limit == 2
    assert log.used == {'limit'}
    assert control.sort_descending
    assert log.used == {'limit', 'sort'}


def test_an_unknown_key_warning_counts_as_the_note():
    """The adapter's own 'Unknown query param' warning named it; the ledger must not repeat it."""
    with collect_query_keys() as log:
        params = parse_query_params('bogus=1&limit=2')
        warn_unknown_query_params(params, {'limit'}, stream=StringIO())
    assert log.used == {'bogus'}


def test_a_parsed_but_unread_key_gets_the_not_for_this_view_note():
    ledger = _ledger(limit=2)
    args = ledger.track(_default_args(limit=2))
    delegate(args, 'limit', 'limit')
    with ledger.dispatching('f.py?limit=2&raw=1&bogus=1'):
        parse_query_params('limit=2&raw=1')
    err = StringIO()
    ledger.report('git', stream=err)
    assert err.getvalue() == (
        "Note: --limit has no effect on this git:// query -- the adapter accepts it, but not "
        "for this view.\n"
        "Note: query param 'bogus' has no effect on git:// -- this adapter does not read it.\n"
        "Note: query param 'raw' has no effect on this git:// query -- the adapter accepts it, "
        "but not for this view.\n")


def test_note_names_every_unused_flag_and_the_bare_path_hint():
    """Flags appear in parser order, so the note is stable."""
    ledger = _ledger(limit=2, depth=1)
    err = StringIO()
    ledger.report('sqlite', stream=err)
    assert err.getvalue() == (
        "Note: --limit, --depth has no effect on sqlite:// queries -- not supported by this "
        "adapter. Use a bare path scan (reveal <path> --depth) instead.\n")


def test_mock_args_are_not_tracked():
    """Unit tests drive handle_uri with MagicMock args; every attribute of a mock 'differs'
    from the default, so tracking them would report every flag."""
    args = MagicMock()
    assert peek(args, 'head') is args.head
    mark(args, 'head')  # no ledger: a no-op, not an error
    delegate(args, 'limit', 'top')


# ---------------------------------------------------------------------------
# 2. Regressions: flags that used to vanish
# ---------------------------------------------------------------------------


def _cli(*argv, cwd):
    """``reveal ARGV`` from *cwd*, in-process: the request is typed as a command line, so the cut's spelling checks
    reach it, which a subprocess keeping the shipped stages does not (BACK-2966)."""
    return _run_reveal_in(cwd, *argv)


@pytest.fixture
def db(tmp_path):
    conn = sqlite3.connect(str(tmp_path / 't.db'))
    for i in range(3):
        conn.execute(f'CREATE TABLE t{i} (a)')
    conn.commit()
    conn.close()
    return tmp_path


def test_sqlite_limit_is_named_not_dropped(db, undeclared_plugin):
    """The BACK-1514 repro (all tables listed, and no word about --limit): since sqlite is declared (BACK-2626) the
    unsupported control is refused by name, before any answer; an undeclared adapter still notes it. The undeclared one
    is a plugin (tests/undeclared_plugin.py): every core noun is declared since diff:// (BACK-2214)."""
    proc = _cli('sqlite://t.db', '--limit', '2', cwd=db)
    assert proc.returncode == 2 and not proc.stdout
    assert "unsupported control '--limit'; supported controls: --view" in proc.stderr
    proc = _run_reveal_direct(f'{undeclared_plugin}://x', '--limit', '2')
    assert proc.returncode == 0 and 'Note: --limit has no effect on undeclared://' in proc.stderr


def test_an_unknown_control_is_named(db):
    proc = _cli('sqlite://t.db', '--bogus', '1', cwd=db)  # declared (BACK-2626): an unknown control is an invalid request
    assert proc.returncode == 2 and "unsupported control '--bogus'; supported controls: --view" in proc.stderr


@pytest.mark.until_cut
def test_unread_query_key_is_named(db):
    """The query-string spelling of an unknown control, while query strings answer."""
    proc = _cli('sqlite://t.db?bogus=1', cwd=db)  # declared (BACK-2626): an unknown key is an invalid request
    assert proc.returncode == 2 and "unsupported control 'bogus'; supported controls: --view" in proc.stderr


def test_exclude_on_an_adapter_that_never_walks_is_named(db, undeclared_plugin):
    for uri in ('sqlite://t.db', 'help://adapters'):  # declared (BACK-2626; help since BACK-2773): refused by name
        proc = _cli(uri, '--exclude', 'tests', cwd=db)
        assert proc.returncode == 2 and "unsupported control '--exclude'" in proc.stderr
    proc = _run_reveal_direct(f'{undeclared_plugin}://x', '--exclude', 'tests')  # undeclared: named by the ledger
    assert proc.returncode == 0 and f'Note: --exclude has no effect on {undeclared_plugin}://' in proc.stderr


@pytest.fixture
def jsons(tmp_path):
    (tmp_path / 'obj.json').write_text('{"a": 1, "b": [1, 2, 3]}', encoding='utf-8')
    (tmp_path / 'arr.json').write_text('[{"n": 1}, {"n": 2}]', encoding='utf-8')
    return tmp_path


@pytest.mark.parametrize('argv, answer', [
    (('json://obj.json', '--view', 'keys'), 'json_keys'),
    (('json://obj.json', '--view', 'schema'), 'json_schema'),
    (('json://obj.json', '--view', 'flatten'), 'json_flatten'),
    (('json://arr.json', '--where', 'n=1'), 'json_value'),
    (('json://arr.json', '--limit', '1'), 'json_value'),
])
def test_json_modes_and_applied_filters_get_no_note(jsons, argv, answer):
    """BACK-1542: the modes were read from the raw query, so ?keys (which works) was told 'this adapter does not
    read it'. Each answers its view with no note (data-only, a setting with no flag, retired with the query string)."""
    proc = _cli(*argv, '--format', 'json', cwd=jsons)
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)['type'] == answer
    assert 'has no effect' not in proc.stderr, proc.stderr


@pytest.mark.parametrize('argv, control', [(('json://obj.json', '--where', 'bogus=1'), 'where'),
                                           (('json://obj.json', '--limit', '1'), 'limit')])
def test_json_filters_on_an_object_are_named(jsons, argv, control):
    """BACK-1542: filters and ?limit apply to arrays; on an object they were silently
    dropped (a filter counted as used when parsed, ?limit when validated). Only the data shows
    they are unread, so the answer names them in the one shared warning (BACK-2656, Q2), which
    counts as their read: the ledger does not name them again."""
    proc = _cli(*argv, '--format', 'json', cwd=jsons)
    assert proc.returncode == 0 and not proc.stderr
    warnings = json.loads(proc.stdout)['meta']['warnings']
    assert [(warning['type'], warning['fields']) for warning in warnings] == [('control_unread_by_data', [control])]
    assert 'has no effect on this data' in warnings[0]['message']


def test_check_on_an_adapter_without_check_is_named(undeclared_plugin):
    # undeclared (env:// is declared: --check is its noted legacy flag; help:// refuses it since BACK-2773)
    proc = _run_reveal_direct(f'{undeclared_plugin}://x', '--check')
    assert f'Note: --check has no effect on {undeclared_plugin}://' in proc.stderr


@pytest.mark.parametrize('argv', [('ast', 'm.py', '--limit', '1'), ('m.py', '--type', 'function'),
                                  ('ast', '.', '--exclude', 'x'), ('ast', 'm.py', '--format', 'json'),
                                  ('m.py', '--name', 'a'), ('.', '--name', 'a'),  # BACK-1604
                                  pytest.param(('m.py', '--search', 'a'), marks=pytest.mark.until_cut)])
def test_a_used_flag_gets_no_note(db, argv):
    (db / 'm.py').write_text('def a():\n    pass\n\n\ndef b():\n    pass\n', encoding='utf-8')
    proc = _cli(*argv, cwd=db)
    assert proc.returncode == 0 and proc.stdout, (argv, proc.stderr)
    assert 'has no effect' not in proc.stderr, (argv, proc.stderr)


def _cap_tree(db):
    for index in range(5):
        (db / f'm{index}.py').write_text(
            f'import m{(index + 1) % 5}\n\ndef f{index}():\n'
            f'    return m{(index + 1) % 5}.f{(index + 1) % 5}()\n', encoding='utf-8')


_NATIVE_CAPS = [('calls', ('--sort=-callers',)), ('imports', ('--sort=-fan-in',)), ('overview', ())]


@pytest.mark.parametrize('noun,mode', _NATIVE_CAPS)
def test_declared_native_cap_accepts_limit(db, noun, mode):
    """--limit caps a declared noun's own ranked list: it answers with no note, and a wider cap answers differently."""
    _cap_tree(db)
    capped, wider = (_cli(noun, '.', *mode, '--limit', n, '--format', 'json', cwd=db) for n in ('2', '4'))
    assert [capped.returncode, wider.returncode] == [0, 0], [capped.stderr, wider.stderr]
    assert 'has no effect' not in capped.stderr
    assert json.loads(capped.stdout) != json.loads(wider.stdout)


@pytest.mark.until_cut
@pytest.mark.parametrize('noun,mode', _NATIVE_CAPS)
def test_declared_native_cap_top_is_limit(db, noun, mode):
    """--top, the legacy word, answers as --limit with its one replaced-by note (BACK-2622)."""
    _cap_tree(db)
    results = [_cli(noun, '.', *mode, flag, '2', '--format', 'json', cwd=db) for flag in ('--top', '--limit')]
    assert [result.returncode for result in results] == [0, 0], [r.stderr for r in results]
    legacy, canonical = (json.loads(result.stdout) for result in results)
    replacement = {'calls': '--limit N; 0 is uncapped', 'imports': '--limit N; 0 is uncapped',
                   'overview': '--limit N, which caps each map section; 0 is uncapped'}  # BACK-2622
    notes = [w for w in legacy['meta']['warnings'] if w.get('field') == f'param:{noun}.top']
    assert len(notes) == 1
    assert notes[0]['replacement'] == replacement[noun]
    legacy['meta']['warnings'].remove(notes[0])
    if 'metadata' in legacy:  # imports' metadata is meta's alias (BACK-2601): the note is in it too
        legacy['metadata']['warnings'].remove(notes[0])
    assert legacy == canonical


# ---------------------------------------------------------------------------
# 3. The ratchet: noun x flag, honored, refused by name, or satisfied
# ---------------------------------------------------------------------------

# dest -> (spelling, the words the probe adds). One flag per mechanism that stays: the binder (limit, sort, since),
# the router's page budget (max_items), walk scope (exclude), the cap lift (all) and the bare-path family (depth stands
# for depth/ext/type/fast, which share one path). --head and --check retire (RETIREMENTS flag:<noun>.--head and
# flag:--check, tests/test_cut_retirements_back2937.py); reveal:// --check stays (test_reveal_check_is_honored).
PROBES = {
    'limit': ('--limit', ['--limit', '1']),
    'sort': ('--sort', ['--sort', 'name']),
    'since': ('--since', ['--since', '2099-01-01']),
    'max_items': ('--max-items', ['--max-items', '1']),
    'exclude': ('--exclude', ['--exclude', 'tests']),
    'all': ('--all', ['--all']),
    'depth': ('--depth', ['--depth', '1']),
}

# The global presentation flags exempt from Applicability (COMMAND_MODEL "Applicability", Scott 2026-11-22,
# BACK-2744): on an answer with nothing to shape they answer with the ledger's one-line unused note, on any noun. The
# conformance file holds the full table (APPLICABILITY_EXEMPT_GLOBALS); max_items is the one probed here.
EXEMPT_GLOBALS = {'max_items'}

# (label, dest) -> task, for a flag that is read yet shows no effect on the fixture. Empty since
# BACK-1538: every pair now shows its effect (xfail strict, so a new row must name its task).
KNOWN_SILENT: dict = {}

# label -> the request every probe of it runs on, where the fixture request selects an answer without the list the
# probes act on: Calls' ranking (a default cap of 10 rows, so a wider one shows), every Patches group.
BASE_REQUESTS = {'calls': ['calls', 'proj', '--sort=-callers'], 'patches': ['patches', 'proj']}

# (label, dest) -> the request a probe and its baseline run on, where the default answer has no cap for the flag to
# lift: Metrics' per-file rows are uncapped, so --all (limit there) is judged on the ranking view it caps
# (BACK-2654 Step 5). diff's fixture pair is two files, which --exclude has nothing to prune in (satisfied quietly,
# D-2730-2): a directory pair walks both sides (BACK-2214).
PROBE_REQUESTS = {('metrics', 'all'): ['metrics', 'proj', '--view', 'hotspots'],
                  ('diff', 'exclude'): ['diff', 'proj', 'proj/tests'],
                  ('diff://', 'exclude'): ['diff://proj:proj/tests']}

# Each adapter's default request, in each form (the views are other answers of the same nouns). check and health
# are subcommands of no adapter: argparse refuses what their parsers do not declare.
TARGETS = sorted(label for label, argv in harness_module.FIXTURE_REQUESTS.items()
                 if label in (harness_module._noun(argv), f'{harness_module._noun(argv)}://')
                 and harness_module._noun(argv) in production_schemes())

def _enrich_past_default_caps(root, proj):
    """More items than any adapter's default cap, so --all (and --limit/--exclude) can show.

    Defaults being lifted: ast 200 results, calls/hotspots 10, architecture 5 per section,
    testability 20 groups, claude 20 sessions (BACK-1538).
    """
    (proj / 'many.py').write_text(''.join(
        f'def fn_{i}():\n    return fn_{i + 1}()\n\n\n' for i in range(210)), encoding='utf-8')
    branches = ''.join(f'    if x == {i}:\n        return {i}\n' for i in range(12))
    for i in range(12):
        (proj / f'mod_{i}.py').write_text(f'def m_{i}():\n    return {i}\n', encoding='utf-8')
        (proj / f'hot_{i}.py').write_text(
            f'import mod_{i}\nimport thirdparty_{i}\n\n\ndef hot_{i}(x):\n{branches}    return mod_{i}.m_{i}()\n',
            encoding='utf-8')
    (proj / 'targets.py').write_text(''.join(f'def t_{i}():\n    return {i}\n\n\n' for i in range(22)),
                                    encoding='utf-8')
    (proj / 'tests' / 'test_many_patches.py').write_text(
        'from unittest import mock\nimport targets\n\n\ndef test_many():\n' + ''.join(
            f'    with mock.patch("targets.t_{i}"), mock.patch("targets.t_{i}"), '
            f'mock.patch("targets.t_{i}"):\n        pass\n' for i in range(22)), encoding='utf-8')
    # --exclude tests must change hotspots (the heaviest function lives in tests/) and trace
    # (tests/ holds a second `main`, so the entry point is ambiguous until tests are excluded).
    heavy = ''.join(f'    if x == {i}:\n        return {i}\n' for i in range(40))
    (proj / 'tests' / 'test_heavy.py').write_text(
        f'def main():\n    return 0\n\n\ndef test_heavy(x):\n{heavy}    return -1\n', encoding='utf-8')
    for i in range(22):
        d = root / 'home' / '.claude' / 'projects' / f'-extra{i}'
        d.mkdir(parents=True)
        (d / f'session-{i}.jsonl').write_text(
            f'{{"type": "user", "sessionId": "session-{i}", "timestamp": "2026-01-02T00:00:00Z", '
            '"message": {"role": "user", "content": "hi"}}\n', encoding='utf-8')


def _enrich(root):
    """More than one item in every list the probes cut, and a second git commit."""
    proj = root / 'proj'
    with open(proj / 'app.py', 'a', encoding='utf-8') as f:
        f.write('\n\ndef alpha(x):\n    if x:\n        return 1\n    return 2\n\n\n'
                'def beta():\n    return alpha(1)\n\n\nclass Gamma:\n    def run(self):\n'
                '        return beta()\n')
    (proj / 'lib.py').write_text('def zeta():\n    return 3\n\n\ndef eta():\n    return zeta()\n',
                                 encoding='utf-8')
    (proj / 'tests' / 'test_lib.py').write_text('def test_zeta():\n    assert True\n',
                                                encoding='utf-8')
    (proj / 'README.md').write_text('# Proj\n\nSee [app](app.py).\n\n## Usage\n\ntext\n\n'
                                    '## More\n\n[lib](lib.py)\n', encoding='utf-8')
    # Positive pressure: several dependency targets, patch groups, callers and
    # complex functions. Tests must matter when --exclude tests is applied.
    (proj / 'tests' / 'test_pressure.py').write_text(
        'from unittest import mock\nimport lib\nimport app\n\n'
        'def test_pressure():\n    app.helper()\n    lib.zeta()\n'
        '    with mock.patch("lib.zeta"), mock.patch("app.alpha"):\n        pass\n',
        encoding='utf-8')
    branches = ''.join(f'    if x == {i}:\n        return {i}\n' for i in range(12))
    (proj / 'pressure.py').write_text(
        'import app\nimport lib\n\n' + ''.join(
            f'def pressure_{i}(x):\n{branches}    return app.helper()\n\n' for i in range(4)),
        encoding='utf-8')
    (proj / 'GUIDE.md').write_text('---\ntitle: Guide\n---\n# Guide\n\n## One\n', encoding='utf-8')
    (proj / 'data.json').write_text(
        '[{"name": "b", "n": 2}, {"name": "a", "n": 1}, {"name": "c", "n": 3}]', encoding='utf-8')
    # two contracts of one kind, so contracts' --limit 1 cuts a list (BACK-2947)
    (root / 'proj' / 'ports.py').write_text('from abc import ABC, abstractmethod\n' + ''.join(
        f'\n\nclass Port{i}(ABC):\n    @abstractmethod\n    def go(self):\n        ...\n' for i in range(2)), encoding='utf-8')
    # two entries in one surface category, so surface's --limit 1 cuts a list (BACK-2623)
    (proj / 'settings.py').write_text('import os\n\nA = os.getenv("PROBE_A")\nB = os.getenv("PROBE_B")\n',
                                      encoding='utf-8')
    _enrich_past_default_caps(root, proj)
    conn = sqlite3.connect(str(proj / 'app.db'))
    conn.execute('CREATE TABLE orders (id INTEGER)')
    conn.execute('CREATE TABLE audit (id INTEGER)')
    conn.commit()
    conn.close()
    if (proj / 'data.xlsx').exists():
        import openpyxl
        wb = openpyxl.load_workbook(str(proj / 'data.xlsx'))
        for i in range(3):
            wb.active.append([f'r{i}', i])
        wb.create_sheet('Second').append(['x'])
        wb.save(str(proj / 'data.xlsx'))
    if (root / '.git').exists():
        env = dict(os.environ, GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@example.com',
                   GIT_COMMITTER_NAME='t', GIT_COMMITTER_EMAIL='t@example.com',
                   GIT_AUTHOR_DATE='2020-01-01T00:00:00', GIT_COMMITTER_DATE='2020-01-01T00:00:00')
        for cmd in (['add', 'proj'], ['commit', '-q', '-m', 'more']):
            subprocess.run(['git', '-C', str(root)] + cmd, check=True, env=env, capture_output=True)


_REFUSED_BY_NAME = ('unsupported control', 'is not read by this answer')
_RETIRED = ('is deprecated; use', 'was removed; use')


def _probe_request(label, dest):
    return PROBE_REQUESTS.get((label, dest)) or BASE_REQUESTS.get(label) or harness_module.FIXTURE_REQUESTS[label]


class _FlagHarness(harness_module._Harness):
    def probe(self, argv, *flags):
        """(exit code, stdout, stderr) for the command line `argv` with `flags`, in JSON."""
        return self.run_subcommand(*argv, *flags, '--format', 'json')[:3]


@pytest.fixture(scope='module')
def flag_harness(tmp_path_factory):
    root = tmp_path_factory.mktemp('flag_ledger')
    harness_module._build_tree(root)
    _enrich(root)
    return _FlagHarness(root)


def _retired_on(label, dest):
    """The RETIREMENTS row that retires the probe's flag on this noun (surface --depth, pack --since), or None: its
    refusal is a retirement row's (tests/test_cut_retirements_back2937.py), not this ratchet's. Read from the rows, so
    the pair returns at the cut, when the flag becomes an unknown control."""
    from reveal.cli.invocation import RETIREMENTS
    option = PROBES[dest][0]
    row = RETIREMENTS.get(f'param:{harness_module._noun(harness_module.FIXTURE_REQUESTS[label])}.{dest}')
    return row if row is not None and f'({option} ' in row.old else None


def _cases():
    params = []
    for label in TARGETS:
        for dest in PROBES:
            if _retired_on(label, dest):
                continue
            task = KNOWN_SILENT.get((label, dest))
            marks = [pytest.mark.xfail(strict=True, reason=f'{task}: dropped silently')] if task else []
            params.append(pytest.param(label, dest, marks=marks, id=f'{label}-{dest}'))
    return params


def test_retired_probe_pairs_are_retirement_rows():
    """The pairs left out of the matrix are the ones a RETIREMENTS row refuses, each naming its replacement."""
    left_out = {(label, dest) for label in TARGETS for dest in PROBES if _retired_on(label, dest)}
    assert {(harness_module._noun(harness_module.FIXTURE_REQUESTS[label]), dest) for label, dest in left_out} <= {
        ('pack', 'since'), ('surface', 'depth')}


def test_known_silent_rows_name_real_cases():
    assert {label for label, _ in KNOWN_SILENT} <= set(TARGETS)
    assert {dest for _, dest in KNOWN_SILENT} <= set(PROBES)
    assert {label for label, _ in PROBE_REQUESTS} <= set(TARGETS) and {d for _, d in PROBE_REQUESTS} <= set(PROBES)
    assert set(BASE_REQUESTS) <= set(TARGETS)
    assert EXEMPT_GLOBALS <= set(PROBES)


def test_every_runnable_adapter_is_probed():
    runnable = set(production_schemes()) - set(harness_module.NOT_RUNNABLE) - harness_module._retired('scheme')
    assert runnable <= {harness_module._noun(harness_module.FIXTURE_REQUESTS[label]) for label in TARGETS}


def _declared(argv):
    """A noun whose controls are declared: the ledger's unused note there means a wrong declaration. reveal:// keeps the
    ledger as its outcome, as undeclared adapters (nginx, plugins) and the subcommands of no adapter do."""
    from reveal.cli.routing.declared import declared_adapter_class
    noun = harness_module._noun(argv)
    return noun != 'reveal' and noun in production_schemes() and declared_adapter_class(noun) is not None


@pytest.mark.parametrize('label, dest', _cases())
def test_flag_is_honored_or_named(flag_harness, label, dest):
    """A set flag is honored (exit 0, the answer changed), refused by name (exit 2, 'unsupported control' or 'not read
    by this answer'), or satisfied (--all on an answer with no cap), never dropped (BACK-1514). A retired spelling's
    refusal names nothing; on a declared noun the ledger's unused note is a wrong declaration (COMMAND_MODEL
    'Applicability'), except for the exempt presentation flags."""
    argv = _probe_request(label, dest)
    reason = harness_module._unrunnable(flag_harness, argv)
    if reason:
        pytest.skip(reason)
    option, words = PROBES[dest]
    base_code, base_out, base_err = flag_harness.probe(argv)
    assert base_code == 0, f'{label}: the base request did not answer (exit {base_code}): {base_err[-300:]}'
    code, out, err = flag_harness.probe(argv, *words)
    assert not any(phrase in err for phrase in _RETIRED), f'{option} on {label} was refused as a retired spelling: {err}'
    names = option in err or f"'{dest}'" in err or f"'{dest.replace('_', '-')}'" in err
    named = code == 2 and any(phrase in err for phrase in _REFUSED_BY_NAME) and names
    # A value the control refuses (a sort field the answer lacks, a bound that needs a search, a value given twice) is
    # read: exit 2 naming the control.
    validated = code == 2 and (names or re.search(rf'\b{dest}\b', err) is not None)
    noted = code == 0 and 'has no effect' in err and option in err
    honored = code == 0 and out != base_out
    if noted and _declared(argv):
        assert dest in EXEMPT_GLOBALS, (
            f'{option} on {label}: the ledger noted it unused on a declared noun, a wrong declaration: {err}')
    assert named or validated or noted or honored or _satisfied(flag_harness, argv, dest), (
        f'{option} on {label} changed nothing and nothing named it (exit {code}: {err[-300:]}). Honor it, or make '
        f'sure the ledger sees that it went unused (reveal/cli/routing/ledger.py).')


def _typed_selection(argv):
    """The typed values a command line gives, by control name: what ``--all`` binds its cap from on the subcommand."""
    selection, words = {}, list(argv[1:])
    while words:
        word = words.pop(0)
        if not word.startswith('--'):
            continue
        name, sep, value = word[2:].partition('=')
        if not sep:
            value = words.pop(0) if words and not words[0].startswith('--') else True
        selection[name] = value
    return selection


def _satisfied(harness, argv, dest):
    """--all on a declared noun's answer with no cap is satisfied (the answer is every row): it answers quietly
    (Scott 2026-11-18, BACK-2656), judged by the one rule the CLI applies on the request's own values, never listed
    by hand."""
    from reveal.adapters.base import get_adapter_class
    from reveal.cli.routing.flag_specs import FLAG_SPECS, declared_flag_fragment, lifts_no_cap
    spec = next((flag for flag in FLAG_SPECS if flag.dest == dest), None)
    noun = harness_module._noun(argv)
    if spec is None or not spec.answer_cap or noun not in production_schemes():
        return False
    if harness_module._is_uri(argv):
        target, _, selection = argv[0].partition('://')[2].partition('?')
    else:
        target = next((word for word in argv[1:] if not word.startswith('--')), '')
        selection = _typed_selection(argv)
    adapter = get_adapter_class(noun)
    fragment = declared_flag_fragment(spec, adapter, selection, str(harness.root / target))
    if lifts_no_cap(spec, adapter, fragment):
        return True
    # A cap whose declared default is already every row (surface's limit, BACK-2623): --all binds its uncapped value,
    # so the answer is the default one, every row
    key, _, value = (fragment or '').partition('=')
    cap = next((p for p in adapter.PARAM_SPECS if key in p.spellings), None)
    return cap is not None and cap.zero_uncaps and cap.default in (None, 0) and value == '0'


def test_reveal_check_is_honored(flag_harness):
    """reveal:// --check stays (the file form's --check retires to reveal check). Bare reveal:// --check is the ~50 s
    self-validation ci-local runs as its own step; one V rule shows it is honored (BACK-2144)."""
    base_code, base_out, _ = flag_harness.probe(['reveal://'])
    code, out, err = flag_harness.probe(['reveal://'], '--check', '--select', 'V001')
    assert base_code == 0 and code == 0, err
    assert out != base_out and json.loads(out)['type'] == 'reveal_check'


def test_tracked_args_behave_like_the_namespace_they_copy():
    args = FlagLedger(_default_args()).track(_default_args(limit=3))
    assert isinstance(args, Namespace)
    assert args.limit == 3 and getattr(args, 'no_such_flag', 'd') == 'd'
    args.limit = 4
    assert args.limit == 4


# ---------------------------------------------------------------------------
# 4. Subcommands (BACK-1539): the same ledger and walk scope through one seam
# ---------------------------------------------------------------------------

from functools import partial
from reveal.cli.routing.declared import create_declared_parser
from reveal.cli.routing.ledger import complete  # noqa: E402
from reveal.cli.routing.subcommand import dispatch_subcommand  # noqa: E402
create_surface_parser = partial(create_declared_parser, 'surface')


def test_a_subcommand_ledger_judges_flags_against_its_own_parser():
    """--kind is surface's own flag and --perf comes from the shared parent; neither is on
    the main parser's defaults, which is what the URI ledger compares against."""
    parser = create_surface_parser()
    ledger = FlagLedger(parser.parse_args(['.', '--kind', 'env', '--perf']), parser=parser,
                        subcommand='surface')
    assert set(ledger.set_flags) == {'kind', 'perf'}
    err = StringIO()
    ledger.report(stream=err)
    note = err.getvalue()
    assert "has no effect on 'reveal surface' -- this subcommand does not use it" in note
    assert '--kind' in note and '--perf' in note


def _dispatch(runner, *argv):
    parser = create_surface_parser()
    err = StringIO()
    with redirect_stderr(err):
        try:
            dispatch_subcommand('surface', parser, runner, parser.parse_args(list(argv)))
        except SystemExit:
            pass
    return err.getvalue()


def test_a_findings_exit_still_reports_and_an_error_exit_does_not():
    """deps/hotspots/check/health/review exit nonzero after printing their result: the flags
    were applied (or not), so the note belongs. An early error exit applied nothing."""
    def findings(args):
        complete(args)
        sys.exit(1)

    def error(args):
        sys.exit(1)

    assert '--perf' in _dispatch(findings, '.', '--perf')
    assert _dispatch(error, '.', '--perf') == ''
    assert _dispatch(lambda args: args.perf, '.', '--perf') == ''  # read = used


def _walk_tree(root):
    """A project whose skipme/ shows up in every walking subcommand's output.

    The config root sits above the walked path, as in a real repo (``reveal surface src``):
    that is where REVEAL_IGNORE went unhonored, since a walker matching patterns against the
    config root sees ``proj/skipme/...``, not ``skipme/...``."""
    (root / '.reveal.yaml').write_text('root: true\n', encoding='utf-8')
    proj = root / 'proj'
    (proj / 'skipme').mkdir(parents=True)
    (proj / 'tests').mkdir()
    (proj / 'app.py').write_text(
        'from abc import ABC, abstractmethod\n\nfrom skipme.extra import extra_fn\n\n\n'
        'class Base(ABC):\n    @abstractmethod\n    def run(self):\n        ...\n\n\n'
        'def main(x):\n    if x:\n        return extra_fn(x)\n    return 0\n', encoding='utf-8')
    (proj / 'skipme' / '__init__.py').write_text('', encoding='utf-8')
    (proj / 'skipme' / 'extra.py').write_text(
        'import os\nimport sys\n\nfrom app import Base\n\n\nclass Impl(Base):\n'
        '    def run(self):\n        return 1\n\n\ndef extra_fn(x):\n'
        + ''.join(f'    if x == {i}:\n        return {i}\n' for i in range(25))
        + '    return os.sep\n', encoding='utf-8')
    (proj / 'tests' / 'test_app.py').write_text(
        'from unittest.mock import patch\n\n\n@patch("skipme.extra.extra_fn")\n'
        '@patch("skipme.extra.os")\ndef test_main(a, b):\n    pass\n', encoding='utf-8')
    (proj / 'README.md').write_text('# Proj\n\nSee [app](app.py).\n', encoding='utf-8')
    (proj / 'skipme' / 'notes.md').write_text('# Excluded notes\n', encoding='utf-8')
    # More of everything than any default --top shows, so --verbose (lift the cap) is visible.
    (proj / 'many').mkdir()
    for i in range(30):
        (proj / 'many' / f'mod{i}.py').write_text(
            f'import json\n\nfrom app import main\n\n\ndef work{i}(x):\n'
            + ''.join(f'    if x == {j}:\n        return main({j})\n' for j in range(12 + i % 5))
            + '    return 0\n', encoding='utf-8')
    # 30 targets patched 3 times each: past testability's --min-patches 3 and its --top 20.
    (proj / 'tests' / 'test_many.py').write_text('from unittest.mock import patch\n\n\n' + ''.join(
        f'@patch("many.mod{i}.work{i}")\ndef test_{i}_{k}(m):\n    pass\n\n\n'
        for i in range(30) for k in range(3)), encoding='utf-8')
    return proj


# name -> argv after the subcommand, for every current subcommand that walks a tree. A subcommand a RETIREMENTS row
# retires is left out; the view replacing it is a WALK_VIEWS row, so its walk scope is still checked.
WALKERS = {
    'ast': ['proj'],
    'calls': ['proj', '--sort=-callers'],
    'check': ['proj'],
    'contracts': ['proj'],
    # A directory pair walks both sides; the right side has no skipme/, so pruning it changes the comparison (BACK-2214).
    'diff': ['proj', 'proj/many'],
    'imports': ['proj'],
    'markdown': ['proj'],
    'metrics': ['proj'],
    'overview': ['proj'],
    'pack': ['proj'],
    'surface': ['proj'],
    # The pressure view (testability's replacement) walks the production tree skipme/ lives in; the default view reads
    # only test files.
    'patches': ['proj', '--view', 'pressure', '--test-paths', 'proj/tests'],
}
# label -> the whole command line of a walking view the retired subcommands moved to (overview took architecture's,
# patches --view pressure testability's): deps -> imports --external, trace -> calls --callees.
WALK_VIEWS = {
    'imports-external': ['imports', 'proj', '--external'],
    'calls-callees': ['calls', 'proj', '--callees', 'main', '--detail', 'full'],
}
# Subcommands that take --verbose, and what else each needs to run on the tree.
VERBOSE_TAKERS = dict(WALKERS)

# (subcommand, probe): the walk consulted the scope, but the fixture cannot show an effect.
# BACK-2003's common binding now makes both testability scope effects visible.
KNOWN_NOT_VISIBLE = {}


class _SubcommandHarness:
    def __init__(self, root):
        self.root = root
        self._cache = {}

    def run(self, name, *extra, reveal_ignore=None, fmt='json'):
        """``reveal NAME ARGV EXTRA`` for a WALKERS name, or the WALK_VIEWS command line of a label."""
        from reveal.cli import invocation
        key = (invocation.REQUEST_STAGE, name, extra, reveal_ignore, fmt)
        if key not in self._cache:
            from conftest import _run_reveal_direct
            from reveal.config import RevealConfig
            line = WALK_VIEWS.get(name) or [name, *WALKERS.get(name, VERBOSE_TAKERS.get(name, []))]
            argv = [*line, *extra, '--format', fmt]
            saved_cwd, saved_env = os.getcwd(), os.environ.get('REVEAL_IGNORE')
            os.chdir(self.root)
            if reveal_ignore:
                os.environ['REVEAL_IGNORE'] = reveal_ignore
            RevealConfig._cache.clear()
            try:
                proc = _run_reveal_direct(*argv)
            finally:
                os.chdir(saved_cwd)
                if saved_env is None:
                    os.environ.pop('REVEAL_IGNORE', None)
                else:
                    os.environ['REVEAL_IGNORE'] = saved_env
                RevealConfig._cache.clear()
            self._cache[key] = (proc.returncode, proc.stdout, proc.stderr)
        return self._cache[key]


@pytest.fixture(scope='module')
def subcommand_harness(tmp_path_factory):
    root = tmp_path_factory.mktemp('subcommand_ledger')
    _walk_tree(root)
    return _SubcommandHarness(root)


def _walk_cases():
    for name in sorted({**WALKERS, **WALK_VIEWS}):
        for probe in ('exclude', 'reveal_ignore'):
            task = KNOWN_NOT_VISIBLE.get((name, probe))
            marks = [pytest.mark.xfail(strict=True, reason=f'{task}: not visible')] if task else []
            yield pytest.param(name, probe, marks=marks, id=f'{name}-{probe}')


def test_walkers_match_the_subcommand_table():
    from reveal.cli.invocation import COMMANDS, RETIREMENTS
    assert set(VERBOSE_TAKERS) <= set(COMMANDS)
    assert {argv[0] for argv in WALK_VIEWS.values()} <= set(WALKERS)
    for name, spec in COMMANDS.items():
        if f'subcommand:{name}' in RETIREMENTS:
            continue  # retired: the cut deletes it; its replacement view is a WALK_VIEWS row
        parser, _runner = spec.load()
        declares = any('--exclude' in a.option_strings for a in parser._actions)
        assert declares == (name in WALKERS), (
            f"reveal {name}: --exclude is declared exactly by the subcommands that walk a tree "
            f"(add_exclude_argument), and each of those is probed in WALKERS")


@pytest.mark.parametrize('name, probe', _walk_cases())
def test_walk_scope_reaches_every_walking_subcommand(subcommand_harness, name, probe):
    """BACK-1517: REVEAL_IGNORE pruned surface:// but not `reveal surface`, and `reveal pack`
    rejected the --exclude pack:// accepted. Both now come from one seam."""
    base = subcommand_harness.run(name)
    assert base[0] in (0, 1), f'reveal {name}: the base request did not answer (exit {base[0]}): {base[2][-300:]}'
    if probe == 'exclude':
        code, out, err = subcommand_harness.run(name, '--exclude', 'skipme/')
    else:
        code, out, err = subcommand_harness.run(name, reveal_ignore='skipme/**')
    assert 'unrecognized arguments' not in err, err
    honored = (code, out) != base[:2]
    assert honored or 'Note: --exclude' in err, (
        f'{probe} on reveal {name} changed nothing and no note named it. The walk scope is '
        f'published by reveal/cli/routing/subcommand.py; a walker that bypasses '
        f'the shared walker (utils.path_utils.walk_filter) does not see it.')


@pytest.mark.until_cut
@pytest.mark.parametrize('name', sorted(VERBOSE_TAKERS))
def test_verbose_is_honored_or_named_on_every_subcommand(subcommand_harness, name):
    """--verbose comes from the shared parent parser, so every subcommand accepts it. Where it
    has nothing to expand (surface, contracts, health, ...) it used to vanish in silence.
    Text output: where --verbose lifts --top, the cap is a display cap (JSON is uncapped)."""
    base = subcommand_harness.run(name, fmt='text')
    assert base[0] in (0, 1), f'reveal {name}: the base request did not answer (exit {base[0]}): {base[2][-300:]}'
    code, out, err = subcommand_harness.run(name, '--verbose', fmt='text')
    assert (code, out) != base[:2] or f"--verbose has no effect on 'reveal {name}'" in err, err
