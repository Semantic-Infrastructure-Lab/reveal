"""BACK-1907 / BACK-2260 (ruling 2026-12-17): ``reveal --stdin --check --format json`` over a list of files prints ONE
JSON document, the one its ``--output json=PATH`` sink already wrote (BACK-2095): every file's result under ``files``
in input order, the totals in ``summary`` (with the run's exit code) and the rule coverage folded across the files in
``coverage``, as ``check <dir>`` reports it. It printed one pretty-printed document per file back to back, which
``json.loads`` refuses, with no batch totals or coverage at all."""

import json
import os
import subprocess
import sys

import pytest


def _run(cwd, stdin, *flags):
    env = {key: value for key, value in os.environ.items() if not key.startswith('REVEAL_')}
    env.update(REVEAL_DISK_CACHE='0', XDG_CONFIG_HOME=str(cwd / 'xdg'))
    return subprocess.run([sys.executable, '-m', 'reveal', '--stdin', '--check', *flags], input=stdin,
                          capture_output=True, text=True, encoding='utf-8', env=env, cwd=cwd, timeout=180)


@pytest.fixture
def project(tmp_path):
    (tmp_path / 'clean.py').write_text('def f():\n    return 1\n', encoding='utf-8')
    (tmp_path / 'unused.py').write_text('import os\n\n\ndef g():\n    return 2\n', encoding='utf-8')
    return tmp_path


@pytest.mark.cli
def test_a_file_list_answers_one_json_document(project):
    result = _run(project, 'clean.py\nunused.py\n', '--format', 'json', '--select', 'I001')
    document = json.loads(result.stdout)  # one document: json.loads refuses two
    assert [entry['file'] for entry in document['files']] == ['clean.py', 'unused.py']
    summary = document['summary']
    assert (summary['files_checked'], summary['files_with_issues'], summary['total_issues']) == (2, 1, 1)
    assert summary['exit_code'] == result.returncode


@pytest.mark.cli
def test_the_document_folds_rule_coverage_across_files(project):
    result = _run(project, 'clean.py\nunused.py\n', '--format', 'json', '--select', 'I001')
    coverage = json.loads(result.stdout)['coverage']
    (row,) = [rule for rule in coverage['rules'] if rule['rule'] == 'I001']
    assert row['files']['run'] == 2  # one row for the rule, counted over both files
    assert coverage['files_covered'] == 2


@pytest.mark.cli
def test_stdout_is_the_document_the_json_sink_writes(project, tmp_path):
    sink = tmp_path / 'out.json'
    result = _run(project, 'clean.py\nunused.py\n', '--format', 'json', '--select', 'I001', '--output', f'json={sink}')
    assert json.loads(result.stdout) == json.loads(sink.read_text(encoding='utf-8'))


@pytest.mark.cli
def test_text_output_is_unchanged_per_file(project):
    """Negative control: only JSON is one document; text keeps one block per file."""
    result = _run(project, 'clean.py\nunused.py\n', '--select', 'I001')
    assert 'clean.py' in result.stdout and 'unused.py:1:' in result.stdout
