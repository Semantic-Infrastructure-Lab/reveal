"""BACK-3075: ``f<typeof import("x")>()`` is valid TypeScript the grammar cannot read.

The bare-name form was a parse error (exit 3); the member form parsed as two
comparisons, so the call itself was lost. Vitest's ``importOriginal<...>()`` is
the common spelling.
"""

import pytest

from reveal.core.treesitter_parse import get_tree


def _walk(node):
    yield node
    for i in range(_value(node.child_count)):
        yield from _walk(node.child(i))


def _value(attr):
    return attr() if callable(attr) else attr


def _kind(node):
    return _value(getattr(node, 'kind', None) or node.type)


def _root(language, source):
    return _value(get_tree(language, source).root_node)


FORMS = [
    'const a = await importOriginal<typeof import("./a")>();',
    "const a = importOriginal<typeof import('./a')>();",
    'f<import("./a").T>();',
    'f<typeof import("./a").b.c>(x, y);',
    'const a = await vi.importActual<typeof import("./a")>("./a");',
    'const a = await importOriginal<\n  typeof import("./a")\n>();',
    'const a = await importOriginal<typeof import("./a"),>();',
]


@pytest.mark.parametrize('language', ['typescript', 'tsx'])
@pytest.mark.parametrize('source', FORMS)
def test_call_with_import_type_argument_parses_as_one_call(language, source):
    nodes = list(_walk(_root(language, source)))
    assert not _value(_root(language, source).has_error)
    assert 'binary_expression' not in {_kind(n) for n in nodes}
    calls = [n for n in nodes if _kind(n) == 'call_expression']
    assert len(calls) == 2  # the outer call and import()


@pytest.mark.parametrize('source', [
    'type T = typeof import("./a");',
    'let v: Array<import("./a").T>;',
    'const s = "f<import(x)>()";',
    'if (a < b && c > (d)) {}',
])
def test_other_source_is_parsed_unchanged(source):
    from reveal.core.ts_import_type_args import normalize_ts_import_type_args
    assert normalize_ts_import_type_args(source) == source


@pytest.mark.parametrize('source', FORMS)
def test_rewrite_keeps_every_offset(source):
    from reveal.core.ts_import_type_args import normalize_ts_import_type_args
    rewritten = normalize_ts_import_type_args(source)
    assert len(rewritten.encode()) == len(source.encode())
    assert [i for i, c in enumerate(rewritten) if c == '\n'] == [i for i, c in enumerate(source) if c == '\n']
