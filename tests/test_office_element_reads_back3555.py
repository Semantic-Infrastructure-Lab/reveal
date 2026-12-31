"""BACK-3555: a row of an office outline is read as its own text or refused, never answered blank with exit 0.

``reveal a.docx Table`` found the outline's row by its name, then took the row's ``line``, a place in the document's XML,
for a text line of the zip: a blank body, exit 0, nothing in ``meta.warnings``. ``overview``, a picture and every ``@N``
read the same way, and ``meta.extractable`` advertised the table and left the document's headings out.
"""
import json
from pathlib import Path

import pytest

from conftest import _run_reveal_direct as run
from outline_samples import write_archive
from reveal import api
from reveal.errors import ElementNotFoundError
from test_ast_kind_words_back3521 import _odf
from test_outline_office_rows_back3543 import PARTS

# file -> each named row of its outline -> a line of its text, or None where the row has none to read
READS = {
    'a.docx': {'H': '# H', 'Table': None, 'overview': None, 'a.png': None},
    'a.odt': {'H': '# H', 'T': None, 'overview': None, 'a.png': None},
    'a.pptx': {'Hi': 'Hi', 'Slide 2': 'Slide 2', 'b.jpg': None},
    'a.odp': {'S': 'Slide 1', 'Two': 'Slide 2', 'a.png': None},
    'a.xlsx': {'Data': '1 | 1', 'Two (2)': 'Sheet: Two (2)'},
    'a.ods': {'T': 'Sheet: T'},
}
READABLE = [(name, row, text) for name, rows in READS.items() for row, text in rows.items() if text]
REFUSED = [(name, row) for name, rows in READS.items() for row, text in rows.items() if text is None]
ORDINALS = [(name, at) for name in READS for at in ('@1', '@2')]


@pytest.fixture(autouse=True)
def documents(tmp_path, monkeypatch):
    for name, parts in PARTS.items():
        write_archive(tmp_path / name, parts)
    monkeypatch.chdir(tmp_path)


def outline(name):
    return json.loads(run(name, '--format', 'json').stdout)


@pytest.mark.parametrize('name', READS)
def test_the_table_above_names_every_row(name):
    rows = [row['name'] for listed in outline(name)['structure'].values() if isinstance(listed, list) for row in listed]
    assert sorted(rows) == sorted(READS[name])


@pytest.mark.parametrize('name, row', [*REFUSED, *ORDINALS])
def test_a_row_with_no_text_is_a_miss(name, row):
    for form in ('json', 'text', 'grep'):
        answer = run(name, row, '--format', form)
        assert (answer.returncode, 'Traceback' in answer.stderr) == (2, False), (form, answer.stdout)
        assert 'UnicodeDecodeError' not in answer.stderr and 'found in' in answer.stderr, (form, answer.stderr)
    with pytest.raises(ElementNotFoundError):
        api.element(name, row)


@pytest.mark.parametrize('name, row, text', READABLE)
def test_sibling_a_row_with_text_reads_it(name, row, text):
    answer = run(name, row, '--format', 'json')
    assert answer.returncode == 0
    assert text in json.loads(answer.stdout)['content'].split('\n')
    assert text in api.element(name, row)['content'].split('\n')
    assert text in run(name, row).stdout


@pytest.mark.parametrize('name, headings', [('a.docx', ['H']), ('a.odt', ['H'])])
def test_what_the_outline_advertises_is_what_reads(name, headings):
    assert outline(name)['meta']['extractable'] == {
        'types': ['section'], 'elements': {'section': headings}, 'examples': [f'reveal {name} {headings[0]}']}


def test_sibling_a_toml_table_is_advertised_and_reads():
    Path('a.toml').write_text('[owner]\nname = "x"\n', encoding='utf-8')
    assert outline('a.toml')['meta']['extractable']['elements'] == {'section': ['owner']}
    assert json.loads(run('a.toml', 'owner', '--format', 'json').stdout)['content'].startswith('[owner]')


W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
LONG = 'A heading of many words ' * 5  # an outline prints the first 80 characters of a heading, then `...`


def _docx(*headings):
    body = ''.join(f'<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>{text}</w:t></w:r></w:p><w:p><w:r><w:t>under {n}</w:t></w:r></w:p>'
                   for n, text in enumerate(headings))
    return {'word/document.xml': f'<w:document {W}><w:body>{body}</w:body></w:document>'}


def _odt(*headings):
    body = ''.join(f'<text:h text:outline-level="1">{text}</text:h><text:p>under {n}</text:p>' for n, text in enumerate(headings))
    return _odf(f'<office:text>{body}</office:text>')


@pytest.mark.parametrize('name, parts', [('b.docx', _docx), ('b.odt', _odt)])
def test_every_heading_is_read_by_the_name_the_outline_gives_it(name, parts):
    write_archive(Path(name), parts('First', LONG, ''))
    listed = outline(name)['meta']['extractable']['elements']['section']
    assert listed == ['First', LONG[:80] + '...', '[Heading1]' if name == 'b.docx' else '[Heading 1]']
    answers = [run(name, heading, '--format', 'json') for heading in listed]
    assert [answer.returncode for answer in answers] == [0, 0, 0]
    assert [json.loads(answer.stdout)['content'].split('\n\n') for answer in answers] == [
        ['# First', 'under 0'], [f'# {LONG}', 'under 1'], ['# ', 'under 2']]
