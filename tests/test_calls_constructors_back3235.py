"""The callee walk follows a constructor call into its class (BACK-3235).

``K()`` and ``new K()`` of a class the project defines were labelled ``[external]``, which the guide defines as "nothing
in the scanned directory defines the name", and the class's ``__init__`` was never followed. Each language's own
constructor is the one the language reference names; a class that writes none is reached itself.
"""
import json
from pathlib import Path

import pytest

from conftest import _run_reveal_direct as run

pytestmark = pytest.mark.component

# file, source, lines of K's constructor, of class P, which writes no constructor, and of boot. `e` builds a P, then a K.
LANGUAGES = [
    ('m.py', 'class K:\n    x = 1\n    def __init__(self):\n        boot()\n\nclass P:\n    x = 1\n\n'
             'def boot():\n    return 1\n\ndef e():\n    P()\n    return K()\n', 3, 6, 9),
    ('m.js', 'class K {\n  constructor() { boot(); }\n}\nclass P { m() {} }\nfunction boot() {}\n'
             'function e() { new P(); return new K(); }\n', 2, 4, 5),
    ('m.ts', 'class K {\n  constructor() { boot(); }\n}\nclass P { m() {} }\nfunction boot() {}\n'
             'function e(): K { new P(); return new K(); }\n', 2, 4, 5),
    ('m.php', '<?php\nclass K {\n  function __construct() { boot(); }\n}\nclass P { }\nfunction boot() {}\n'
              'function e() { new P(); return new K(); }\n', 3, 5, 6),
    ('m.rb', 'def boot; end\nclass K\n  def initialize\n    boot()\n  end\nend\nclass P\nend\n'
             'def e\n  P.new\n  K.new\nend\n', 3, 7, 1),
    ('m.swift', 'func boot() {}\nclass K {\n  init() { boot() }\n}\nclass P { }\nfunc e() { _ = P(); _ = K() }\n', 3, 5, 1),
    ('m.kt', 'fun boot() {}\nclass K {\n  constructor(a: Int) { boot() }\n}\nclass P\nfun e() { P(); K(1) }\n', 3, 5, 1),
    ('M.java', 'class K {\n  K() { boot(); }\n  static void boot() {}\n}\nclass P { }\n'
               'class M { static K e() { new P(); return new K(); } }\n', 2, 5, 3),
    ('m.cs', 'class K {\n  public K() { boot(); }\n  static void boot() {}\n}\nclass P { }\n'
             'class M { static K e() { new P(); return new K(); } }\n', 2, 5, 3),
    ('m.cpp', 'void boot() {}\nclass K {\n public: K() { boot(); }\n};\nclass P { };\n'
              'void e() { new P(); auto x = new K(); }\n', 3, 5, 1),
    ('m.dart', 'void boot() {}\nclass K {\n  K() { boot(); }\n}\nclass P { }\nvoid e() { P(); K(); }\n', 3, 5, 1),
]


def _walk(root, name, depth=3):
    result = run('calls', root.as_posix(), '--callees', name, '--depth', str(depth), '--format', 'json')
    assert result.returncode == 0, result.stderr
    answer = json.loads(result.stdout)
    return answer, [(level['level'], edge['callee'], edge['resolved'], edge.get('callee_def_line'))
                    for level in answer['levels'] for edge in level['callees']]


@pytest.mark.parametrize('name, source, constructor, plain, boot', LANGUAGES, ids=[row[0] for row in LANGUAGES])
def test_a_constructor_call_reaches_the_class_and_its_constructor(tmp_path, name, source, constructor, plain, boot):
    (tmp_path / name).write_text(source, encoding='utf-8')
    answer, edges = _walk(tmp_path, 'e')
    assert edges == [(1, 'P', True, plain), (1, 'K', True, constructor), (2, 'boot', True, boot)]
    assert answer['total_unresolved'] == 0
    # The next level lists K's calls; P has none of its own (an inherited constructor is not looked for).
    assert [edge['expanded'] for edge in answer['levels'][0]['callees']] == [False, True]


def _python(tmp_path, **files):
    for name, source in files.items():
        (tmp_path / f'{name}.py').write_text(source, encoding='utf-8')


def test_a_class_of_another_package_stays_external(tmp_path):
    """The controls: an import says the name is someone else's, and a name nothing defines is no project class."""
    _python(tmp_path, k='class K:\n    def __init__(self):\n        pass\n',
            use='from elsewhere import K\n\n\ndef e():\n    Missing()\n    return K()\n')
    assert _walk(tmp_path, 'e')[1] == [(1, 'Missing', False, None), (1, 'K', False, None)]


def test_a_new_expression_reads_its_import_too(tmp_path):
    (tmp_path / 'k.js').write_text('export class K { constructor() {} }\n', encoding='utf-8')
    (tmp_path / 'use.js').write_text("import { K } from 'elsewhere';\nfunction e() { return new K(); }\n", encoding='utf-8')
    assert _walk(tmp_path, 'e')[1] == [(1, 'new K', False, None)]


def test_two_classes_of_one_name_are_told_apart_by_the_import_or_called_ambiguous(tmp_path):
    source = 'class K:\n    def __init__(self):\n        pass\n'
    _python(tmp_path, a=source, b='X = 1\n' + source, use='from b import K\n\n\ndef e():\n    return K()\n',
            blind='def g(K):\n    pass\n\n\ndef f():\n    return K()\n')
    assert _walk(tmp_path, 'e')[1] == [(1, 'K', True, 3)]
    answer, _ = _walk(tmp_path, 'f')
    edge = answer['levels'][0]['callees'][0]
    assert edge['ambiguous'] and [(Path(c['file']).name, c['line']) for c in edge['candidates']] == [
        ('a.py', 2), ('b.py', 3)]


