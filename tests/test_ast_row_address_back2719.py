"""An ast row for a member carries the address ``reveal FILE Owner.name`` reads (BACK-2719).

``reveal ast log.py`` printed a method as ``:  145  format [31 lines]`` and its JSON row as ``name: format`` with the
class only in ``owner``, so a CLI reader could not name ``ColorFormatter.format`` without opening the file. A member's
row now carries ``qualified_name`` (``Owner.name``, the outline's label, built from the analyzer's own ``owner``) and
the text, grep and call-graph rows print it. Each language whose outline nests members is proven here: every
qualified name a row prints reads back, through the element read, as that row's definition and nothing else.
"""
import json

import pytest

from conftest import _run_reveal_direct
from reveal import api

pytestmark = pytest.mark.component

# language -> (file name, source, the qualified names its member rows must print)
SAMPLES = {
    'python': ('n.py', 'class Outer:\n    def method(self):\n        return 1\n\n    class Inner:\n'
               '        def deep(self):\n            return 2\n',
               {'Outer.method', 'Outer.Inner', 'Outer.Inner.deep'}),
    'go': ('n.go', 'package main\n\ntype Heap struct{}\n\nfunc (h *Heap) Pop() int {\n\treturn 1\n}\n', {'Heap.Pop'}),
    'rust': ('n.rs', 'struct Foo;\n\ntrait Speak {\n    fn speak(&self) -> u32;\n}\n\nimpl Foo {\n'
             '    fn bar(&self) -> u32 {\n        1\n    }\n}\n\nimpl Speak for Foo {\n'
             '    fn speak(&self) -> u32 {\n        2\n    }\n}\n',
             {'Foo.bar', 'Foo.speak'}),
    'java': ('n.java', 'class Outer {\n    void method() {\n    }\n\n    static class Inner {\n'
             '        void deep() {\n        }\n    }\n}\n',
             {'Outer.method', 'Outer.Inner', 'Outer.Inner.deep'}),
    'kotlin': ('n.kt', 'class Outer {\n    fun method(): Int {\n        return 1\n    }\n\n    class Inner {\n'
               '        fun deep(): Int {\n            return 2\n        }\n    }\n\n    companion object {\n'
               '        fun make(): Outer {\n            return Outer()\n        }\n    }\n}\n',
               {'Outer.method', 'Outer.Inner', 'Outer.Inner.deep', 'Outer.make'}),
    'swift': ('n.swift', 'class Outer {\n    func method() -> Int {\n        return 1\n    }\n\n    class Inner {\n'
              '        func deep() -> Int {\n            return 2\n        }\n    }\n}\n\nextension Outer {\n'
              '    func ext() -> Int {\n        return 3\n    }\n}\n',
              {'Outer.method', 'Outer.Inner', 'Outer.Inner.deep', 'Outer.ext'}),
    'csharp': ('n.cs', 'namespace Shop\n{\n    class Outer\n    {\n        void Method()\n        {\n        }\n\n'
               '        class Inner\n        {\n            void Deep()\n            {\n            }\n        }\n    }\n}\n',
               {'Shop.Outer', 'Shop.Outer.Method', 'Shop.Outer.Inner', 'Shop.Outer.Inner.Deep'}),
    'cpp': ('n.cpp', 'namespace ns {\nclass A {\npublic:\n    int f();\n    int g() {\n        return 2;\n    }\n};\n}\n\n'
            'int ns::A::f() {\n    return 1;\n}\n',
            {'ns.A', 'ns.A.g'}),
    'typescript': ('n.ts', 'class Outer {\n    method(): number {\n        return 1;\n    }\n}\n\nnamespace Space {\n'
                   '    export class Inner {\n        deep(): number {\n            return 2;\n        }\n    }\n}\n',
                   {'Outer.method', 'Space.Inner', 'Space.Inner.deep'}),
    'tsx': ('n.tsx', 'class View {\n    render(): number {\n        return 1;\n    }\n}\n', {'View.render'}),
    'javascript': ('n.js', 'class Outer {\n    method() {\n        return 1;\n    }\n\n    static make() {\n'
                   '        return new Outer();\n    }\n}\n',
                   {'Outer.method', 'Outer.make'}),
    'php': ('n.php', '<?php\nnamespace App;\n\nclass Outer\n{\n    public function method()\n    {\n        return 1;\n'
            '    }\n}\n',
            {'Outer.method'}),
    'ruby': ('n.rb', 'module Shop\n  class Outer\n    def method\n      1\n    end\n\n    def self.make\n      new\n'
             '    end\n  end\nend\n',
             {'Shop.Outer', 'Shop.Outer.method', 'Shop.Outer.make'}),
    'scala': ('n.scala', 'object Shop {\n  class Outer {\n    def method(): Int = {\n      1\n    }\n  }\n}\n',
              {'Shop.Outer', 'Shop.Outer.method'}),
    'dart': ('n.dart', 'class Outer {\n  int method() {\n    return 1;\n  }\n}\n', {'Outer.method'}),
    'gdscript': ('n.gd', 'extends Node\n\nclass Inner:\n\tfunc deep():\n\t\treturn 2\n', {'Inner.deep'}),
    'lua': ('n.lua', 'local M = {}\n\nfunction M.f()\n  return 1\nend\n\nfunction M:g()\n  return 2\nend\n\nreturn M\n',
            {'M.f', 'M.g'}),
}


