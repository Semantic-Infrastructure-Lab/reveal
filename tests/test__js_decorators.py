"""``analyzers/_js_decorators.py``: one reader for the places two grammars put a decorator (BACK-1087, BACK-2535)."""
import pytest

from reveal.registry import get_analyzer

pytestmark = pytest.mark.component

METHOD = '@a class C {\n  @b() @c m() {}\n  n() {}\n}\n'
EXPORTS = '@a export class D {}\nexport @b class E {}\nexport default @c class F {}\n'


def _decorators(tmp_path, name, source, category):
    path = tmp_path / name
    path.write_text(source, encoding='utf-8')
    return {item['name']: item['decorators'] for item in get_analyzer(str(path))(str(path)).get_structure()[category]}


@pytest.mark.parametrize('name', ['a.js', 'a.jsx', 'a.ts', 'a.tsx'])
def test_a_method_keeps_its_own_decorators_in_source_order(tmp_path, name):
    """tree-sitter-javascript nests them in the method; tree-sitter-typescript puts them before it."""
    assert _decorators(tmp_path, name, METHOD, 'functions') == {'m': ['@b()', '@c'], 'n': []}
    assert _decorators(tmp_path, name, METHOD, 'classes') == {'C': ['@a']}


def test_an_exported_class_has_the_decorators_on_either_side_of_export(tmp_path):
    assert _decorators(tmp_path, 'a.js', EXPORTS, 'classes') == {'D': ['@a'], 'E': ['@b'], 'F': ['@c']}
