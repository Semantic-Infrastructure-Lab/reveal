"""BACK-3078: ``import('x')`` written as a type is a type import, not a runtime dynamic import.

It stays an edge, as ``import type`` does (BACK-2077)."""
import pytest

from reveal.analyzers.imports.javascript import extract_js_imports


@pytest.mark.parametrize('source', [
    "type A = typeof import('./a');",
    "type B = import('./a').T;",
    "let c: import('./a').T;",
    "const e = y as typeof import('./a');",
    "function f(x: typeof import('./a')) {}",
])
def test_a_type_position_import_is_labelled_as_a_type(tmp_path, source):
    path = tmp_path / 'x.ts'
    path.write_text(source + '\n', encoding='utf-8')
    (found,) = extract_js_imports(path)
    assert (found.module_name, found.import_type, found.dynamic) == ('./a', 'type_import', False)


@pytest.mark.parametrize('source', [
    "const m: M = await import('./a');",
    "export const i = () => import('./a');",
    "load<T>(import('./a'));",
])
def test_a_runtime_import_stays_dynamic(tmp_path, source):
    path = tmp_path / 'x.ts'
    path.write_text(source + '\n', encoding='utf-8')
    (found,) = extract_js_imports(path)
    assert (found.import_type, found.dynamic) == ('dynamic_import', True)
