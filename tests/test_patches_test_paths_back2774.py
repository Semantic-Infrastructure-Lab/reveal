"""Patches' trusted test roots are ``--test-paths PATHS`` (Scott 2026-11-23, D21, BACK-2774).

``--tests`` is the shared test/support policy (``include|exclude``) on every noun that declares it. The pressure view's
list of test roots, trusted as the suite, was also spelled ``--tests PATHS`` / ``?tests=``, so an agent taught
``--tests exclude`` by metrics or surface got "Test path not found: exclude". The roots are ``--test-paths``: one
answer on the subcommand, the URI, ``api.query`` and MCP. The old spelling is refused with its replaced-by
text, on every transport and on the retired ``testability`` twin.

Also here (ruling S4 on the V1 inventory): testability's ``limit`` takes patches' shape, so ``--limit -1`` is an
invalid request (exit 2) as it is on patches, instead of reading a negative cap as uncapped.
"""
import json
from pathlib import Path

import pytest

from conftest import _run_reveal_direct as run, without_request_notes, without_retirement_notes

PATCH = "from unittest import mock\n\n\ndef test_x():\n    with mock.patch('pkg.mod.target'):\n        pass\n"
BOUNDARY = ("import subprocess\nimport requests\n\n\n"
            "def target(url):\n"
            "    requests.get(url)\n"
            "    subprocess.run(['ls'])\n"
            "    return 1\n")
# The suite lives under a name the conventions do not find (qa/check_mod.py): only the named roots find its patch. The
# conventional tests/ holds a test that patches nothing, so the default policy answers with no patch.
REPO, QA = 'repo', str(Path('repo', 'qa'))


def _w(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')


@pytest.fixture
def repo(tmp_path, monkeypatch):
    _w(tmp_path / REPO / 'pkg' / 'mod.py', BOUNDARY)
    _w(tmp_path / REPO / 'qa' / 'check_mod.py', PATCH)
    _w(tmp_path / REPO / 'tests' / 'test_plain.py', 'def test_y():\n    assert True\n')
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _doc(result):
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def _retired(doc):
    return [w for w in (doc.get('meta') or {}).get('warnings', []) if w.get('code') == 'retired_spelling']


def _answer(doc):
    """The answer without its notes (the designed difference between spellings and transports) and without the
    echoed command line, which names the transport's own spelling."""
    doc = without_request_notes(without_retirement_notes(json.loads(json.dumps(doc, default=str))))
    meta = doc.get('meta') or {}
    meta.get('execution', {}).pop('command', None)
    return doc


def _cli(*spelling):
    return run('patches', REPO, '--view', 'pressure', *spelling, '--format', 'json')


def test_test_paths_names_the_trusted_suite(repo):
    doc = _doc(_cli('--test-paths', QA))
    assert doc['type'] == 'patches_pressure'
    assert [Path(p) for p in doc['test_paths']] == [Path(QA)]
    assert doc['summary']['total_patch_uses'] == 1  # the named root's patch, which the default policy never finds
    assert not _retired(doc)
    default = _doc(_cli())
    assert default['summary']['total_patch_uses'] == 0  # control: the default policy reads tests/, which patches nothing


def test_test_paths_is_one_answer_on_every_transport(repo):
    from reveal import api
    expected = _answer(_doc(_cli('--test-paths', QA)))
    assert expected['summary']['total_patch_uses'] == 1  # the named root answered, not the default policy
    answers = {
        'api.query keyword': _answer(api.query('patches', REPO, view='pressure', test_paths=[QA])),
    }
    try:
        from reveal.mcp_server import reveal_run
    except ImportError:  # the optional mcp extra
        reveal_run = None
    if reveal_run is not None:
        shown = reveal_run(['patches', REPO, '--view', 'pressure', '--test-paths', QA, '--format', 'json'])
        answers['MCP reveal_run'] = _answer(json.loads(shown))
    assert {name: answer == expected for name, answer in answers.items()} == {name: True for name in answers}


def test_the_shared_tests_policy_keeps_its_meaning_on_its_nouns(repo):
    """Negative control: --tests include|exclude is the shared policy where it was; the rename touches patches only."""
    for noun in ('imports', 'surface'):
        result = run(noun, REPO, '--tests', 'exclude', '--format', 'json')
        assert result.returncode == 0 and 'test-paths' not in result.stderr, (noun, result.stderr)


def test_no_scannable_tests_teaches_test_paths(repo):
    """A tree with no test file the conventions find is declined, teaching the spelling that names the suite."""
    _w(repo / 'lib' / 'mod.py', BOUNDARY)  # no test file anywhere beside it
    for request in (['patches', 'lib'], ['patches', 'lib', '--view', 'pressure']):
        result = run(*request)
        assert result.returncode == 0, result.stderr
        assert '--test-paths' in result.stdout + result.stderr and 'tests=<path>' not in result.stdout + result.stderr, \
            result.stdout + result.stderr


def test_the_test_scope_names_the_control_that_chose_the_files(repo):
    assert _doc(_cli('--test-paths', QA))['test_scope']['rule'] == 'test-paths'
    assert _doc(_cli())['test_scope']['rule'] == 'is_test_path'


@pytest.mark.parametrize('noun', ['patches'])
def test_a_negative_limit_is_an_invalid_request(repo, noun):
    """S4: testability's cap takes patches' shape (minimum 0, zero is all); patches is the unaffected sibling."""
    head = ['patches', REPO, '--view', 'pressure'] if noun == 'patches' else ['testability', REPO]
    negative = run(*head, '--limit', '-1')
    assert negative.returncode == 2 and 'limit' in negative.stderr, (negative.returncode, negative.stderr)
    every = run(*head, '--limit', '0', '--format', 'json')
    assert every.returncode == 0, every.stderr
