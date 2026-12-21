"""Swift's `()` value parses cleanly for every reader, not only surface (BACK-1696).

The outline, contracts, calls and check read `[()]` through a parse that lost its place: the file was called
"recovered" and a class after it could vanish. The rewrite now sits at the parser seam.
"""
import pytest

from reveal.core import tree_root
from reveal.core.treesitter_compat import tree_has_recovery_artifacts
from reveal.core.treesitter_parse import get_tree
from reveal.registry import get_analyzer

pytestmark = pytest.mark.component

SOURCE = ('let v: [()] = [()]\nclass Source {\n  func values() -> Int { return load(section: 0, values: [()]) }\n'
          '  func other() { done(()) }\n}\n')


def _analyzer(tmp_path, source):
    path = tmp_path / 'a.swift'
    path.write_text(source, encoding='utf-8')
    return get_analyzer(str(path))(str(path))


def test_the_outline_keeps_the_class_after_a_unit_value(tmp_path):
    analyzer = _analyzer(tmp_path, SOURCE)
    assert not analyzer.has_parse_errors()
    structure = analyzer.get_structure()
    assert [c['name'] for c in structure['classes']] == ['Source']
    assert [(f['name'], f['owner']) for f in structure['functions']] == [('values', 'Source'), ('other', 'Source')]


def test_shown_source_is_the_file_s_own_text(tmp_path):
    result = _analyzer(tmp_path, SOURCE).extract_element('function', 'values')
    assert 'values: [()]' in result['source'] and 'vv' not in result['source']


@pytest.mark.parametrize('source', ['foo()\n', 'let f: () -> Void = {}\n', 'let s = "( () )"\n', 'let xs = [()]\n'])
def test_offsets_do_not_move(source):
    assert tree_root(get_tree('swift', source)).end_byte == len(source.encode())


def test_control_a_broken_file_is_still_a_recovered_parse():
    assert tree_has_recovery_artifacts(get_tree('swift', 'func f( {\n let x = 1\n}}}\n'))
