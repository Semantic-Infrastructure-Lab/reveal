"""BACK-3498: how deep a function nests is ``nesting_depth`` in every JSON answer, in ``--where`` and in ``--sort``.

The file outline, ``ast`` and ``metrics`` printed it as ``depth`` while ``ast --where depth`` exited 2 naming
``nesting_depth``, and ``ast --sort=-nesting_depth`` left the rows unsorted. ``depth`` stays what it is elsewhere: the
place of a row in the ``--typed`` tree, and the hops of a call walk.
"""

import json
from pathlib import Path

import pytest
import yaml

from conftest import _run_reveal_direct
from reveal import api

CONFORMANCE_DIR = Path(__file__).parent / 'fixtures' / 'conformance'
LANGUAGES = sorted(yaml.safe_load((CONFORMANCE_DIR / 'expected.yaml').read_text(encoding='utf-8')))

NESTED = ('def flat():\n    return 1\n\n\n'
          'def deep(x):\n    if x:\n        for i in x:\n            while i:\n                if i:\n'
          '                    with i:\n                        return i\n\n\n'
          'class Box:\n    def lid(self, x):\n        if x:\n            return x\n')
# SQL, and a Kotlin function read out of a parse error, build their rows by hand. The functions that are measured:
BY_HAND = {
    'q.sql': ('CREATE FUNCTION f(a int) RETURNS int AS $$ SELECT a $$ LANGUAGE sql;\n', set()),
    'r.kt': ('fun healthy(): Int { return 1 }\n\nfun damaged(\n', {'healthy'}),
}

_C = '{ if (a) { while (a) { if (a) { if (a) { g(); } } } } }'
_PHP = _C.replace('(a)', '($a)')
_TYPED = f'void f(int a) {_C}\n'
_ENDS = 'def f(a)\n if a\n  while a\n   if a\n    if a\n     g\n    end\n   end\n  end\n end\nend\n'
_COLONS = 'if a:\n\t\twhile a:\n\t\t\tif a:\n\t\t\t\tif a:\n\t\t\t\t\tg()\n'
# One function ``f`` nested four deep in every language reveal has a grammar for, and the depth it reports: None where
# its analyzer measures none, so the row has no key (BACK-3554 point 47, BACK-3573: a 0 there is a wrong number).
DEEP = {
    'c': ('n.c', _TYPED, 4), 'cpp': ('n.cpp', _TYPED, 4), 'objc': ('n.m', _TYPED, 4), 'dart': ('n.dart', _TYPED, 4),
    'java': ('n.java', f'class A {{ void f(boolean a) {_C} }}\n', 4),
    'csharp': ('n.cs', f'class A {{ void f(bool a) {_C} }}\n', 4),
    'javascript': ('n.js', f'function f(a) {_C}\n', 4),
    'typescript': ('n.ts', f'function f(a: any) {_C}\n', 4),
    'tsx': ('n.tsx', f'function f(a: any) {_C}\n', 4),
    'php': ('n.php', f'<?php\nfunction f($a) {_PHP}\n', 4),
    'powershell': ('n.ps1', f'function f($a) {_PHP.replace("g();", "g")}\n', 4),
    'kotlin': ('n.kt', f'fun f(a: Boolean) {_C}\n', 4),
    'scala': ('n.scala', f'def f(a: Boolean): Unit = {_C}\n', 4),
    'swift': ('n.swift', 'func f(a: Bool) { if a { while a { if a { if a { g() } } } } }\n', 4),
    'go': ('n.go', 'package p\nfunc f(a bool) { if a { for a { if a { if a { g() } } } } }\n', 4),
    'rust': ('n.rs', 'fn f(a: bool) { if a { while a { if a { if a { g(); } } } } }\n', 4),
    'ruby': ('n.rb', _ENDS, 4),
    'lua': ('n.lua', 'function f(a)\n if a then while a do if a then if a then g() end end end end\nend\n', 4),
    'python': ('n.py', f'def f(a):\n\t{_COLONS}', 4),
    'gdscript': ('n.gd', f'func f(a):\n\t{_COLONS}', 4),
    'bash': ('n.sh', 'f() {\n if a; then while a; do if a; then if a; then g; fi; fi; done; fi\n}\n', 4),
    'zig': ('n.zig', f'fn f(a: bool) void {_C}\n', None),
    'elixir': ('n.ex', 'defmodule M do\n  def f(a) do\n    if a do\n      for i <- a do\n        if i do\n          if i do\n'
                       '            g()\n          end\n        end\n      end\n    end\n  end\nend\n', None),
    'haskell': ('n.hs', 'f :: Int -> Int\nf a = if a > 1 then (if a > 2 then (case a of { 3 -> if a > 3 then 1 else 2; _ -> 4 })'
                        ' else 5) else 6\n', None),
    'sql': ('n.sql', 'CREATE FUNCTION f(a INT) RETURNS INT AS $$\n SELECT CASE WHEN a>1 THEN CASE WHEN a>2 THEN CASE WHEN a>3'
                     ' THEN CASE WHEN a>4 THEN 1 END END END END;\n$$ LANGUAGE sql;\n', None),
}
# A function in these is no row of an outline: there is no depth to report. One that learns to list them needs a row above.
LISTS_NO_FUNCTION = {
    'r': ('n.r', 'f <- function(a) { if (a) { while (a) { g() } } }\n'),
    'ocaml': ('n.ml', 'let f a = if a then (while a do g () done)\n'),
    'elm': ('n.elm', 'module M exposing (..)\n\nf a =\n    if a then\n        1\n\n    else\n        2\n'),
    'erlang': ('n.erl', '-module(n).\nf(A) -> if A -> g() end.\n'),
    'verilog': ('n.v', 'module m;\nfunction f(input a);\n begin\n  if (a) f = a;\n end\nendfunction\nendmodule\n'),
}
# Data, markup and configuration: no functions in the language.
NO_FUNCTIONS = {'dockerfile', 'graphql', 'hcl', 'json', 'markdown', 'proto', 'rst', 'toml', 'yaml'}


