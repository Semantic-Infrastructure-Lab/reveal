"""``surface --kind CATEGORY`` where no scanned language has a CATEGORY detector declines (BACK-2745).

Nothing was looked for, so ``total: 0`` with empty ``meta.warnings`` read as "this code has no mcp surface"
on JSON, ``api.query`` and MCP; only the text report's matrix block said otherwise. The answer is the shared
not-applicable decline (``applicable: false``, a ``reason``, a ``not_applicable`` warning, exit 0), the same seam
``patches`` uses for a tree with no test file it reads. A scan where some language has the detector still answers,
with the gap in ``matrix.not_implemented`` as before.
"""
import json

import pytest

from conftest import _run_reveal_direct
from reveal import api
from reveal.adapters.ast import surface_matrix as sm


@pytest.fixture
def go_only(tmp_path, monkeypatch):
    (tmp_path / 'svc').mkdir()
    (tmp_path / 'svc' / 'main.go').write_text('package main\n\nfunc main() {}\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return 'svc'


def _json(*args):
    run = _run_reveal_direct('surface', *args, '--format', 'json')
    return run.returncode, json.loads(run.stdout)


def test_the_premise_go_has_no_mcp_detector_but_python_does():
    """The fixtures below depend on these cells; if Go gains an mcp detector, pick another empty cell."""
    assert sm.cell_status('go', 'mcp') == sm.NOT_IMPLEMENTED
    assert sm.cell_status('python', 'mcp') != sm.NOT_IMPLEMENTED
    assert sm.cell_status('go', 'http') != sm.NOT_IMPLEMENTED


def test_a_category_no_scanned_language_detects_declines(go_only):
    code, doc = _json(go_only, '--kind', 'mcp')
    assert code == 0
    assert doc['applicable'] is False
    assert 'mcp' in doc['reason'] and 'Go' in doc['reason']
    assert [w['type'] for w in doc['meta']['warnings']] == ['not_applicable']
    assert 'total' not in doc  # no count that could be read as "none found"


def test_the_reason_names_where_the_category_is_detected(go_only):
    _code, doc = _json(go_only, '--kind', 'mcp')
    assert 'Python' in doc['reason'] and 'TypeScript' in doc['reason']


def test_a_single_file_target_declines_the_same(go_only):
    code, doc = _json(f'{go_only}/main.go', '--kind', 'mcp')
    assert code == 0 and doc['applicable'] is False


def test_text_says_not_applicable_and_exits_0(go_only):
    run = _run_reveal_direct('surface', go_only, '--kind', 'mcp')
    assert run.returncode == 0
    said = run.stdout + run.stderr
    assert 'not applicable' in said and 'mcp' in said
    assert 'Total surface entries: 0' not in said


def test_api_query_returns_the_same_decline(go_only):
    doc = api.query('surface', go_only, kind='mcp')
    assert doc['applicable'] is False
    assert doc['reason'] == _json(go_only, '--kind', 'mcp')[1]['reason']


def test_mcp_reveal_run_returns_the_same_document(go_only):
    from reveal.mcp_server import reveal_run
    assert json.loads(reveal_run(['surface', go_only, '--kind', 'mcp', '--format', 'json'])) == \
        _json(go_only, '--kind', 'mcp')[1]


def test_a_category_the_language_detects_still_answers(go_only):
    code, doc = _json(go_only, '--kind', 'http')
    assert code == 0
    assert doc.get('applicable') is not False
    assert doc['total'] == 0 and doc['matrix']['not_implemented'] == {}


def test_a_mixed_scan_answers_and_keeps_the_gap_in_the_matrix(go_only):
    (__import__('pathlib').Path(go_only) / 'tool.py').write_text('x = 1\n', encoding='utf-8')
    code, doc = _json(go_only, '--kind', 'mcp')
    assert code == 0
    assert doc.get('applicable') is not False
    assert doc['matrix']['not_implemented'] == {'mcp': ['go']}


def test_without_a_kind_the_scan_answers(go_only):
    code, doc = _json(go_only)
    assert code == 0
    assert doc.get('applicable') is not False
    assert 'go' in doc['matrix']['not_implemented']['mcp']
