"""Declared GDScript file classes share structure, lookup and owners (BACK-1947)."""

import pytest

from reveal.display.element import _extract_by_syntax, _parse_element_syntax
from reveal.element_resolve import TYPE_TIER, describe_candidates, resolve_bare_name, resolve_path
from reveal.registry import get_analyzer
from reveal.treesitter import FUNCTION_NODE_TYPES

pytestmark = pytest.mark.component


def _analyzer(tmp_path, source, filename='service.gd'):
    path = tmp_path / filename
    path.write_text(source, encoding='utf-8')
    analyzer = get_analyzer(str(path))(str(path))
    assert not analyzer.has_parse_errors()
    return analyzer


def _extract(analyzer, name):
    return _extract_by_syntax(analyzer, name, _parse_element_syntax(name))


@pytest.mark.parametrize('header,bases', [
    ('extends Node2D\nclass_name Service', ['Node2D']),
    ('class_name Service\nextends Other.Base', ['Other.Base']),
    ('class_name Service extends Node2D', ['Node2D']),
    ('class_name Service', []),
    ('class_name Service\nextends "res://base.gd"', ['"res://base.gd"']),
])
@pytest.mark.parametrize('final_newline', ['', '\n'])
def test_declared_file_class_and_named_source_have_identical_spans(
        tmp_path, header, bases, final_newline):
    source = '# Café\n' + header + '\nfunc run():\n    pass' + final_newline
    analyzer = _analyzer(tmp_path, source)
    for _ in range(2):
        item = next(item for item in analyzer.get_structure()['classes']
                    if item['name'] == 'Service')
        result = _extract(analyzer, 'Service')
        assert item['bases'] == bases
        assert item.get('owner') is None
        # The file's last line, not the empty row after its final newline.
        assert (item['line'], item['line_end']) == (1, len(source.splitlines()))
        assert (result['line_start'], result['line_end']) == (item['line'], item['line_end'])
        assert result['source'] == source.removesuffix('\n')


def test_file_class_owners_and_qualified_methods_agree(tmp_path):
    source = '''class_name Service
extends Node
func run():
    return 1
class Inner extends Resource:
    func run():
        return 2
    class Deep:
        func nested():
            return 3
'''
    analyzer = _analyzer(tmp_path, source)
    structure = analyzer.get_structure()
    assert [(item['name'], item.get('owner')) for item in structure['classes']] == [
        ('Service', None), ('Inner', 'Service'), ('Deep', 'Service.Inner'),
    ]
    assert [(item['name'], item.get('owner')) for item in structure['functions']] == [
        ('run', 'Service'), ('run', 'Service.Inner'), ('nested', 'Service.Inner.Deep'),
    ]
    assert _extract(analyzer, 'Service.run')['source'] == 'func run():\n    return 1'
    assert _extract(analyzer, 'Service.Inner.run')['source'] == '    func run():\n        return 2'
    assert _extract(analyzer, 'Service.Inner.Deep.nested')['source'] == (
        '        func nested():\n            return 3')
    bare = resolve_bare_name(analyzer, 'run', (FUNCTION_NODE_TYPES, TYPE_TIER))
    assert bare is not None
    assert len(bare.candidates) == 2
    assert [item['name'] for item in describe_candidates(analyzer, bare, 'run')] == [
        'Service.run', 'Service.Inner.run',
    ]


def test_duplicate_root_nested_and_function_names_keep_tier_precedence(tmp_path):
    source = '''class_name Service
func Service():
    pass
class Service:
    func nested():
        pass
'''
    analyzer = _analyzer(tmp_path, source)
    assert _extract(analyzer, 'Service')['source'] == source.removesuffix('\n')
    # A method and an inner class share the address: the first is shown and both are disclosed, as in Python.
    twice = resolve_path(analyzer, 'Service.Service')
    assert twice is not None
    assert [analyzer.element_span(node)['decl_line'] for node in twice.candidates] == [2, 4]
    assert _extract(analyzer, 'Service.Service')['source'] == 'func Service():\n    pass'


@pytest.mark.parametrize('tiers', [(FUNCTION_NODE_TYPES,), (FUNCTION_NODE_TYPES, TYPE_TIER)])
def test_function_tier_keeps_precedence_over_the_file_class(tmp_path, tiers):
    analyzer = _analyzer(tmp_path, 'class_name Service\nfunc Service():\n    pass\n')
    function = resolve_bare_name(analyzer, 'Service', tiers)
    assert function is not None
    assert analyzer.element_span(function.node)['source'] == 'func Service():\n    pass'


@pytest.mark.parametrize('source', [
    'extends Node\nfunc run():\n    pass\n',
    '# class_name Service\nclass Inner:\n    pass\n',
    'const Hint = "class_name Service"\nfunc run():\n    pass\n',
])
def test_unnamed_scripts_and_quoted_or_commented_names_are_not_file_classes(tmp_path, source):
    analyzer = _analyzer(tmp_path, source, 'Service.gd')
    structure = analyzer.get_structure()
    assert not any(item['name'] == 'Service' for item in structure.get('classes', []))
    assert all(item.get('owner') is None for item in structure.get('functions', []))


def test_other_language_roots_do_not_become_classes(tmp_path):
    analyzer = _analyzer(tmp_path, 'def run():\n    pass\n', 'service.py')
    assert analyzer.get_structure().get('classes', []) == []
    assert analyzer.get_structure()['functions'][0].get('owner') is None


def test_the_outline_and_calls_name_the_class(tmp_path):
    """The two readers a user meets: the outline nests methods under the class, and a caller is named with it."""
    from reveal.adapters.calls import CallsAdapter
    (tmp_path / 'service.gd').write_text(
        'class_name Service\nfunc helper():\n\tpass\nfunc run():\n\thelper()\n', encoding='utf-8')
    (tmp_path / 'plain.gd').write_text('func go():\n\thelper()\n', encoding='utf-8')
    answer = CallsAdapter(str(tmp_path), 'callers=helper').get_structure()
    callers = {(c.get('caller_owner'), c['caller']) for level in answer['levels'] for c in level['callers']}
    assert callers == {('Service', 'run'), (None, 'go')}
