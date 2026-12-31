"""BACK-2853: single-file ``reveal check FILE`` skips whole-project I002 by scope (exit 0/1 with disclosure)
instead of triggering an incomplete whole-project cycle scan (exit 3), unless ``--select I002`` is passed.
Directory ``REVEAL_I002_CYCLE_LIMIT`` default rises from 2,000 to 5,000 source files.
"""
import json
import os
from pathlib import Path

from conftest import _run_reveal_direct
from reveal.rules.imports.I002 import _cycle_detection_max_files


def _make_project(tmp_path: Path, n_files: int = 4) -> Path:
    (tmp_path / '.git').mkdir()
    for i in range(n_files):
        (tmp_path / f'mod_{i}.py').write_text(f'def f_{i}():\n    return {i}\n', encoding='utf-8')
    return tmp_path / 'mod_0.py'


def test_default_cycle_limit_is_5000(monkeypatch):
    monkeypatch.delenv('REVEAL_I002_CYCLE_LIMIT', raising=False)
    assert _cycle_detection_max_files() == 5000


def test_single_file_check_skips_i002_by_scope_and_exits_0(tmp_path, monkeypatch):
    target = _make_project(tmp_path, n_files=4)
    monkeypatch.setenv('REVEAL_I002_CYCLE_LIMIT', '2')
    run = _run_reveal_direct('check', str(target), '--format', 'json')
    assert run.returncode == 0, run.stderr
    doc = json.loads(run.stdout)
    disclosures = doc['summary']['scan_disclosures']
    assert any('skipped for single-file targets' in d for d in disclosures), disclosures
    assert not any('cycle-detection threshold' in d for d in disclosures), disclosures
    i002_cov = [r for r in doc['coverage'].get('rules', []) if r.get('rule') == 'I002']
    assert i002_cov and i002_cov[0]['files']['skipped'] == 1, i002_cov


def test_single_file_check_text_discloses_i002_scope_skip(tmp_path, monkeypatch):
    target = _make_project(tmp_path, n_files=4)
    monkeypatch.setenv('REVEAL_I002_CYCLE_LIMIT', '2')
    run = _run_reveal_direct('check', str(target))
    assert run.returncode == 0, run.stderr
    assert 'skipped for single-file targets' in run.stdout
    assert 'scan incomplete' not in run.stdout


def test_single_file_check_explicit_select_i002_still_runs_it(tmp_path, monkeypatch):
    """Positive control: explicit --select I002 on a single file runs I002 and honors the cycle limit."""
    target = _make_project(tmp_path, n_files=4)
    monkeypatch.setenv('REVEAL_I002_CYCLE_LIMIT', '2')
    run = _run_reveal_direct('check', str(target), '--select', 'I002', '--format', 'json')
    assert run.returncode == 3, (run.returncode, run.stderr)
    doc = json.loads(run.stdout)
    assert any('cycle-detection threshold' in d for d in doc['summary']['scan_disclosures'])


def test_single_file_check_non_cycle_language_omits_i002_scope_note(tmp_path):
    doc_file = tmp_path / 'notes.md'
    doc_file.write_text('# Title\n\nHello.\n', encoding='utf-8')
    run = _run_reveal_direct('check', str(doc_file), '--format', 'json')
    assert run.returncode == 0, run.stderr
    doc = json.loads(run.stdout)
    assert not any('skipped for single-file targets' in d for d in doc['summary']['scan_disclosures'])
