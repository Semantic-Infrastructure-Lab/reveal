"""A refusal of a removed noun names the target the user gave, and a flag user is shown the flag (BACK-2971).

After 1.0 the refusal is the migration guide for an agent that learned an old word, so it should be a command to run:
``stats://src`` says ``use reveal metrics src``, not ``use reveal metrics <path>``. A row that names both an old URI key
and its flag (``calls ?top=N (--top N)``) shows the flag on the CLI, where only the flag reaches it.
"""
import shlex

import pytest

from conftest import _run_reveal_direct as run


@pytest.fixture
def project(tmp_path):
    root = tmp_path / 'my proj'
    root.mkdir()
    (root / 'a.py').write_text('def main():\n    return 1\n', encoding='utf-8')
    return root


def refusal(*argv):
    result = run(*argv)
    assert result.returncode == 2, result.stderr
    return result.stderr


@pytest.mark.expects_refusal
def test_removed_scheme_names_the_path_quoted(project):
    text = refusal(f'stats://{project}')
    assert '<path>' not in text
    assert f"use reveal metrics {shlex.quote(str(project))} (" in text


@pytest.mark.expects_refusal
def test_removed_subcommand_names_the_path(project):
    text = refusal('trace', project, '--from', 'main')
    assert '<path>' not in text
    assert f"use reveal calls {shlex.quote(str(project))} --callees" in text


@pytest.mark.expects_refusal
def test_health_on_a_code_path_names_that_path(project):
    assert f"use reveal check {shlex.quote(str(project / 'a.py'))};" in refusal('health', project / 'a.py')


@pytest.mark.expects_refusal
def test_removed_noun_without_a_target_keeps_the_placeholder():
    assert 'use reveal metrics <path>' in refusal('help://schemas/stats')


@pytest.mark.expects_refusal
def test_a_flag_user_is_shown_the_flag_not_the_uri_key(project):
    text = refusal('calls', project, '--top', '5')
    assert '?top' not in text
    assert 'calls --top N was removed; use --limit N' in text
