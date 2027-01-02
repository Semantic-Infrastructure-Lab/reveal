"""An import names the same module however it is spelled: comments, spacing, line breaks and quotes are not the name (BACK-3143)."""
from pathlib import Path

import pytest

from reveal import api
from reveal.analyzers.imports.base import get_extractor

# suffix, the declaration, what it names, what it is bound to
SPELLINGS = [
    ('.kt', 'import p.B // why', 'p.B', None),
    ('.kt', 'import p.B /* a */', 'p.B', None),
    ('.kt', 'import `p`.`B`', 'p.B', None),
    ('.kt', 'import p.B as Q // why', 'p.B', 'Q'),
    ('.kt', 'import p.*', 'p.*', None),
    ('.java', 'import /* x */ p.B;', 'p.B', None),
    ('.java', 'import p . B ;', 'p.B', None),
    ('.java', 'import p.\n    B;', 'p.B', None),
    ('.java', 'import static p . B . *;', 'p.B.*', None),
    ('.scala', 'import _root_.p.B', 'p.B', None),
    ('.scala', 'import p . B', 'p.B', None),
    ('.scala', 'import p.{B => Q}', 'p.B', 'Q'),
    ('.scala', 'import p.{B as Q}', 'p.B', 'Q'),
    ('.scala', 'import p.my_root_.B', 'p.my_root_.B', None),
    ('.py', 'import pkg . b', 'pkg.b', None),
    ('.py', 'import pkg.b  as  q', 'pkg.b', 'q'),
    ('.py', 'from  pkg . b  import  f', 'pkg.b', None),
    ('.php', '<?php\nrequire "b.php";', 'b.php', None),
    ('.php', '<?php\nrequire __DIR__ . "/b.php";', 'b.php', None),
    ('.lua', "local ok, b = pcall(require, 'b')", 'b', None),
]


def _read(tmp_path, suffix, source) -> list:
    path = Path(tmp_path) / f'm{suffix}'
    path.write_text(source + '\n', encoding='utf-8')
    return get_extractor(path).extract_imports(path)


@pytest.mark.parametrize('suffix,source,module,alias', SPELLINGS)
def test_a_spelling_names_its_module(tmp_path, suffix, source, module, alias):
    assert [(s.module_name, s.alias) for s in _read(tmp_path, suffix, source)] == [(module, alias)]


@pytest.mark.parametrize('suffix,source', [
    ('.lua', "local ok, b = pcall(load, 'b')"),
    ('.php', '<?php\nrequire $x;'),
])
def test_what_names_no_module_is_not_guessed(tmp_path, suffix, source):
    assert _read(tmp_path, suffix, source) == []


def test_a_partly_computed_path_is_listed_but_not_guessed(tmp_path):
    """It was dropped without a word (BACK-3198)."""
    [statement] = _read(tmp_path, '.php', '<?php\nrequire __DIR__ . "/$x.php";')
    assert (statement.module_name, statement.computed) == ('__DIR__ . "/$x.php"', True)


def test_two_modules_over_a_continued_line(tmp_path):
    assert [s.module_name for s in _read(tmp_path, '.py', 'import a.b, \\\n    c')] == ['a.b', 'c']


def test_the_declaration_is_cited_as_written(tmp_path):
    assert [s.source_line for s in _read(tmp_path, '.kt', 'import p.B // why')] == ['import p.B // why']


def test_a_commented_kotlin_import_is_an_importer(tmp_path):
    (tmp_path / 'p').mkdir()
    (tmp_path / 'p' / 'B.kt').write_text('package p\nclass B\n', encoding='utf-8')
    (tmp_path / 'A.kt').write_text('package q\nimport p.B // why\nclass A(val b: B)\n', encoding='utf-8')
    answer = api.query('imports', str(tmp_path), importers=str(tmp_path / 'p' / 'B.kt'))
    assert [Path(row['file']).name for row in answer['importers']] == ['A.kt']
