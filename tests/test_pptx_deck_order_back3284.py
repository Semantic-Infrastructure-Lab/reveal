"""BACK-3284: a slide's ``number`` and place in the list are its place in the deck, which ``presentation.xml`` keeps in
``sldIdLst``. PowerPoint does not rename a part when a slide is moved, so ``slide3.xml`` can be the first slide; the outline
numbered slides by their part's name.
"""
import json
from pathlib import Path

import pytest

from conftest import _run_reveal_direct as run
from outline_samples import _SLIDES, write_archive
from reveal.registry import get_analyzer
from test_ast_kind_words_back3521 import _odf

R = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
RELS = 'ppt/_rels/presentation.xml.rels'


def slide(title):
    return (f'<p:sld {_SLIDES}><p:cSld><p:spTree><p:sp><p:nvSpPr><p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr><p:txBody><a:p><a:r>'
            f'<a:t>{title}</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:sld>')


def deck(order, parts, target='slides/slide{}.xml', related=None):
    """A .pptx whose parts are ``slideN.xml`` titled ``FileN``, shown in *order*."""
    ids = ''.join(f'<p:sldId id="{256 + n}" r:id="rId{n}"/>' for n in order)
    links = ''.join(f'<Relationship Id="rId{n}" Type="{R}/slide" Target="{target.format(n)}"/>'
                    for n in (parts if related is None else related))
    return {
        'ppt/presentation.xml': f'<p:presentation {_SLIDES} xmlns:r="{R}"><p:sldIdLst>{ids}</p:sldIdLst></p:presentation>',
        RELS: f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{links}</Relationships>',
        **{f'ppt/slides/slide{n}.xml': slide(f'File{n}') for n in parts},
    }


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)


def slides(name):
    return [(row['number'], row['name'], row['line']) for row in json.loads(run(name, '--format', 'json').stdout)['structure']['slides']]


@pytest.mark.parametrize('target', ['slides/slide{}.xml', '/ppt/slides/slide{}.xml', './slides/slide{}.xml'])
def test_the_slides_are_listed_and_numbered_as_the_deck_shows_them(target):
    write_archive(Path('a.pptx'), deck([3, 1, 12], [1, 3, 12], target))
    assert slides('a.pptx') == [(1, 'File3', 1), (2, 'File1', 2), (3, 'File12', 3)]


def test_a_slide_read_by_its_title_or_number_is_headed_with_its_place():
    write_archive(Path('a.pptx'), deck([3, 1, 12], [1, 3, 12]))
    lines = run('a.pptx', 'File12', '--format', 'json').stdout
    assert json.loads(lines)['content'].split('\n')[0] == 'Slide 3'
    third = get_analyzer('a.pptx')('a.pptx').extract_element('slide', '3')
    assert third['source'].split('\n') == ['Slide 3', '=' * 40, '', 'File12']


def test_a_slide_part_the_deck_does_not_show_is_no_slide():
    """What deleting a slide from ``sldIdLst`` alone leaves behind."""
    write_archive(Path('a.pptx'), deck([2, 3], [1, 2, 3]))
    assert slides('a.pptx') == [(1, 'File2', 1), (2, 'File3', 2)]
    assert run('a.pptx', 'File1').returncode == 2


UNRESOLVED = pytest.mark.parametrize('parts', [
    {name: part for name, part in deck([2, 1], [1, 2]).items() if name != RELS},
    {**deck([2, 1], [1, 2]), RELS: '<broken'},
    deck([2, 1], [1, 2], related=[1]),
    deck([], [1, 2]),
], ids=['no relationships', 'broken relationships', 'an id with no relationship', 'an empty list'])


@UNRESOLVED
def test_sibling_a_deck_whose_order_cannot_be_read_keeps_every_part_in_name_order(parts):
    write_archive(Path('a.pptx'), parts)
    assert slides('a.pptx') == [(1, 'File1', 1), (2, 'File2', 2)]


@UNRESOLVED
def test_a_deck_whose_order_cannot_be_read_says_the_order_is_a_guess(parts):
    write_archive(Path('a.pptx'), parts)
    answer = run('a.pptx', '--format', 'json')
    meta = json.loads(answer.stdout)['meta']
    [warning] = meta['warnings']
    assert warning['type'] == warning['code'] == 'slide_order_unresolved'
    assert 'part-name order' in warning['message']
    assert answer.returncode == 0 and meta['errors'] == [] and meta.get('confidence') != 1.0
    text = run('a.pptx')
    assert text.returncode == 0 and (text.stdout + text.stderr).count(warning['message']) == 1
    rows = run('a.pptx', '--format', 'grep')
    assert rows.stdout.splitlines() == ['a.pptx:1:[1] File1, 1 shapes', 'a.pptx:2:[2] File2, 1 shapes'] and warning['message'] in rows.stderr


@UNRESOLVED
def test_the_typed_text_says_it_too(parts):
    write_archive(Path('a.pptx'), parts)
    [warning] = json.loads(run('a.pptx', '--format', 'json').stdout)['meta']['warnings']
    assert run('a.pptx', '--typed').stdout.count(warning['message']) == 1


@UNRESOLVED
def test_ast_says_it_too(parts):
    write_archive(Path('a.pptx'), parts)
    [warning] = json.loads(run('a.pptx', '--format', 'json').stdout)['meta']['warnings']
    answer = run('ast', 'a.pptx', '--format', 'json')
    said = [entry for entry in json.loads(answer.stdout)['meta']['warnings'] if entry['type'] == 'slide_order_unresolved']
    assert (answer.returncode, said) == (0, [warning])
    assert run('ast', 'a.pptx').stdout.count(warning['message']) == 1


@pytest.mark.parametrize('parts', [deck([2, 1], [1, 2]), deck([], [])], ids=['a deck in order', 'a deck with no slide'])
def test_a_deck_whose_order_is_known_has_no_warning(parts):
    """The control."""
    write_archive(Path('a.pptx'), parts)
    assert json.loads(run('a.pptx', '--format', 'json').stdout)['meta']['warnings'] == []
    for request in (('a.pptx', '--typed'), ('ast', 'a.pptx')):
        assert 'slide order' not in run(*request).stdout


def test_sibling_an_odp_lists_its_pages_in_document_order():
    pages = ''.join(f'<draw:page draw:name="{name}"/>' for name in ('page3', 'page1', 'page12'))
    write_archive(Path('a.odp'), _odf(f'<office:presentation>{pages}</office:presentation>'))
    assert slides('a.odp') == [(1, 'page3', 1), (2, 'page1', 2), (3, 'page12', 3)]
