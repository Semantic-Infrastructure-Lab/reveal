"""A Go call with explicit type arguments is a call, whatever its type and value arguments are (BACK-3211).

tree-sitter-go reads ``f[T](x)``, one value argument, as a type conversion, and ``f[int]()`` as a call of an element of
``f``; neither was an edge to ``f``, so ``ptr.To[int32](1)`` had no caller and its function no callee. The module below
compiles (``go vet``), and the Go specification ("Instantiations") says each row of the grid calls its function.
"""
import json

import pytest

from conftest import _run_reveal_direct as run

pytestmark = pytest.mark.component

TYPES = ['int', 'T', '*T', 'pkg.T', '*pkg.T', '[]int', '[3]int', 'map[string]int', 'func(int) string', 'any',
         'interface{}', 'chan int', 'Pair[int]']
ARGUMENTS = ['', '1', '1, 2', 'xs...']
GRID = [(f'one[{t}]({a})', 'one') for t in TYPES for a in ARGUMENTS]
GRID += [(f'two[{t}, string]({a})', 'two') for t in TYPES for a in ARGUMENTS]
GRID += [(f'pkg.Gen[{t}]({a})', 'Gen') for t in TYPES for a in ARGUMENTS]
GRID += [('(one[int])(1)', 'one'), ('_ = *one[int](1)', 'one'), ('_ = **one[*int](1)', 'one')]

HEAD = '''package m

import "m/pkg"

type T struct{}
type Pair[A any] struct{ a A }

var xs []any

func one[A any](v ...any) *A         { return nil }
func two[A, B any](v ...any) *A      { return nil }
func plain(v ...any)                 {}
func table() []func(v ...any)        { return nil }
func named() map[string]func(v ...any) { return nil }

'''
PKG = 'package pkg\n\ntype T struct{}\n\nfunc Gen[A any](v ...any) *A { return nil }\n'


def _module(root, body):
    (root / 'go.mod').write_text('module m\n\ngo 1.22\n', encoding='utf-8')
    (root / 'pkg').mkdir()
    (root / 'pkg' / 'p.go').write_text(PKG, encoding='utf-8')
    (root / 'm.go').write_text(HEAD + body, encoding='utf-8')
    return root.as_posix()


def _json(*argv):
    result = run(*argv, '--format', 'json')
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def _callers(root, name):
    return {row['caller'] for level in _json('calls', root, '--callers', name)['levels'] for row in level['callers']}


def test_every_shape_of_an_explicit_instantiation_is_a_call(tmp_path):
    body = ''.join(f'func c{i}() {{ {call} }}\n' for i, (call, _) in enumerate(GRID))
    root = _module(tmp_path, body)
    found = {name: _callers(root, name) for name in ('one', 'two', 'Gen')}
    missed = [call for i, (call, name) in enumerate(GRID) if f'c{i}' not in found[name]]
    assert missed == []
    assert {name: len(callers) for name, callers in found.items()} == {'one': 55, 'two': 52, 'Gen': 52}


@pytest.mark.parametrize('call, callees', [
    ('_ = pkg.Gen[int](1)', ['pkg.Gen']),
    ('_ = one[int]()', ['one']),
    ('plain(1)', ['plain']),
    ('_ = one[T](two[int, string](1))', ['one', 'two']),
    # An element of a table is no instantiation: a value is no type. Its text stays.
    ('fs := table(); fs[0](1)', ['table', 'fs[0]']),
    ('m := named(); m["k"](1)', ['named', 'm["k"]']),
    # A conversion to a type that is not generic calls nothing.
    ('_ = []byte("x")', []),
    ('_ = (*Pair[int])(nil)', []),
    ('_ = [2]any(xs)', []),
    ('_ = map[string]int(nil)', []),
])
def test_what_the_call_names(tmp_path, call, callees):
    root = _module(tmp_path, f'func user() {{\n\t{call}\n}}\n')
    assert sorted(_json('calls', root, '--callees', 'user')['matches'][0]['calls']) == sorted(callees)


def test_the_element_views_read_the_call_and_its_argument(tmp_path):
    root = _module(tmp_path, 'func user() {\n\t_ = pkg.Gen[int]("v")\n\tplain("w")\n}\n')
    result = run(f'{root}/m.go', 'user', '--callsites')
    assert result.returncode == 0, result.stderr
    assert [line.split(':  ')[1] for line in result.stdout.splitlines() if ':  ' in line] == [
        'pkg.Gen("v")', 'plain("w")']
