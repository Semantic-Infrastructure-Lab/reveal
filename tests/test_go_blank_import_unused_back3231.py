"""A Go import kept for its side effect, or whose package name its path cannot tell, is not "unused" (BACK-3231).

The Go compiler refuses a file with an unused import, so a row for code that builds is always wrong; the blank
identifier (`import _ "embed"`) is the language's own way to say "side effects only" (Go spec, Import declarations).
"""
import json

import pytest

from conftest import _run_reveal_direct

BLANK = 'package a\n\nimport _ "embed"\n\n//go:embed a.go\nvar S string\n'
# k8s.io/mount-utils declares `package mount`, semconv/v1.41.0 `package semconv`, .../api_cache `package apicache`.
UNGUESSABLE = ('package a\n\nimport (\n\t"k8s.io/mount-utils"\n\t"go.opentelemetry.io/otel/semconv/v1.41.0"\n'
               '\t"ex.com/m/api_cache"\n)\n\nvar A = mount.New()\nvar B = semconv.X\nvar C = apicache.New()\n')
UNUSED = 'package a\n\nimport (\n\t"os"\n\tstr "strings"\n\t"ex.com/m/api_cache"\n)\n\nvar A = 1\n'


def _write(tmp_path, text):
    (tmp_path / '.git').mkdir()
    (tmp_path / 'go.mod').write_text('module ex.com/m\n\ngo 1.22\n', encoding='utf-8')
    path = tmp_path / 'a.go'
    path.write_text(text, encoding='utf-8')
    return path


def _unused(tmp_path):
    result = _run_reveal_direct('imports', str(tmp_path), '--unused', '--format', 'json')
    assert result.returncode == 0, result.stderr
    return sorted((row['line'], row['module']) for row in json.loads(result.stdout)['unused'])


@pytest.mark.parametrize('text', [BLANK, UNGUESSABLE], ids=['blank', 'name-not-in-path'])
def test_an_import_go_accepts_is_not_reported(tmp_path, text):
    path = _write(tmp_path, text)
    assert _unused(tmp_path) == []
    checked = _run_reveal_direct('check', str(path), '--select', 'I001', '--format', 'json')
    assert json.loads(checked.stdout)['files'][0]['detections'] == []


def test_a_really_unused_go_import_is_still_reported(tmp_path):
    path = _write(tmp_path, UNUSED)
    assert _unused(tmp_path) == [(4, 'os'), (5, 'strings'), (6, 'ex.com/m/api_cache')]
    checked = _run_reveal_direct('check', str(path), '--select', 'I001', '--format', 'json')
    assert [row['line'] for row in json.loads(checked.stdout)['files'][0]['detections']] == [4, 5, 6]
