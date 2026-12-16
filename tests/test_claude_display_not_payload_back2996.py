"""Claude's text views read the request's display settings from the request, never from the answer (BACK-2996).

``--max-snippet-chars`` and ``--range`` shape the text a renderer prints; they were also written into every claude
answer as ``_display``, a renderer-state key 1.0 would have frozen into the JSON. The router now hands them to the
renderer (``ACCEPTS_DISPLAY``), so the text is as before and the document carries no such key.
"""
import json

import pytest

from claude_transcript_builder import SESSION, assistant, install, prompt, tool_result, tool_use
from conftest import _run_reveal_direct

pytestmark = pytest.mark.component

LONG = 'x' * 300


@pytest.fixture
def session(monkeypatch, tmp_path):
    records = []
    for turn in range(4):
        records.append(prompt(len(records), f'question {turn}'))
        records.append(assistant(len(records), [{'type': 'text', 'text': f'answer {turn} ' + 'a' * 300},
                                                tool_use(f'c{turn}', 'Bash', command=f'echo {turn} {LONG}')],
                                 f'm{turn}'))
        records.append(tool_result(len(records), f'c{turn}', 'out'))
    install(monkeypatch, tmp_path, records)
    return f'claude://session/{SESSION}'


def _text(*argv):
    result = _run_reveal_direct(*argv)
    assert result.returncode == 0, result.stderr
    return result.stdout


def _json(*argv):
    result = _run_reveal_direct(*argv, '--format', 'json')
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


VIEWS = ['/', '/tools --tools Bash', '/messages', '/workflow', '/message', '/message/1']


@pytest.mark.parametrize('view', VIEWS)
def test_no_claude_answer_carries_the_display_settings(session, view):
    uri, *flags = (session + view).split()
    answer = _json(uri, *flags, '--max-snippet-chars', '30')
    assert '_display' not in answer, sorted(answer)


def _longest_run(text):
    return max(len(run) for run in text.split('\n')[3].split() if set(run) <= {'x', '.'})


def test_the_snippet_width_still_shortens_the_text(session):
    default = _text(f'{session}/tools', '--tools', 'Bash')
    narrow = _text(f'{session}/tools', '--tools', 'Bash', '--max-snippet-chars', '30')
    assert _longest_run(default) > 60  # control: the default width is untouched
    assert _longest_run(narrow) <= 33 and 'use --detail full or --max-snippet-chars' in narrow


@pytest.mark.parametrize('view', ['/messages', '/workflow'])
def test_the_snippet_width_reaches_every_view_that_reads_it(session, view):
    assert _text(f'{session}{view}', '--max-snippet-chars', '12') != _text(f'{session}{view}')


def test_the_message_range_reaches_the_renderer_beside_the_answer(capsys):
    """The request's range is the renderer's argument, not a key of the answer it renders."""
    from reveal.adapters.claude.renderer import ClaudeRenderer
    answer = {'type': 'claude_message_range', 'session': 's', 'messages': [], 'total_messages': 0, 'displayed': 0}
    args = type('Args', (), {'range': (2, 3), 'max_snippet_chars': 9})()
    assert ClaudeRenderer.display_of(args) == {'max_snippet_chars': 9, 'range': (2, 3)}
    ClaudeRenderer.render_structure(answer, 'text', display=ClaudeRenderer.display_of(args))
    assert capsys.readouterr().out.startswith('Messages 2–3:')
    ClaudeRenderer.render_structure(answer, 'text')  # control: no display, no range heading
    assert capsys.readouterr().out.startswith('Messages:')
    assert '_display' not in answer


def test_the_filter_receipt_names_match_by_its_own_word(session):
    """``query.contains`` was the word claude retired for ``--match``; a frozen payload key may not be a retired word."""
    from test_payload_key_names_back2991 import leftover_keys
    answer = _json(f'{session}/tools', '--tools', 'Bash', '--match', 'echo')
    assert answer['type'] == 'claude_filtered_results'
    assert answer['query'] == {'tools': 'Bash', 'match': ['echo']}
    assert leftover_keys('claude', answer) == []
    narrower = _json(f'{session}/tools', '--tools', 'Bash')  # control: no match, no match key
    assert 'match' not in narrower.get('query', {})
