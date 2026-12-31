"""An office outline's rows hold their facts apart, and each says ``line`` (BACK-3543 points 23 and 24, BACK-3499).

A ``.docx`` overview was named ``1 paragraphs, 1 words``, a picture ``a.png (PNG, 1.0 B)``, a slide ``[1] Hi, 1 shapes``; and the rows
of the three Microsoft formats said ``line_start`` where the OpenDocument ones said ``line``. The text views print the sentence still.
"""
import json
from pathlib import Path

import pytest

from conftest import _run_reveal_direct as run
from outline_samples import _ARCHIVES, _SLIDES, write_archive
from test_ast_kind_words_back3521 import _odf

SLIDE = f'<p:sld {_SLIDES}><p:cSld><p:spTree>{{}}</p:spTree></p:cSld></p:sld>'
SHAPE = '<p:sp><p:nvSpPr><p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr><p:txBody><a:p><a:r><a:t>Hi</a:t></a:r></a:p></p:txBody></p:sp>'
PARTS = {
    'a.docx': {**_ARCHIVES['.docx'], 'word/media/a.png': 'x' * 2048},
    'a.odt': _ARCHIVES['.odt'],
    'a.pptx': {**_ARCHIVES['.pptx'], 'ppt/slides/slide1.xml': SLIDE.format(SHAPE), 'ppt/slides/slide2.xml': SLIDE.format(''),
               'ppt/media/b.jpg': 'xyz'},
    'a.odp': {**_odf('<office:presentation><draw:page draw:name="S"><draw:frame/><draw:frame/></draw:page><draw:page draw:name="Two"/>'
                     '</office:presentation>'), 'Pictures/a.png': 'x'},
    'a.xlsx': _ARCHIVES['.xlsx'],
    'a.ods': _ARCHIVES['.ods'],
}
# file -> category -> (the rows, what text calls each)
ROWS = {
    'a.docx': {
        'overview': ([{'name': 'overview', 'paragraphs': 1, 'words': 1, 'line': 1}], ['1 paragraphs, 1 words']),
        'tables': ([{'name': 'Table', 'rows': 1, 'cols': 1, 'line': 2}], ['Table (1×1)']),
        'media': ([{'name': 'a.png', 'format': 'PNG', 'size': 2048, 'line': 1}], ['a.png (PNG, 2.0 KB)']),
    },
    'a.odt': {
        'overview': ([{'name': 'overview', 'paragraphs': 0, 'words': 1, 'line': 1}], ['0 paragraphs, 1 words']),
        'tables': ([{'name': 'T', 'rows': 1, 'cols': 1, 'line': 2}], ['T (1×1)']),
        'media': ([{'name': 'a.png', 'format': 'PNG', 'size': 1, 'line': 1}], ['a.png (PNG, 1.0 B)']),
    },
    'a.pptx': {
        'slides': ([{'name': 'Hi', 'number': 1, 'shapes': 1, 'line': 1}, {'name': 'Slide 2', 'number': 2, 'shapes': 0, 'line': 2}],
                   ['[1] Hi, 1 shapes', '[2] Slide 2']),
        'media': ([{'name': 'b.jpg', 'format': 'JPG', 'size': 3, 'line': 1}], ['b.jpg (JPG, 3.0 B)']),
    },
    'a.odp': {
        'slides': ([{'name': 'S', 'number': 1, 'shapes': 2, 'line': 1}, {'name': 'Two', 'number': 2, 'shapes': 0, 'line': 2}],
                   ['[1] S, 2 frames', '[2] Two']),
        'media': ([{'name': 'a.png', 'format': 'PNG', 'size': 1, 'line': 1}], ['a.png (PNG, 1.0 B)']),
    },
}


@pytest.fixture(autouse=True)
def documents(tmp_path, monkeypatch):
    for name, parts in PARTS.items():
        write_archive(tmp_path / name, parts)
    monkeypatch.chdir(tmp_path)


def outline(name):
    return json.loads(run(name, '--format', 'json').stdout)['structure']


@pytest.mark.parametrize('name, category', [(name, category) for name, rows in ROWS.items() for category in rows])
def test_a_row_has_its_plain_name_and_its_facts_beside_it(name, category):
    assert [{key: value for key, value in row.items() if key != 'file'} for row in outline(name)[category]] == ROWS[name][category][0]


@pytest.mark.parametrize('name', PARTS)
def test_every_row_says_line(name):
    rows = [row for listed in outline(name).values() if isinstance(listed, list) for row in listed]
    assert rows and all(isinstance(row.get('line'), int) and 'line_start' not in row for row in rows), rows


@pytest.mark.parametrize('name, view', [
    *((name, view) for name in ROWS for view in ([], ['--typed'], ['--format', 'grep'])),
    ('a.pptx', ['--outline']), ('a.odp', ['--outline']),  # a document's --outline is its headings
])
def test_every_text_view_still_prints_the_sentence(name, view):
    text = run(name, *view).stdout
    assert all(label in text for _, labels in ROWS[name].values() for label in labels), text


@pytest.mark.parametrize('name, title', [('a.pptx', 'Hi'), ('a.odp', 'Two')])
def test_the_name_of_a_slide_reads_it(name, title):
    assert title in [row['name'] for row in outline(name)['slides']]
    assert run(name, title).returncode == 0


def test_the_number_of_a_slide_is_its_place_in_a_deck_of_more_than_nine():
    """``slide10.xml`` was listed second, as text sorts, so ``number`` was 2 for the tenth slide."""
    slides = {f'ppt/slides/slide{number}.xml': SLIDE.format(SHAPE.replace('Hi', f'Title {number}')) for number in range(1, 13)}
    write_archive(Path('long.pptx'), {'ppt/presentation.xml': _ARCHIVES['.pptx']['ppt/presentation.xml'], **slides})
    assert [(row['number'], row['name']) for row in outline('long.pptx')['slides']] == [(number, f'Title {number}') for number in range(1, 13)]
    assert 'Slide 10\n' in run('long.pptx', 'Title 10').stdout.replace('\r\n', '\n')
