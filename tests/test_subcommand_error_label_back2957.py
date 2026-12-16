"""A subcommand's error line names the subcommand, `Error (reveal NAME)`, in JSON mode too (BACK-2957).

COMMAND_MODEL "Legacy operations" (BACK-2749): the error line names the spelling the caller typed. A usage error caught
while the subcommand's own parser reads the request (a flag given twice, a stray positional) said `Error (ast://)`, a
URI the caller never typed, because the label was set only after parsing.
"""
import pytest

from conftest import _run_reveal_direct as run


@pytest.fixture
def project(tmp_path):
    (tmp_path / 'a.py').write_text('def f():\n    return 1\n', encoding='utf-8')
    return tmp_path


def _error_line(result):
    return next((line for line in result.stderr.splitlines() if line.startswith('Error (')), '')


@pytest.mark.parametrize('noun,extra', [
    ('ast', ('--limit', '1', '--limit', '2')),
    ('calls', ('--callers', 'f', '--limit', '1', '--limit', '2')),
    ('metrics', ('stray',)),
])
def test_a_subcommands_usage_error_names_the_subcommand(project, noun, extra):
    result = run(noun, project, *extra, '--format', 'json')
    assert result.returncode == 2, result.stderr
    assert _error_line(result).startswith(f'Error (reveal {noun}): '), result.stderr


def test_the_uri_spelling_keeps_its_uri_label(project):
    result = run(f'git://{project}', '--max-items', '-1', '--format', 'json')
    assert result.returncode == 2, result.stderr
    assert _error_line(result).startswith('Error (git://): '), result.stderr
