"""A C++ call whose argument holds a pointer-to-member type is a call, and asking costs what the call holds (BACK-3532).

``void (Base::*mfp)() = ...;`` has no node of its own in tree-sitter-cpp: it parses as a call with ``Base::*mfp`` as its
argument (BACK-745), so such a "call" is dropped. The check looked for that declarator anywhere below the arguments: a real
call with one inside a cast, a template argument or a lambda went too, and each of N nested calls walked all the calls in it.
"""
import json

import pytest

from conftest import _run_reveal_direct
from reveal.core.callees import cpp

pytestmark = pytest.mark.component

HEAD = 'struct B { void x(); int y; };\ntemplate <typename T> struct Slot { T held; };\n'
# An argument that is an expression, whatever is declared or named inside it -> does tree-sitter-cpp read it without an error?
ARGUMENTS = {
    'lambda': ('[]() { void (B::*m)() = &B::x; return m; }', True),
    'lambda, data member': ('[]() { int B::*m = &B::y; return m; }', True),
    'lambda, parameter': ('[](void (B::*m)()) { return m; }', True),
    'lambda, called': ('[]() { int B::*m = &B::y; return 1; }()', True),
    'cast': ('static_cast<void (B::*)()>(&B::x)', False),
    'cast, second argument': ('1, static_cast<void (B::*)()>(&B::x)', False),
    'cast, C style': ('(void (B::*)())&B::x', False),
    'cast, data member': ('static_cast<int B::*>(&B::y)', False),
    'cast, data member, C style': ('(int B::*)p', False),
    'template argument': ('Slot<int B::*>{&B::y}', False),
}


@pytest.fixture(params=ARGUMENTS)
def project(request, tmp_path):
    argument, clean = ARGUMENTS[request.param]
    (tmp_path / 'a.cpp').write_text(
        HEAD + f'void plain() {{ sleep(1); system("ls"); }}\nvoid user() {{ sleep({argument}); system({argument}); }}\n',
        encoding='utf-8')
    return tmp_path, clean


def _answer(clean, *args):
    result = _run_reveal_direct(*args, '--format', 'json')
    if clean:
        assert result.returncode == 0, result.stderr[-500:]
    return json.loads(result.stdout)


def _callers(root, name, clean=True):
    answer = _answer(clean, 'calls', str(root), '--callers', name)
    return {row['caller'] for level in answer['levels'] for row in level['callers']}


def _callees(root, name, clean=True):
    answer = _answer(clean, 'calls', str(root), '--callees', name)
    return {call for match in answer['matches'] for call in match['calls']}


def test_callers_lists_the_call_beside_a_plain_one(project):
    root, clean = project
    assert _callers(root, 'sleep', clean) == {'plain', 'user'}


def test_callees_lists_the_call(project):
    root, clean = project
    assert {'sleep', 'system'} <= _callees(root, 'plain', clean)
    assert {'sleep', 'system'} <= _callees(root, 'user', clean)


@pytest.mark.parametrize('view', ['--callsites', '--view effects', '--view boundary'])
def test_the_element_views_list_the_call(project, view):
    root, clean = project
    for function in ('plain', 'user'):
        found = _answer(clean, str(root / 'a.cpp'), function, *view.split())['findings']
        assert 'sleep' in [row.get('callee') for row in found], (function, found)


def test_surface_lists_the_process_it_starts(project):
    root, clean = project
    found = _answer(clean, 'surface', str(root))['surfaces']['subprocess']
    assert [row['line'] for row in found] == [3, 4]


# A declaration, and the name a call list would show for it were it taken for a call.
DECLARATIONS = {
    'a variable': ('void run() { void (B::*m)() = &B::x; real(); }', 'void'),
    'a variable of a class type': ('void run() { Slot (B::*m)() = &B::x; real(); }', 'Slot'),
    'in a nested scope': ('void run() { void (n::B::*m)() = 0; real(); }', 'void'),
    'in parentheses': ('void run() { void ((B::*m))() = 0; real(); }', 'void'),
    'returning a pointer': ('void run() { void (*B::*m)() = 0; real(); }', 'void'),
    # A class behind an export macro is read as a function, so its constructor is read as a call.
    'a constructor parameter': ('class EXPORT W { W(void (B::*m)()); void go() { real(); } };', 'W'),
    'a constructor parameter with a default': ('class EXPORT W { W(void (B::*m)() = nullptr); void go() { real(); } };', 'W'),
    'the second constructor parameter': ('class EXPORT W { W(Slot, void (B::*m)()); void go() { real(); } };', 'W'),
}


@pytest.mark.parametrize('declaration', DECLARATIONS)
def test_a_declaration_is_still_no_call(tmp_path, declaration):
    code, name = DECLARATIONS[declaration]
    (tmp_path / 'a.cpp').write_text(HEAD + code + '\n', encoding='utf-8')
    structure = _answer(False, 'ast', str(tmp_path), '--kind', 'function')['results']
    called = {call for row in structure for call in row['calls']}
    assert 'real' in called and name not in called, structure
    assert _callers(tmp_path, name, clean=False) == set()
    outer = 'W' if name == 'W' else 'run'
    sites = _answer(False, str(tmp_path / 'a.cpp'), outer, '--callsites')['findings']
    assert name not in [row['callee'] for row in sites], sites


NESTED = {
    'g(g(a))': lambda depth: 'g(' * depth + 'a' + ')' * depth,
    'g(g(a)())()': lambda depth: 'g(' * depth + 'a' + ')()' * depth,
}
SOURCES = {'js': 'function f(a) {{\n  return {};\n}}\n', 'cpp': 'int f(int a) {{\n  return {};\n}}\n'}


@pytest.mark.parametrize('request_line', ['--view boundary', 'calls'])
@pytest.mark.parametrize('shape', NESTED)
@pytest.mark.parametrize('language', SOURCES)
def test_nested_calls_are_looked_at_in_proportion_to_their_number(tmp_path, monkeypatch, language, shape, request_line):
    looked_at = []
    children = cpp._children

    def counted(node):
        found = children(node)
        looked_at.append(len(found))
        return found

    monkeypatch.setattr(cpp, '_children', counted)
    totals = []
    for depth in (50, 100, 200):
        folder = tmp_path / str(depth)
        folder.mkdir()
        source = folder / f'nested.{language}'
        source.write_text(SOURCES[language].format(NESTED[shape](depth)), encoding='utf-8')
        looked_at.clear()
        if request_line == 'calls':
            assert _callers(folder, 'g') == {'f'}
        else:
            _answer(True, str(source), 'f', *request_line.split())
        totals.append(sum(looked_at))
    first, second, third = totals
    assert first > 0, 'the check looked at nothing: this test no longer measures it'
    # Twice the calls add twice as much again: a straight line, whatever a request costs before its first call.
    assert third - second <= 2 * (second - first) * 1.05, totals
