"""BACK-2783: a tree entry for a file whose analyzer counts no lines (.xlsx, .docx) shows its size, not a KeyError.

``reveal DIR --format json`` gave an .xlsx/.docx entry ``"error": "KeyError: 'lines'"`` (the office analyzers'
metadata has no line count), and the text tree printed the bare name; neither is a read failure.
"""
import json

import pytest

from conftest import _run_reveal_direct


@pytest.fixture
def tree(tmp_path, monkeypatch):
    openpyxl = pytest.importorskip('openpyxl')
    (tmp_path / 'a.py').write_text('def f():\n    return 1\n', encoding='utf-8')
    workbook = openpyxl.Workbook()
    workbook.active['A1'] = 1
    workbook.save(tmp_path / 'b.xlsx')
    (tmp_path / 'c.docx').write_bytes(b'not a zip')
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _entries(run):
    return {entry['name']: entry for entry in json.loads(run.stdout)['entries']}


def test_an_office_entry_carries_its_size_and_no_error(tree):
    run = _run_reveal_direct('.', '--format', 'json')
    entries = _entries(run)
    for name in ('b.xlsx', 'c.docx'):
        assert 'error' not in entries[name], entries[name]
        assert entries[name]['size'] == (tree / name).stat().st_size
        assert 'lines' not in entries[name]
    assert entries['a.py']['lines'] == 2  # positive control: a line-counting analyzer keeps its count
    assert run.returncode == 0


def test_the_text_tree_shows_the_office_size(tree):
    out = _run_reveal_direct('.').stdout
    xlsx = next(line for line in out.splitlines() if 'b.xlsx' in line)
    assert '(' in xlsx and 'B' in xlsx, xlsx  # "b.xlsx (4.9 KB, ...)"
    assert 'a.py (2 lines' in out
