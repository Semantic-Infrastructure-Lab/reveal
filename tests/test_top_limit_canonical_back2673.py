"""Hotspots and Testability take --limit as the cap (COMMAND_MODEL "Caps"; Scott 2026-11-19, BACK-2708 ruling 4):
`--limit N` capped their lists only after a URI, while the subcommand and `?limit=N` exited 2. Now `limit` is the
declared cap on every spelling, each list still capped separately, and `top` is its legacy word, refused. Patches'
pressure view keeps `top` (BACK-2625 owns its --limit question).

`reveal testability` and `testability://` are refused for `reveal patches --view pressure` (the same answer); the
pressure view carries the assertions."""
import json


import test_vocabulary_conformance_back2654 as C
from legacy_modifier_fixture import rich, workspace  # noqa: F401  (fixtures)


def _json(*argv):
    run = C._run(*argv, '--format', 'json')
    return run, (json.loads(run.out) if run.out.strip().startswith('{') else None)


def _retired(doc):
    return [w['message'] for w in doc['meta'].get('warnings', []) if w.get('code') == 'retired_spelling']


PRESSURE = ['--view', 'pressure', '--where', 'patches>=1', '--where', 'categories>=1', '--include-unresolved']
PRESSURE_LISTS = ('patch_hotspots', 'boundary_hotspots')


def _pressure_lists(doc):
    return {field: doc[field] for field in PRESSURE_LISTS}


def test_limit_caps_each_pressure_list(rich):  # noqa: F811
    _, base = _json('patches', 'proj', *PRESSURE, '--limit', '0')
    assert {field: len(rows) for field, rows in _pressure_lists(base).items()} == {'patch_hotspots': 7,
                                                                                 'boundary_hotspots': 4}
    run, doc = _json('patches', 'proj', *PRESSURE, '--limit', '1')
    assert run.rc == 0 and not _retired(doc)
    assert _pressure_lists(doc) == {field: rows[:1] for field, rows in _pressure_lists(base).items()}


def test_pressure_limit_zero_is_uncapped(rich):  # noqa: F811
    _, capped = _json('patches', 'proj', *PRESSURE, '--limit', '1')
    _, uncapped = _json('patches', 'proj', *PRESSURE, '--limit', '0')
    _, every = _json('patches', 'proj', *PRESSURE, '--all')
    assert _pressure_lists(uncapped) == _pressure_lists(every)
    assert sum(map(len, _pressure_lists(uncapped).values())) > sum(map(len, _pressure_lists(capped).values()))


def test_two_values_for_the_pressure_cap_exit_2_naming_both(rich):  # noqa: F811
    run = C._run('patches', 'proj', *PRESSURE, '--limit', '1', '--limit', '2')
    assert run.rc == 2, run.brief()
    assert '--limit 1' in run.err and '--limit 2' in run.err


def test_api_query_and_mcp_take_the_pressure_limit(rich):  # noqa: F811
    from reveal import query
    from reveal.mcp_server import reveal_run
    _, cli = _json('patches', 'proj', *PRESSURE, '--limit', '1')
    api = query('patches', 'proj', view='pressure', where=['patches>=1', 'categories>=1'], include_unresolved=True,
                limit=1)
    mcp = json.loads(reveal_run(['patches', 'proj', *PRESSURE, '--limit', '1', '--format', 'json', '--provenance']))
    assert _pressure_lists(api) == _pressure_lists(cli) == _pressure_lists(mcp)
    assert [len(rows) for rows in _pressure_lists(cli).values()] == [1, 1]
