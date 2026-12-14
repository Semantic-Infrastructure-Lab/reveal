"""imports --fail-on findings is refused on a view with no findings verdict (BACK-2528).

The findings views (--circular, --unused, --violations) gate: exit 1 when the answer has a row. The
default summary, --sort=-fan-in, --entrypoints, --components, --external and --importers have no verdict,
so --fail-on findings there exited 0 whatever the code held: a CI run that forgot --circular passed.
"""
import json

import pytest

from conftest import _run_reveal_direct as run


@pytest.fixture
def cyclic(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    pkg = tmp_path / 'proj' / 'pkg'
    pkg.mkdir(parents=True)
    (tmp_path / 'proj' / 'pyproject.toml').write_text('[project]\nname = "proj"\n', encoding='utf-8')
    (pkg / '__init__.py').write_text('', encoding='utf-8')
    (pkg / 'a.py').write_text('from pkg import b\n', encoding='utf-8')
    (pkg / 'b.py').write_text('from pkg import a\n', encoding='utf-8')
    return tmp_path


NO_GITIGNORE = ['--respect-gitignore', 'off']


def _assert_gate_refused(argv):
    result = run(*argv, '--fail-on', 'findings', *NO_GITIGNORE, '--format', 'json')
    assert result.returncode == 2, (result.stdout, result.stderr)
    assert 'imports gates --circular, --unused and --violations' in json.loads(result.stdout)['error']


def _assert_two_answers_are_refused(argv):
    result = run(*argv, '--fail-on', 'findings', *NO_GITIGNORE, '--format', 'json')
    assert result.returncode == 2, (result.stdout, result.stderr)
    assert 'circular and importers select different answers' in json.loads(result.stdout)['error']


def _assert_gates(argv):
    result = run(*argv, '--fail-on', 'findings', *NO_GITIGNORE)
    assert result.returncode == 1, (result.stdout, result.stderr)


@pytest.mark.parametrize('argv', [
    ['imports', 'proj/pkg'],
    ['imports', 'proj/pkg', '--sort=-fan-in'],
    ['imports', 'proj/pkg', '--entrypoints'],
    ['imports', 'proj/pkg', '--components'],
])
def test_a_view_with_no_verdict_refuses_the_gate(cyclic, argv):
    _assert_gate_refused(argv)


@pytest.mark.until_cut
@pytest.mark.parametrize('argv', [
    ['imports://proj/pkg'],
    ['imports://proj/pkg?entrypoints'],
    ['imports://proj/pkg?components'],
])
def test_a_uri_view_with_no_verdict_refuses_the_gate(cyclic, argv):
    _assert_gate_refused(argv)


def test_importers_beside_a_findings_view_is_two_answers(cyclic):
    """BACK-2654 rule 17: --importers used to win over the findings views (then the gate refused); two answers now
    exit 2 naming both, before the gate is consulted."""
    _assert_two_answers_are_refused(['imports', 'proj/pkg', '--importers', 'a.py', '--circular'])


@pytest.mark.until_cut
def test_importers_beside_a_findings_view_in_a_query_string_is_two_answers(cyclic):
    _assert_two_answers_are_refused(['imports://proj/pkg?importers=a.py&circular'])


def test_a_findings_view_still_gates(cyclic):
    """Positive control: the cycle a <-> b is a finding, exit 1."""
    _assert_gates(['imports', 'proj/pkg', '--circular'])


@pytest.mark.until_cut
def test_a_uri_findings_view_still_gates(cyclic):
    _assert_gates(['imports://proj/pkg?circular'])


def test_without_the_gate_every_view_answers(cyclic):
    result = run('imports', 'proj/pkg', *NO_GITIGNORE)
    assert result.returncode == 0, result.stderr
