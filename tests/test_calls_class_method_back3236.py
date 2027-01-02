"""``Class.method`` is an address calls takes, as its own callers rows print it (BACK-3236).

``--callees Other.save`` exited 2, "not found", for a method that exists, and ``--callers Other.save`` merged the callers
of every class's ``save`` without the ``Defined in`` line that ``--callers save`` prints.
"""
import json
from pathlib import Path

import pytest

from conftest import _run_reveal_direct as run

pytestmark = pytest.mark.component

SOURCE = '''class Other:
    def save(self):
        return first()

    class Inner:
        def save(self):
            return inner()


class Third:
    def save(self):
        return third()


def first():
    return deep()


def deep():
    return 1


def inner():
    return 1


def third():
    return 1


def use(o):
    o.save()


def use3(t):
    t.save()
'''


@pytest.fixture
def root(tmp_path):
    (tmp_path / 's.py').write_text(SOURCE, encoding='utf-8')
    (tmp_path / 'other.py').write_text('class Other:\n    def load(self):\n        return 1\n', encoding='utf-8')
    return tmp_path.as_posix()


def _calls(root, *flags):
    result = run('calls', root, *flags, '--format', 'json')
    return result.returncode, json.loads(result.stdout), result.stderr


@pytest.mark.parametrize('name, matches', [
    ('Other.save', [(2, ['first'])]),
    ('Third.save', [(11, ['third'])]),
    ('Inner.save', [(6, ['inner'])]),
    ('Other.Inner.save', [(6, ['inner'])]),
    ('s.py:Third.save', [(11, ['third'])]),
    # The control: the bare name is every class's.
    ('save', [(2, ['first']), (6, ['inner']), (11, ['third'])]),
])
def test_callees_of_a_class_method_are_that_methods(root, name, matches):
    code, answer, stderr = _calls(root, '--callees', name)
    assert code == 0, stderr
    assert [(m['line'], m['calls']) for m in answer['matches']] == matches


def test_the_walk_starts_at_that_method(root):
    code, answer, stderr = _calls(root, '--callees', 'Other.save', '--depth', '3')
    assert code == 0, stderr
    assert [(level['level'], [(e['callee'], e['callee_def_line']) for e in level['callees']]) for level in answer['levels']] == [
        (1, [('first', 15)]), (2, [('deep', 19)])]
    assert [(d['line'], d['level']) for d in answer['definitions']] == [(2, 0), (15, 1), (19, 2)]


@pytest.mark.parametrize('name', ['Nope.save', 'Other.nope', 'ther.save', 'Third.Inner.save'])
@pytest.mark.parametrize('depth', ['1', '2'])
def test_an_address_that_names_nothing_exits_2(root, name, depth):
    """The controls: exit 2 is kept for a name that names nothing."""
    code, _answer, stderr = _calls(root, '--callees', name, '--depth', depth)
    assert code == 2 and f"Function '{name}' not found" in stderr


@pytest.mark.parametrize('name', ['save', 'Other.save'])
def test_callers_name_every_definition_they_merge(root, name):
    code, answer, stderr = _calls(root, '--callers', name)
    assert code == 0, stderr
    assert [row['caller'] for level in answer['levels'] for row in level['callers']] == ['use', 'use3']
    assert [(Path(d['file']).name, d['line']) for d in answer['definitions']] == [('s.py', 2), ('s.py', 6), ('s.py', 11)]
    text = run('calls', root, '--callers', name).stdout
    assert 'Defined in: 3 places' in text and 'callers are matched by name' in text


def test_callers_of_a_method_only_one_class_defines_say_nothing_more(root):
    assert 'definitions' not in _calls(root, '--callers', 'Other.load')[1]


LANGUAGES = [
    ('m.cpp', 'void a() {}\nclass K {\n void m() { a(); }\n void n();\n};\nvoid K::n() { a(); }\n', ['K.m', 'K::m', 'K::n', 'K.n']),
    ('m.php', '<?php\nclass K { function m() { a(); } }\nclass L { function m() { b(); } }\n', ['K.m', 'K::m']),
    ('m.js', 'class K { m() { a(); } }\nclass L { m() { b(); } }\n', ['K.m']),
    ('m.rb', 'class K\n  def m\n    a()\n  end\nend\nclass L\n  def m\n    b()\n  end\nend\n', ['K.m', 'K::m']),
    ('m.go', 'package p\ntype K struct{}\ntype L struct{}\nfunc (k *K) m() { a() }\nfunc (l L) m() { b() }\n', ['K.m']),
    ('m.rs', 'struct K;\nstruct L;\nimpl K { fn m() { a(); } }\nimpl L { fn m() { b(); } }\n', ['K.m', 'K::m']),
]


@pytest.mark.parametrize('file, source, names', LANGUAGES, ids=[row[0] for row in LANGUAGES])
def test_either_separator_names_the_owner_in_every_language(tmp_path, file, source, names):
    (tmp_path / file).write_text(source, encoding='utf-8')
    for name in names:
        code, answer, stderr = _calls(tmp_path.as_posix(), '--callees', name)
        assert code == 0, (name, stderr)
        assert [m['calls'] for m in answer['matches']] == [['a']], name
