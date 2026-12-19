"""BACK-2810: an error-stage retired spelling on one --stdin line answers for that line and the run goes on.

`python://` is at the error stage. Alone it exits 2 with its replacement. On a --stdin --batch or --stdin --check
line it raised past the per-line loop: the batch printed nothing (empty stdout) and no later line was answered.
"""
import json
import subprocess
import sys

import pytest


def _docs(text):
    decoder, i, docs = json.JSONDecoder(), 0, []
    while i < len(text):
        while i < len(text) and text[i].isspace():
            i += 1
        if i < len(text):
            doc, i = decoder.raw_decode(text, i)
            docs.append(doc)
    return docs


@pytest.fixture
def code_file(tmp_path):
    path = tmp_path / 'core.py'
    path.write_text('def helper():\n    return 1\n', encoding='utf-8')
    return path


def _run(stdin, *flags, cwd):
    return subprocess.run([sys.executable, '-m', 'reveal', '--stdin', *flags], input=stdin, capture_output=True,
                          text=True, encoding='utf-8', cwd=cwd)


def test_batch_reports_the_retired_line_as_an_error_row_and_answers_the_next(code_file):
    result = _run('python://\nenv://PATH\n', '--format', 'json', cwd=code_file.parent)
    rows = {row['request']: row for row in _docs(result.stdout)[-1]['results']}
    assert rows['python://']['outcome'] == 'failed' and rows['python://']['exit_code'] == 2
    error = rows['python://']['data'].get('error') or rows['python://'].get('error') or ''
    assert 'python://' in error and 'removed' in error
    assert rows['env://PATH']['outcome'] != 'failed'
    assert result.returncode == 2


def test_check_answers_every_line_after_a_refused_one(code_file):
    """``reveal check --stdin`` checks file paths: a URI line (here a retired one) is refused for that line, exit 2, and
    the file after it is still checked (BACK-3042)."""
    result = subprocess.run([sys.executable, '-m', 'reveal', 'check', '--stdin'], input=f'python://\n{code_file.name}\n',
                            capture_output=True, text=True, encoding='utf-8', cwd=code_file.parent)
    assert 'python://' in result.stderr and 'reveal health --stdin' in result.stderr
    assert f'{code_file.name}: ' in result.stdout  # the file after it was still checked
    assert result.returncode == 2
