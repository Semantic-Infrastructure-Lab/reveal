"""BACK-3099: a Scala range ends with its own code, not the next doc comment or the class brace.

The grammar ends an indented body where the next token starts.
"""
import pytest

from reveal import api

SOURCE = """object A {
  def one(x: Int): Int =
    x + 1

  /** Doc of two. */
  def two(y: Int): Int = {
    y
  }

  def three(z: Int) =
    z match {
      case 0 => 1
    } // about three

  def four(z: Int) =
    z + 4
    // still about four

  // about last
  def last(z: Int) =
    z + 5
}

class B:
  def five =
    5

/** Doc of C. */
class C
"""

EXPECTED = {'one': (2, 3), 'two': (6, 8), 'three': (10, 13), 'four': (15, 17), 'last': (20, 21),
            'five': (25, 26)}


@pytest.fixture
def path(tmp_path):
    source = tmp_path / 'a.scala'
    source.write_text(SOURCE, encoding='utf-8')
    return source


def test_outline_ranges(path):
    functions = api.analyze(str(path))['structure']['functions']
    assert {f['name']: (f['line'], f['line_end']) for f in functions} == EXPECTED


@pytest.mark.parametrize('name', sorted(EXPECTED))
def test_element_reads_end_where_the_code_does(path, name):
    result = api.element(str(path), name)
    assert result['line_end'] == EXPECTED[name][1]


def test_the_enclosing_braces_stay_with_the_object(path):
    structure = api.analyze(str(path))['structure']
    spans = {c['name']: (c['line'], c['line_end']) for c in structure['classes'] + structure['objects']}
    assert spans['A'] == (1, 22)
    assert spans['B'] == (24, 26)