def test_a_class_and_a_method_of_one_name_are_told_apart_by_how_they_are_called(tmp_path):
    """celery's `class group` beside `def group(self)`: a bare call is the class, `s.group()` the method."""
    _python(tmp_path, m='class Store:\n    def group(self):\n        return 1\n\n\nclass group:\n    def __init__(self):\n'
                        '        pass\n\n\ndef e(s):\n    s.group()\n    return group()\n')
    assert _walk(tmp_path, 'e')[1] == [(1, 'group', True, 2), (1, 'group', True, 7)]


def test_a_call_on_a_new_object_is_the_member(tmp_path):
    """The control: `new K().run()` calls `run`, beside the `new K` of its own."""
    (tmp_path / 'm.js').write_text('class K {\n  run() {}\n}\nclass run {}\nfunction e() { new K().run(); }\n', encoding='utf-8')
    assert sorted(_walk(tmp_path, 'e')[1]) == [(1, 'K', True, 1), (1, 'run', True, 2)]


def test_a_method_is_no_constructor_where_the_language_needs_new(tmp_path):
    (tmp_path / 'M.java').write_text('class item { }\nclass M { void e(M o) { o.item(1); } }\n', encoding='utf-8')
    assert _walk(tmp_path, 'e')[1] == [(1, 'o.item', False, None)]


def test_a_scoped_cpp_call_prefers_the_function_and_std_is_no_projects(tmp_path):
    """`Env::Instance()` is the static member, though another class is named Instance; `std::vector<T>()` is the library's."""
    (tmp_path / 'm.cpp').write_text('class Env {\n public: static int Instance() { return 1; }\n};\nclass Instance {};\n'
                                    'class vector {};\nclass Box {};\n'
                                    'void e(Env x) { Env::Instance(); std::vector<int>(); ns::Box(); x.Box(); }\n', encoding='utf-8')
    assert sorted(edge[1:] for edge in _walk(tmp_path, 'e')[1]) == [
        ('Box', True, 6), ('Instance', True, 2), ('std::vector<int>', False, None), ('x.Box', False, None)]


def test_a_class_declared_in_several_places_is_one_class(tmp_path):
    """Ruby reopens a class, C# splits one, Swift extends one: the declaration that says how it is built is reached."""
    files = {
        'a.rb': 'class R\n  def initialize\n  end\nend\n', 'b.rb': 'class R\n  def more\n  end\nend\n',
        'e.rb': 'def er\n  R.new\nend\n',
        'a.cs': 'partial class C { public C() { } }\n', 'b.cs': 'partial class C { void More() { } }\n',
        'e.cs': 'class M { void ec() { new C(); } }\n',
        'a.swift': '\nstruct S { }\n', 'b.swift': 'extension S { func more() { } }\nextension Date { }\n',
        'e.swift': 'func es() { _ = S(); _ = Date() }\n',
    }
    for name, source in files.items():
        (tmp_path / name).write_text(source, encoding='utf-8')
    assert _walk(tmp_path, 'er')[1] == [(1, 'R', True, 2)]
    assert _walk(tmp_path, 'ec')[1] == [(1, 'C', True, 1)]
    assert _walk(tmp_path, 'es')[1] == [(1, 'S', True, 2), (1, 'Date', False, None)]


def test_a_php_method_named_as_its_class_is_no_second_constructor(tmp_path):
    (tmp_path / 'm.php').write_text('<?php\nclass K {\n  function __construct() {}\n  function K() {}\n}\n'
                                    'function e() { new K(); }\n', encoding='utf-8')
    assert _walk(tmp_path, 'e')[1] == [(1, 'K', True, 3)]


def test_c_has_no_constructors(tmp_path):
    (tmp_path / 'm.c').write_text('struct stat { int a; };\nvoid e(void) { stat("f"); }\n', encoding='utf-8')
    assert _walk(tmp_path, 'e')[1] == [(1, 'stat', False, None)]


def test_a_dart_named_constructor_is_reached(tmp_path):
    (tmp_path / 'm.dart').write_text('class K {\n  K.named() { boot(); }\n}\nvoid boot() {}\nvoid e() { K.named(); }\n',
                                     encoding='utf-8')
    assert _walk(tmp_path, 'e')[1] == [(1, 'K.named', True, 2), (2, 'boot', True, 4)]


def test_a_kotlin_class_with_a_primary_constructor_is_not_read_as_its_secondary_one(tmp_path):
    """`K(1)` may be either: the class (its primary constructor) and the secondary one are both named."""
    (tmp_path / 'm.kt').write_text('class K(val a: Int) {\n  constructor() : this(1) { }\n}\nfun e() { K(1) }\n', encoding='utf-8')
    edge = _walk(tmp_path, 'e')[0]['levels'][0]['callees'][0]
    assert edge['ambiguous'] and [c['line'] for c in edge['candidates']] == [1, 2]


def test_the_text_tree_follows_the_constructor(tmp_path):
    (tmp_path / 'm.py').write_text(LANGUAGES[0][1], encoding='utf-8')
    text = run('calls', tmp_path.as_posix(), '--callees', 'e', '--depth', '3').stdout
    assert '[external]' not in text
    rows = [line.strip() for line in text.splitlines() if '→' in line]
    assert [row.split(' [')[0] for row in rows] == ['→ P', '→ K', '→ boot']
    assert text.count('(no calls detected)') == 1  # boot's
