"""The first commands a newcomer runs answer right, and every hint they print runs (pre-rc1 review, 2026-12-23)."""
import re
import shlex
import sqlite3

import pytest

from conftest import _run_reveal_direct
from reveal.adapters.sqlite.adapter import SQLiteAdapter
from reveal.cli.handlers.introspection import adapter_form
from reveal.adapters.base import list_public_schemes

SOURCES = {
    'fields.py': 'from dataclasses import dataclass\n\n\n@dataclass\nclass User:\n    name: str\n\n\ndef load(p):\n    return p\n',
    'later.py': 'class Empty:\n    x = 1\n\n\nclass Full:\n    def go(self):\n        return 1\n',
    't.sql': 'create table t(id int);\n',
    'a.ts': 'export class Store {\n  push(x: string): void { console.log(x); }\n}\n',
    'a.kt': 'class A { fun go() = 1 }\n',
    'a.php': '<?php\nclass A { function go() { return 1; } }\n',
    'a.rb': 'class A\n  def ready?\n    true\n  end\n\n  def go\n    1\n  end\nend\n',
    'A.java': 'public class A {\n    int go() { return 1; }\n}\n',
    'A.cs': 'class A {\n    int Go() { return 1; }\n}\n',
    'a.cpp': 'class A {\npublic:\n    bool operator==(const A& o) { return true; }\n    int go() { return 1; }\n};\n',
    'a.swift': 'class A {\n    func go() -> Int { return 1 }\n}\n',
    'a.scala': 'class A {\n  def go(): Int = 1\n}\n',
    'guide.md': '# Guide\n\ntext\n',
}


@pytest.mark.parametrize('name', sorted(SOURCES))
def test_every_next_step_an_outline_prints_runs(tmp_path, monkeypatch, name):
    (tmp_path / name).write_text(SOURCES[name], encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    outline = _run_reveal_direct(name, '--breadcrumbs', 'on')  # off by default when piped
    assert outline.returncode == 0, outline.stderr
    hints = re.findall(r'^(?:Next:)? +(reveal \S.*?)(?: +#.*)?$', outline.stdout, re.M)
    hints = [hint for hint in hints if '<' not in hint]
    for hint in hints:
        result = _run_reveal_direct(*shlex.split(hint)[1:])
        assert result.returncode == 0, f'{hint}: {result.stderr}'
    if name in ('later.py', 'a.ts', 'A.java'):  # the positive control: a class with a method does get its hint
        assert any('.go' in hint or 'Store.push' in hint for hint in hints), outline.stdout


MACRO = '''static int get(int x) {
    int value = 0;
    GET_NUMERIC_TYPE(value)
    if (value > 3) {
        return helper(value);
    } else if (value > 2) {
        return other(2);
    }
    return 0;
}
int after(void) { return 1; }
'''


@pytest.mark.parametrize('suffix', ['c', 'cpp'])
def test_an_if_after_a_macro_is_no_function_and_its_calls_are_kept(tmp_path, suffix):
    from reveal.registry import get_analyzer
    source = tmp_path / f'm.{suffix}'
    source.write_text(MACRO, encoding='utf-8')
    functions = {f['name']: f for f in get_analyzer(str(source))(str(source)).get_structure()['functions']}
    assert sorted(functions) == ['after', 'get']
    assert {'helper', 'other'} <= set(functions['get']['calls'])
    assert functions['get']['complexity'] == 3


def test_the_help_index_lists_no_scheme_that_is_refused():
    index = _run_reveal_direct('help://').stdout
    commands = [s for s in list_public_schemes() if adapter_form(s) == 'command']
    assert 'ast' in commands and '  🟢 env://' in index
    for scheme in commands:
        assert f'{scheme}://  ' not in index
        assert re.search(rf'^  \S+ reveal {scheme}  ', index, re.M), scheme


def test_two_files_and_one_import_can_rule_a_cycle_out(tmp_path):
    (tmp_path / 'a.py').write_text('import os\n', encoding='utf-8')
    (tmp_path / 'b.py').write_text('x = 1\n', encoding='utf-8')
    out = _run_reveal_direct('imports', str(tmp_path)).stdout
    assert '2 scanned, 1 with imports' in out
    assert 'only one file scanned' not in out and 'Cycles Found:  ✅ No' in out


@pytest.mark.parametrize('ddl, nullable', [
    ('create table t(k integer primary key)', False),
    ('create table t(k text primary key)', True),
    ('create table t(k int primary key)', True),
    ('create table t(k text not null primary key)', False),
    ('create table t(k text primary key) without rowid', False),
    ('create table t(k text, j text, primary key (k, j))', True),
])
def test_a_key_reads_not_null_only_where_sqlite_refuses_null(tmp_path, ddl, nullable):
    path = tmp_path / 'k.db'
    con = sqlite3.connect(path)
    con.execute(ddl)
    try:
        con.execute('insert into t(k) values (NULL)')
        # An INTEGER PRIMARY KEY accepts the statement and stores a number.
        accepted = con.execute('select count(*) from t where k is null').fetchone()[0] == 1
    except sqlite3.IntegrityError:
        accepted = False
    con.rollback()
    con.close()
    assert accepted is nullable  # the case itself, checked against SQLite
    column = SQLiteAdapter(f'sqlite://{path}').get_element('t')['columns'][0]
    assert column['nullable'] is nullable and column['primary_key'] is True
