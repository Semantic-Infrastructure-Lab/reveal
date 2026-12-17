"""Tests for the public Python SDK (reveal.api).

Covers: structure(), element(), query(), check()
"""
import textwrap
from pathlib import Path

import pytest

import reveal
from reveal.api import analyze, check, element, query

# BACK-1149: component-layer test -- single module in isolation, no subprocess/CLI/MCP/network
pytestmark = pytest.mark.component


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _write_py(tmp_path: Path, name: str, src: str) -> Path:
    p = tmp_path / name
    p.write_text(textwrap.dedent(src))
    return p


# ---------------------------------------------------------------------------
# analyze()
# ---------------------------------------------------------------------------

class TestAnalyze:
    def test_contains_function(self, tmp_path):
        f = _write_py(tmp_path, "mod.py", """\
            def greet(name):
                return f"Hello, {name}"
        """)
        result = analyze(str(f))
        # Collect all names across all list-valued sections of the outline (keys vary by analyzer); analyze returns
        # the CLI's document, the outline under "structure" (BACK-2325)
        all_names = [
            item.get("name", "")
            for items in result["structure"].values()
            if isinstance(items, list)
            for item in items
            if isinstance(item, dict)
        ]
        assert "greet" in all_names

    def test_contains_class(self, tmp_path):
        f = _write_py(tmp_path, "mod.py", """\
            class Foo:
                pass
        """)
        result = analyze(str(f))
        all_names = [
            item.get("name", "")
            for items in result["structure"].values()
            if isinstance(items, list)
            for item in items
            if isinstance(item, dict)
        ]
        assert "Foo" in all_names

    def test_file_not_found_raises(self):
        with pytest.raises(FileNotFoundError):
            analyze("/no/such/file.py")

    def test_no_analyzer_raises(self, tmp_path):
        f = tmp_path / "data.unknownext12345"
        f.write_bytes(b"\x00binary\x00")  # binary: a text file reads as plain text (BACK-3027)
        # A RequestValidationError (still a ValueError) with the CLI's message (BACK-2325)
        with pytest.raises(ValueError, match="No analyzer found for file"):
            analyze(str(f))


# ---------------------------------------------------------------------------
# element()
# ---------------------------------------------------------------------------

class TestElement:
    def test_returns_function_source(self, tmp_path):
        f = _write_py(tmp_path, "mod.py", """\
            def add(a, b):
                return a + b
        """)
        result = element(str(f), "add")
        assert result is not None
        assert "add" in result.get("content", "")

    def test_a_missing_element_raises_element_not_found(self, tmp_path):
        from reveal.errors import ElementNotFoundError
        f = _write_py(tmp_path, "mod.py", "x = 1\n")
        with pytest.raises(ElementNotFoundError, match="Element 'nonexistent_function_xyz' not found"):
            element(str(f), "nonexistent_function_xyz")

    def test_file_not_found_raises(self):
        with pytest.raises(FileNotFoundError):
            element("/no/such/file.py", "foo")

    def test_no_analyzer_raises(self, tmp_path):
        f = tmp_path / "data.unknownext12345"
        f.write_bytes(b"\x00binary\x00")  # binary: a text file reads as plain text (BACK-3027)
        with pytest.raises(ValueError, match="No analyzer found for file"):  # the CLI's RequestValidationError
            element(str(f), "foo")


# ---------------------------------------------------------------------------
# query()
# ---------------------------------------------------------------------------

class TestQuery:
    def test_ast_uri_returns_dict(self, tmp_path):
        _write_py(tmp_path, "mod.py", """\
            def foo():
                pass
            class Bar:
                pass
        """)
        result = query("ast", f"{tmp_path}/")
        assert isinstance(result, dict)

    def test_invalid_uri_raises(self):
        # A word without '://' is read as a noun (BACK-2717); one that is not a noun names both forms.
        with pytest.raises(ValueError, match="neither a noun nor a URI"):
            query("not-a-uri")

    def test_unsupported_scheme_raises(self):
        with pytest.raises(ValueError, match="Unsupported URI scheme"):
            query("xyzscheme://something")

    def test_env_uri(self):
        """env:// adapter returns a dict containing real env vars."""
        result = query("env://")
        assert isinstance(result, dict)
        assert len(result) > 0  # must surface actual environment content


# ---------------------------------------------------------------------------
# check()
# ---------------------------------------------------------------------------

class TestCheck:
    def test_returns_list(self, tmp_path):
        f = _write_py(tmp_path, "mod.py", "x = 1\n")
        result = check(str(f))
        assert isinstance(result, list)

    def test_detects_long_line(self, tmp_path):
        f = _write_py(tmp_path, "mod.py", "x = " + "a" * 120 + "\n")
        result = check(str(f), select=["E501"])
        codes = [d.rule_code for d in result]
        assert "E501" in codes

    def test_select_filters_rules(self, tmp_path):
        # A very long line should trigger E501 but not appear when selecting C
        f = _write_py(tmp_path, "mod.py", "x = " + "a" * 120 + "\n")
        result = check(str(f), select=["C"])
        codes = [d.rule_code for d in result]
        assert "E501" not in codes

    def test_ignore_suppresses_rule(self, tmp_path):
        f = _write_py(tmp_path, "mod.py", "x = " + "a" * 120 + "\n")
        result = check(str(f), ignore=["E501"])
        codes = [d.rule_code for d in result]
        assert "E501" not in codes

    def test_detection_has_expected_attrs(self, tmp_path):
        f = _write_py(tmp_path, "mod.py", "x = " + "a" * 120 + "\n")
        result = check(str(f), select=["E501"])
        assert result  # at least one detection
        d = result[0]
        assert hasattr(d, "rule_code")
        assert hasattr(d, "message")
        assert hasattr(d, "line")
        assert hasattr(d, "severity")

    def test_to_dict_serializable(self, tmp_path):
        f = _write_py(tmp_path, "mod.py", "x = " + "a" * 120 + "\n")
        result = check(str(f), select=["E501"])
        for d in result:
            serialized = d.to_dict()
            assert isinstance(serialized, dict)
            assert "rule_code" in serialized

    def test_file_not_found_raises(self):
        with pytest.raises(FileNotFoundError):
            check("/no/such/file.py")



# ---------------------------------------------------------------------------
# Public package-root exports (reveal.analyze, .element, .query, .check)
# ---------------------------------------------------------------------------

class TestPublicApiExports:
    """Verify all four public functions are re-exported from the package root and work end-to-end."""

    def test_all_functions_exported(self, tmp_path):
        f = _write_py(tmp_path, "mod.py", "def greet(name): return name\n")
        path = str(f)

        all_names = [
            item.get("name")
            for items in reveal.analyze(path)["structure"].values()
            if isinstance(items, list)
            for item in items
            if isinstance(item, dict)
        ]
        assert "greet" in all_names

        elem = reveal.element(path, "greet")
        assert elem is not None
        assert "greet" in elem.get("content", "")

        query_result = reveal.query("ast", f"{tmp_path}/")
        assert isinstance(query_result, dict)
        assert len(query_result) > 0

        check_result = reveal.check(path)
        assert isinstance(check_result, list)
