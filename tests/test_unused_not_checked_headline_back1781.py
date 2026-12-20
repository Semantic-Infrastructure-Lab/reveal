"""A population with no unused-import detector never reports a clean 0 (BACK-1781 ask 4)."""
import json
import subprocess
import sys

import pytest

pytestmark = pytest.mark.cli


def _imports(cwd, *argv):
    return subprocess.run([sys.executable, '-m', 'reveal', 'imports', *argv, '--unused'],
                          capture_output=True, text=True, encoding='utf-8', cwd=cwd, timeout=120)


def test_c_only_directory_says_not_checked_in_text_and_json(tmp_path):
    (tmp_path / 'a.c').write_text('#include <stdio.h>\nint main(void){return 0;}\n', encoding='utf-8')
    text = _imports(tmp_path, '.')
    assert 'Unused Imports: not checked' in text.stdout and 'Unused Imports: 0' not in text.stdout
    doc = json.loads(_imports(tmp_path, '.', '--format', 'json').stdout)
    assert doc['count'] == 0
    assert [w['type'] for w in doc['meta']['warnings']] == ['unused_not_checked']


def test_mixed_population_keeps_the_count_and_carries_the_warning(tmp_path):
    (tmp_path / 'a.c').write_text('#include <stdio.h>\nint main(void){return 0;}\n', encoding='utf-8')
    (tmp_path / 'b.py').write_text('import os\nx = 1\n', encoding='utf-8')
    doc = json.loads(_imports(tmp_path, '.', '--format', 'json').stdout)
    assert doc['count'] == 1
    assert 'unused_not_checked' in [w['type'] for w in doc['meta']['warnings']]
    assert 'Unused Imports: 1' in _imports(tmp_path, '.').stdout


def test_python_only_directory_has_no_not_checked_warning(tmp_path):
    (tmp_path / 'b.py').write_text('import os\nx = 1\n', encoding='utf-8')
    doc = json.loads(_imports(tmp_path, '.', '--format', 'json').stdout)
    assert 'unused_not_checked' not in [w['type'] for w in doc['meta']['warnings']]
