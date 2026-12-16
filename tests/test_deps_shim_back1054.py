"""deps:// as a shim over the one imports:// engine (BACK-1054 item 2, slice S4).

deps composed imports:// three times per request (the default view, ?circular, ?unused), and
each child built the whole import graph again: three builds for one dashboard. Its package
table (unresolved and stdlib packages by use) was computed in the text renderer only, so JSON
had none of it, and imports:// had no findings gate. Now deps reads the three views from one
build, imports:// answers ``?external`` with the package table as JSON, ``--fail-on findings``
gates the imports views that report findings, and both deps spellings keep their old shapes and
exit codes while printing the note that names the replacement (decision Q8, D5).
"""
import json
from pathlib import Path

import pytest

from conftest import _run_reveal_direct
from reveal.adapters.imports import ImportsAdapter

pytestmark = [pytest.mark.component]


def _write(root: Path, files: dict) -> Path:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
    return root


# a and b import each other at load time (one cycle); b's imports are unused; c uses two
# third-party packages; os and json are stdlib.
PROJECT = {
    'pyproject.toml': '[project]\nname = "fx"\nversion = "0"\n',
    'pkg/__init__.py': '',
    'pkg/a.py': 'import os\nfrom pkg import b\n\n\ndef f():\n    return b.X, os.sep\n',
    'pkg/b.py': 'import json\nfrom pkg import a\n\nX = 1\n',
    'pkg/c.py': 'import requests\nimport yaml\nfrom pkg import a\n\nrequests.get(a.f, yaml)\n',
}
# The same project with the cycle and the unused imports removed: nothing for a gate to match.
NO_FINDINGS = {
    **PROJECT,
    'pkg/b.py': 'X = 1\n',
}


@pytest.fixture
def proj(tmp_path):
    return _write(tmp_path / 'proj', PROJECT)


@pytest.fixture
def no_findings(tmp_path):
    return _write(tmp_path / 'quiet', NO_FINDINGS)


@pytest.fixture
def builds(monkeypatch):
    """Every ImportsAdapter._build_graph call (one per graph build), by target."""
    calls = []
    original = ImportsAdapter._build_graph

    def counting(self, target_path, *args, **kwargs):
        calls.append(Path(target_path))
        return original(self, target_path, *args, **kwargs)

    monkeypatch.setattr(ImportsAdapter, '_build_graph', counting)
    return calls


# ── one build ─────────────────────────────────────────────────────────────────────────────────


# ── imports ?external: the package table as JSON ──────────────────────────────────────────────

def _packages(entries) -> dict:
    return {entry['package']: entry['uses'] for entry in entries}


def test_imports_external_answers_the_package_table_as_json(proj):
    result = _run_reveal_direct('imports', str(proj), '--external', '--format', 'json')
    assert result.returncode == 0, result.stderr
    doc = json.loads(result.stdout)
    assert doc['type'] == 'external_packages'  # was 'imports': ?external was an unknown parameter
    assert _packages(doc['external_packages']) == {'requests': 1, 'yaml': 1}
    assert _packages(doc['stdlib_packages']) == {'os': 1, 'json': 1}
    assert [entry['languages'] for entry in doc['external_packages']] == [['python'], ['python']]
    assert doc['total_imports'] == 7 and doc['total_files'] == 3
    assert doc['internal_imports'] == 3  # from pkg import b / a / a: resolved in the tree


def test_the_imports_command_takes_external(proj):
    result = _run_reveal_direct('imports', str(proj), '--external', '--format', 'json')
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)['type'] == 'external_packages'


def test_imports_external_tests_exclude_drops_test_files(proj):
    from reveal.api import query
    _write(proj, {'tests/test_c.py': 'import pytest\nfrom pkg import c\n\n\ndef test_c():\n    assert c\n'})
    every = query('imports', str(proj), external=True)
    no_tests = query('imports', str(proj), external=True, tests='exclude')
    assert 'pytest' in _packages(every['external_packages'])
    assert _packages(no_tests['external_packages']) == {'requests': 1, 'yaml': 1}
    assert every['total_files'] == no_tests['total_files'] + 1


def test_imports_external_text_lists_the_packages(proj):
    result = _run_reveal_direct('imports', str(proj), '--external')
    assert result.returncode == 0, result.stderr
    assert 'requests' in result.stdout and 'yaml' in result.stdout and 'os' in result.stdout


# ── --fail-on on the imports views ────────────────────────────────────────────────────────────

@pytest.mark.parametrize('view', ['--circular', '--unused'])
def test_imports_fail_on_findings_exits_1_on_a_view_with_findings(proj, view):
    result = _run_reveal_direct('imports', str(proj), view, '--scope', 'path', '--fail-on', 'findings')
    assert result.returncode == 1, result.stderr  # was 2: --fail-on findings was not supported


def test_imports_json_fail_on_findings_exits_1_with_the_findings(proj):
    result = _run_reveal_direct('imports', str(proj), '--circular', '--scope', 'path', '--fail-on', 'findings',
                                '--format', 'json')
    assert result.returncode == 1, result.stderr
    assert json.loads(result.stdout)['count'] == 1


@pytest.mark.parametrize('argv', [
    ('--circular', '--fail-on', 'none'),          # the gate is off
    ('--circular',),                              # off by default
])
def test_imports_exits_0_when_no_gate_matches(proj, argv):
    result = _run_reveal_direct('imports', str(proj), '--scope', 'path', *argv)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize('argv', [
    ('--sort=-fan-in', '--fail-on', 'findings'),  # a view with no findings to gate
    ('--external', '--fail-on', 'findings'),
    ('--importers', 'pkg/a.py', '--fail-on', 'findings'),  # a counted answer that is not a finding
])
def test_imports_refuses_the_gate_on_a_view_with_no_verdict(proj, argv):
    """These exited 0, so the gate could never fire there (BACK-2528); now exit 2 naming the views that gate."""
    result = _run_reveal_direct('imports', str(proj), '--scope', 'path', *argv)
    assert result.returncode == 2, result.stderr
    assert 'imports gates --circular, --unused and --violations' in result.stderr


@pytest.mark.parametrize('view', ['--circular', '--unused'])
def test_imports_fail_on_findings_exits_0_without_findings(no_findings, view):
    result = _run_reveal_direct('imports', str(no_findings), view, '--scope', 'path', '--fail-on', 'findings')
    assert result.returncode == 0, result.stderr


def _partial(tmp_path):
    return _write(tmp_path / 'partial', {**PROJECT, 'pkg/bad.py': 'from pkg import a\ndef broken(\n'})


def test_an_incomplete_answer_exits_3_before_a_findings_gate(tmp_path):
    """D6: incomplete beats findings, as deps' gate always did (a file that does not parse)."""
    result = _run_reveal_direct('imports', str(_partial(tmp_path)), '--circular', '--scope', 'path',
                                '--fail-on', 'findings')
    assert result.returncode == 3, result.stderr


# ── the old spellings: same shapes and exit codes, plus the note ─────────────────────────────
