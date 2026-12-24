"""BACK-2778: ``imports PATH --importers FILE`` says which importers sit outside the requested path, and its rule says
what its rows are.

Importers are counted across the whole scan root (decided: BACK-1054 Q1, BACK-2440), so ``reveal imports pkg/
--importers pkg/a.py`` lists ``../tests/test_a.py`` too. It gave one count with no split, and its rule said "rows are
files under the requested path", false for this view. The population is unchanged; only the disclosure is new.
"""
import json

import pytest

from conftest import _run_reveal_direct


@pytest.fixture
def project(tmp_path, monkeypatch):
    (tmp_path / 'pyproject.toml').write_text('[project]\nname = "x"\n', encoding='utf-8')
    (tmp_path / 'pkg').mkdir()
    (tmp_path / 'pkg' / '__init__.py').write_text('', encoding='utf-8')
    (tmp_path / 'pkg' / 'a.py').write_text('def f():\n    return 1\n', encoding='utf-8')
    (tmp_path / 'pkg' / 'b.py').write_text('from pkg.a import f\n', encoding='utf-8')
    (tmp_path / 'tests').mkdir()
    (tmp_path / 'tests' / 'test_a.py').write_text('from pkg.a import f\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _json(*argv):
    run = _run_reveal_direct('imports', *argv, '--format', 'json')
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


def test_the_count_is_split_under_and_outside_the_requested_path(project):
    doc = _json('pkg/', '--importers', 'pkg/a.py')
    assert sorted(row['file'] for row in doc['importers']) == ['../tests/test_a.py', 'b.py']  # population unchanged
    assert (doc['count'], doc['count_under_path'], doc['count_outside_path']) == (2, 1, 1)


def test_the_rule_says_the_rows_are_importers_from_the_scan_root(project):
    text = _json('pkg/', '--importers', 'pkg/a.py')['edge_rule']['text']
    assert 'rows are files under the requested path' not in text, text
    assert 'rows are its importers, from anywhere under the scan root' in text, text


def test_the_directory_summary_rule_says_where_importers_come_from(project):
    text = _json('pkg/', '--importers')['edge_rule']['text']
    assert 'rows are modules under the requested path, their importers from anywhere under the scan root' in text, text


def test_a_view_with_rows_under_the_path_keeps_its_rule(project):
    """The positive control: fan-in rows are targets under the path, as the rule says."""
    text = _json('pkg/', '--sort=-fan-in')['edge_rule']['text']
    assert 'rows are files under the requested path' in text, text


def test_the_text_header_states_the_split(project):
    out = _run_reveal_direct('imports', 'pkg/', '--importers', 'pkg/a.py').stdout
    assert 'Importers of a.py: 2 (1 under pkg, 1 outside it)' in out, out


def test_no_split_is_printed_when_every_importer_is_under_the_path(project):
    (project / 'tests' / 'test_a.py').write_text('x = 1\n', encoding='utf-8')
    out = _run_reveal_direct('imports', 'pkg/', '--importers', 'pkg/a.py').stdout
    assert 'Importers of a.py: 1\n' in out, out


def test_scope_path_says_its_numbers_stop_at_the_requested_path(project):
    """tests/test_a.py imports pkg/a.py too: ``--scope path`` leaves it out, and the rule must say so."""
    answer = _json('pkg', '--sort=-fan-in', '--scope', 'path')
    assert {row['file']: row['fan_in'] for row in answer['entries']}['a.py'] == 1
    text = answer['edge_rule']['text']
    assert 'the requested path is the scan root' in text and 'rows are files under' not in text, text
