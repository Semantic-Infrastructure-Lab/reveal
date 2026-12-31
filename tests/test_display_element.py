"""Comprehensive tests for reveal.display.element module."""

import pytest
import tempfile
import os
from unittest.mock import Mock, patch
from reveal.display.element import (
    _parse_element_syntax,
    _extract_by_syntax,
    _extract_by_name,
    _try_treesitter_extraction,
    _try_grep_extraction,
    _handle_extraction_error,
    extract_element,
    _extract_hierarchical_element,
    _extract_element_at_line,
    _extract_markdown_section_at_line,
    _extract_line_range,
    _extract_ordinal_element,
    _get_analyzer_structure,
    _determine_target_category,
    _get_category_items,
    _build_element_from_item,
    _read_lines,
    _output_result,
)

# BACK-1149: component-layer test -- single module in isolation, no subprocess/CLI/MCP/network
pytestmark = pytest.mark.component


# ============================================================================
# Task #1: Test syntax parsing edge cases (lines 73-81, 90, 98)
# ============================================================================

class TestParseSyntax:
    """Test _parse_element_syntax for all syntax types."""

    def test_ordinal_syntax_plain(self):
        """Test @N syntax for plain ordinal extraction."""
        result = _parse_element_syntax('@3')
        assert result == {
            'type': 'ordinal',
            'ordinal': 3,
            'element_type': None
        }

    def test_ordinal_syntax_typed(self):
        """Test function:N syntax for typed ordinal extraction."""
        result = _parse_element_syntax('function:2')
        assert result == {
            'type': 'ordinal',
            'ordinal': 2,
            'element_type': 'function'
        }

    def test_line_range_syntax(self):
        """Test :START-END syntax for line range extraction."""
        result = _parse_element_syntax(':10-20')
        assert result == {
            'type': 'line',
            'start_line': 10,
            'end_line': 20
        }

    def test_single_line_syntax(self):
        """Test :LINE syntax for single line extraction."""
        result = _parse_element_syntax(':42')
        assert result == {
            'type': 'line',
            'start_line': 42,
            'end_line': None
        }

    def test_hierarchical_syntax(self):
        """Test Class.method syntax for hierarchical extraction."""
        result = _parse_element_syntax('MyClass.my_method')
        assert result == {'type': 'hierarchical'}

    def test_hierarchical_with_underscore_method(self):
        """Test Class._private_method is treated as hierarchical."""
        result = _parse_element_syntax('FileAnalyzer._read_file')
        assert result == {'type': 'hierarchical'}

    def test_version_string_not_hierarchical(self):
        """Test [0.50.0] version strings are NOT treated as hierarchical."""
        result = _parse_element_syntax('[0.50.0]')
        assert result == {'type': 'name'}

    def test_semver_tag_not_hierarchical(self):
        """Test v1.2.3 version tags are NOT treated as hierarchical."""
        result = _parse_element_syntax('v1.2.3')
        assert result == {'type': 'name'}

    def test_ip_address_not_hierarchical(self):
        """Test IP addresses like 1.2.3.4 are NOT treated as hierarchical."""
        result = _parse_element_syntax('1.2.3.4')
        assert result == {'type': 'name'}

    def test_heading_with_dot_and_spaces_not_hierarchical(self):
        """Test markdown headings with dots followed by spaces are NOT hierarchical.

        Regression: 'rr.php sentinel locking' was misclassified as hierarchical
        (parent='rr', child='php sentinel locking') because the regex didn't anchor
        the end of the string.
        """
        result = _parse_element_syntax('rr.php sentinel locking')
        assert result == {'type': 'name'}

    def test_heading_with_dot_and_dash_words_not_hierarchical(self):
        """Test headings like 'rr.php how it works' are NOT hierarchical."""
        result = _parse_element_syntax('rr.php how it works and why locks get stuck')
        assert result == {'type': 'name'}

    def test_bare_integer_is_line_ref(self):
        """Test bare integer is treated as line reference (editor convention)."""
        result = _parse_element_syntax('200')
        assert result == {'type': 'line', 'start_line': 200, 'end_line': None}

    def test_bare_integer_single_digit(self):
        """Test single-digit bare integer is treated as line reference."""
        result = _parse_element_syntax('1')
        assert result == {'type': 'line', 'start_line': 1, 'end_line': None}

    def test_bare_integer_large(self):
        """Test large bare integer is treated as line reference."""
        result = _parse_element_syntax('9999')
        assert result == {'type': 'line', 'start_line': 9999, 'end_line': None}

    def test_name_syntax_default(self):
        """Test plain name defaults to name-based extraction."""
        result = _parse_element_syntax('my_function')
        assert result == {'type': 'name'}


# ============================================================================
# Task #2: Test extraction routing (lines 118, 121-124, 127-130)
# ============================================================================

