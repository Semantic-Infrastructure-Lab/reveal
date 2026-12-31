"""``--grep`` puts each hit under the definition that holds it, and one definition is one group (BACK-3202, BACK-3510, BACK-3201).

Headings, functions and classes were read by hand, so a hit in a Go struct or a TypeScript interface had no element, or the
function above it; and hits in ``A.run`` and ``B.run``, or under two ``### Fixed`` headings, were one group. The rule is asked
of every line of every file here, against the rows ``reveal FILE --format json`` lists.
"""
import json

import pytest

from conftest import _run_reveal_direct as run
from test_ast_kind_words_back3521 import SAMPLES, singular
from test_conformance_matrix import LANGUAGES, _sample_path

pytestmark = pytest.mark.cli

TWO_RUNS = '''import os

class A:
    def run(self):
        return needle(1)


class B:
    def run(self):
        return needle(2)


TOTAL = needle(3)

if __name__ == "__main__":
    needle(4)
'''
GO = '''package a

func first() int {
\treturn needle
}

type Config struct {
\tneedle string
}

type Reader interface {
\tneedle()
}

var x = needle
'''
TS = '''function first() { return needle }

interface Shape {
  needle: number
}

enum Color {
  needle,
}
'''
SECTIONS = '# T\n\n## 2.0\n\n### Fixed\n\nneedle\n\n## 1.0\n\n### Fixed\n\nneedle\n'


def write(tmp_path, name, text):
    path = tmp_path / name
    path.write_text(text, encoding='utf-8', newline='\n')
    return path


def grep(path, pattern='needle'):
    result = run(path.as_posix(), '--grep', pattern, '--format', 'json')
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def groups(document):
    return [(group['name'], group['kind'], group['lines']) for group in document['groups']]


def test_a_hit_is_under_the_inner_of_two_definitions_of_one_kind(tmp_path):
    """An outline lists the outer first, and functions before classes: no sample below has one kind inside itself."""
    text = 'def outer():\n    def inner():\n        return needle\n    return inner\n\n\nclass A:\n    class B:\n        x = needle\n'
    assert groups(grep(write(tmp_path, 'a.py', text))) == [('inner', 'function', [3]), ('B', 'class', [9])]


@pytest.mark.parametrize('name, text, expected', [
    ('a.py', TWO_RUNS, [('run', 'function', [5]), ('run', 'function', [10]), (None, None, [13, 16])]),
    ('a.md', SECTIONS, [('Fixed', 'section', [7]), ('Fixed', 'section', [13])]),
], ids=['python', 'markdown'])
def test_two_definitions_of_one_name_are_two_groups(tmp_path, name, text, expected):
    document = grep(write(tmp_path, name, text))
    assert groups(document) == expected
    assert document['elements_matched'] == 2


@pytest.mark.parametrize('name, text, expected', [
    ('a.go', GO, [('first', 'function', [4]), ('Config', 'struct', [8]), ('Reader', 'interface', [12]), (None, None, [15])]),
    ('a.ts', TS, [('first', 'function', [1]), ('Shape', 'interface', [4]), ('Color', 'enum', [8])]),
], ids=['go', 'typescript'])
def test_a_hit_in_any_kind_of_definition_is_under_it(tmp_path, name, text, expected):
    assert groups(grep(write(tmp_path, name, text))) == expected


def test_a_directory_search_groups_as_the_file_search_does(tmp_path):
    for name, text in (('a.py', TWO_RUNS), ('b.go', GO), ('c.md', SECTIONS)):
        write(tmp_path, name, text)
    found = {entry['path'].rpartition('/')[2]: groups(entry) for entry in grep(tmp_path)['files']}
    assert found == {name: groups(grep(tmp_path / name)) for name in ('a.py', 'b.go', 'c.md')}
    assert len(found['a.py']) == 3 and len(found['b.go']) == 4 and len(found['c.md']) == 2


def test_text_names_the_owner_and_the_kind(tmp_path):
    python = run(write(tmp_path, 'a.py', TWO_RUNS).as_posix(), '--grep', 'needle').stdout.splitlines()
    assert '4 hits in 2 elements' in python
    assert [line for line in python if line.startswith('  ') and line[2] != ' '] == ['  A.run()', '  B.run()', '  (top level)']
    go = run(write(tmp_path, 'a.go', GO).as_posix(), '--grep', 'needle').stdout.splitlines()
    assert '  Config (struct)' in go and '  Reader (interface)' in go and '  first()' in go


@pytest.mark.parametrize('name, text', [('a.py', TWO_RUNS), ('a.go', GO), ('a.md', SECTIONS)], ids=['python', 'go', 'markdown'])
def test_grep_rows_name_no_element(tmp_path, name, text):
    """The frozen ``--format grep`` rows: every hit once, in line order."""
    path = write(tmp_path, name, text)
    rows = run(path.as_posix(), '--grep', 'needle', '--format', 'grep').stdout.splitlines()
    assert rows == [f'{path.as_posix()}:{number}:{line.strip()}' for number, line in enumerate(text.splitlines(), 1) if 'needle' in line]


def test_grep_rows_are_in_line_order_when_a_group_has_another_inside_it(tmp_path):
    path = write(tmp_path, 'a.py', 'class K:\n    a = needle\n    def run(self):\n        needle\n    b = needle\n')
    rows = run(path.as_posix(), '--grep', 'needle', '--format', 'grep').stdout.splitlines()
    assert [row.removeprefix(path.as_posix() + ':').split(':')[0] for row in rows] == ['2', '4', '5']


@pytest.mark.parametrize('text, expected', [
    ('needle\n\n# T\n\nneedle\n', [(None, None, [1]), ('T', 'section', [5])]),
    ('# T\n\nneedle\n', [('T', 'section', [3])]),
], ids=['before the first heading', 'last section'])
def test_markdown_text_belongs_to_the_heading_above_it(tmp_path, text, expected):
    assert groups(grep(write(tmp_path, 'a.md', text))) == expected


def spans(path):
    """``(name, kind, first, last)`` of every row of the outline that says where it ends; a heading ends at the next one."""
    outline = json.loads(run(path.as_posix(), '--format', 'json').stdout)['structure']
    found = []
    for category, rows in outline.items():
        if not isinstance(rows, list) or category == 'imports':
            continue
        starts = [row.get('line') for row in rows if isinstance(row, dict)] + [10 ** 9]
        for index, row in enumerate(rows):
            first = row.get('line', row.get('line_start')) if isinstance(row, dict) else None
            last = starts[index + 1] - 1 if category == 'headings' else first and row.get('line_end')
            if first and last and row.get('name'):
                found.append((row['name'], 'section' if category == 'headings' else singular(category), first, last))
    return found


@pytest.mark.parametrize('name', [*LANGUAGES, *SAMPLES])
def test_every_line_is_under_the_innermost_row_that_holds_it(tmp_path, name):
    path = _sample_path(name) if name in LANGUAGES else write(tmp_path, name, SAMPLES[name])
    listed = spans(path)
    answered = groups(grep(path, '^'))
    assert sorted(line for _, _, lines in answered for line in lines) == list(
        range(1, len(path.read_text(encoding='utf-8').splitlines()) + 1))
    for element, kind, lines in answered:
        for line in lines:
            holding = [row for row in listed if row[2] <= line <= row[3]]
            innermost = [row for row in holding if row[3] - row[2] == min(r[3] - r[2] for r in holding)]
            assert (element, kind) in {row[:2] for row in innermost} or (element is None and not holding), (line, holding)
        assert element is None or any((element, kind) == row[:2] and row[2] <= lines[0] and lines[-1] <= row[3] for row in listed)