@pytest.fixture
def nested(tmp_path, monkeypatch):
    (tmp_path / 'n.py').write_text(NESTED, encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return 'n.py'


def _json(*argv):
    result = _run_reveal_direct(*argv, '--format', 'json')
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def _names_nesting(row, measured=True):
    return ('nesting_depth' in row) is measured and 'depth' not in row


@pytest.mark.parametrize('language', LANGUAGES)
def test_outline_and_ast_rows_agree_in_every_language(monkeypatch, language):
    [sample] = (CONFORMANCE_DIR / language).glob('sample.*')
    monkeypatch.chdir(sample.parent)
    outline = _json(sample.name)['structure']['functions']
    listed = [row for row in _json('ast', sample.name, '--limit', '0')['results'] if row['category'] == 'functions']
    assert outline and listed
    measured = DEEP[language][2] is not None
    assert [row for row in [*outline, *listed] if not _names_nesting(row, measured)] == []
    assert [row.get('nesting_depth') for row in outline] == [row.get('nesting_depth') for row in listed]


def test_every_language_with_a_grammar_is_in_the_census():
    from reveal.registry import TREESITTER_EXTENSION_MAP, get_analyzer
    from reveal.treesitter import TreeSitterAnalyzer
    from reveal.registry import get_analyzer_mapping
    registered = {cls.language for cls in get_analyzer_mapping().values() if issubclass(cls, TreeSitterAnalyzer)}
    fallback = {'csharp' if name == 'c_sharp' else name for name in TREESITTER_EXTENSION_MAP.values()}
    assert registered | fallback == set(DEEP) | set(LISTS_NO_FUNCTION) | NO_FUNCTIONS
    assert all(get_analyzer(name).language == language for language, (name, *_) in {**DEEP, **LISTS_NO_FUNCTION}.items())


@pytest.mark.parametrize('language', sorted(DEEP))
def test_a_deep_function_has_its_depth_or_no_key_in_every_language(tmp_path, monkeypatch, language):
    name, source, depth = DEEP[language]
    (tmp_path / name).write_text(source, encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    [outlined] = [row for row in _json(name)['structure']['functions'] if row['name'] == 'f']
    [listed] = [row for row in _json('ast', name)['results'] if row['name'] == 'f']
    expected = {} if depth is None else {'nesting_depth': depth}
    assert [{key: row[key] for key in row if key == 'nesting_depth'} for row in (outlined, listed)] == [expected] * 2
    assert ('depth:' in _run_reveal_direct(name).stdout) is (depth is not None)
    below = _json('ast', name, '--where', 'nesting_depth<1')['results']
    assert [row['name'] for row in below if row['category'] == 'functions'] == []  # a false 0 is listed here


@pytest.mark.parametrize('language', sorted(LISTS_NO_FUNCTION))
def test_a_language_whose_functions_are_not_listed_has_no_depth_to_report(tmp_path, monkeypatch, language):
    name, source = LISTS_NO_FUNCTION[language]
    (tmp_path / name).write_text(source, encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    assert not api.analyze(name)['structure'].get('functions')


@pytest.mark.parametrize('name', sorted(BY_HAND))
def test_rows_an_analyzer_builds_by_hand(tmp_path, monkeypatch, name):
    source, measured = BY_HAND[name]
    (tmp_path / name).write_text(source, encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    functions = api.analyze(name)['structure']['functions']
    assert functions and all(_names_nesting(row, row['name'] in measured) for row in functions), functions


def test_metrics_names_it_too(nested):
    [row] = _json('metrics', nested)['files'][0]['issues']['deep_nesting']
    assert row['name'] == 'deep' and _names_nesting(row) and row['nesting_depth'] == 5


@pytest.mark.parametrize('field, order', [('nesting_depth', ['flat', 'Box.lid', 'deep']), ('-nesting_depth', ['deep', 'Box.lid', 'flat'])])
def test_ast_sorts_by_it(nested, field, order):
    answer = _json('ast', nested, '--kind', 'function', f'--sort={field}')
    assert [row.get('qualified_name', row['name']) for row in answer['results']] == order
    assert answer['meta']['warnings'] == []


@pytest.mark.expects_refusal
@pytest.mark.parametrize('retired, current', [('depth', 'nesting_depth'), ('type', 'kind')])
def test_a_retired_word_is_refused_in_sort_as_it_is_in_where(nested, retired, current):
    where = _run_reveal_direct('ast', nested, '--where', f'{retired}=1')
    assert where.returncode == 2 and current in where.stderr
    for sort in (retired, f'-{retired}'):
        refused = _run_reveal_direct('ast', nested, f'--sort={sort}')
        assert refused.returncode == 2 and f"--sort={sort.replace(retired, current)}" in refused.stderr, refused.stderr
        with pytest.raises(ValueError, match=current):
            api.query('ast', nested, sort=sort)


def test_control_the_other_depths_keep_their_name(nested):
    tree = _json(nested, '--typed')['tree']
    [box] = [row for row in tree if row['name'] == 'Box']
    assert box['depth'] == 0 and box['children'][0]['depth'] == 1  # its place in the tree; lid nests its code 1 deep too
    [deep] = [row for row in tree if row['name'] == 'deep']
    assert deep['depth'] == 0 and 'nesting_depth' not in deep


def test_control_the_text_outline_prints_the_same_words(nested):
    text = _run_reveal_direct(nested).stdout
    assert 'deep(x) [7 lines, depth:5]' in text and 'flat() [2 lines, depth:0]' in text
