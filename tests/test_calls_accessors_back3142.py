"""A call inside a property accessor has the property as its caller, once (BACK-3142)."""
import re

import pytest

from reveal import api
from reveal.adapters.ast.analysis import analyze_file, call_sources
from reveal.errors import RequestValidationError

# language file, program, every (caller, line, call lines) of helper that a reader finds
PROGRAMS = {
    'c.cs': ("""class C {
  int helper() { return 1; }
  int A { get { return helper(); } set { helper(); } }
  int B => helper();
  int this[int i] { get => helper(); }
  event System.Action E { add { helper(); } remove { } }
  ~C() { helper(); }
  int M() => helper();
  void N() { helper(); }
}
""", {('A', 3), ('B', 4), ('this[]', 5), ('E', 6), ('~C', 7), ('M', 8), ('N', 9)}),
    'c.kt': ("""class C {
  fun helper(): Int = 1
  val a: Int get() { return helper() }
  var b: Int = 0
    get() = helper()
    set(v) { field = helper() }
  fun m() { helper() }
  fun n() = object : I {
    override val inner: Int get() = helper()
  }
}
""", {('a', 3), ('b', 4), ('m', 7), ('n', 8)}),
    'c.swift': ("""class C {
  func helper() -> Int { return 1 }
  var body: Int { return helper() }
  var x: Int { get { return helper() } set { _ = helper() } }
  var y: Int = 0 { didSet { _ = helper() } }
  subscript(i: Int) -> Int { return helper() }
  deinit { _ = helper() }
  func m() {
    var local: Int { return helper() }
    _ = local
  }
}
""", {('body', 3), ('x', 4), ('y', 5), ('subscript', 6), ('deinit', 7), ('m', 8)}),
    'c.php': ("""<?php
class C {
  function helper() { return 1; }
  public int $a { get { return $this->helper(); } set { $this->helper(); } }
  public int $b { get => $this->helper(); }
  function m() { $this->helper(); }
}
""", {('a', 4), ('b', 5), ('m', 6)}),
}


@pytest.fixture(params=sorted(PROGRAMS))
def program(request, tmp_path):
    source, callers = PROGRAMS[request.param]
    (tmp_path / request.param).write_text(source, encoding='utf-8')
    return tmp_path, source, callers


def _callers(root):
    answer = api.query('calls', str(root), callers='helper')
    return [row for level in answer['levels'] for row in level['callers']], answer


def test_every_caller_is_listed_once(program):
    root, _, expected = program
    rows, answer = _callers(root)
    assert sorted((row['caller'], row['caller_def_line']) for row in rows) == sorted(expected)
    assert not [w for w in answer['meta']['warnings'] if 'accessor' in w.get('message', '')]


def test_every_line_that_calls_is_some_callers_call_line(program):
    root, source, _ = program
    rows, _ = _callers(root)
    calling = {n for n, line in enumerate(source.split('\n'), 1)
               if 'helper()' in line and not re.search(r'(?:int|fun|func|function) helper\(', line)}
    assert {line for row in rows for line in row['call_lines']} == calling


def test_no_accessor_repeats_a_listed_functions_call(program):
    """The callers list merges equal rows, so a scope read twice only shows in the call sources."""
    root, _, _ = program
    path = next(root.iterdir())
    sources = list(call_sources(analyze_file(str(path))))
    lines = [(callee, line) for source in sources for callee, found in (source.get('call_lines') or {}).items() for line in found]
    assert len(lines) == len(set(lines)) and any(source.get('caller_kind') == 'accessor' for source in sources)


def test_a_property_is_no_call_target(tmp_path):
    """`A` the property does not make `x.A()` a call to it, but what it calls can be asked."""
    (tmp_path / 'c.cs').write_text(PROGRAMS['c.cs'][0], encoding='utf-8')
    rows, _ = _callers(tmp_path)
    assert {row['caller'] for row in rows if row.get('caller_kind') == 'accessor'} == {'A', 'B', 'this[]', 'E', '~C'}


def test_the_walk_does_not_look_for_callers_of_a_property(tmp_path):
    (tmp_path / 'c.cs').write_text('''class C {
  int helper() { return 1; }
  int Query { get { return helper(); } }
  void Other(Db db) { db.Query("select"); }
  void Direct() { helper(); }
  void Outer() { Direct(); }
}
''', encoding='utf-8')
    levels = api.query('calls', str(tmp_path), callers='helper', depth=3)['levels']
    assert [{row['caller'] for row in level['callers']} for level in levels] == [{'Query', 'Direct'}, {'Outer'}]


def test_a_name_only_called_where_no_index_reads_is_not_called_absent_without_saying_so(tmp_path):
    """Exit 2 stays (nothing defines it), and the answer says what it did not read (BACK-3134)."""
    (tmp_path / 'A.scala').write_text('object A {\n  val x = outside()\n  def f() = 1\n}\n', encoding='utf-8')
    with pytest.raises(RequestValidationError, match="'outside' not found.*not indexed for scala"):
        api.query('calls', str(tmp_path), callers='outside')
