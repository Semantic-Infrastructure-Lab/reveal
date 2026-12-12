"""BACK-2915 & BACK-2916: calls warm-path alias pre-filter and downward tree walkers."""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from reveal.adapters.ast.call_graph import _has_candidate_alias_assign, build_class_attribute_aliases
from reveal.analyzers.imports.python import PythonExtractor


def test_alias_prefilter_skips_ast_parse_on_non_matching_files(tmp_path: Path):
    py = tmp_path / 'plain.py'
    py.write_text('def f():\n    return 1\n', encoding='utf-8')
    with patch('reveal.adapters.ast.call_graph.parse_python') as mock_parse:
        assert build_class_attribute_aliases(str(py), {'Schedule': 'Timer'}) == []
        mock_parse.assert_not_called()


@pytest.mark.parametrize('source,expected', [
    ('class T:\n    Schedule = Schedule\n', [(1, 2, {'Schedule': 'Timer'})]),
    ('class T: S = Schedule\n', [(1, 1, {'S': 'Timer'})]),
    ('class T:\n    S: object = Schedule\n', [(1, 2, {'S': 'Timer'})]),
    ('class T:\n    S = (\n        Schedule\n    )\n', [(1, 4, {'S': 'Timer'})]),
    ('class T:\n    S = \\\n        Schedule\n', [(1, 3, {'S': 'Timer'})]),
])
def test_alias_prefilter_keeps_every_valid_class_alias_form(tmp_path: Path, source: str, expected):
    py = tmp_path / 'mod.py'
    py.write_text(source, encoding='utf-8')
    assert _has_candidate_alias_assign(source, {'Schedule': 'Timer'}) is True
    assert build_class_attribute_aliases(str(py), {'Schedule': 'Timer'}) == expected


def test_python_usage_symbols_downward_walk_matches_legacy_context(tmp_path: Path):
    py = tmp_path / 'sample.py'
    py.write_text(
        'import os\n'
        'from pathlib import Path as P\n'
        'def compute(param, kw=1):\n'
        '    local = os.path.join(param, str(P(".")))\n'
        '    return helper(arg=local)\n'
        'class Box:\n'
        '    pass\n',
        encoding='utf-8',
    )
    extractor = PythonExtractor()
    symbols = extractor.extract_symbols(py)
    assert {'os', 'P', 'param', 'str', 'helper', 'local'} <= symbols
    assert 'compute' not in symbols
    assert 'Box' not in symbols
    assert 'arg' not in symbols
    # Differential check: downward walk equals per-node _is_usage_context.
    from reveal.analyzers.python import PythonAnalyzer
    analyzer = PythonAnalyzer(str(py))
    legacy = {
        analyzer._get_node_text(n) for n in analyzer._find_nodes_by_type('identifier')
        if extractor._is_usage_context(n)
    }
    assert symbols == legacy