class TestExtractionRouting:
    """Test _extract_by_syntax routes to correct extractors."""

    def test_route_to_ordinal_extraction(self, tmp_path):
        """Test routing to ordinal extraction."""
        source = tmp_path / "f.py"
        source.write_text("def func1():\n    pass\n\n\n\n", encoding="utf-8")
        analyzer = Mock()
        analyzer.path = source  # a real path: _read_lines no longer swallows open(Mock) (BACK-1059)
        analyzer._detected_encoding = 'utf-8'
        analyzer.get_structure.return_value = {'functions': [
            {'name': 'func1', 'line': 1, 'line_end': 5}
        ]}

        syntax = {'type': 'ordinal', 'ordinal': 1, 'element_type': 'function'}
        result = _extract_by_syntax(analyzer, 'function:1', syntax)

        assert result is not None
        assert result['name'] == 'func1'

    def test_route_to_line_range_extraction(self):
        """Test routing to line range extraction."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write('def func():\n    pass\n    return 42\n')
            f.flush()
            temp_path = f.name

        try:
            analyzer = Mock()
            analyzer.path = temp_path

            syntax = {'type': 'line', 'start_line': 1, 'end_line': 3}
            result = _extract_by_syntax(analyzer, ':1-3', syntax)

            assert result is not None
            assert result['line_start'] == 1
            assert result['line_end'] == 3
        finally:
            os.unlink(temp_path)

    def test_route_to_single_line_extraction(self):
        """Test routing to single line extraction (at_line) returns enclosing function."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write('def simple():\n    pass\n')
            f.flush()
            temp_path = f.name

        try:
            from reveal.registry import get_analyzer
            analyzer_class = get_analyzer(temp_path)
            analyzer = analyzer_class(temp_path)

            syntax = {'type': 'line', 'start_line': 2, 'end_line': None}
            result = _extract_by_syntax(analyzer, ':2', syntax)

            assert result is not None
            assert 'simple' in result['name']
            assert 'def simple' in result['source']
        finally:
            os.unlink(temp_path)

    def test_route_bare_integer_to_analyzer_get_element(self):
        """BACK-666: a bare integer on an analyzer with get_element() (e.g. CSV
        row lookup) must reach get_element(), not line-number semantics."""
        from reveal.analyzers.csv_analyzer import CsvAnalyzer

        with tempfile.NamedTemporaryFile(mode='w', suffix='.csv', delete=False) as f:
            f.write('id,name\n1,alice\n2,bob\n3,carol\n')
            f.flush()
            temp_path = f.name

        try:
            analyzer = CsvAnalyzer(temp_path)
            syntax = _parse_element_syntax('3')
            result = _extract_by_syntax(analyzer, '3', syntax)

            assert result == {'row_number': 3, 'data': {'id': '3', 'name': 'carol'}}
        finally:
            os.unlink(temp_path)

    def test_explicit_colon_line_still_uses_line_semantics(self):
        """BACK-666 regression guard: ':N' must never be treated as get_element(),
        only bare 'N' — even on an analyzer that defines get_element()."""
        from reveal.analyzers.csv_analyzer import CsvAnalyzer

        with tempfile.NamedTemporaryFile(mode='w', suffix='.csv', delete=False) as f:
            f.write('id,name\n1,alice\n')
            f.flush()
            temp_path = f.name

        try:
            analyzer = CsvAnalyzer(temp_path)
            syntax = _parse_element_syntax(':2')
            result = _extract_by_syntax(analyzer, ':2', syntax)

            # Line semantics: no row_number/data shape from get_element()
            assert result is not None
            assert 'row_number' not in result
        finally:
            os.unlink(temp_path)

    def test_route_to_single_line_fallback_context_window(self):
        """Line between elements falls back to ±10 context window."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write('def func_a():\n    pass\n\n# module-level comment\nx = 1\n\ndef func_b():\n    pass\n')
            f.flush()
            temp_path = f.name

        try:
            from reveal.registry import get_analyzer
            analyzer_class = get_analyzer(temp_path)
            analyzer = analyzer_class(temp_path)

            # Line 5 (x = 1) is module-level — not inside any function
            syntax = {'type': 'line', 'start_line': 5, 'end_line': None}
            result = _extract_by_syntax(analyzer, ':5', syntax)

            # Falls back to context window — result has a lines:N-M name
            assert result is not None
            assert result['line_start'] <= 5 <= result['line_end']
        finally:
            os.unlink(temp_path)

    def test_route_to_hierarchical_with_treesitter(self):
        """Test routing to hierarchical extraction with TreeSitter."""
        # Create a Python file with class and method
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write('class Foo:\n    def bar(self):\n        pass\n')
            f.flush()
            temp_path = f.name

        try:
            from reveal.registry import get_analyzer
            analyzer_class = get_analyzer(temp_path)
            analyzer = analyzer_class(temp_path)

            syntax = {'type': 'hierarchical'}
            result = _extract_by_syntax(analyzer, 'Foo.bar', syntax)

            assert result is not None
            assert 'bar' in result['name']
        finally:
            os.unlink(temp_path)

    def test_hierarchical_without_treesitter_asks_the_analyzer_by_name(self):
        """A dotted element on a non-tree-sitter analyzer is not a member path
        it can walk; the analyzer's own by-name extractor gets the literal name
        (BACK-1400: a YAML/JSON key `db.url` used to be "not found")."""
        analyzer = Mock(spec=['tree', 'extract_element'])
        analyzer.tree = None
        analyzer.extract_element.side_effect = (
            lambda kind, name: {'name': name} if kind == 'function' else None)

        result = _extract_by_syntax(analyzer, 'db.url', {'type': 'hierarchical'})

        assert result == {'name': 'db.url'}
        analyzer.extract_element.assert_any_call('function', 'db.url')

    def test_route_to_name_based_extraction(self):
        """Test routing to name-based extraction."""
        analyzer = Mock()
        analyzer.tree = None
        analyzer.extract_by_selector = None  # code analyzer: no selector method
        analyzer.extract_element.return_value = {
            'name': 'my_func',
            'line_start': 10,
            'line_end': 20,
            'source': 'def my_func(): pass'
        }

        syntax = {'type': 'name'}
        result = _extract_by_syntax(analyzer, 'my_func', syntax)

        assert result is not None
        assert result['name'] == 'my_func'


# ============================================================================
# Task #3: Test grep fallback and error paths
# (lines 155, 182, 195-199, 210-230, 250-251)
# ============================================================================

class TestGrepFallback:
    """Test grep fallback when TreeSitter unavailable."""

    def test_try_grep_extraction_finds_function(self):
        """Test _try_grep_extraction successfully finds function."""
        analyzer = Mock()
        analyzer.extract_by_selector = None  # code analyzer: no selector method
        analyzer.extract_element.side_effect = [
            None,  # function type - not found
            {'name': 'my_class', 'line_start': 1, 'line_end': 10, 'source': 'class'},  # class type - found
        ]

        result = _try_grep_extraction(analyzer, 'my_class')

        assert result is not None
        assert result['name'] == 'my_class'

    def test_try_grep_extraction_returns_none_when_not_found(self):
        """Test _try_grep_extraction returns None when element not found."""
        analyzer = Mock()
        analyzer.extract_by_selector = None  # code analyzer: no selector method
        analyzer.extract_element.return_value = None

        result = _try_grep_extraction(analyzer, 'nonexistent')

        assert result is None

    def test_extract_by_name_uses_grep_fallback(self):
        """Test _extract_by_name falls back to grep when TreeSitter unavailable."""
        analyzer = Mock()
        analyzer.tree = None
        analyzer.extract_by_selector = None  # code analyzer: no selector method
        analyzer.extract_element.return_value = {
            'name': 'found_func',
            'line_start': 5,
            'line_end': 10,
            'source': 'def found_func(): pass'
        }

        result = _extract_by_name(analyzer, 'found_func')

        assert result is not None
        assert result['name'] == 'found_func'

    def test_try_treesitter_returns_none_when_not_found(self):
        """Test _try_treesitter_extraction returns None when element not found."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write('def other_func():\n    pass\n')
            f.flush()
            temp_path = f.name

        try:
            from reveal.registry import get_analyzer
            analyzer_class = get_analyzer(temp_path)
            analyzer = analyzer_class(temp_path)

            result = _try_treesitter_extraction(analyzer, 'nonexistent_func')

            assert result is None
        finally:
            os.unlink(temp_path)


