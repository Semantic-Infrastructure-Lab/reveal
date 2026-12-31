"""BACK-3502 (Scott 2026-12-28): one spelling per answer (COMMAND_MODEL rule 2). ``claude --tokens``, ``--timeline`` and
``--digest`` answered exactly as ``--view tokens|timeline|digest``; the three are retired to ``--view``, as codex's words
were, and ``--errors`` and ``--tools NAME`` stay: they are filters, which combine.

The test of the rule reads every declared noun's own parser: no flag its ``--help`` shows has the name of one of the
noun's ``--view`` choices, but the ones listed in ``NOT_A_SECOND_SPELLING`` with what else they do.
"""
import argparse
import json

import pytest

from claude_session_fixture import build_claude_home
from conftest import _run_reveal_direct
from reveal import api
from reveal.cli.invocation import COMMANDS, RETIREMENTS
from reveal.cli.routing.declared import create_declared_parser, declared_adapter_class
from reveal.errors import RequestValidationError

SESSION = 'session/my-session'
VIEWS = {'tokens': 'claude_token_breakdown', 'timeline': 'claude_timeline', 'digest': 'claude_digest'}
# (noun, flag): what the flag does that ``--view`` of the same name does not.
NOT_A_SECOND_SPELLING = {
    ('claude', 'errors'): 'a filter: with --tools or --match it keeps the tool results that failed',
    ('claude', 'tools'): 'a filter: --tools NAME keeps the calls of the named tools',
    ('patches', 'target'): 'a filter: --target NAME keeps the patches of the named target',
    ('metrics', 'provenance'): "the receipt every noun's --provenance adds, not the classification --view provenance",
}


@pytest.fixture
def claude(tmp_path, monkeypatch):
    adapter = declared_adapter_class('claude')
    home = build_claude_home(tmp_path / 'claude-home')
    monkeypatch.setattr(adapter, 'CLAUDE_HOME', home)
    monkeypatch.setattr(adapter, 'CONVERSATION_BASE', home / 'projects')
    monkeypatch.setattr(adapter, 'SESSIONS_DIR', None)
    monkeypatch.chdir(tmp_path)


def _flags_named_like_a_view(noun):
    view = next((spec for spec in declared_adapter_class(noun).PARAM_SPECS if spec.name == 'view'), None)
    shown = {option.removeprefix('--') for option, action in create_declared_parser(noun)._option_string_actions.items()
             if action.help is not argparse.SUPPRESS}
    return shown & {str(choice) for choice in (view.choices or ())} if view else set()


def test_no_shown_flag_of_any_noun_is_a_second_spelling_of_its_view():
    nouns = [noun for noun, command in COMMANDS.items() if command.declared_adapter]
    assert len(nouns) > 10
    found = {(noun, flag) for noun in nouns for flag in _flags_named_like_a_view(noun)}
    assert found == set(NOT_A_SECOND_SPELLING), 'a second spelling to retire, or an entry above that is dead'


@pytest.mark.expects_refusal
@pytest.mark.parametrize('word', sorted(VIEWS))
@pytest.mark.parametrize('argv', [('claude', SESSION), (f'claude://{SESSION}',)], ids=['subcommand', 'uri'])
def test_the_flag_exits_2_naming_the_view(claude, argv, word):
    run = _run_reveal_direct(*argv, f'--{word}', '--format', 'json')
    assert run.returncode == 2, run.stdout[:200]
    assert f'claude --{word} was removed; use --view {word}' in run.stderr, run.stderr


@pytest.mark.expects_refusal
@pytest.mark.parametrize('word', sorted(VIEWS))
def test_the_query_word_and_the_python_keyword_name_the_view(claude, word):
    run = _run_reveal_direct(f'claude://{SESSION}?{word}', '--format', 'json')
    assert run.returncode == 2 and f'--view {word}' in run.stderr, run.stderr
    with pytest.raises(RequestValidationError, match=f'view.{{0,3}}{word}'):
        api.query('claude', SESSION, **{word: True})


@pytest.mark.parametrize('word', sorted(VIEWS))
def test_each_retired_flag_has_a_row_and_help_does_not_show_it(word):
    row = RETIREMENTS[f'param:claude.{word}']
    assert row.stage == 'error' and f'--view {word}' in row.replacement
    assert f'--{word}' not in create_declared_parser('claude').format_help().replace(f'--view {word}', '')


@pytest.mark.parametrize('word,kind', sorted(VIEWS.items()))
def test_sibling_the_view_and_the_path_answer_as_before(claude, word, kind):
    by_view = _run_reveal_direct('claude', SESSION, '--view', word, '--format', 'json')
    by_path = _run_reveal_direct(f'claude://{SESSION}/{word}', '--format', 'json')
    assert (by_view.returncode, by_path.returncode) == (0, 0), by_view.stderr + by_path.stderr
    assert json.loads(by_view.stdout)['type'] == json.loads(by_path.stdout)['type'] == kind
    assert api.query('claude', SESSION, view=word)['type'] == kind


@pytest.mark.parametrize('flags,kind', [(['--errors'], 'claude_errors'), (['--tools', 'Bash'], 'claude_tool_calls'),
                                        (['--tools', 'Bash', '--errors'], 'claude_filtered_results')])
def test_sibling_the_two_filters_stay(claude, flags, kind):
    run = _run_reveal_direct('claude', SESSION, *flags, '--format', 'json')
    assert run.returncode == 0 and json.loads(run.stdout)['type'] == kind, run.stderr
