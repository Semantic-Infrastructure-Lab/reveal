"""An XML element is a row of ``--typed`` and ``ast`` under its tag, at its own lines, however deep (BACK-3539).

The rows had an empty name and line 0, and an element nested below the root's children was not listed at all. The expected
rows are written out here, by hand from the text, so the two answers cannot be wrong together.
"""
import json

import pytest

from conftest import _run_reveal_in
from reveal import api

pytestmark = pytest.mark.cli

POM = '''<?xml version="1.0"?>
<project xmlns="http://maven.apache.org/POM/4.0.0">
  <groupId>com.x</groupId>
  <!-- <hidden/> -->
  <dependencies>
    <dependency>
      <artifactId>junit</artifactId>
      <exclusions>
        <exclusion/>
      </exclusions>
    </dependency>
    <dependency><artifactId>guava</artifactId></dependency>
  </dependencies>
  <xs:build xmlns:xs="urn:x"
            id="7"/>
</project>
'''
# (path, first line, last line) of every element below the root, in document order.
ELEMENTS = [
    ('groupId', 3, 3),
    ('dependencies', 5, 13),
    ('dependencies.dependency', 6, 11),
    ('dependencies.dependency.artifactId', 7, 7),
    ('dependencies.dependency.exclusions', 8, 10),
    ('dependencies.dependency.exclusions.exclusion', 9, 9),
    ('dependencies.dependency', 12, 12),
    ('dependencies.dependency.artifactId', 12, 12),
    ('build', 14, 15),
]


@pytest.fixture
def folder(tmp_path):
    (tmp_path / 'pom.xml').write_text(POM, encoding='utf-8')
    (tmp_path / 'one-line.xml').write_text('<r><a><b/><b><c/></b></a><a/></r>\n', encoding='utf-8')
    (tmp_path / 'many.xml').write_text(
        '<r>\n' + ''.join(f'  <c{n}>\n    <d{n}/>\n  </c{n}>\n' for n in range(15)) + '</r>\n', encoding='utf-8')
    return tmp_path


def _answer(folder, *argv):
    run = _run_reveal_in(folder, *argv, '--format', 'json')
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


def _walk(rows, depth=0):
    for row in rows:
        assert row['depth'] == depth
        yield row
        yield from _walk(row.get('children', []), depth + 1)


def _elements(answer):
    return [row for row in _walk(answer['tree']) if row['category'] == 'child']


def test_typed_nests_every_element_at_its_lines(folder):
    answer = _answer(folder, 'pom.xml', '--typed')
    rows = _elements(answer)
    assert [(row['path'], row['line'], row['line_end']) for row in rows] == ELEMENTS
    assert [row['name'] for row in rows] == [path.rpartition('.')[2] for path, _, _ in ELEMENTS]
    assert answer['stats']['child'] == len(ELEMENTS)
    assert answer['stats']['max_depth'] == 3


def test_typed_text_shows_them(folder):
    shown = _run_reveal_in(folder, 'pom.xml', '--typed').stdout.split('\n')
    start = next(n for n, line in enumerate(shown) if line.startswith('groupId'))
    assert shown[start:start + 5] == [
        'groupId (child) [3]', 'dependencies (child) [5-13]', '  dependency (child) [6-11]',
        '    artifactId (child) [7]', '    exclusions (child) [8-10]']


def test_ast_lists_every_element_at_its_lines(folder):
    rows = [row for row in _answer(folder, 'ast', 'pom.xml')['results'] if row['category'] == 'children']
    assert [(row['name'], row['line'], row['line_count']) for row in rows] == [
        (path.rpartition('.')[2], first, last - first + 1) for path, first, last in ELEMENTS]


def test_ast_finds_a_nested_element_by_name(folder):
    """A name query first asks which files hold the name; that pass must see the nested tags too."""
    rows = _answer(folder, 'ast', 'pom.xml', '--where', 'name=artifactId')['results']
    assert [(row['name'], row['line']) for row in rows] == [('artifactId', 7), ('artifactId', 12)]


def test_elements_on_one_line_keep_their_own_parent(folder):
    """Every element here spans line 1, so lines cannot say what holds what."""
    rows = _elements(_answer(folder, 'one-line.xml', '--typed'))
    assert [row['path'] for row in rows] == ['a', 'a.b', 'a.b', 'a.b.c', 'a']


@pytest.mark.parametrize('cut, kept', [((), range(10)), (('--head', '2'), range(2)), (('--tail', '1'), range(14, 15))],
                         ids=['default', 'head', 'tail'])
def test_a_cut_counts_the_elements_under_the_root_and_keeps_what_they_hold(folder, cut, kept):
    answer = _answer(folder, 'many.xml', '--typed', *cut)
    assert [(row['name'], row['line']) for row in _elements(answer)] == [
        row for n in kept for row in ((f'c{n}', 2 + 3 * n), (f'd{n}', 3 + 3 * n))]
    shown = _run_reveal_in(folder, 'many.xml', '--typed', *cut).stdout
    assert f'Truncated children: showing {len(kept)} of 15' in shown


def test_the_python_api_gives_the_same_rows(folder):
    answer = api.analyze(str(folder / 'pom.xml'), typed=True)
    assert [(row['path'], row['line'], row['line_end']) for row in _elements(answer)] == ELEMENTS


@pytest.mark.parametrize('depth', [100, 300])
def test_a_deep_document_the_outline_reads_is_listed_too(folder, depth):
    (folder / 'deep.xml').write_text(f"<r>{'<a>' * depth}{'</a>' * depth}</r>\n", encoding='utf-8')
    outline = _run_reveal_in(folder, 'deep.xml')
    assert outline.returncode == 0, outline.stderr
    typed = _run_reveal_in(folder, 'deep.xml', '--typed')
    assert (typed.returncode, typed.stdout.count('a (child) [1]')) == (0, depth), typed.stderr
    assert _answer(folder, 'deep.xml', '--typed')['stats']['max_depth'] == depth - 1


def test_control_the_outline_shows_two_levels_and_its_text_is_as_it_was(folder):
    row = _answer(folder, 'pom.xml')['structure']['children'][1]
    assert row == {
        'name': 'dependencies', 'line': 5, 'line_end': 13,
        'tag': 'dependencies', 'namespace': 'http://maven.apache.org/POM/4.0.0', 'child_count': 2, 'file': 'pom.xml',
        'children': [{'name': 'dependency', 'line': first, 'line_end': last, 'tag': 'dependency', 'namespace': 'http://maven.apache.org/POM/4.0.0'}
                     for first, last in ((6, 11), (12, 12))]}
    assert '  <dependencies> (2 children)' in _run_reveal_in(folder, 'pom.xml').stdout


def test_control_grep_rows_do_not_name_an_element(folder):
    """``--format grep`` lines freeze at 1.0; only the typed rows were ruled."""
    run = _run_reveal_in(folder, 'pom.xml', '--grep', 'junit', '--format', 'grep')
    assert run.stdout == 'pom.xml:7:<artifactId>junit</artifactId>\n'


def test_control_a_python_outline_is_unchanged(folder):
    (folder / 'a.py').write_text('class K:\n    def m(self):\n        return 1\n', encoding='utf-8')
    tree = _answer(folder, 'a.py', '--typed')['tree']
    assert [(row['path'], row['line'], row['depth']) for row in _walk(tree)] == [('K', 1, 0), ('K.m', 2, 1)]
