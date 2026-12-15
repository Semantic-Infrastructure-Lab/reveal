"""``reveal check`` refuses a request in the shared document, and ``health --all`` keeps the targets it was given.

BACK-2980: a missing path, a URI or an unusable ``--changed`` range printed bare text under ``--format json`` where every
noun prints the invalid-request document (COMMAND_MODEL "Transports"). BACK-2982: ``health TARGET --all`` replaced TARGET
with what it detected, and at the cut was refused for a code path nobody named.
"""
import json
import sqlite3

import pytest

from conftest import _run_reveal_in


@pytest.fixture
def tree(tmp_path):
    (tmp_path / 'src').mkdir()
    (tmp_path / 'src' / 'a.py').write_text('value = 1\n', encoding='utf-8')
    for name in ('app.db', 'other.db'):
        connection = sqlite3.connect(tmp_path / name)
        connection.execute('CREATE TABLE t (id INTEGER PRIMARY KEY)')
        connection.commit()
        connection.close()
    return tmp_path


REFUSALS = [
    (['check', 'missing.py'], 'missing.py: no such file or directory'),
    (['check', 'ast://src'], "'ast://src' looks like a URI, not a file path"),
    (['check', 'src/a.py', '--changed', 'HEAD~1..HEAD'], "cannot check --changed 'HEAD~1..HEAD'"),
    (['check'], 'path is required'),
    (['health'], 'name a target'),
]


@pytest.mark.parametrize('argv,message', REFUSALS, ids=[' '.join(argv) for argv, _ in REFUSALS])
def test_a_refused_request_is_one_document(tree, argv, message):
    run = _run_reveal_in(tree, *argv, '--format', 'json')
    assert run.returncode == 2, run.stderr
    document = json.loads(run.stdout)
    assert document['type'] == argv[0] and message in document['error']
    assert [e['code'] for e in document['meta']['errors']] == ['invalid_request']
    text = _run_reveal_in(tree, *argv)
    assert text.returncode == 2 and not text.stdout
    assert text.stderr.count(message) == 1 and text.stderr.startswith(f'Error (reveal {argv[0]}): '), text.stderr


def _targets(run):
    return [row['target'] for row in json.loads(run.stdout)['results']]


def test_all_adds_the_configured_targets_to_the_named_one(tree):
    (tree / '.reveal.yaml').write_text('health:\n  targets: ["sqlite://other.db", "sqlite://app.db"]\n', encoding='utf-8')
    run = _run_reveal_in(tree, 'health', 'sqlite://app.db', '--all', '--format', 'json')
    assert run.returncode == 0, run.stderr
    assert _targets(run) == ['sqlite://app.db', 'sqlite://other.db']  # the named one first, each once


def test_all_with_a_named_target_and_no_configuration_checks_the_named_one(tree):
    """No code path is added (src/ is here): the request named none."""
    run = _run_reveal_in(tree, 'health', 'sqlite://app.db', '--all', '--format', 'json')
    assert run.returncode == 0, run.stderr
    assert _targets(run) == ['sqlite://app.db']


def test_all_with_nothing_to_check_says_how_to_name_targets(tree):
    """At the cut health checks no code path, so there is no directory to fall back to."""
    run = _run_reveal_in(tree, 'health', '--all')
    assert run.returncode == 2 and not run.stdout
    assert 'health.targets' in run.stderr and 'deprecated' not in run.stderr, run.stderr


@pytest.mark.until_cut
def test_all_alone_still_checks_the_detected_source_directory(tree):
    run = _run_reveal_in(tree, 'health', '--all', '--format', 'json')
    assert run.returncode == 0, run.stderr
    assert _targets(run) == ['src']


def test_the_usage_text_teaches_no_code_path(tree):
    assert './src' not in _run_reveal_in(tree, 'health').stderr
