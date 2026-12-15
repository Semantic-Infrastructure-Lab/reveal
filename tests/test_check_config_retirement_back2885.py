"""``check --config`` was advertised and never read; it notes REVEAL_CONFIG until 1.0 (BACK-2885)."""
import pytest

from conftest import _run_reveal_direct


@pytest.fixture
def project(tmp_path):
    (tmp_path / 'a.py').write_text('import os\n', encoding='utf-8')
    (tmp_path / 'my.yaml').write_text('rules:\n  disable:\n    - I001\n', encoding='utf-8')
    return tmp_path


@pytest.mark.until_cut
def test_the_flag_notes_its_replacement_and_changes_nothing(project):
    run = _run_reveal_direct('check', str(project / 'a.py'), '--config', str(project / 'my.yaml'))
    assert 'REVEAL_CONFIG=FILE reveal check' in run.stderr
    assert 'has no effect' not in run.stderr
    assert 'I001' in run.stdout


def test_the_replacement_does_what_the_flag_claimed(project, monkeypatch):
    monkeypatch.setenv('REVEAL_CONFIG', str(project / 'my.yaml'))
    run = _run_reveal_direct('check', str(project / 'a.py'))
    assert 'I001' not in run.stdout


def test_check_help_no_longer_lists_it():
    assert '--config' not in _run_reveal_direct('check', '--help').stdout
