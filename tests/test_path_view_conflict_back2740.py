"""Shared path-vs-view selection conflict seam (BACK-2740)."""
import pytest

from reveal.adapters.claude.adapter import ClaudeAdapter
from reveal.adapters.codex.adapter import CodexAdapter
from reveal.errors import RequestValidationError
from reveal.utils.query_binding import PathSelection, reject_selection_conflict
from reveal.utils.query_parser import ParamSpec


def _demo_specs():
    return (
        ParamSpec('view', 'string', 'View', None, str, choices=('tools', 'messages', 'overview'), role='operation'),
        ParamSpec('search', 'string', 'Search', None, str, role='operation'),
        ParamSpec('limit', 'integer', 'Limit', None, int),
    )


def test_reject_selection_conflict_generic_noun():
    specs = _demo_specs()
    # Equal view in path and --view is one selection (allowed)
    reject_selection_conflict(specs, {'view': 'tools'}, PathSelection(view='tools', allowed_operations=('view',)))
    # Different view conflicts
    with pytest.raises(RequestValidationError, match="view=messages and the resource's view tools"):
        reject_selection_conflict(
            specs, {'view': 'messages'}, PathSelection(view='tools', allowed_operations=('view',), label='demo://x/tools'))
    # Disallowed operation on resource conflicts
    with pytest.raises(RequestValidationError, match='search and the resource'):
        reject_selection_conflict(
            specs, {'search': 'foo'}, PathSelection(view='tools', allowed_operations=('view',), label='demo://x/tools'))
    # Non-operation controls are never rejected by path selection
    reject_selection_conflict(specs, {'limit': 5}, PathSelection(allowed_operations=(), label='demo://named'))


def test_codex_and_claude_declare_path_selection():
    # Codex catalog allows search, rejects view
    cat = CodexAdapter.path_selection('sessions')
    assert cat.allowed_operations == ('search',)
    with pytest.raises(RequestValidationError, match='select different answers'):
        reject_selection_conflict(CodexAdapter.PARAM_SPECS, {'view': 'tools'}, cat)

    # Codex session path view allows matching view, rejects conflicting view
    sess = CodexAdapter.path_selection('019c0000-0000-7000-8000-000000000001/tools')
    assert sess.view == 'tools'
    reject_selection_conflict(CodexAdapter.PARAM_SPECS, {'view': 'tools'}, sess)
    with pytest.raises(RequestValidationError, match="view=messages and the resource's view tools"):
        reject_selection_conflict(CodexAdapter.PARAM_SPECS, {'view': 'messages'}, sess)

    # Claude non-session resource rejects view
    hist = ClaudeAdapter.path_selection('history')
    assert 'view' not in (hist.allowed_operations or ())
    with pytest.raises(RequestValidationError, match='select different answers'):
        reject_selection_conflict(ClaudeAdapter.PARAM_SPECS, {'view': 'tools'}, hist)

    # Claude session path view allows matching view, rejects conflicting view
    csess = ClaudeAdapter.path_selection('session/demo-1234/tools')
    assert csess.view == 'tools'
    reject_selection_conflict(ClaudeAdapter.PARAM_SPECS, {'view': 'tools'}, csess)
    with pytest.raises(RequestValidationError, match="view=messages and the resource's view tools"):
        reject_selection_conflict(ClaudeAdapter.PARAM_SPECS, {'view': 'messages'}, csess)
