"""The callee walk follows a constructor call into its class (BACK-3235).

``K()`` and ``new K()`` of a class the project defines were labelled ``[external]``, which the guide defines as "nothing
in the scanned directory defines the name", and the class's ``__init__`` was never followed. Each language's own
constructor is the one the language reference names; a class that writes none is reached itself.
"""
import json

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
    assert edge['ambiguous'] and [(c['file'].rsplit('/', 1)[-1], c['line']) for c in edge['candidates']] == [
        ('a.py', 2), ('b.py', 3)]


def test_a_method_named_like_a_class_is_still_reached(tmp_path):
    """The control: the class adds a candidate for a bare name; a method's own owner is not called through it."""
    _python(tmp_path, m='class Store:\n    def save(self):\n        return 1\n\n\ndef e(s):\n    return s.save()\n')
    assert _walk(tmp_path, 'e')[1] == [(1, 'save', True, 2)]


def test_the_text_tree_follows_the_constructor(tmp_path):
    (tmp_path / 'm.py').write_text(LANGUAGES[0][1], encoding='utf-8')
    text = run('calls', tmp_path.as_posix(), '--callees', 'e', '--depth', '3').stdout
    assert '[external]' not in text
    rows = [line.strip() for line in text.splitlines() if '→' in line]
    assert [row.split(' [')[0] for row in rows] == ['→ P', '→ K', '→ boot']
