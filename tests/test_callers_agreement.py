"""``ast`` "called by" and ``calls --callers`` name the same callers within one file.

Each row is a small program and the callers its author can read off it, so an agreed wrong answer fails too.
``ast`` documents callers in the same file; each program is alone in its directory, so ``calls`` sees no others.
"""
from pathlib import Path

import pytest

from conftest import _run_reveal_direct
from reveal import api

pytestmark = pytest.mark.conformance

# suffix, how the call is spelled, the program, the function asked about, its callers
ROWS = [
    ('.c', 'bare', 'void g(void) {}\nvoid f(void) { g(); }\n', 'g', {'f'}),
    ('.cpp', 'bare', 'void g() {}\nvoid f() { g(); }\n', 'g', {'f'}),
    ('.cpp', 'member defined outside its class', 'void A::g() {}\nvoid A::f() { g(); }\n', 'A::g', {'A::f'}),
    ('.cs', 'bare', 'class A {\n  void G() {}\n  void F() { G(); }\n}\n', 'G', {'F'}),
    ('.cs', 'this.', 'class A {\n  void G() {}\n  void F() { this.G(); }\n}\n', 'G', {'F'}),
    ('.dart', 'bare', 'void g() {}\nvoid f() { g(); }\n', 'g', {'f'}),
    ('.gd', 'bare', 'func g():\n\tpass\n\nfunc f():\n\tg()\n', 'g', {'f'}),
    ('.go', 'bare', 'package p\n\nfunc g() {}\n\nfunc f() { g() }\n', 'g', {'f'}),
    ('.go', 'method', 'package p\n\ntype T struct{}\n\nfunc (t T) g() {}\n\nfunc (t T) f() { t.g() }\n', 'g', {'f'}),
    ('.java', 'bare', 'class A {\n  void g() {}\n  void f() { g(); }\n}\n', 'g', {'f'}),
    ('.java', 'new', 'class A {\n  A() {}\n  static A make() { return new A(); }\n}\n', 'A', {'make'}),
    ('.js', 'bare', 'function g() {}\nfunction f() { g(); }\n', 'g', {'f'}),
    ('.js', 'this.', 'class A {\n  g() {}\n  f() { this.g(); }\n}\n', 'g', {'f'}),
    ('.kt', 'bare', 'fun g() {}\nfun f() { g() }\n', 'g', {'f'}),
    ('.lua', 'bare', 'local function g() end\nlocal function f() g() end\n', 'g', {'f'}),
    ('.php', 'bare', '<?php\nfunction g() {}\nfunction f() { g(); }\n', 'g', {'f'}),
    ('.php', '$this->', '<?php\nclass A {\n  function g() {}\n  function f() { $this->g(); }\n}\n', 'g', {'f'}),
    ('.php', 'self::', '<?php\nclass A {\n  static function g() {}\n  function f() { self::g(); }\n}\n', 'g', {'f'}),
    ('.py', 'bare', 'def g():\n    pass\n\n\ndef f():\n    g()\n', 'g', {'f'}),
    ('.py', 'self.', 'class A:\n    def g(self):\n        pass\n\n    def f(self):\n        self.g()\n', 'g', {'f'}),
    ('.py', 'recursion', 'def g(n):\n    return g(n - 1) if n else 0\n', 'g', {'g'}),
    ('.py', 'recursion through a child', 'def walk(n):\n    for c in n.children:\n        c.walk()\n', 'walk', {'walk'}),
    ('.py', 'same name in another module', 'import json\n\n\ndef load(p):\n    return json.load(p)\n', 'load', set()),
    ('.py', 'nobody', 'def g():\n    pass\n\n\ndef f():\n    pass\n', 'g', set()),
    ('.rb', 'bare', 'def g\nend\n\ndef f\n  g()\nend\n', 'g', {'f'}),
    ('.rs', 'bare', 'fn g() {}\nfn f() { g(); }\n', 'g', {'f'}),
    ('.rs', 'Type::', 'struct S;\nimpl S {\n  fn new() -> S { S }\n  fn f() -> S { S::new() }\n}\n', 'new', {'f'}),
    ('.scala', 'bare', 'object A {\n  def g(): Unit = {}\n  def f(): Unit = { g() }\n}\n', 'g', {'f'}),
    ('.swift', 'bare', 'func g() {}\nfunc f() { g() }\n', 'g', {'f'}),
    ('.ts', 'bare', 'function g(): void {}\nfunction f(): void { g(); }\n', 'g', {'f'}),
    ('.tsx', 'bare', 'function g(): void {}\nfunction f(): void { g(); }\n', 'g', {'f'}),
    ('.zig', 'bare', 'fn g() void {}\nfn f() void { g(); }\n', 'g', {'f'}),
]

