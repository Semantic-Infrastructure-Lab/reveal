"""The B006 ratchet trusts a count only from a complete scan (BACK-3483).

The gate in test.yml and ci-local.sh read a failed scan (exit 3) and a crashed reveal as
"0 issues" and passed. Both now call scripts/check_b006_ratchet.py.
"""
import importlib.util
import json
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location('check_b006_ratchet', REPO / 'scripts' / 'check_b006_ratchet.py')
gate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gate)


def _doc(total, **extra):
    return json.dumps({'summary': {'total_issues': total, 'files_checked': 10, **extra}})


@pytest.mark.parametrize('returncode, total', [(0, 0), (1, 3), (1, 5)])
def test_a_complete_scan_at_or_under_the_baseline_passes(returncode, total):
    ok, message = gate.verdict(returncode, _doc(total), baseline=5, sources=10)
    assert ok, message
    assert f'B006 issues: {total}' in message


def test_a_count_over_the_baseline_fails():
    ok, message = gate.verdict(1, _doc(6), baseline=5, sources=10)
    assert not ok and '5 -> 6' in message


def test_an_incomplete_scan_is_not_zero_issues():
    # What the old pipeline did: exit 3 with total_issues 0 printed "B006 issues: 0" and passed.
    ok, message = gate.verdict(3, _doc(0, files_errored=634), baseline=0, sources=10)
    assert not ok and 'exited 3' in message


@pytest.mark.parametrize('lost', ['files_errored', 'files_degraded'])
def test_lost_files_fail_even_when_the_exit_code_looks_complete(lost):
    ok, message = gate.verdict(1, _doc(0, **{lost: 1}), baseline=0, sources=10)
    assert not ok and lost in message


@pytest.mark.parametrize('stdout', ['', 'Traceback (most recent call last):', '{}', '{"summary": {}}', '[1]'])
def test_a_crashed_reveal_is_not_a_pass(stdout):
    # ci-local.sh: an empty count made `[[ "" -le 0 ]]` true.
    ok, message = gate.verdict(0, stdout, baseline=0, sources=10)
    assert not ok and 'no usable JSON' in message


def test_both_callers_use_the_one_owner():
    for caller in ('.github/workflows/test.yml', 'scripts/ci-local.sh'):
        text = (REPO / caller).read_text(encoding='utf-8')
        assert 'check_b006_ratchet.py' in text, caller
        assert "['summary']['total_issues']" not in text, f'{caller} still parses the count itself'


SILENT = 'def f():\n    try:\n        return g()\n    except Exception:\n        pass\n'


@pytest.fixture
def scan(tmp_path, monkeypatch, capfd):
    """Run the whole gate over a small checkout: (exit code, what it printed), the scan being reveal's own."""
    if shutil.which('git') is None:
        pytest.skip('git not installed')
    (tmp_path / 'reveal').mkdir()  # no __init__.py: the reveal that runs is this checkout's
    for name in ('a', 'b'):
        (tmp_path / 'reveal' / f'{name}.py').write_text(SILENT, encoding='utf-8')
    (tmp_path / 'baseline.txt').write_text('2\n', encoding='utf-8')
    monkeypatch.setattr(gate, 'REPO', tmp_path)
    monkeypatch.setattr(gate, 'BASELINE', tmp_path / 'baseline.txt')
    monkeypatch.setenv('PYTHONPATH', str(REPO))

    subprocess.run(['git', 'init', '-q'], cwd=tmp_path, check=True, timeout=60)  # .gitignore is read in a repository

    def run(files=()):
        for name, text in dict(files).items():
            (tmp_path / name).write_text(text, encoding='utf-8')
        code = gate.main()
        out, err = capfd.readouterr()
        return code, out + err
    return run


def test_the_whole_gate_passes_on_a_complete_scan(scan):
    code, said = scan()
    assert code == 0 and 'B006 issues: 2' in said, said


@pytest.mark.parametrize('config', [
    {'.reveal.yaml': 'root: true\nignore: ["reveal/**"]\n'},
    {'.reveal.yaml': 'root: true\nignore: ["reveal/a.py"]\n'},
    {'.gitignore': 'reveal/\n'},
], ids=['all ignored', 'one ignored', 'gitignored'])
def test_a_scan_that_skipped_the_source_is_no_pass(scan, config):
    code, said = scan(config)
    assert code == 1, said
    assert 'of the 2 Python files' in said, said


def test_a_failed_scan_shows_why(scan):
    code, said = scan({'.reveal.yaml': 'ignore: [unclosed\n'})
    assert code == 1 and 'exited 3' in said
    assert 'could not be loaded' in said, said
