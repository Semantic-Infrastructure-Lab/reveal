"""Each row of ``--typed`` and of ``ast`` is an element: it has a name or a line (BACK-3539). The namespaces an .xml document uses
are a table of its outline, and so are the sample rows of a .csv; as rows of those two they had no name and stood at line 0."""

import json

import pytest

from conftest import _run_reveal_in
from outline_samples import EXTENSIONS, sample_name, write_samples

DOCUMENT = '<?xml version="1.0"?>\n<r xmlns="http://a/" xmlns:b="http://b/">\n  <b:x>1</b:x>\n  <y/>\n</r>\n'


def _answer(root, *request):
    result = _run_reveal_in(root, *request, '--format', 'json')
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


@pytest.fixture
def xml(tmp_path):
    (tmp_path / 'a.xml').write_text(DOCUMENT, encoding='utf-8')
    return tmp_path


def test_the_typed_tree_of_an_xml_document_holds_its_tags_alone(xml):
    answer = _answer(xml, 'a.xml', '--typed')
    assert [(row['name'], row['line'], row['category']) for row in answer['tree']] == [('x', 3, 'child'), ('y', 4, 'child')]
    assert (answer['stats']['total'], 'namespace' in answer['stats']) == (2, False)


def test_ast_of_an_xml_document_lists_its_tags_alone(xml):
    answer = _answer(xml, 'ast', 'a.xml')
    assert [(row['name'], row['line']) for row in answer['results']] == [('x', 3), ('y', 4)]
    assert answer['total_results'] == 2


def test_a_csv_is_its_columns(tmp_path):
    (tmp_path / 'a.csv').write_text('id,v\n1,x\n2,y\n', encoding='utf-8')
    assert [row['name'] for row in _answer(tmp_path, 'a.csv', '--typed')['tree']] == ['id', 'v']
    assert [row['name'] for row in _answer(tmp_path, 'ast', 'a.csv')['results']] == ['id', 'v']
    assert len(_answer(tmp_path, 'a.csv')['structure']['sample_rows']) == 2, 'the outline keeps them'


@pytest.mark.parametrize('name, text, lines', [
    ('a.csv', 'id,v\n1,x\n', (1, 1)), ('a.tsv', 'id\tv\n1\tx\n', (1, 1)), ('b.csv', '"id\nno",v\n1,x\n', (1, 2)),
], ids=['csv', 'tsv', 'a header over two lines'])
def test_a_column_is_at_the_header(tmp_path, name, text, lines):
    """It was at line 0, which no file has, where ``--format grep`` of the outline said 1."""
    (tmp_path / name).write_text(text, encoding='utf-8', newline='\n')
    assert [(row['line'], row['line_end']) for row in _answer(tmp_path, name, '--typed')['tree']] == [lines] * 2
    first, last = lines
    assert [(row['line'], row['line_count']) for row in _answer(tmp_path, 'ast', name)['results']] == [(first, last - first + 1)] * 2


def test_the_outline_keeps_its_namespaces(xml):
    """The control."""
    structure = _answer(xml, 'a.xml')['structure']
    assert {row['uri'] for row in structure['namespaces']} == {'http://a/', 'http://b/'}
    assert structure['statistics']['namespace_count'] == 2


def _rows(tree):
    for row in tree:
        yield row
        yield from _rows(row.get('children') or [])


def test_no_format_has_a_row_with_neither_a_name_nor_a_line(tmp_path):
    """The rule, over a sample of every format reveal reads."""
    write_samples(tmp_path)
    nameless, seen = {}, 0
    for ext in EXTENSIONS:
        name = sample_name(ext)
        rows = [*_rows(_answer(tmp_path, name, '--typed')['tree']), *_answer(tmp_path, 'ast', name)['results']]
        seen += len(rows)
        if any(not row['name'] and not row['line'] for row in rows):
            nameless[ext] = [row['category'] for row in rows if not row['name'] and not row['line']]
    assert nameless == {} and seen > 100, seen
