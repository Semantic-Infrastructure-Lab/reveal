"""BACK-2622: overview's vocabulary under D20 (Scott 2026-11-20 decisions A, B, C).

--limit caps each map section and 0 is uncapped; the legacy top keeps its own zero (no graph rows) with a note until the
cut, and top/limit with different meanings exit 2. --imports on|off is the switch, --no-imports its legacy word. The
comparison's population is four times the limit, the whole population at 0. --all stays the shared uncapping word.
"""
import json

from conftest import _run_reveal_direct as run
from test_architecture_alias_back2377 import project  # noqa: F401  (the fixture: seven components)

from reveal import api

ROWS = 7  # components the fixture observes


def _components(answer):
    return answer['map']['components']['returned']


def _noted(answer, key):
    return [w for w in answer['meta']['warnings'] if w.get('field') == key]


def _cli(*argv):
    response = run(*argv, '--format', 'json')
    return response.returncode, json.loads(response.stdout), response.stderr


def test_limit_caps_each_section_and_zero_is_uncapped(project):  # noqa: F811
    assert _components(api.query('overview', str(project))) == 5
    assert _components(api.query('overview', str(project), limit=2)) == 2
    assert _components(api.query('overview', str(project), limit=0)) == ROWS
    assert _components(api.query('overview', str(project), all=True)) == ROWS  # decision A: --all stays


def test_imports_is_a_switch(project):  # noqa: F811
    code, off, _ = _cli('overview', str(project), '--imports', 'off')
    assert code == 0 and off['map_status'] == 'not_requested'
    assert _noted(off, 'param:overview.no_imports') == []
    code, on, _ = _cli('overview', str(project), '--imports', 'on')
    assert code == 0 and on['map_status'] == 'complete'
    assert api.query('overview', str(project), imports='on')['map_status'] == 'complete'


def test_the_comparison_population_follows_the_limit():
    """Decision C: population 4 x limit (every current answer unchanged), the whole population at --limit 0, and the
    legacy top=0 keeps population 4."""
    from reveal.adapters.overview import _section_rows
    from reveal.defaults import UNLIMITED_TOP
    populations = [_section_rows(params)[1] for params in ({}, {'limit': 3}, {'limit': 0}, {'top': 0}, {'top': 2})]
    assert populations == [20, 12, UNLIMITED_TOP, 4, 8]
