"""Phase 2 call graph tests: AST adapter surface.

Tests that calls/called_by propagate through create_element_dict.
"""

import os
import tempfile
import textwrap
import unittest
from typing import Dict, Any

import pytest

from reveal.adapters.ast.adapter import AstAdapter
from reveal.adapters.ast.analysis import create_element_dict

# BACK-1149: component-layer test -- single adapter/module in isolation, no subprocess/CLI/MCP
pytestmark = pytest.mark.component


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _write_temp(code: str, suffix: str = '.py') -> str:
    f = tempfile.NamedTemporaryFile(mode='w', suffix=suffix, delete=False, encoding='utf-8')
    f.write(code)
    f.flush()
    f.close()
    return f.name


def _query(path: str, query_string: str) -> Dict[str, Any]:
    adapter = AstAdapter(path, query_string)
    return adapter.get_structure()


def _results_by_name(path: str, query_string: str) -> Dict[str, Dict]:
    s = _query(path, query_string)
    return {r['name']: r for r in s.get('results', [])}


# ---------------------------------------------------------------------------
# A module whose functions call each other
# ---------------------------------------------------------------------------

SAMPLE_CODE = """
def tokenize(s):
    return s.split()

def parse(text):
    tokens = tokenize(text)
    return tokens

def run(data):
    result = parse(data)
    return result

def main():
    run("hello")
    parse("test")
"""


# ---------------------------------------------------------------------------
# Integration: calls/called_by in result elements
# ---------------------------------------------------------------------------

class TestCallFieldsPropagation(unittest.TestCase):

    def setUp(self):
        self.path = _write_temp(SAMPLE_CODE)

    def tearDown(self):
        os.unlink(self.path)

    def test_calls_field_present(self):
        fns = _results_by_name(self.path, 'type=function')
        self.assertIn('calls', fns['parse'])
        self.assertIn('tokenize', fns['parse']['calls'])

    def test_called_by_field_present(self):
        fns = _results_by_name(self.path, 'type=function')
        self.assertIn('called_by', fns['parse'])
        self.assertIn('run', fns['parse']['called_by'])
        self.assertIn('main', fns['parse']['called_by'])

    def test_leaf_function_empty_called_by(self):
        fns = _results_by_name(self.path, 'type=function')
        self.assertEqual(fns['main']['called_by'], [])


# ---------------------------------------------------------------------------
# Integration: show=calls mode
# ---------------------------------------------------------------------------

class TestShowCallsMode(unittest.TestCase):

    def setUp(self):
        self.path = _write_temp(SAMPLE_CODE)

    def tearDown(self):
        os.unlink(self.path)

    def test_show_mode_set(self):
        adapter = AstAdapter(self.path, 'show=calls')
        self.assertEqual(adapter.show_mode, 'calls')

    def test_show_calls_returns_functions(self):
        """show=calls with no other filter still returns all functions."""
        s = _query(self.path, 'show=calls&type=function')
        names = {r['name'] for r in s.get('results', [])}
        self.assertIn('main', names)
        self.assertIn('parse', names)

    def test_show_calls_combined_with_filter(self):
        """show=calls + name filter narrows results normally."""
        s = _query(self.path, 'show=calls&name=parse')
        names = [r['name'] for r in s.get('results', [])]
        self.assertEqual(names, ['parse'])


# ---------------------------------------------------------------------------
# Integration: builtins filtering in ast:// adapter
# ---------------------------------------------------------------------------

class TestBuiltinsFiltering(unittest.TestCase):

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        # Write a Python file that calls both user-defined and builtin functions
        code = textwrap.dedent("""\
            def process(items):
                result = []
                for item in items:
                    result.append(validate(item))
                return result

            def validate(item):
                return len(item) > 0
        """)
        self.py_file = os.path.join(self.tmpdir, 'sample.py')
        with open(self.py_file, 'w') as f:
            f.write(code)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _get_calls_for(self, fn_name: str, query_string: str = '') -> list:
        adapter = AstAdapter(self.py_file, query_string)
        data = adapter.get_structure()
        results = data.get('results', [])
        for elem in results:
            if elem.get('name') == fn_name:
                return elem.get('calls', [])
        return []

    def test_builtins_filtered_by_default(self):
        """len/append should not appear in calls by default."""
        calls = self._get_calls_for('process')
        self.assertNotIn('append', calls)  # list method — a builtin
        self.assertNotIn('len', calls)

    def test_user_calls_preserved(self):
        """User-defined function calls should survive filtering."""
        calls = self._get_calls_for('process')
        self.assertIn('validate', calls)

    def test_builtins_shown_with_param(self):
        """?builtins=true should restore builtin calls in output."""
        calls = self._get_calls_for('validate', 'builtins=true')
        self.assertIn('len', calls)

    def test_include_builtins_false_attribute(self):
        adapter = AstAdapter(self.py_file, 'builtins=false')
        self.assertFalse(adapter.include_builtins)

    def test_include_builtins_true_attribute(self):
        adapter = AstAdapter(self.py_file, 'builtins=true')
        self.assertTrue(adapter.include_builtins)


if __name__ == '__main__':
    unittest.main()
