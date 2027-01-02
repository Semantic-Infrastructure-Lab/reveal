"""``reveal xlsx --format json`` counts and numbers rows by the words the other table nouns use (BACK-3390, L17): ``row_count`` and
``column_count`` as a CSV file and a SQLite table say, and ``row`` for the number of a matching row.
"""
import json

import pytest

from conftest import _run_reveal_in

openpyxl = pytest.importorskip('openpyxl', reason='openpyxl builds the fixture workbook')


@pytest.fixture
def folder(tmp_path):
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = 'Sales'
    for row in (['Year', 'Amount', 'Who'], [2001, 10, 'ann'], [2002, 20, 'bob'], [2003, 30, 'ann']):
        sheet.append(row)
    book.save(tmp_path / 'book.xlsx')
    return tmp_path


def _answer(folder, *request):
    run = _run_reveal_in(folder, 'xlsx', 'book.xlsx', *request, '--format', 'json')
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


def test_a_sheet_counts_its_rows_and_columns(folder):
    """Four rows of three columns; ``--limit`` cuts ``rows`` and not the count."""
    answer = _answer(folder, '--sheet', 'Sales', '--limit', '2')
    assert (answer['row_count'], answer['column_count'], len(answer['rows'])) == (4, 3, 2)
    assert not {'rows_count', 'cols_count'} & set(answer)


def test_a_match_numbers_its_row_as_excel_does(folder):
    matches = _answer(folder, '--match', 'ann')['sheet_results'][0]['matches']
    assert [(match['row'], match['cells'][2]) for match in matches] == [(2, 'ann'), (4, 'ann')]
    assert all('row_num' not in match for match in matches)


def test_the_text_answers_say_what_they_said(folder):
    """The control."""
    assert 'Rows: 4, Cols: 3' in _run_reveal_in(folder, 'xlsx', 'book.xlsx', '--sheet', 'Sales').stdout
    assert 'row    2:  2001 | 10 | ann' in _run_reveal_in(folder, 'xlsx', 'book.xlsx', '--match', 'ann').stdout
