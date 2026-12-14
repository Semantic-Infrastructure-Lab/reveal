"""BACK-2749: a failed request's error line names the spelling the caller typed.

``reveal metrics nope`` said ``Error (metrics://): Path not found``: the declared route labelled every failure with
the retiring scheme, teaching the URI form on the subcommand, while ``subcommand.py`` already printed
``Error (reveal NAME)``. Scott 2026-12-01: the label echoes the spelling, like the deprecation note does, and the
parity tests leave it out the same way (COMMAND_MODEL "Legacy operations": only the spelling and its note differ).
After the cut the URI forms of analysis nouns exit 2, so ``Error (reveal NAME)`` is the one that remains.
"""
import pytest

from conftest import _run_reveal_direct
from reveal.utils.path_utils import to_posix

pytestmark = pytest.mark.component

MISSING_PATH_NOUNS = ['ast', 'calls', 'git', 'markdown', 'metrics']


def _error_lines(run):
    return [line for line in run.stderr.splitlines() if line.startswith('Error (')]


def _missing(tmp_path):
    return to_posix(tmp_path / 'nope')


@pytest.mark.parametrize('noun', MISSING_PATH_NOUNS)
def test_the_subcommand_labels_its_error_as_the_subcommand(tmp_path, noun):
    extra = ['--callers', 'x'] if noun == 'calls' else []
    run = _run_reveal_direct(noun, _missing(tmp_path), *extra)
    assert run.returncode == 2
    lines = _error_lines(run)
    assert len(lines) == 1 and lines[0].startswith(f'Error (reveal {noun}): Path not found'), lines


def test_a_resource_uri_that_stays_keeps_its_scheme_label(tmp_path):
    run = _run_reveal_direct(f'git://{_missing(tmp_path)}')
    assert run.returncode == 2
    lines = _error_lines(run)
    assert len(lines) == 1 and lines[0].startswith('Error (git://): Path not found'), lines


@pytest.mark.until_cut
@pytest.mark.parametrize('noun', MISSING_PATH_NOUNS)
def test_the_uri_form_keeps_its_scheme_label(tmp_path, noun):
    query = '?callers=x' if noun == 'calls' else ''
    run = _run_reveal_direct(f'{noun}://{_missing(tmp_path)}{query}')
    assert run.returncode == 2
    lines = _error_lines(run)
    assert len(lines) == 1 and lines[0].startswith(f'Error ({noun}://): Path not found'), lines


@pytest.mark.until_cut
def test_a_uri_followed_by_flags_is_the_uri_spelling(tmp_path):
    run = _run_reveal_direct(f'metrics://{_missing(tmp_path)}', '--limit', '3')
    assert run.returncode == 2
    assert _error_lines(run)[0].startswith('Error (metrics://): Path not found')


def test_a_failed_analysis_is_labelled_the_same_way(tmp_path):
    """Not only refusals: an analysis failure (invalid JSON, exit 3) names the spelling too."""
    bad = tmp_path / 'bad.json'
    bad.write_text('{"a": }', encoding='utf-8')
    typed = _run_reveal_direct('json', to_posix(bad))
    uri = _run_reveal_direct(f'json://{to_posix(bad)}')
    assert typed.returncode == uri.returncode == 3
    assert _error_lines(typed) == [line.replace('Error (json://)', 'Error (reveal json)') for line in _error_lines(uri)]
    assert _error_lines(typed)[0].startswith('Error (reveal json): ')
