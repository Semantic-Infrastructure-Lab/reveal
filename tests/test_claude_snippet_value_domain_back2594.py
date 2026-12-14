"""BACK-2594 mechanism 4: a control's value domain is checked once, by its declaration.

``--snippet`` (claude cross-session search) had a converter that turned any non-number into 120 and clamped
out-of-range values into 60..500, and the search handler clamped again: ``--snippet abc`` and ``--snippet 5``
exited 0 with a window nobody asked for. The declaration now refuses them (exit 2) on every transport.
"""
import pytest

from conftest import _run_reveal_in
from test_claude_source_evidence_back2617 import transcript  # noqa: F401  (fixture)


@pytest.mark.parametrize('args, message', [
    (('claude://sessions', '--match', 'payments', '--snippet', 'abc'), "snippet must be a whole number, got 'abc'"),
    (('claude://sessions', '--match', 'payments', '--snippet', '5'), 'snippet must be 60..500, got 5'),
    (('claude://sessions', '--match', 'payments', '--snippet', '501'), 'snippet must be 60..500, got 501'),
    (('claude://sessions', '--match', 'payments', '--snippet', '1.5'), "snippet must be a whole number, got '1.5'"),
], ids=['word', 'below', 'above', 'fraction'])
def test_invalid_snippet_exits_2_naming_the_domain(transcript, args, message):  # noqa: F811
    result = _run_reveal_in(transcript.parent, *args)
    assert result.returncode == 2, (result.returncode, result.stderr)
    assert message in result.stderr


@pytest.mark.until_cut
def test_invalid_snippet_in_the_query_string_exits_2_naming_the_domain(transcript):  # noqa: F811
    result = _run_reveal_in(transcript.parent, 'claude://sessions/?search=payments&snippet=abc')
    assert result.returncode == 2, (result.returncode, result.stderr)
    assert "snippet must be a whole number, got 'abc'" in result.stderr


@pytest.mark.parametrize('value', ['60', '300', '500', '300.0'])
def test_valid_snippet_is_accepted(transcript, value):  # noqa: F811
    result = _run_reveal_in(transcript.parent, 'claude://sessions', '--match', 'payments', '--snippet', value)
    assert result.returncode == 0, result.stderr
