"""BACK-3502: ``--view NAME`` answers on every address a session has. ``claude://my-session --tokens`` answered while
``claude://my-session --view tokens`` exited 2 ("Unsupported Claude session resource: my-session/tokens"), because a name
with neither the ``session/`` prefix nor a recognized shape lost its place when the view became its path. The
retired flags' replacement has to answer wherever the flags did.
"""
import json

import pytest

from claude_session_fixture import build_claude_home
from conftest import _run_reveal_direct
from reveal.adapters.claude.resources import SESSION_VIEW_NAMES
from reveal.cli.routing.declared import declared_adapter_class

NEEDS_MORE = {'search', 'chain'}  # a view that takes a --match, and one that reads REVEAL_SESSIONS_DIR


@pytest.fixture
def claude(tmp_path, monkeypatch):
    adapter = declared_adapter_class('claude')
    home = build_claude_home(tmp_path / 'claude-home')
    monkeypatch.setattr(adapter, 'CLAUDE_HOME', home)
    monkeypatch.setattr(adapter, 'CONVERSATION_BASE', home / 'projects')
    monkeypatch.setattr(adapter, 'SESSIONS_DIR', None)
    monkeypatch.chdir(tmp_path)


def _answer(*argv):
    run = _run_reveal_direct(*argv, '--format', 'json')
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


@pytest.mark.parametrize('view', sorted(set(SESSION_VIEW_NAMES) - NEEDS_MORE))
@pytest.mark.parametrize('name', ['my-session', 'infernal-earth-0118', '2627362f'])
def test_a_view_answers_the_same_on_the_bare_name_and_on_session_name(claude, name, view):
    prefixed = _answer(f'claude://session/{name}', '--view', view)
    assert _answer(f'claude://{name}', '--view', view) == prefixed
    assert _answer('claude', name, '--view', view) == prefixed


def test_sibling_a_view_on_a_resource_that_is_no_session_is_still_refused(claude):
    assert _run_reveal_direct('claude', 'history', '--view', 'tokens').returncode == 2
    assert _run_reveal_direct('claude', 'no-such-session', '--view', 'tokens').returncode == 2
