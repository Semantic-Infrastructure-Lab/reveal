"""Claude --type/--name/--search and --check/--lint on Claude, Git and JSON (Scott 2026-11-19, BACK-2708 rulings 2 and
3; COMMAND_MODEL "Flags after a URI", BACK-2673). After a URI the main parser read them (Claude's readers filtered on
--type/--name; --check changed nothing and was noted unused) while the subcommand exited 2. They were
legacy modifiers on both spellings, one RETIREMENTS row per flag per noun, and are refused now. Codex keeps its old
route until BACK-2618.

The replacements (the rows' own text:
``--where tool==TYPE`` and ``--match TEXT`` on the workflow view and history, ``--where session~=TEXT`` on the session
list) keep the same checks: the same rows after a URI and on the subcommand, the filter filters, and an answer that does
not read the filter exits 2."""
import json

import pytest

import test_vocabulary_conformance_back2654 as C
from legacy_modifier_fixture import rich, workspace  # noqa: F401  (fixtures)
# The same questions in the replacement flags (selecting the same rows as the legacy flag did, measured 2026-12-15)
CLAUDE_READ_NOW = [
    ('claude://session/my-session/workflow', ['claude', 'session/my-session/workflow'], ['--where', 'tool==Read']),
    ('claude://session/my-session/workflow', ['claude', 'session/my-session/workflow'], ['--match', 'read']),
    ('claude://session/my-session', ['claude', 'session/my-session'],
     ['--view', 'workflow', '--where', 'tool==Bash', '--match', 'test']),
    ('claude://sessions', ['claude', 'sessions'], ['--where', 'session~=my']),
    ('claude://history', ['claude', 'history'], ['--match', 'review']),
]
CLAUDE_NOT_READ_NOW = [
    ('claude://session/my-session', ['claude', 'session/my-session'], ['--where', 'tool==Read']),
    ('claude://session/my-session', ['claude', 'session/my-session'], ['--view', 'messages', '--where', 'tool==Read']),
]


@pytest.mark.parametrize('uri,sub,typed', CLAUDE_READ_NOW, ids=[f'{u} {" ".join(t)}' for u, _, t in CLAUDE_READ_NOW])
def test_claude_filters_answer_alike_after_the_uri_and_on_the_subcommand(rich, uri, sub, typed):  # noqa: F811
    after_uri = C._run(uri, *typed, '--format', 'json')
    on_sub = C._run(*sub, *typed, '--format', 'json')
    assert after_uri.rc == 0, after_uri.brief()
    assert on_sub.rc == 0, on_sub.brief()
    answer = json.loads(on_sub.out)
    assert answer['type'].startswith('claude_') and not answer.get('error'), answer
    assert answer == json.loads(after_uri.out)
    assert not [w for w in answer['meta'].get('warnings', []) if w.get('code') == 'retired_spelling']


@pytest.mark.parametrize('typed', [['--where', 'tool==Read']], ids=['where'])
def test_the_filter_still_filters(rich, typed):  # noqa: F811
    every = json.loads(C._run('claude://session/my-session/workflow', '--format', 'json').out)['workflow']
    run = C._run('claude', 'session/my-session/workflow', *typed, '--format', 'json')
    assert run.rc == 0, run.brief()
    read = json.loads(run.out)
    expected = [step for step in every if (step.get('tool') or '').lower() == 'read']
    assert read['workflow'] == expected and 0 < len(expected) < len(every)  # it filtered: some kept, some not


@pytest.mark.parametrize('uri,sub,typed', CLAUDE_NOT_READ_NOW, ids=['overview', 'messages'])
def test_a_claude_answer_that_does_not_read_where_exits_2(rich, uri, sub, typed):  # noqa: F811
    for run in (C._run(uri, *typed, '--format', 'json'), C._run(*sub, *typed, '--format', 'json')):
        assert run.rc == 2, run.brief()
        assert "control 'where' is not read by this answer" in run.err + run.out
