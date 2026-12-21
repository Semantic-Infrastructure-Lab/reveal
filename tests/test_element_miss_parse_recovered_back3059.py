"""BACK-3059: an element read that misses on a file whose parse recovered around errors says so, in text and JSON,
as the file's outline does: the name may sit in the part the recovered parse lost."""

import json
import subprocess
import sys

import pytest

from reveal.display.element import MISS_PARSE_RECOVERY_NOTICE

RECOVERED = 'def ok():\n    return 1\n\ndef broken(:\n    pass\n\ndef after():\n    return 2\n'
CLEAN = 'def ok():\n    return 1\n'


def _read(tmp_path, source, *args):
    path = tmp_path / 'mod.py'
    path.write_text(source, encoding='utf-8')
    return subprocess.run([sys.executable, '-m', 'reveal', str(path), 'missing_name', *args],
                          capture_output=True, text=True, encoding='utf-8', cwd=tmp_path)


def test_outline_of_the_fixture_is_recovered(tmp_path):
    path = tmp_path / 'mod.py'
    path.write_text(RECOVERED, encoding='utf-8')
    out = subprocess.run([sys.executable, '-m', 'reveal', str(path), '--format', 'json'],
                         capture_output=True, text=True, encoding='utf-8', cwd=tmp_path)
    assert json.loads(out.stdout)['meta']['parse_recovered'] is True


@pytest.mark.parametrize('source, recovered', [(RECOVERED, True), (CLEAN, False)])
def test_text_miss_names_the_recovery(tmp_path, source, recovered):
    proc = _read(tmp_path, source)
    assert proc.returncode == 2
    assert proc.stderr.startswith("Error: Element 'missing_name' not found")
    assert (MISS_PARSE_RECOVERY_NOTICE in proc.stderr) is recovered


@pytest.mark.parametrize('source, recovered', [(RECOVERED, True), (CLEAN, False)])
def test_json_miss_carries_parse_recovered_in_meta(tmp_path, source, recovered):
    proc = _read(tmp_path, source, '--format', 'json')
    assert proc.returncode == 2
    meta = json.loads(proc.stdout)['meta']
    assert meta['errors'][0]['code'] == 'invalid_request'
    assert meta.get('parse_recovered') is (True if recovered else None)


def test_line_read_miss_needs_no_structure_and_says_nothing_of_recovery(tmp_path):
    proc = _read(tmp_path, RECOVERED)  # sanity for the name miss above
    assert MISS_PARSE_RECOVERY_NOTICE in proc.stderr
    path = tmp_path / 'mod.py'
    line = subprocess.run([sys.executable, '-m', 'reveal', str(path), ':999'],
                          capture_output=True, text=True, encoding='utf-8', cwd=tmp_path)
    assert line.returncode == 2
    assert MISS_PARSE_RECOVERY_NOTICE not in line.stderr
