"""A custom schema rule without field/check is rejected once, before any file runs (BACK-2213 C17, BACK-2291)."""
import json
import subprocess
import sys

import pytest

BAD_SCHEMA = "name: bad\nrequired_fields: [title]\nvalidation_rules:\n  - name: oops\n    expression: \"len(title) > 3\"\n    message: broken\n"


def _cli(tmp_path, *argv, stdin=None):
    return subprocess.run([sys.executable, '-m', 'reveal', *argv], capture_output=True, text=True,
                          encoding='utf-8', cwd=tmp_path, input=stdin, timeout=120)


@pytest.fixture
def docs(tmp_path):
    (tmp_path / 'bad.yaml').write_text(BAD_SCHEMA, encoding='utf-8')
    for i in range(4):
        (tmp_path / f'd{i}.md').write_text('---\ntitle: x\n---\n# T\n', encoding='utf-8')
    return tmp_path


@pytest.mark.cli
def test_malformed_rule_is_one_invalid_request_not_one_finding_per_file(docs):
    out = _cli(docs, 'd0.md', '--validate-schema', 'bad.yaml', '--format', 'json')
    assert out.returncode == 2
    doc = json.loads(out.stdout)
    assert "'field' and 'check'" in doc['error'] and doc['results'] == []
    assert 'F005' not in out.stdout


@pytest.mark.cli
def test_unknown_schema_is_the_same_json_error_on_the_file_and_stdin_paths(docs):
    file_out = _cli(docs, 'd0.md', '--validate-schema', 'nosuch', '--format', 'json')
    stdin_out = _cli(docs, '--stdin', '--validate-schema', 'nosuch', '--format', 'json', stdin='d0.md\n')
    assert file_out.returncode == stdin_out.returncode == 2
    assert 'not found' in json.loads(file_out.stdout)['error']
    assert 'not found' in json.loads(stdin_out.stdout)['error']


@pytest.mark.cli
def test_stdin_batch_rejects_a_malformed_rule_once(docs):
    out = _cli(docs, '--stdin', '--validate-schema', 'bad.yaml', '--format', 'json',
               stdin=''.join(f'd{i}.md\n' for i in range(4)))
    assert out.returncode == 2 and json.loads(out.stdout)['results'] == []
