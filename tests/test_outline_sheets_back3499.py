"""A spreadsheet outline names each sheet by its name, with its size in the keys ``reveal xlsx FILE`` uses (BACK-3499).

``structure.sheets[].name`` was a sentence, ``Data (A1:B2) - 2 rows, 2 cols, 1 formulas``, which read nothing as an element.
The text views print the sentence still.
"""
import json

import pytest

from conftest import _run_reveal_direct as run
from outline_samples import LOST_SHEET, WORKBOOK, _ARCHIVES, write_archive

SIZE = ('dimension', 'rows', 'cols', 'formulas', 'error')
FIRST, SECOND, LOST = 'Data (A1:B2) - 2 rows, 2 cols, 1 formulas', 'Two (2) - 0 rows, 0 cols', 'Two (2) - could not parse (corrupt or malformed XML)'


@pytest.fixture(autouse=True)
def books(tmp_path, monkeypatch):
    write_archive(tmp_path / 'book.xlsx', WORKBOOK)
    write_archive(tmp_path / 'lost.xlsx', LOST_SHEET)
    write_archive(tmp_path / 'book.ods', _ARCHIVES['.ods'])
    monkeypatch.chdir(tmp_path)


def answer(*argv):
    return json.loads(run(*argv, '--format', 'json').stdout)


def sized(rows):
    return [{key: row[key] for key in ('name', *SIZE) if key in row} for row in rows]


@pytest.mark.parametrize('name', ['book.xlsx', 'lost.xlsx'])
def test_the_outline_says_of_a_sheet_what_the_workbook_answer_says(name):
    rows = sized(answer(name)['structure']['sheets'])
    assert rows == sized(answer('xlsx', name)['sheets'])
    assert [row['name'] for row in rows] == ['Data', 'Two (2)']


def test_the_sizes_are_numbers():
    first, second = answer('book.xlsx')['structure']['sheets']
    assert (first['dimension'], first['rows'], first['cols'], first['formulas']) == ('A1:B2', 2, 2, 1)
    assert (second['dimension'], second['rows'], second['cols'], second['formulas']) == ('', 0, 0, 0)


def test_an_ods_sheet_has_the_same_keys_for_what_it_knows():
    assert sized(answer('book.ods')['structure']['sheets']) == [{'name': 'T', 'rows': 1, 'cols': 1}]


def test_every_name_the_outline_gives_reads_its_sheet():
    for row in answer('book.xlsx')['structure']['sheets']:
        read = run('book.xlsx', row['name'])
        assert read.returncode == 0 and f"Sheet: {row['name']}" in read.stdout


@pytest.mark.parametrize('name, labels', [('book.xlsx', [FIRST, SECOND]), ('lost.xlsx', [FIRST, LOST]), ('book.ods', ['T - 1 rows, 1 cols'])])
@pytest.mark.parametrize('view', [[], ['--outline'], ['--typed'], ['--format', 'grep']])
def test_every_text_view_still_prints_the_size_beside_the_name(name, labels, view):
    text = run(name, *view).stdout
    assert all(label in text for label in labels), text