class TestErrorHandling:
    """Test error handling and error messages."""

    def test_handle_ordinal_error_with_type(self, capsys):
        """Test error message for typed ordinal extraction failure."""
        analyzer = Mock()
        analyzer.path = '/tmp/test.py'

        syntax = {'type': 'ordinal', 'ordinal': 5, 'element_type': 'function'}
        _handle_extraction_error(analyzer, 'function:5', syntax)

        captured = capsys.readouterr()
        assert 'No function #5 found' in captured.err
        assert '/tmp/test.py' in captured.err # noqa: win-path — analyzer.path is str, not Path; output is unchanged

    def test_handle_ordinal_error_without_type(self, capsys):
        """Test error message for plain ordinal extraction failure."""
        analyzer = Mock()
        analyzer.path = '/tmp/test.py'

        syntax = {'type': 'ordinal', 'ordinal': 3, 'element_type': None}
        _handle_extraction_error(analyzer, '@3', syntax)

        captured = capsys.readouterr()
        assert 'No element #3 found' in captured.err
        assert '/tmp/test.py' in captured.err # noqa: win-path — analyzer.path is str, not Path; output is unchanged

    def test_handle_line_error(self, capsys):
        """Test error message for line extraction failure."""
        analyzer = Mock()
        analyzer.path = '/tmp/test.py'

        syntax = {'type': 'line', 'start_line': 42, 'end_line': None}
        _handle_extraction_error(analyzer, ':42', syntax)

        captured = capsys.readouterr()
        assert 'No element found at line 42' in captured.err
        assert '/tmp/test.py' in captured.err # noqa: win-path — analyzer.path is str, not Path; output is unchanged

    def test_handle_hierarchical_error(self, capsys):
        """Test error message for hierarchical extraction failure."""
        analyzer = Mock()
        analyzer.path = '/tmp/test.py'

        syntax = {'type': 'hierarchical'}
        _handle_extraction_error(analyzer, 'MyClass.my_method', syntax)

        captured = capsys.readouterr()
        assert "Element 'MyClass.my_method' not found" in captured.err
        assert "Looking for 'my_method' within 'MyClass'" in captured.err

    def test_handle_name_error(self, capsys):
        """Test error message for name-based extraction failure."""
        analyzer = Mock()
        analyzer.path = '/tmp/test.py'

        syntax = {'type': 'name'}
        _handle_extraction_error(analyzer, 'my_func', syntax)

        captured = capsys.readouterr()
        assert "Element 'my_func' not found" in captured.err
        assert '/tmp/test.py' in captured.err # noqa: win-path — analyzer.path is str, not Path; output is unchanged

    def test_extract_element_exits_on_failure(self):
        """Test extract_element exits with code 1 when element not found."""
        analyzer = Mock()
        analyzer.path = '/tmp/test.py'
        analyzer.tree = None
        analyzer.extract_by_selector = None  # code analyzer: no selector method
        analyzer.extract_element.return_value = None
        analyzer.get_structure.return_value = {}  # outline fallback (BACK-1411) lists nothing

        with pytest.raises(SystemExit) as exc_info:
            extract_element(analyzer, 'nonexistent', 'human')

        assert exc_info.value.code == 2


# ============================================================================
# Task #4: Test hierarchical extraction (lines 268-308)
# ============================================================================

