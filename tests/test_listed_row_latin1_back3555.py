"""BACK-3555: a row read at its line is read in the encoding its file was. The outline of a Latin-1 ``.ini`` lists its
sections, and ``reveal a.ini owner`` answered a blank body with exit 0: the outline had read Latin-1, the row UTF-8 alone.
"""
import json
from pathlib import Path

import pytest

from conftest import _run_reveal_direct as run
from reveal import api

FILES = {
    'a.ini': ('[owner]\nname = Zoé\n', 'owner', '[owner]'),
    'Dockerfile': ('# café\nFROM a AS base\nRUN x\n', 'a AS base', 'FROM a AS base'),
    'a.sh': ('# café\nX=1\nf() {\n  echo é\n}\n', 'X', 'X=1'),
}


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)


@pytest.mark.parametrize('encoding', ['latin-1', 'utf-8', 'utf-8-sig'])
@pytest.mark.parametrize('name', FILES)
def test_a_listed_row_reads_its_line_in_the_files_encoding(name, encoding):
    text, row, line = FILES[name]
    Path(name).write_bytes(text.encode(encoding))
    listed = json.loads(run(name, '--format', 'json').stdout)['structure']
    assert row in [item.get('name') for rows in listed.values() if isinstance(rows, list) for item in rows]
    answer = run(name, row, '--format', 'json')
    assert (answer.returncode, answer.stderr) == (0, '')
    assert json.loads(answer.stdout)['content'].split('\n')[0] == line
    assert api.element(name, row)['content'].split('\n')[0] == line
