"""V004: Test coverage gaps.

Validates that each analyzer has a corresponding test file.
Helps prevent untested analyzers from being deployed.

Example violation:
    - Analyzer: reveal/analyzers/newanalyzer.py
    - Missing: tests/test_newanalyzer.py
    - Result: No tests for this analyzer
"""

from typing import List, Dict, Any, Optional

from ..base import BaseRule, Detection, RulePrefix, Severity, RuleScope
from .utils import find_reveal_root, is_dev_checkout
from ...utils.path_utils import to_posix


class V004(BaseRule):
    """Validate that analyzers have corresponding test files."""

    code = "V004"
    scope = RuleScope.CROSS_FILE
    message = "Analyzer missing test file"
    category = RulePrefix.V
    severity = Severity.LOW  # Nice to have but not critical
    file_patterns = []  # No file-extension form; reveal:// self-check only
    uri_patterns = ['^reveal://.*']
    internal = True  # reveal-internal self-check, never applies to external user code
    # (e.g., tested via integration tests or shared test suites)
    EXEMPT_ANALYZERS = {
        '__init__',
        'base',
    }

    # Analyzers tested in shared test files
    # Format: {analyzer_name: shared_test_file_name}
    SHARED_TEST_FILES = {
        'bash': 'test_new_analyzers.py',
        'javascript': 'test_new_analyzers.py',
        'typescript': 'test_new_analyzers.py',
        'python': 'test_treesitter_utf8.py',  # Also in test_shebang_detection.py
        # BACK-662: not a registered analyzer itself, a mixin shared by
        # JavaScriptAnalyzer/TypeScriptAnalyzer's describe/it/test extraction —
        # exercised by TestBack334TestCallbacks there (plus JS-side coverage in
        # test_new_analyzers.py and the BACK-530 conformance-fixture audit).
        '_js_test_callbacks': 'test_typescript_react.py',
        # BACK-915: not a registered analyzer itself, a mixin shared by
        # JavaScriptAnalyzer/TypeScriptAnalyzer's extends/implements
        # extraction — exercised by test_typescript_react.py's TS/TSX
        # interface/extends tests plus plain-JS `class X extends Y` coverage
        # in test_new_analyzers.py.
        '_js_class_bases': 'test_typescript_react.py',
        # BACK-1093: not a registered analyzer itself, a shared per-
        # (language, adapter, signal) capability registry consulted by
        # depends:// and calls://'s confidence scoring — exercised by
        # test_capability_table.py (file kept singly-underscored to avoid
        # an awkward test__capability_table.py name).
        '_capability_table': 'test_capability_table.py',
        # BACK-1280: not a registered analyzer itself, the arrow/function-expression/
        # class-field mixin shared by JavaScriptAnalyzer/TypeScriptAnalyzer -- exercised
        # by test_js_function_values.py (singly-underscored, as above).
        '_js_function_values': 'test_js_function_values.py',
        # BACK-3554: not a registered analyzer itself, the helper that gives MarkdownAnalyzer's
        # ``related`` rows their line -- exercised by the ``--related`` rows of
        # test_every_grep_line_is_a_row_back3554.py (they fail with its line replaced).
        '_related_lines': 'test_every_grep_line_is_a_row_back3554.py',
    }

    def check(self,
              file_path: str,
              structure: Optional[Dict[str, Any]],
              content: str) -> List[Detection]:
        """Check for missing test files."""
        if not file_path.startswith('reveal://'):
            return []

        detections: List[Detection] = []

        # Find reveal root
        reveal_root = find_reveal_root()
        if not reveal_root:
            return self.unavailable("reveal source root unavailable")

        # Test coverage checks only make sense for dev checkouts
        # (installed packages don't have tests/ directory)
        if not is_dev_checkout(reveal_root):
            return self.not_applicable("requires a development checkout")

        # Find project root (parent of reveal/)
        project_root = reveal_root.parent
        tests_dir = project_root / 'tests'

        if not tests_dir.exists():
            # No tests directory at all - report once
            detections.append(self.create_detection(
                file_path=".",
                line=1,
                message="No tests/ directory found in project",
                suggestion="Create tests/ directory for test files",
                context=f"Expected: {tests_dir}"
            ))
            return detections

        # Get all analyzer files
        analyzers_dir = reveal_root / 'analyzers'
        if not analyzers_dir.exists():
            return self.unavailable("required source or documentation missing", analyzers_dir.as_posix())

        for analyzer_file in analyzers_dir.glob('*.py'):
            detection = self._check_analyzer_test_coverage(analyzer_file, tests_dir, reveal_root)
            if detection:
                detections.append(detection)

        return detections

    def _check_analyzer_test_coverage(self, analyzer_file, tests_dir, reveal_root):
        """Check if a single analyzer file has test coverage. Returns Detection or None."""
        analyzer_name = analyzer_file.stem
        if analyzer_name in self.EXEMPT_ANALYZERS:
            return None
        if analyzer_name in self.SHARED_TEST_FILES:
            if (tests_dir / self.SHARED_TEST_FILES[analyzer_name]).exists():
                return None
        expected = [
            tests_dir / f'test_{analyzer_name}.py',
            tests_dir / f'test_{analyzer_name}_analyzer.py',
        ]
        if any(tf.exists() for tf in expected):
            return None
        return self.create_detection(
            file_path=to_posix(analyzer_file.relative_to(reveal_root)),
            line=1,
            message=f"Analyzer '{analyzer_name}' has no test file",
            suggestion=f"Create tests/test_{analyzer_name}.py or add to shared test suite",
            context=f"Analyzer: {analyzer_file.name}"
        )