def _write(tmp_path, monkeypatch, name, source):
    (tmp_path / name).write_text(source, encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return name


def _rows(name):
    return [row for row in api.query('ast', name, limit=0)['results'] if row.get('category') != 'imports']


@pytest.mark.parametrize('lang', sorted(SAMPLES))
def test_every_member_row_names_the_address_that_reads_it(tmp_path, monkeypatch, lang):
    name, source, expected = SAMPLES[lang]
    _write(tmp_path, monkeypatch, name, source)
    members = [row for row in _rows(name) if row.get('owner')]
    assert {row.get('qualified_name') for row in members} == expected
    for row in members:
        assert row['qualified_name'] == f"{row['owner']}.{row['name']}"
        read = api.element(name, row['qualified_name'])
        assert row['line'] in (read['line_start'], read['decl_line']), (row, read['line_start'], read['decl_line'])
        assert not read.get('candidates'), (row['qualified_name'], read['candidates'])


def test_the_text_and_grep_rows_print_it(tmp_path, monkeypatch):
    name, source, _ = SAMPLES['python']
    _write(tmp_path, monkeypatch, name, source)
    text = _run_reveal_direct('ast', name)
    assert text.returncode == 0, text.stderr
    assert ':   6  Outer.Inner.deep [2 lines, complexity: 1]' in text.stdout
    assert ':   5  Outer.Inner [3 lines]' in text.stdout
    assert ':   1  Outer [7 lines]' in text.stdout  # a top-level class keeps its name
    grep = _run_reveal_direct('ast', name, '--format', 'grep')
    assert 'n.py:6:Outer.Inner.deep' in grep.stdout.splitlines()


def test_control_a_free_function_and_an_unnested_language_are_unchanged(tmp_path, monkeypatch):
    _write(tmp_path, monkeypatch, 'free.py', 'def free():\n    return 1\n')
    [row] = _rows('free.py')
    assert 'qualified_name' not in row and 'owner' not in row
    assert ':   1  free [2 lines, complexity: 1]' in _run_reveal_direct('ast', 'free.py').stdout
    _write(tmp_path, monkeypatch, 'n.c', 'struct S { int x; };\n\nint f(void) {\n    return 1;\n}\n')
    assert all('qualified_name' not in row for row in _rows('n.c'))


def test_the_element_view_echoes_the_rows_spelling(tmp_path, monkeypatch):
    name, source, _ = SAMPLES['python']
    _write(tmp_path, monkeypatch, name, source)
    [row] = [row for row in _rows(name) if row['name'] == 'deep']
    assert api.element(name, row['qualified_name'], view='flow')['meta']['element'] == row['qualified_name']


def test_a_free_function_shadowed_by_a_method_reads_back_as_itself(tmp_path, monkeypatch):
    _write(tmp_path, monkeypatch, 'm.py', 'class Formatter:\n    def format(self, record):\n        return record\n\n\n'
                                          'def format(record):\n    return record\n')
    [row] = [row for row in _rows('m.py') if row['name'] == 'format' and not row.get('owner')]
    assert 'qualified_name' not in row  # its name is shared: the line is what addresses it (BACK-3510)
    read = api.element('m.py', f":{row['line']}")
    assert read['line_start'] == row['line'] and not read.get('candidates')


def test_calls_rows_spell_a_method_as_the_ast_row_does(tmp_path, monkeypatch):
    name, source, _ = SAMPLES['python']
    _write(tmp_path, monkeypatch, name, source)
    # calls --callers also carries caller_qualified_name in JSON and prints Owner.method in text (BACK-2912)
    _write(tmp_path, monkeypatch, 'caller_sample.py',
           'def target():\n    return 1\n\nclass Service:\n    def run(self):\n        return target()\n')
    callers_json = _run_reveal_direct('calls', '.', '--callers', 'target', '--format', 'json')
    assert callers_json.returncode == 0, callers_json.stderr
    recs = [r for lvl in json.loads(callers_json.stdout)['levels'] for r in lvl['callers']]
    assert any(r.get('caller_qualified_name') == 'Service.run' for r in recs)
    callers_text = _run_reveal_direct('calls', '.', '--callers', 'target')
    assert callers_text.returncode == 0, callers_text.stderr
    assert 'Service.run' in callers_text.stdout


# BACK-3072: shapes whose printed label the element read rejected, or answered with a different definition.
ROUND_TRIP = {
    'csharp-block-namespace': ('a.cs', 'namespace Acme.App\n{\n    public class Season\n    {\n'
                                       '        public void Run() { }\n    }\n}\n', 'Acme.App.Season'),
    'kotlin-nested-object': ('d.kt', 'sealed interface Ev {\n    data object Toggle : Ev\n}\n', 'Ev.Toggle'),
    'js-dollar-member': ('e.js', 'var Edit = function() {};\nEdit.prototype.$set = function() { return 1; };\n'
                                 'class S {\n  $go() { return 2; }\n}\n', 'S.$go'),
    'dart-named-constructor': ('b.dart', 'class Data {\n  Data.fromJson(Map j) {}\n}\n', 'Data.fromJson'),
    'cpp-scoped-namespace': ('c.cpp', 'namespace a::b {\nstruct impl {\n  void go() {}\n};\n}\n', 'a::b.impl.go'),
    'ts-assigned-class-expression': ('r.ts', '(global as any).ResizeObserver = class {\n  observe() {}\n};\n', None),
    'ts-anonymous-class-member': ('a.ts', 'class P {\n  run() {\n    const x = new (class extends Base {\n'
                                          '      override dispose() { a(); }\n    })();\n  }\n'
                                          '  override dispose() {\n    b();\n  }\n}\n', 'P.dispose'),
}


@pytest.mark.parametrize('shape', sorted(ROUND_TRIP))
def test_every_printed_name_reads_back_or_says_it_is_shared(tmp_path, monkeypatch, shape):
    name, source, expected = ROUND_TRIP[shape]
    _write(tmp_path, monkeypatch, name, source)
    rows = _rows(name)
    labels = [row.get('qualified_name') or row['name'] for row in rows]
    if expected:
        assert expected in labels, labels
    for row, label in zip(rows, labels):
        read = api.element(name, label)
        spans = [(read['line_start'], read['line_end'])]
        spans += [(c['line_start'], c['line_end']) for c in read.get('candidates') or ()]
        assert any(start <= row['line'] <= end for start, end in spans), (label, row['line'], spans)
        if labels.count(label) > 1:
            listed = {c['line_start'] for c in read.get('candidates') or ()}
            assert len(listed) >= labels.count(label), (label, read.get('candidates'))
        assert _run_reveal_direct(name, label, '--view', 'flow').returncode == 0 or row['category'] != 'functions', label


def test_a_shadowed_free_function_keeps_its_name_on_text_and_grep_rows(tmp_path, monkeypatch):
    # BACK-3215: the row printed the ':START-END' address in the name's place (':   1  :1-1 [1 line...]'), so the
    # function's name was nowhere on it; 0.136.0 printed the name. The address stays in the JSON row.
    _write(tmp_path, monkeypatch, 'a.py', 'def h(x): pass\nclass C:\n    def h(self): pass\n')
    text = _run_reveal_direct('ast', 'a.py', '--kind', 'function')
    assert ':   1  h [' in text.stdout and ':1-1 [' not in text.stdout, text.stdout
    assert ':   3  C.h [' in text.stdout
    grep = _run_reveal_direct('ast', 'a.py', '--where', 'name=h', '--format', 'grep')
    assert grep.stdout.splitlines() == ['a.py:1:h', 'a.py:3:C.h'], grep.stdout
