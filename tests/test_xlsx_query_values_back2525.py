"""xlsx:// rejects a query value it cannot apply (BACK-2525, plan rule 9, guideline 5).

Each value was silently replaced: ``?powerpivot=bogus`` answered as ``schema``, ``?connections=``
and ``?formulas=``/``?format=`` took any value and read as their default, ``?limit=abc`` and
``?limit=-5`` read as no limit, ``?powerquery=Nope`` returned every query with exit 0, and a bare
``?search`` crashed with ``'bool' object has no attribute 'lower'`` (exit 3). Bare ``?powerquery``
and ``?connections`` reported ``mode: true``. Now each parameter is declared once, checked before
any work, and a value that names nothing exits 2 naming what it accepts.
"""
import base64
import json
import struct
import zipfile
import zlib

import pytest

from conftest import _run_reveal_direct

pytestmark = pytest.mark.component

openpyxl = pytest.importorskip('openpyxl')


def _member(name, body):
    """One local-file-header entry (deflate), as a DataMashup blob holds them."""
    header = struct.pack('<HHHHHIIIHH', 20, 0, 8, 0, 0, 0, len(body), 0, len(name), 0)
    return b'PK\x03\x04' + header + name.encode('utf-8') + body


def _query_member(name, code):
    deflater = zlib.compressobj(wbits=-15)
    return _member(name, deflater.compress(code.encode('utf-8')) + deflater.flush())