class TestHierarchicalExtraction:
    """Test _extract_hierarchical_element (Class.method syntax)."""

    def test_hierarchical_multi_level(self):
        """Outer.Inner.method resolves (BACK-1400: AGENT_HELP documented it, the
        code only took two levels); a wrong outer name does not."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write('class Outer:\n    class Inner:\n        def deep(): pass\n'
                    'class Other:\n    class Inner:\n        def deep(): pass\n')
            f.flush()
            temp_path = f.name

        try:
            from reveal.registry import get_analyzer
            analyzer_class = get_analyzer(temp_path)
            analyzer = analyzer_class(temp_path)

            result = _extract_hierarchical_element(analyzer, 'Other.Inner.deep')
            assert (result['line_start'], 'candidates' in result) == (6, False)
            assert _extract_hierarchical_element(analyzer, 'Nope.Inner.deep') is None
        finally:
            os.unlink(temp_path)

    def test_hierarchical_parent_not_found(self):
        """Test hierarchical extraction when parent class not found."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write('class RealClass:\n    def method(self): pass\n')
            f.flush()
            temp_path = f.name

        try:
            from reveal.registry import get_analyzer
            analyzer_class = get_analyzer(temp_path)
            analyzer = analyzer_class(temp_path)

            result = _extract_hierarchical_element(analyzer, 'FakeClass.method')
            assert result is None
        finally:
            os.unlink(temp_path)

    def test_hierarchical_child_not_found(self):
        """Test hierarchical extraction when child method not found."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write('class MyClass:\n    def real_method(self): pass\n')
            f.flush()
            temp_path = f.name

        try:
            from reveal.registry import get_analyzer
            analyzer_class = get_analyzer(temp_path)
            analyzer = analyzer_class(temp_path)

            result = _extract_hierarchical_element(analyzer, 'MyClass.fake_method')
            assert result is None
        finally:
            os.unlink(temp_path)

    def test_hierarchical_successful_extraction(self):
        """Test successful hierarchical extraction of nested method."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write('class MyClass:\n    def my_method(self):\n        return 42\n')
            f.flush()
            temp_path = f.name

        try:
            from reveal.registry import get_analyzer
            analyzer_class = get_analyzer(temp_path)
            analyzer = analyzer_class(temp_path)

            result = _extract_hierarchical_element(analyzer, 'MyClass.my_method')
            assert result is not None
            assert 'my_method' in result['name']
            assert result['line_start'] >= 1
            assert 'def my_method' in result['source']
        finally:
            os.unlink(temp_path)

    def test_hierarchical_ruby_instance_method(self):
        """Ruby `class Foo ... def bar` — BACK-451/477: 'class' was missing
        from PARENT_NODE_TYPES entirely, so Class.method always failed for
        Ruby regardless of the child method's node kind."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.rb', delete=False) as f:
            f.write('class Batch\n  def process(y)\n    y * 2\n  end\nend\n')
            f.flush()
            temp_path = f.name

        try:
            from reveal.registry import get_analyzer
            analyzer_class = get_analyzer(temp_path)
            analyzer = analyzer_class(temp_path)

            result = _extract_hierarchical_element(analyzer, 'Batch.process')
            assert result is not None
            assert 'process' in result['name']
            assert 'def process' in result['source']
        finally:
            os.unlink(temp_path)

    def test_hierarchical_ruby_class_method(self):
        """Ruby `def self.bar` parses to 'singleton_method', a distinct node
        kind from instance methods' 'method' — BACK-451/477: neither was in
        CHILD_NODE_TYPES, so `Batch.run`-style class methods (the common
        factory/class-method idiom) were unreachable even after 'class' is
        added to PARENT_NODE_TYPES."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.rb', delete=False) as f:
            f.write('class Batch\n  def self.run(x)\n    x + 1\n  end\nend\n')
            f.flush()
            temp_path = f.name

        try:
            from reveal.registry import get_analyzer
            analyzer_class = get_analyzer(temp_path)
            analyzer = analyzer_class(temp_path)

            result = _extract_hierarchical_element(analyzer, 'Batch.run')
            assert result is not None
            assert 'run' in result['name']
            assert 'def self.run' in result['source']
        finally:
            os.unlink(temp_path)

    def test_hierarchical_go_pointer_receiver_method(self):
        """Go `func (b *Batch) Run(...)` — BACK-451: Go has no Class.method
        OOP shape at all; the method_declaration is a top-level node, not an
        AST child of the struct, so the generic PARENT_NODE_TYPES/
        CHILD_NODE_TYPES containment walk can never find it. Matched instead
        by receiver-type text (unwrapping the `*Batch` pointer_type)."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.go', delete=False) as f:
            f.write(
                'package sample\n\n'
                'type Batch struct {\n\tTotal int\n}\n\n'
                'func (b *Batch) Run(items []int) {\n\tb.Total = len(items)\n}\n'
            )
            f.flush()
            temp_path = f.name

        try:
            from reveal.registry import get_analyzer
            analyzer_class = get_analyzer(temp_path)
            analyzer = analyzer_class(temp_path)

            result = _extract_hierarchical_element(analyzer, 'Batch.Run')
            assert result is not None
            assert 'Run' in result['name']
            assert 'func (b *Batch) Run' in result['source']
        finally:
            os.unlink(temp_path)

    def test_hierarchical_go_value_receiver_method(self):
        """Go value receiver `func (c Counter) Value()` — no pointer_type to
        unwrap, the receiver's type_identifier is a direct child."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.go', delete=False) as f:
            f.write(
                'package sample\n\n'
                'type Counter struct {\n\tN int\n}\n\n'
                'func (c Counter) Value() int {\n\treturn c.N\n}\n'
            )
            f.flush()
            temp_path = f.name

        try:
            from reveal.registry import get_analyzer
            analyzer_class = get_analyzer(temp_path)
            analyzer = analyzer_class(temp_path)

            result = _extract_hierarchical_element(analyzer, 'Counter.Value')
            assert result is not None
            assert 'Value' in result['name']
            assert 'func (c Counter) Value' in result['source']
        finally:
            os.unlink(temp_path)

    def test_hierarchical_go_wrong_receiver_type_not_found(self):
        """A method name that exists, but not on the named receiver type,
        must not match — receiver-type text has to be exact."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.go', delete=False) as f:
            f.write(
                'package sample\n\n'
                'type Batch struct {\n\tTotal int\n}\n\n'
                'func (b *Batch) Run(items []int) {\n\tb.Total = len(items)\n}\n'
            )
            f.flush()
            temp_path = f.name

        try:
            from reveal.registry import get_analyzer
            analyzer_class = get_analyzer(temp_path)
            analyzer = analyzer_class(temp_path)

            result = _extract_hierarchical_element(analyzer, 'Wrong.Run')
            assert result is None
        finally:
            os.unlink(temp_path)

    def test_hierarchical_go_free_function_unaffected(self):
        """A free (non-receiver) function with the same name as a receiver
        method must not be matched by the Go receiver-method fallback —
        Class.method syntax should only ever resolve the receiver method."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.go', delete=False) as f:
            f.write(
                'package sample\n\n'
                'func Run(order string) string {\n\treturn order\n}\n\n'
                'type Batch struct {\n\tTotal int\n}\n\n'
                'func (b *Batch) Run(items []int) {\n\tb.Total = len(items)\n}\n'
            )
            f.flush()
            temp_path = f.name

        try:
            from reveal.registry import get_analyzer
            analyzer_class = get_analyzer(temp_path)
            analyzer = analyzer_class(temp_path)

            result = _extract_hierarchical_element(analyzer, 'Batch.Run')
            assert result is not None
            assert 'func (b *Batch) Run' in result['source']
        finally:
            os.unlink(temp_path)

    def test_hierarchical_go_nav_flag_lookup_matches_element_extraction(self):
        """`--loopmap`/`--fanout`/etc. resolve Class.method via a *separate*
        by-name path (file_handler._find_element_node), not this module's
        _extract_hierarchical_element — BACK-530 precedent showed the two
        can drift. Both must resolve Go receiver methods identically."""
        from reveal.file_handler import _find_element_node

        with tempfile.NamedTemporaryFile(mode='w', suffix='.go', delete=False) as f:
            f.write(
                'package sample\n\n'
                'type Batch struct {\n\tTotal int\n}\n\n'
                'func (b *Batch) Run(items []int) {\n\tb.Total = len(items)\n}\n'
            )
            f.flush()
            temp_path = f.name

        try:
            from reveal.registry import get_analyzer
            analyzer_class = get_analyzer(temp_path)
            analyzer = analyzer_class(temp_path)

            node = _find_element_node(analyzer, 'Batch.Run')
            assert node is not None
            assert analyzer._get_node_name(node) == 'Run'
        finally:
            os.unlink(temp_path)


