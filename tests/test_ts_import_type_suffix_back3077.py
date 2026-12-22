"""BACK-3077: ``import('x').T`` followed by ``[...]`` or ``<...>`` is read, and stays an edge."""
import pytest

from reveal.analyzers.imports.javascript import extract_js_imports
from reveal.core.treesitter_compat import tree_has_recovery_artifacts
from reveal.core.treesitter_parse import get_tree

SHAPES = [
    "let a: import('x').T[];",
    "let a: readonly import('x').T[];",
    "declare const E: import('x').D[];",
    "let a: (import('x').T)[];",
    "let a: string | import('x').T<string>;",
    "type A<M> = import('x').B<M>;",
    "type E = Extract<import('x').M['k'][number], {a: 1}>;",
    "let a: import('x').T<Map<string, number>>[][];",
]


def broken(language, source):
    return tree_has_recovery_artifacts(get_tree(language, source))


@pytest.mark.parametrize('language', ['typescript', 'tsx'])
@pytest.mark.parametrize('source', SHAPES)
def test_the_shape_parses(language, source):
    assert not broken(language, source + '\nfunction f() { return 1; }\n')


@pytest.mark.parametrize('source', SHAPES)
def test_the_import_is_still_an_edge(tmp_path, source):
    path = tmp_path / 'x.ts'
    path.write_text(source + '\n', encoding='utf-8')
    assert [(s.module_name, s.import_type) for s in extract_js_imports(path)] == [('x', 'type_import')]


def test_a_real_syntax_error_is_still_reported():
    assert broken('typescript', "let a: import('x').T[];\nfunction ( {\n")


def test_a_clean_file_is_parsed_once_as_written():
    source = "const k = (await import('x'))['default'];\n"
    tree = get_tree('typescript', source)
    assert not tree_has_recovery_artifacts(tree)
