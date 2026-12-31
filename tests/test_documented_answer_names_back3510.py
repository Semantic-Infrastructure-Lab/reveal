"""BACK-3510 notes #7 and #9 (Scott 2026-12-28): three names kept for 1.0 that no page told a reader about.

``columns`` beside a ``markdown`` listing, ``error`` on an ``xlsx`` sheet that could not be read, and the warning code
``input_skipped`` of a list that passed a line over. Each is on a live answer and in its guide and OUTPUT_CONTRACT.md, so a
rename that leaves the page behind fails here.
"""
import io
import json
import sys
from pathlib import Path

import pytest

from conftest import _run_reveal_direct
from test_xlsx_exit_contract_back2325 import books  # noqa: F401  (a fixture: corrupt.xlsx has one sheet that does not parse)

DOCS = Path(__file__).resolve().parent.parent / 'reveal' / 'docs'
GUIDES = {'columns': 'adapters/MARKDOWN_GUIDE.md', 'error': 'adapters/XLSX_ADAPTER_GUIDE.md', 'input_skipped': 'AGENT_HELP.md'}
# How each page names it: with where it is, so the word alone in another sentence (the option --columns) does not count.
SPELLED = {'columns': 'top-level `columns`', 'error': '`sheets[].error`', 'input_skipped': '`input_skipped`'}


def _json(*argv):
    return json.loads(_run_reveal_direct(*argv, '--format', 'json').stdout)


def test_columns_is_beside_the_listing_that_asked_for_it(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / 'a.md').write_text('---\ntitle: A\nauthor: me\n---\n# A\n', encoding='utf-8')
    listing = _json('markdown', '.', '--columns', 'author,date')
    assert listing['columns'] == ['author', 'date'], 'as asked, a field no page has included'
    assert 'author' in listing['results'][0] and 'date' not in listing['results'][0]
    assert 'columns' not in _json('markdown', '.')


def test_a_sheet_that_could_not_be_read_has_an_error_in_place_of_its_size(books):  # noqa: F811
    read, lost = _json('xlsx', 'corrupt.xlsx')['sheets']
    assert 'rows' in read and 'error' not in read
    assert lost['name'] == 'S2' and isinstance(lost['error'], str) and lost['error'] and 'rows' not in lost


@pytest.mark.parametrize('command', [(), ('check',)], ids=['list', 'check-list'])
def test_a_line_a_list_passed_over_is_an_input_skipped_warning(tmp_path, monkeypatch, command):
    monkeypatch.chdir(tmp_path)
    (tmp_path / 'a.py').write_text('x = 1\n', encoding='utf-8')
    (tmp_path / 'sub').mkdir()
    monkeypatch.setattr(sys, 'stdin', io.StringIO('a.py\ngone.py\nsub\n'))
    warnings = _json(*command, '--stdin')['meta']['warnings']
    assert [(entry['type'], entry['code']) for entry in warnings] == [('input_skipped', 'input_skipped')] * 2
    assert 'gone.py' in warnings[0]['message'] and 'sub' in warnings[1]['message']


@pytest.mark.parametrize('name', sorted(GUIDES))
@pytest.mark.parametrize('page', ['guide', 'contract'])
def test_the_name_is_on_its_pages(name, page):
    path = GUIDES[name] if page == 'guide' else 'development/OUTPUT_CONTRACT.md'
    assert SPELLED[name] in ' '.join((DOCS / path).read_text(encoding='utf-8').split())