@pytest.fixture
def books(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    wb = openpyxl.Workbook()
    wb.active.title = 'Data'
    for i in range(150):
        wb.active.append(['revenue', i])
    wb.save(tmp_path / 'book.xlsx')
    wb.save(tmp_path / 'queries.xlsx')
    inner = (_query_member('Formulas/Sales.m', 'let\n    Source = 1\nin\n    Source')
             + _query_member('Formulas/Costs.m', 'let\n    Source = 2\nin\n    Source'))
    blob = base64.b64encode(inner + b'\x00' * 100).decode('ascii')
    with zipfile.ZipFile(tmp_path / 'queries.xlsx', 'a') as zf:
        zf.writestr('customXml/item1.xml',
                    f'<?xml version="1.0" encoding="utf-8"?><DataMashup>{blob}</DataMashup>')
    return tmp_path


def _json(uri):
    response = _run_reveal_direct(uri, '--format', 'json')
    return response.returncode, json.loads(response.stdout)


# Each case is spelled with the subcommand's flags; the xlsx:// query string answers the same until the cut.
SPELLINGS = ['flags', pytest.param('uri', marks=pytest.mark.until_cut)]


def _answer(spelling, book, flags, query, *extra):
    argv = ['xlsx', book, *flags] if spelling == 'flags' else [f'xlsx://{book}?{query}']
    response = _run_reveal_direct(*argv, *extra, '--format', 'json')
    return response.returncode, json.loads(response.stdout)


@pytest.mark.parametrize('spelling', SPELLINGS)
@pytest.mark.parametrize('flags,query,says', [
    (['--powerpivot', 'bogus'], 'powerpivot=bogus', 'relationships'),
    (['--connections', 'bogus'], 'connections=bogus', "show"),
    (['--sheet', 'Data', '--limit', 'abc'], 'sheet=Data&limit=abc', 'limit'),
    (['--sheet', 'Data', '--limit', '-5'], 'sheet=Data&limit=-5', 'limit must be >= 0'),
    (['--sheet', 'Data', '--limit', '1.5'], 'sheet=Data&limit=1.5', 'limit'),
    (['--match', 'revenue', '--limit', 'abc'], 'search=revenue&limit=abc', 'limit'),
    (['--sheet', 'Data', '--formulas', 'maybe'], 'sheet=Data&formulas=maybe', 'formulas'),
    (['--match'], 'search', '--match'),  # search is --match's legacy word (BACK-2626): the refusal names the flag
    (['--match', ''], 'search=', '--match'),
    (['--names', 'bogus'], 'names=bogus', "list"),
    (['--names', 'true'], 'names=true', "list"),
    (['--powerquery', 'Nope'], 'powerquery=Nope', 'no Power Query'),
], ids=lambda value: value if isinstance(value, str) else None)
def test_a_value_it_cannot_apply_exits_2_and_says_what_it_accepts(books, spelling, flags, query, says):
    code, result = _answer(spelling, 'book.xlsx', flags, query)
    assert code == 2, result
    assert [e.get('code') for e in result['meta']['errors']] == ['invalid_request']
    assert says in result['error']


def test_an_unknown_output_format_exits_2(books):
    """The query string's ?format= is the shared --format on the subcommand, which takes text, json or csv here."""
    response = _run_reveal_direct('xlsx', 'book.xlsx', '--sheet', 'Data', '--format', 'xml')
    assert response.returncode == 2 and "invalid choice: 'xml'" in response.stderr, response.stderr


@pytest.mark.until_cut
def test_an_unknown_format_value_in_the_query_string_says_what_it_accepts(books):
    code, result = _json('xlsx://book.xlsx?sheet=Data&format=xml')
    assert code == 2, result
    assert [e.get('code') for e in result['meta']['errors']] == ['invalid_request']
    assert "one of text, json, csv" in result['error']


@pytest.mark.parametrize('spelling', SPELLINGS)
def test_a_query_name_that_matches_nothing_lists_the_queries(books, spelling):
    code, result = _answer(spelling, 'queries.xlsx', ['--powerquery', 'Nope'], 'powerquery=Nope')
    assert code == 2, result
    assert 'Nope' in result['error'] and 'Costs, Sales' in result['error']


@pytest.mark.parametrize('spelling', SPELLINGS)
def test_a_name_that_may_be_in_an_unreadable_query_is_incomplete_not_invalid(books, spelling):
    inner = (_query_member('Formulas/Sales.m', 'let\n    Source = 1\nin\n    Source')
             + _member('Formulas/Bad.m', b'\xff' * 20))  # does not inflate: a part_unreadable warning
    blob = base64.b64encode(inner + b'\x00' * 100).decode('ascii')
    with zipfile.ZipFile(books / 'damaged.xlsx', 'w') as zf:
        with zipfile.ZipFile(books / 'book.xlsx') as src:
            for item in src.infolist():
                zf.writestr(item, src.read(item.filename))
        zf.writestr('customXml/item1.xml',
                    f'<?xml version="1.0" encoding="utf-8"?><DataMashup>{blob}</DataMashup>')
    code, result = _answer(spelling, 'damaged.xlsx', ['--powerquery', 'Bad'], 'powerquery=Bad')
    assert code == 3, result
    assert result['queries'] == []
    assert [w['type'] for w in result['meta']['warnings'] if w['type'] != 'retired_spelling'] == [
        'part_unreadable', 'analysis_incomplete']  # plus the answer's own incomplete marker (BACK-2650); the query
    # string's own deprecation note (BACK-2626) is not a diagnostic of the read


@pytest.mark.parametrize('spelling', SPELLINGS)
def test_a_named_query_answers_with_that_query_only(books, spelling):
    flags, query = ['--powerquery', 'sales'], 'powerquery=sales'  # names match case-insensitively
    code, result = _answer(spelling, 'queries.xlsx', flags, query)
    assert code == 0, result
    assert [q['name'] for q in result['queries']] == ['Sales']
    argv = ['xlsx', 'queries.xlsx', *flags] if spelling == 'flags' else [f'xlsx://queries.xlsx?{query}']
    text = _run_reveal_direct(*argv)
    assert text.returncode == 0 and '// Sales' in text.stdout and 'Costs' not in text.stdout


@pytest.mark.parametrize('spelling', SPELLINGS)
@pytest.mark.parametrize('flags,query,mode', [
    (['--powerquery'], 'powerquery', 'list'), (['--powerquery', 'show'], 'powerquery=show', 'show'),
    (['--connections'], 'connections', 'list'), (['--connections', 'show'], 'connections=show', 'show'),
    (['--powerpivot'], 'powerpivot', 'schema'), (['--powerpivot', 'relationships'], 'powerpivot=relationships',
                                                 'relationships'),
], ids=lambda value: value if isinstance(value, str) else None)
def test_a_bare_view_takes_its_default_mode_by_name(books, spelling, flags, query, mode):
    code, result = _answer(spelling, 'queries.xlsx', flags, query)
    assert code == 0, result
    assert result['mode'] == mode


@pytest.mark.parametrize('spelling', SPELLINGS)
@pytest.mark.parametrize('flags,query,rows,cause', [
    (['--sheet', 'Data'], 'sheet=Data', 100, 'auto_cap'),
    (['--sheet', 'Data', '--limit', '5'], 'sheet=Data&limit=5', 5, 'limit'),
    (['--sheet', 'Data', '--formulas', 'on', '--limit', '5'], 'sheet=Data&formulas=true&limit=5', 5, 'limit'),
    # ?format=text is the shared --format on the subcommand, which the JSON request sets; formulas off is its default
    (['--sheet', 'Data', '--formulas', 'off', '--limit', '5'], 'sheet=Data&formulas=false&format=text&limit=5', 5,
     'limit'),
], ids=lambda value: value if isinstance(value, str) else None)
def test_valid_values_still_answer(books, spelling, flags, query, rows, cause):
    code, result = _answer(spelling, 'book.xlsx', flags, query)
    assert code == 0, result
    assert len(result['rows']) == rows
    assert [w['cause'] for w in result['meta']['warnings'] if w['type'] == 'truncated'] == [cause]


@pytest.mark.parametrize('spelling', SPELLINGS)
def test_limit_zero_is_every_row(books, spelling):
    """0 is uncapped (COMMAND_MODEL Caps, ruling Q1, BACK-2626): it meant the default 100 rows."""
    code, result = _answer(spelling, 'book.xlsx', ['--sheet', 'Data', '--limit', '0'], 'sheet=Data&limit=0')
    assert code == 0, result
    assert len(result['rows']) == 150
    assert not [w for w in result['meta']['warnings'] if w['type'] == 'truncated']


def test_csv_still_returns_every_row(books):
    response = _run_reveal_direct('xlsx', 'book.xlsx', '--sheet', 'Data', '--format', 'csv')
    assert response.returncode == 0
    assert len(response.stdout.strip().splitlines()) == 150


@pytest.mark.until_cut
def test_csv_in_the_query_string_still_returns_every_row(books):
    response = _run_reveal_direct('xlsx://book.xlsx?sheet=Data&format=csv')
    assert response.returncode == 0
    assert len(response.stdout.strip().splitlines()) == 150


@pytest.mark.parametrize('spelling', SPELLINGS)
@pytest.mark.parametrize('flags,query', [(['--names'], 'names'), (['--names', 'list'], 'names=list'),
                                         (['--match', 'revenue', '--limit', '3'], 'search=revenue&limit=3')],
                         ids=lambda value: value if isinstance(value, str) else None)
def test_flag_and_search_controls(books, spelling, flags, query):
    code, result = _answer(spelling, 'book.xlsx', flags, query)
    assert code == 0, result


def test_the_library_call_raises_before_any_work(books):
    from reveal.adapters.xlsx import XlsxAdapter
    from reveal.errors import RequestValidationError
    with pytest.raises(RequestValidationError, match='powerpivot'):
        XlsxAdapter('xlsx://book.xlsx?powerpivot=bogus')


def test_the_schema_comes_from_the_declarations(books):
    from reveal.adapters.xlsx import XlsxAdapter
    params = XlsxAdapter.get_schema()['query_params']
    assert params['powerpivot']['choices'] == ['tables', 'schema', 'measures', 'dax', 'relationships']
    assert params['connections']['choices'] == ['list', 'show']
    assert params['names']['choices'] == ['list']
    assert params['format']['choices'] == ['text', 'json', 'csv']
    assert params['limit']['minimum'] == 0