# ============================================================================
# Task #5: Test line-based extraction (lines 330-361, 441-460)
# ============================================================================

class TestLineBasedExtraction:
    """Test line-based element extraction."""

    def test_extract_element_at_line_markdown_analyzer(self):
        """Test _extract_element_at_line routes to markdown extraction for .md files."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.md', delete=False) as f:
            f.write('# Heading 1\nSome content\n\n# Heading 2\nMore content\n')
            f.flush()
            temp_path = f.name

        try:
            from reveal.registry import get_analyzer
            analyzer_class = get_analyzer(temp_path)
            analyzer = analyzer_class(temp_path)

            # Should route to markdown section extraction
            result = _extract_element_at_line(analyzer, 2)
            assert result is not None
            assert 'Heading 1' in result['name']
        finally:
            os.unlink(temp_path)

    def test_extract_element_at_line_non_treesitter(self):
        """Test _extract_element_at_line with non-TreeSitter analyzer."""
        analyzer = Mock()
        analyzer.tree = None

        result = _extract_element_at_line(analyzer, 10)
        assert result is None

    def test_extract_element_at_line_no_match(self):
        """Test _extract_element_at_line returns None when no element contains target line."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            # Function on lines 1-2, then module-level code on line 4
            f.write('def func():\n    pass\n\n# Comment only\n')
            f.flush()
            temp_path = f.name

        try:
            from reveal.registry import get_analyzer
            analyzer_class = get_analyzer(temp_path)
            analyzer = analyzer_class(temp_path)

            # Line 4 is module-level — not inside any function or class
            result = _extract_element_at_line(analyzer, 4)
            assert result is None
        finally:
            os.unlink(temp_path)

    def test_extract_line_range_invalid_start(self):
        """Test _extract_line_range with invalid start line."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write('line1\nline2\nline3\n')
            f.flush()
            temp_path = f.name

        try:
            analyzer = Mock()
            analyzer.path = temp_path

            result = _extract_line_range(analyzer, 0, 2)  # start_line < 1
            assert result is None
        finally:
            os.unlink(temp_path)

    def test_extract_line_range_invalid_end(self):
        """Test _extract_line_range clamps end line to actual file length."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write('line1\nline2\nline3\n')
            f.flush()
            temp_path = f.name

        try:
            analyzer = Mock()
            analyzer.path = temp_path

            # end_line > len(lines) should clamp to file length, not fail
            result = _extract_line_range(analyzer, 1, 100)
            assert result is not None
            assert result['line_start'] == 1
            assert result['line_end'] == 3  # clamped to actual file length
            assert result['source'] == 'line1\nline2\nline3'
        finally:
            os.unlink(temp_path)

    def test_extract_line_range_exception_handling(self):
        """Test _extract_line_range handles file read exceptions."""
        analyzer = Mock()
        analyzer.path = '/nonexistent/path/file.py'

        result = _extract_line_range(analyzer, 1, 10)
        assert result is None

    def test_extract_line_range_clamps_end_beyond_file(self):
        """Test _extract_line_range clamps end_line to file length (BACK-001 fallback)."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write('a = 1\nb = 2\nc = 3\n')
            f.flush()
            temp_path = f.name

        try:
            analyzer = Mock()
            analyzer.path = temp_path
            # Context window may extend past EOF — should clamp gracefully
            result = _extract_line_range(analyzer, 1, 9999)
            assert result is not None
            assert result['line_end'] == 3
        finally:
            os.unlink(temp_path)


# ============================================================================
# Task #6: Test markdown section extraction (lines 381-422)
# ============================================================================

class TestMarkdownSectionExtraction:
    """Test _extract_markdown_section_at_line for markdown files."""

    def test_markdown_no_headings(self):
        """Test markdown extraction with no headings returns None."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.md', delete=False) as f:
            f.write('Just plain text\nNo headings here\n')
            f.flush()
            temp_path = f.name

        try:
            from reveal.registry import get_analyzer
            analyzer_class = get_analyzer(temp_path)
            analyzer = analyzer_class(temp_path)

            result = _extract_markdown_section_at_line(analyzer, 2)
            assert result is None
        finally:
            os.unlink(temp_path)

    def test_markdown_target_before_first_heading(self):
        """Test markdown extraction when target line is before first heading."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.md', delete=False) as f:
            f.write('Intro text\n\n# First Heading\nContent\n')
            f.flush()
            temp_path = f.name

        try:
            from reveal.registry import get_analyzer
            analyzer_class = get_analyzer(temp_path)
            analyzer = analyzer_class(temp_path)

            # Line 1 is before the first heading
            result = _extract_markdown_section_at_line(analyzer, 1)
            assert result is None
        finally:
            os.unlink(temp_path)

    def test_markdown_section_middle(self):
        """Test markdown extraction finds correct section in middle of file."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.md', delete=False) as f:
            f.write('# Heading 1\nContent 1\n\n# Heading 2\nContent 2\nMore content\n\n# Heading 3\n')
            f.flush()
            temp_path = f.name

        try:
            from reveal.registry import get_analyzer
            analyzer_class = get_analyzer(temp_path)
            analyzer = analyzer_class(temp_path)

            # Line 5 is in "Heading 2" section
            result = _extract_markdown_section_at_line(analyzer, 5)
            assert result is not None
            assert 'Heading 2' in result['name']
            assert result['line_start'] == 4  # "# Heading 2" line
        finally:
            os.unlink(temp_path)

    def test_markdown_section_end_calculation(self):
        """Test markdown section end is calculated correctly."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.md', delete=False) as f:
            f.write('# H1\nLine 2\nLine 3\n\n## H1.1\nLine 6\n\n# H2\nLine 9\n')
            f.flush()
            temp_path = f.name

        try:
            from reveal.registry import get_analyzer
            analyzer_class = get_analyzer(temp_path)
            analyzer = analyzer_class(temp_path)

            # Target line 2 (in H1 section which ends before H2)
            result = _extract_markdown_section_at_line(analyzer, 2)
            assert result is not None
            assert 'H1' in result['name']
            # H1 section should end at line 7 (before "# H2")
            assert result['line_end'] == 7
        finally:
            os.unlink(temp_path)


# ============================================================================
# Task #7: Test ordinal edge cases (lines 503-504, 535, 550, 579)
# ============================================================================

class TestOrdinalEdgeCases:
    """Test edge cases in ordinal extraction helpers."""

    def test_get_analyzer_structure_exception(self):
        """Test _get_analyzer_structure handles exceptions."""
        analyzer = Mock()
        analyzer.get_structure.side_effect = Exception("Parse error")

        result = _get_analyzer_structure(analyzer)
        assert result is None

    def test_determine_target_category_no_match(self):
        """Test _determine_target_category returns None when no match."""
        structure = {'functions': [], 'classes': []}

        # Unknown element type
        result = _determine_target_category(structure, 'nonexistent_type')
        assert result is None

        # Empty structure
        result = _determine_target_category({}, 'function')
        assert result is None

    def test_determine_target_category_no_categories_with_items(self):
        """Test _determine_target_category returns None when structure has no categories with items."""
        structure = {
            'functions': [],
            'classes': [],
            'imports': 'not_a_list',  # Invalid type
        }

        # No element_type specified, all categories empty or invalid
        result = _determine_target_category(structure, None)
        assert result is None

    def test_get_category_items_invalid(self):
        """Test _get_category_items returns None for invalid data."""
        structure = {'functions': 'not_a_list'}

        result = _get_category_items(structure, 'functions')
        assert result is None

        # Missing category
        result = _get_category_items(structure, 'classes')
        assert result is None

    def test_determine_target_category_skips_non_dict_list(self):
        """BACK-667: a list-of-strings category (e.g. CSV's 'columns') must not
        be picked by the 'any category with items' fallback — it has no dict
        shape for downstream ordinal extraction to sort/build from."""
        structure = {
            'columns': ['id', 'name', 'age'],  # bare strings, not dicts
            'schema': [{'name': 'id', 'type': 'integer'}],
        }

        result = _determine_target_category(structure, None)
        assert result == 'schema'

    def test_get_category_items_skips_non_dict_entries(self):
        """BACK-667: non-dict entries must be filtered out rather than crashing
        the sort on .get()."""
        structure = {'mixed': ['bare_string', {'name': 'a', 'line': 2}]}

        result = _get_category_items(structure, 'mixed')
        assert result == [{'name': 'a', 'line': 2}]

    def test_ordinal_extraction_on_csv_schema(self):
        """BACK-667 end-to-end: '@N' on a CSV file resolves via 'schema', not a
        crash or the wrong 'columns' category."""
        from reveal.analyzers.csv_analyzer import CsvAnalyzer

        with tempfile.NamedTemporaryFile(mode='w', suffix='.csv', delete=False) as f:
            f.write('id,name,age\n1,alice,30\n2,bob,25\n')
            f.flush()
            temp_path = f.name

        try:
            analyzer = CsvAnalyzer(temp_path)
            result = _extract_ordinal_element(analyzer, 2, None)

            assert result is not None
            assert result['name'] == 'name'
        finally:
            os.unlink(temp_path)

    def test_build_element_non_treesitter_source(self):
        """Test _build_element_from_item with non-TreeSitter analyzer."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write('def func1():\n    pass\n\ndef func2():\n    pass\n')
            f.flush()
            temp_path = f.name

        try:
            # Use a mock analyzer without TreeSitter
            analyzer = Mock()
            analyzer.path = temp_path
            analyzer._detected_encoding = 'utf-8'
            analyzer.tree = None

            item = {'name': 'func1', 'line': 1, 'line_end': 2}
            result = _build_element_from_item(analyzer, item, 'functions', 1)

            assert result is not None
            assert result['name'] == 'func1'
            assert 'def func1' in result['source']
        finally:
            os.unlink(temp_path)


# ============================================================================
# Task #8: Test output formats (lines 625-626, 639-641)
# ============================================================================

class TestOutputFormats:
    """Test _output_result with different output formats."""

    def test_output_json_format(self, capsys):
        """Test _output_result with JSON format."""
        analyzer = Mock()
        analyzer.path = '/tmp/test.py'

        result = {
            'name': 'my_func',
            'line_start': 10,
            'line_end': 15,
            'source': 'def my_func():\n    pass'
        }

        _output_result(analyzer, result, 'my_func', 'json')

        captured = capsys.readouterr()
        assert '"name": "my_func"' in captured.out or '"name":"my_func"' in captured.out
        assert '"line_start": 10' in captured.out or '"line_start":10' in captured.out

    def test_output_grep_format(self, capsys):
        """Test _output_result with grep format."""
        analyzer = Mock()
        analyzer.path = '/tmp/test.py'

        result = {
            'name': 'my_func',
            'line_start': 10,
            'line_end': 12,
            'source': 'def my_func():\n    pass\n    return 42'
        }

        _output_result(analyzer, result, 'my_func', 'grep')

        captured = capsys.readouterr()
        # Grep format: path:line_num:content
        assert '/tmp/test.py:10:' in captured.out # noqa: win-path — analyzer.path is str, not Path; output is unchanged
        assert '/tmp/test.py:11:' in captured.out # noqa: win-path — analyzer.path is str, not Path; output is unchanged

    def test_output_get_element_style_data_dict(self, capsys):
        """BACK-666: get_element()-style results (e.g. CSV row lookup) have no
        'source'/'line_start' — text mode must render the data dict, not fall
        through to the source-span renderer with empty defaults."""
        analyzer = Mock()
        analyzer.path = '/tmp/test.csv'

        result = {'row_number': 3, 'data': {'id': '3', 'name': 'carol'}}

        _output_result(analyzer, result, '3', 'text')

        captured = capsys.readouterr()
        assert 'row 3' in captured.out
        assert 'id: 3' in captured.out
        assert 'name: carol' in captured.out


# ============================================================================
# UX-12: exact-match hint + _print_available_names (BACK-118)
# ============================================================================

class TestHandleExtractionErrorHints:
    """Test hint messages in the else branch of _handle_extraction_error."""

    def test_ux12_hint_shown_for_simple_name(self, capsys):
        """Code extraction exact-match hint fires when no | in element name."""
        analyzer = Mock()
        analyzer.path = '/tmp/deploy.sh'
        analyzer.get_structure.return_value = {}

        _handle_extraction_error(analyzer, 'staging', {'type': 'name'})

        captured = capsys.readouterr()
        assert 'Code extraction matches exact names' in captured.err
        assert "--grep 'staging'" in captured.err
        assert '--search' not in captured.err  # --search is a name filter, not content search
        assert '/tmp/deploy.sh' in captured.err # noqa: win-path — analyzer.path is str, not Path; output is unchanged

    def test_ux12_hint_not_shown_when_pipe_in_element(self, capsys):
        """Pipe hint fires instead of exact-match hint when | is in element."""
        analyzer = Mock()
        analyzer.path = '/tmp/doc.md'
        analyzer.get_structure.return_value = {}

        _handle_extraction_error(analyzer, 'Open Issues|Action Items', {'type': 'name'})

        captured = capsys.readouterr()
        assert 'Code extraction' not in captured.err
        assert "'|' pattern matches headings only" in captured.err

    def test_pipe_hint_suggests_search_with_first_term(self, capsys):
        """Pipe hint --grep suggestion uses first term before |."""
        analyzer = Mock()
        analyzer.path = '/tmp/doc.md'
        analyzer.get_structure.return_value = {}

        _handle_extraction_error(analyzer, 'Open Issues|Closed', {'type': 'name'})

        captured = capsys.readouterr()
        assert "--grep 'Open Issues'" in captured.err

    def test_ux12_hint_search_uses_full_element_name(self, capsys):
        """--grep suggestion uses the full element name, not a substring."""
        analyzer = Mock()
        analyzer.path = '/tmp/script.py'
        analyzer.get_structure.return_value = {}

        _handle_extraction_error(analyzer, 'deploy_to_staging', {'type': 'name'})

        captured = capsys.readouterr()
        assert "--grep 'deploy_to_staging'" in captured.err


class TestPrintAvailableNames:
    """Test _print_available_names output via _handle_extraction_error."""

    def test_available_names_printed_from_functions(self, capsys):
        """Functions in structure appear in Available: line."""
        analyzer = Mock()
        analyzer.path = '/tmp/test.py'
        analyzer.get_structure.return_value = {
            'functions': [
                {'name': 'foo'},
                {'name': 'bar'},
            ]
        }
        _handle_extraction_error(analyzer, 'missing', {'type': 'name'})

        captured = capsys.readouterr()
        assert 'Available:' in captured.err
        assert 'foo' in captured.err
        assert 'bar' in captured.err

    def test_available_names_printed_from_classes(self, capsys):
        """Classes appear in Available: line."""
        analyzer = Mock()
        analyzer.path = '/tmp/test.py'
        analyzer.get_structure.return_value = {
            'classes': [{'name': 'MyClass'}],
        }
        _handle_extraction_error(analyzer, 'missing', {'type': 'name'})

        captured = capsys.readouterr()
        assert 'MyClass' in captured.err

    def test_available_names_capped_at_10(self, capsys):
        """More than 10 names shows truncation suffix."""
        analyzer = Mock()
        analyzer.path = '/tmp/test.py'
        analyzer.get_structure.return_value = {
            'functions': [{'name': f'func_{i}'} for i in range(15)],
        }
        _handle_extraction_error(analyzer, 'missing', {'type': 'name'})

        captured = capsys.readouterr()
        assert 'and 5 more' in captured.err

    def test_no_available_line_when_structure_empty(self, capsys):
        """Available: line not shown when structure has no names."""
        analyzer = Mock()
        analyzer.path = '/tmp/test.py'
        analyzer.get_structure.return_value = {}

        _handle_extraction_error(analyzer, 'missing', {'type': 'name'})

        captured = capsys.readouterr()
        assert 'Available:' not in captured.err

    def test_no_available_line_when_get_structure_raises(self, capsys):
        """Exception in get_structure is silently swallowed."""
        analyzer = Mock()
        analyzer.path = '/tmp/test.py'
        analyzer.get_structure.side_effect = RuntimeError('broken')

        # Should not raise
        _handle_extraction_error(analyzer, 'missing', {'type': 'name'})

        captured = capsys.readouterr()
        assert 'Available:' not in captured.err
        assert 'Error:' in captured.err  # the not-found error still prints

    def test_non_dict_items_skipped(self, capsys):
        """Non-dict items in structure lists don't crash or appear."""
        analyzer = Mock()
        analyzer.path = '/tmp/test.py'
        analyzer.get_structure.return_value = {
            'functions': ['not_a_dict', {'name': 'real_func'}],
        }
        _handle_extraction_error(analyzer, 'missing', {'type': 'name'})

        captured = capsys.readouterr()
        assert 'real_func' in captured.err
        assert 'not_a_dict' not in captured.err

    def test_available_names_are_distinct(self, capsys):
        """Same-named items (overloads, same-named methods) list once."""
        analyzer = Mock()
        analyzer.path = '/tmp/test.py'
        analyzer.get_structure.return_value = {
            'functions': [{'name': 'bar'}, {'name': 'bar'}, {'name': 'qux'}],
            'methods': [{'name': 'bar'}],
        }
        _handle_extraction_error(analyzer, 'missing', {'type': 'name'})

        available = [l for l in capsys.readouterr().err.splitlines() if l.startswith('Available:')]
        assert available == ['Available: bar, qux']

    def test_typo_gets_did_you_mean(self, capsys):
        analyzer = Mock()
        analyzer.path = '/tmp/test.py'
        analyzer.get_structure.return_value = {'functions': [{'name': 'process_order'}, {'name': 'zzz'}]}

        _handle_extraction_error(analyzer, 'proces_order', {'type': 'name'})

        assert 'Did you mean: process_order?' in capsys.readouterr().err

    def test_a_partial_name_gets_did_you_mean(self, capsys):
        """A prefix or fragment of a real name (load for load_config) is the commonest miss; difflib alone skips it."""
        analyzer = Mock()
        analyzer.path = '/tmp/test.py'
        analyzer.get_structure.return_value = {'functions': [
            {'name': 'unrelated'}, {'name': 'load_config'}, {'name': 'reload_config_cache'}, {'name': 'zzz'}]}

        _handle_extraction_error(analyzer, 'load', {'type': 'name'})

        assert 'Did you mean: load_config, reload_config_cache?' in capsys.readouterr().err

    def test_no_did_you_mean_for_unrelated_name(self, capsys):
        analyzer = Mock()
        analyzer.path = '/tmp/test.py'
        analyzer.get_structure.return_value = {'functions': [{'name': 'process_order'}]}

        _handle_extraction_error(analyzer, 'xyzzy', {'type': 'name'})

        assert 'Did you mean' not in capsys.readouterr().err


# ============================================================================
# BACK-1422: `:N` past EOF is an error; the "Nearby" hint names a real element
# ============================================================================

FOUR_ELEMENTS = (
    'def pop():\n    return 1\n'
    '\n'
    'def bar():\n    return 2\n'
    '\n\n'
    'class K:\n    def m(self):\n        return 3\n'
)


@pytest.fixture
def py_file(tmp_path):
    path = tmp_path / 'sample.py'
    path.write_text(FOUR_ELEMENTS, encoding='utf-8')
    return path


def _run_extract(path, element, capsys):
    from reveal.registry import get_analyzer
    from reveal.display.element import extract_element
    analyzer = get_analyzer(str(path))(str(path))
    # Breadcrumbs on explicitly: by default they are off when stdout is not a
    # TTY (as under capsys), unless a user config turns them on -- so without
    # this the hint tests passed only on a machine with such a config.
    config = Mock()
    config.is_breadcrumbs_enabled.return_value = True
    try:
        extract_element(analyzer, element, 'text', config=config)
        code = 0
    except SystemExit as e:
        code = e.code
    captured = capsys.readouterr()
    return code, captured.out, captured.err


class TestLinePastEof:
    def test_bare_line_past_eof_is_an_error(self, py_file, capsys):
        code, out, err = _run_extract(py_file, ':50', capsys)
        assert code == 2
        assert out == ''
        assert 'past the end' in err and '(10 lines)' in err

    def test_bare_integer_past_eof_is_an_error(self, py_file, capsys):
        code, out, err = _run_extract(py_file, '50', capsys)
        assert code == 2 and 'past the end' in err

    def test_range_entirely_past_eof_is_an_error(self, py_file, capsys):
        code, _, err = _run_extract(py_file, ':50-60', capsys)
        assert code == 2 and 'past the end' in err

    def test_range_straddling_eof_still_clamps(self, py_file, capsys):
        code, out, _ = _run_extract(py_file, ':9-60', capsys)
        assert code == 0 and 'lines:9-10' in out

    def test_last_line_still_resolves(self, py_file, capsys):
        code, out, _ = _run_extract(py_file, ':10', capsys)
        assert code == 0 and '| m' in out

    def test_blank_line_between_elements_still_gives_context_window(self, py_file, capsys):
        code, out, _ = _run_extract(py_file, ':3', capsys)
        assert code == 0 and out.strip()


class TestNextElementHint:
    def _hint(self, out):
        import re
        m = re.search(r'Nearby: reveal \S+ :(\d+)  # Next element', out)
        return int(m.group(1)) if m else None

    def test_hint_is_the_next_outline_element_not_arithmetic(self, py_file, capsys):
        _, out, _ = _run_extract(py_file, 'pop', capsys)
        assert self._hint(out) == 4  # `def bar`, not pop's end + 5

    def test_hint_round_trips_to_that_element(self, py_file, capsys):
        _, out, _ = _run_extract(py_file, 'bar', capsys)
        line = self._hint(out)
        assert line == 8
        _, out2, _ = _run_extract(py_file, f':{line}', capsys)
        assert '| K' in out2

    def test_last_element_has_no_hint(self, py_file, capsys):
        _, out, _ = _run_extract(py_file, 'K', capsys)
        assert 'Next element' not in out

    def test_hint_never_points_past_eof(self, tmp_path, capsys):
        path = tmp_path / 'tiny.py'
        path.write_text('def pop():\n    return 1\n\ndef bar():\n    return 2\n', encoding='utf-8')
        _, out, _ = _run_extract(path, 'pop', capsys)
        assert self._hint(out) == 4
        _, out, _ = _run_extract(path, 'bar', capsys)
        assert 'Next element' not in out


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
