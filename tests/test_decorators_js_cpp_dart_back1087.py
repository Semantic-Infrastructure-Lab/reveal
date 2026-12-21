"""Decorators and attributes of JavaScript, C, C++ and Dart (BACK-1087): `decorators` was always empty for them."""
import pytest

from reveal.adapters.ast.adapter import AstAdapter
from reveal.conventions import decorator_attributes, decorator_name
from reveal.registry import get_analyzer

pytestmark = pytest.mark.component

SOURCES = {
    'a.js': ('@dec class X {\n  @m("a") @n foo() { return 1 }\n  bar() { return 2 }\n}\n'
             'export @inner class Y {}\n@outer export class Z {}\nclass Plain {}\nfunction free() { return 3 }\n'),
    'a.ts': ('@dec class X {\n  @m("a") @n foo() { return 1 }\n  bar() { return 2 }\n}\n'
             '@outer export class Z {}\nclass Plain {}\nfunction free() { return 3 }\n'),
    'a.cpp': ('[[nodiscard]] int free() { return 1; }\nclass [[deprecated("x")]] X {\n'
              '  [[nodiscard, gnu::cold]] int foo() { return 1; }\n  int bar() { return 1; }\n};\n'
              '__attribute__((noinline)) int gnu() { return 1; }\nclass Plain { int a; };\n'),
    'a.c': '__attribute__((noinline, cold)) int gnu(void) { return 1; }\nint free(void) { return 1; }\n',
    'a.dart': ('@immutable\nclass X {\n  @override\n  // why\n  @protected\n  int foo() { return 1; }\n'
               '  int bar() { return 2; }\n  @deprecated\n  X.named();\n}\n@deprecated\nint free() { return 1; }\n'
               'class Plain {}\nint last() { return 1; }\n'),
}
EXPECTED = {
    'a.js': {'X': ['@dec'], 'foo': ['@m("a")', '@n'], 'bar': [], 'Y': ['@inner'], 'Z': ['@outer'], 'Plain': [], 'free': []},
    'a.ts': {'X': ['@dec'], 'foo': ['@m("a")', '@n'], 'bar': [], 'Z': ['@outer'], 'Plain': [], 'free': []},
    'a.cpp': {'free': ['[[nodiscard]]'], 'X': ['[[deprecated("x")]]'], 'foo': ['[[nodiscard, gnu::cold]]'], 'bar': [],
              'gnu': ['__attribute__((noinline))'], 'Plain': []},
    'a.c': {'gnu': ['__attribute__((noinline, cold))'], 'free': []},
    'a.dart': {'X': ['@immutable'], 'foo': ['@override', '@protected'], 'bar': [], 'named': ['@deprecated'],
               'free': ['@deprecated'], 'Plain': [], 'last': []},
}


@pytest.fixture(scope='module')
def root(tmp_path_factory):
    directory = tmp_path_factory.mktemp('back1087')
    for name, text in SOURCES.items():
        (directory / name).write_text(text, encoding='utf-8')
    return directory


@pytest.mark.parametrize('name', sorted(SOURCES))
def test_every_definition_lists_its_own_decorators(root, name):
    path = str(root / name)
    structure = get_analyzer(path)(path).get_structure()
    found = {item['name'].rsplit('.', 1)[-1]: item['decorators']
             for category in ('classes', 'functions') for item in structure.get(category, [])}
    assert {key: found.get(key) for key in EXPECTED[name]} == EXPECTED[name]


@pytest.mark.parametrize('name,query,hits', [
    ('a.js', 'decorator=m', {'foo'}), ('a.js', 'decorator=outer', {'Z'}),
    ('a.cpp', 'decorator=nodiscard', {'free', 'foo'}), ('a.cpp', 'decorator=cold', {'foo'}),
    ('a.cpp', 'decorator=deprecated', {'X'}), ('a.cpp', 'decorator=noinline', {'gnu'}),
    ('a.c', 'decorator=cold', {'gnu'}), ('a.dart', 'decorator=override', {'foo'}),
])
def test_the_filter_finds_them_by_name(root, name, query, hits):
    results = AstAdapter(str(root / name), query).get_structure()['results']
    assert {r['name'].rsplit('.', 1)[-1] for r in results} == hits


@pytest.mark.parametrize('text,names', [
    ('[[nodiscard]]', ['nodiscard']), ('[[gnu::cold, deprecated("a, b")]]', ['gnu.cold', 'deprecated']),
    ('[[using gnu: cold]]', ['cold']), ('__attribute__((format(printf, 1, 2), cold))', ['format', 'cold']),
    ('[HttpGet("{id}"), Authorize]', ['HttpGet', 'Authorize']), ('[return: NotNull]', ['NotNull']),  # C# controls
    ('#[derive(Debug, Clone)]', ['derive']),
])
def test_wrappers_are_read_by_language(text, names):
    assert [decorator_name(a) for a in decorator_attributes(text)] == names