ROW = pytest.mark.parametrize('suffix,spelling,source,name,callers',
                              [pytest.param(*row, id=f'{row[0][1:]}-{row[1]}') for row in ROWS])


@pytest.fixture
def program(tmp_path):
    def write(suffix, source):
        path = tmp_path / f'm{suffix}'
        path.write_text(source, encoding='utf-8')
        return path.as_posix()
    return write


@ROW
def test_calls_names_the_callers(program, suffix, spelling, source, name, callers):
    answer = api.query('calls', program(suffix, source), callers=name)
    assert {row['caller'] for level in answer['levels'] for row in level['callers']} == callers


@ROW
def test_ast_names_the_callers(program, suffix, spelling, source, name, callers):
    answer = api.query('ast', program(suffix, source))
    found = [row for row in answer['results'] if row['name'] == name and 'called_by' in row]
    assert len(found) == 1, answer['results']
    assert set(found[0]['called_by']) == callers


# A qualifier can say the call goes to another function of the same name, or that it stays here after all.
OWN_NAME = [
    ('.cpp', 'void A::init() { Base::init(); }\n', 'A::init', set()),
    ('.cpp', 'void A::init() {}\nvoid B::init() {}\nvoid B::f() { A::init(); }\n', 'A::init', {'B::f'}),
    ('.cpp', 'void A::init() {}\nvoid B::init() {}\nvoid B::f() { A::init(); }\n', 'B::init', set()),
    ('.php', '<?php\nclass A extends B {\n  function init() { parent::init(); }\n}\n', 'init', set()),
    ('.py', 'class A(B):\n    def init(self):\n        super().init()\n', 'init', set()),
    ('.py', 'import json\n\n\ndef load(json):\n    return json.load()\n', 'load', {'load'}),
    ('.py', 'import json\n\n\ndef load(p):\n    json = p.child\n    return json.load()\n', 'load', {'load'}),
    ('.rs', 'use lib::Match;\nstruct S;\nimpl S {\n  fn new() -> S { S }\n}\nfn f() -> Match { Match::new() }\n', 'new', set()),
    ('.rs', 'use crate::v2;\nimpl From<A> for v2::Settings {\n  fn from(a: A) -> Self { v2::Settings {} }\n}\n'
            'fn f(a: A) -> v2::Settings { v2::Settings::from(a) }\n', 'from', {'f'}),
    ('.go', 'package p\n\nimport "strings"\n\nfunc Trim(s string) string { return strings.Trim(s, " ") }\n', 'Trim', set()),
    ('.js', 'import path from "path";\nfunction join(a) { return path.join(a); }\n', 'join', set()),
]


@pytest.mark.parametrize('suffix,source,name,callers', OWN_NAME)
def test_ast_reads_the_qualifier_of_a_same_named_call(program, suffix, source, name, callers):
    found = [row for row in api.query('ast', program(suffix, source))['results'] if row['name'] == name]
    assert len(found) == 1 and set(found[0]['called_by']) == callers, found


# One caller is an ordinary function, the other a property getter. Listing only the first is a wrong answer unless
# the answer says getters are not read.
GETTERS = {
    '.js': 'function g() {}\nfunction f() { g(); }\nclass A { get b() { return g(); } }\n',
    '.ts': 'function g(): number { return 1; }\nfunction f() { g(); }\nclass A { get b() { return g(); } }\n',
    '.dart': 'int g() => 1;\nvoid f() { g(); }\nclass A { int get b { return g(); } }\n',
    '.cs': 'class A {\n  static int g() { return 1; }\n  int f() { return g(); }\n  int B { get { return g(); } }\n}\n',
    '.kt': 'fun g() = 1\nfun f() = g()\nclass A { val b: Int get() { return g() } }\n',
    '.php': '<?php\nfunction g() { return 1; }\nfunction f() { return g(); }\n'
            'class A { public int $b { get { return g(); } } }\n',
    '.swift': 'func g() -> Int { 1 }\nfunc f() -> Int { g() }\nstruct A { var b: Int { return g() } }\n',
}


@pytest.mark.parametrize('suffix', list(GETTERS))
def test_a_getter_that_calls_is_listed_or_disclosed(program, suffix):
    path = program(suffix, GETTERS[suffix])
    run = _run_reveal_direct('calls', path, '--callers', 'g')
    assert run.returncode == 0 and '(calls g)' in run.stdout, run.stdout + run.stderr
    folder = Path(path).parent.name  # pytest names it after this test, 'getter' included
    said = (run.stdout + run.stderr).replace(folder, '').lower()
    assert run.stdout.count('(calls g)') == 2 or 'getter' in said or 'accessor' in said, run.stdout
