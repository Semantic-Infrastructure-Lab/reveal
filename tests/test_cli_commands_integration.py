"""Integration tests for CLI commands.

Tests CLI commands end-to-end using subprocess to ensure they work
in real-world usage, not just when functions are called directly.
"""

import unittest
import subprocess
import sys
from pathlib import Path
from conftest import _run_reveal_direct

import pytest

# BACK-1149: exercises reveal.main's CLI entry point via conftest's _run_reveal_direct/subprocess
pytestmark = pytest.mark.cli


class TestCLICommandsIntegration(unittest.TestCase):
    """Integration tests for reveal CLI commands."""

    def run_reveal_command(self, *args):
        """Run reveal command and return result."""
        cmd = [sys.executable, "-m", "reveal.main"] + list(args)
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding='utf-8',
            timeout=30
        )
        return result

    def test_rules_command_works(self):
        """Test `reveal help://rules` (was --rules) doesn't crash.

        This is the specific bug we fixed: TypeError when file_patterns=None.
        """
        result = self.run_reveal_command("help://rules")

        # Should exit successfully
        self.assertEqual(
            result.returncode, 0,
            f"reveal help://rules failed:\nstdout: {result.stdout}\nstderr: {result.stderr}"
        )

        # Should show rule codes
        self.assertIn('B001', result.stdout)
        self.assertIn('I001', result.stdout)
        self.assertIn('Total:', result.stdout)

        # Should not have TypeError
        self.assertNotIn('TypeError', result.stderr)
        self.assertNotIn('can only join an iterable', result.stderr)

    def test_rules_command_shows_categories(self):
        """Test `reveal help://rules` shows organized categories."""
        result = self.run_reveal_command("help://rules")

        self.assertEqual(result.returncode, 0)

        # Should show category headers
        self.assertIn('## B (', result.stdout)  # Bugs
        self.assertIn('## I (', result.stdout)  # Imports
        self.assertIn('## C (', result.stdout)  # Complexity

    def test_explain_rule_command_works(self):
        """Test `reveal help://rules/CODE` works."""
        result = self.run_reveal_command("help://rules/B001")

        self.assertEqual(
            result.returncode, 0,
            f"reveal help://rules/B001 failed:\nstdout: {result.stdout}\nstderr: {result.stderr}"
        )

        # Should explain the rule
        self.assertIn('B001', result.stdout)

    def test_explain_nonexistent_rule_fails_gracefully(self):
        """Test `reveal help://rules/CODE` with invalid code."""
        result = self.run_reveal_command("help://rules/X999")

        self.assertEqual(result.returncode, 2)  # an invalid request (D6)
        # Error message goes to stderr
        self.assertIn('not found', result.stderr.lower())

    def test_languages_command_works(self):
        """Test `reveal help://languages` works."""
        result = self.run_reveal_command("help://languages")

        self.assertEqual(
            result.returncode, 0,
            f"reveal help://languages failed:\nstdout: {result.stdout}\nstderr: {result.stderr}"
        )

        # Should list languages
        self.assertIn('python', result.stdout.lower())

    def test_list_schemas_command_works(self):
        """Test `reveal help://schema` lists the built-in schemas."""
        result = self.run_reveal_command("help://schema")

        self.assertEqual(
            result.returncode, 0,
            f"reveal help://schema failed:\nstdout: {result.stdout}\nstderr: {result.stderr}"
        )

        # Should list schemas
        self.assertIn('Built-in Schemas', result.stdout)
        for name in ('hugo', 'jekyll', 'mkdocs', 'obsidian', 'session'):
            self.assertIn(f'**{name}**', result.stdout)

    def test_version_command_works(self):
        """Test `reveal --version` command works."""
        result = self.run_reveal_command("--version")

        self.assertEqual(
            result.returncode, 0,
            f"reveal --version failed:\nstdout: {result.stdout}\nstderr: {result.stderr}"
        )

        # Should show version number
        self.assertRegex(result.stdout, r'\d+\.\d+\.\d+')

    def test_help_command_works(self):
        """Test `reveal --help` command works."""
        result = self.run_reveal_command("--help")

        self.assertEqual(
            result.returncode, 0,
            f"reveal --help failed:\nstdout: {result.stdout}\nstderr: {result.stderr}"
        )

        # Should show usage information
        self.assertIn('usage:', result.stdout.lower())
        self.assertIn('reveal', result.stdout.lower())


class TestCLIWithFilesIntegration(unittest.TestCase):
    """Integration tests for reveal with actual files."""

    def run_reveal_on_file(self, file_path, *args):
        """Run reveal on a file and return result."""
        cmd = [sys.executable, "-m", "reveal.main", str(file_path)] + list(args)
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding='utf-8',
            timeout=30
        )
        return result

    def test_check_on_test_file_works(self):
        """Test `reveal check <file>` works and exits 0 or 1 without crashing."""
        import tempfile as _tmp, os as _os
        with _tmp.NamedTemporaryFile(suffix='.py', mode='w', delete=False) as f:
            f.write(
                'import os\n'
                'import sys\n\n'
                'def compute(x):\n'
                '    return x * 2\n'
            )
            target = f.name
        try:
            result = _run_reveal_direct("check", target)
            self.assertIn(
                result.returncode, [0, 1],
                f"reveal check failed with unexpected code {result.returncode}:\n"
                f"stdout: {result.stdout}\nstderr: {result.stderr}"
            )
            self.assertNotIn('TypeError', result.stderr)
            self.assertNotIn('Traceback', result.stderr)
        finally:
            _os.unlink(target)

    def test_check_subcommand_exits_1_with_violations(self):
        """reveal check <file> must exit 1 when violations are found."""
        import tempfile as _tmp, os as _os
        with _tmp.NamedTemporaryFile(suffix='.py', mode='w', delete=False) as f:
            f.write('def add(a, b):\n    try:\n        return a + b\n    except:\n        return None\n')
            target = f.name
        try:
            result = _run_reveal_direct("check", target)
            self.assertEqual(
                result.returncode, 1,
                f"Expected exit 1 (violations found), got {result.returncode}:\n"
                f"stdout: {result.stdout}\nstderr: {result.stderr}"
            )
            self.assertNotIn('Traceback', result.stderr)
        finally:
            _os.unlink(target)

    def test_check_subcommand_exits_0_no_violations(self):
        """reveal check <file> must exit 0 when no violations are found."""
        import tempfile, os
        with tempfile.NamedTemporaryFile(suffix='.py', mode='w', delete=False) as f:
            f.write('def add(a, b):\n    return a + b\n')
            clean_file = f.name
        try:
            result = _run_reveal_direct("check", clean_file)
            self.assertEqual(
                result.returncode, 0,
                f"Expected exit 0 (no violations), got {result.returncode}:\n"
                f"stdout: {result.stdout}\nstderr: {result.stderr}"
            )
        finally:
            os.unlink(clean_file)

    def test_stdin_check_exits_1_with_violations(self):
        """git diff --name-only | reveal --stdin --check must exit 1 when violations found."""
        import tempfile, os
        from io import StringIO
        from contextlib import redirect_stdout, redirect_stderr
        from reveal.main import main

        with tempfile.NamedTemporaryFile(suffix='.py', mode='w', delete=False) as f:
            f.write('def add(a, b):\n    try:\n        return a + b\n    except:\n        return None\n')
            dirty_file = f.name
        original_stdin = sys.stdin
        try:
            sys.argv = ['reveal', '--stdin', '--check']
            sys.stdin = StringIO(dirty_file + '\n')
            buf_out, buf_err = StringIO(), StringIO()
            rc = 0
            with redirect_stdout(buf_out), redirect_stderr(buf_err):
                try:
                    main()
                except SystemExit as e:
                    rc = e.code if isinstance(e.code, int) else 0
            self.assertEqual(
                rc, 1,
                f"Expected exit 1 (violations found via stdin), got {rc}:\n"
                f"stdout: {buf_out.getvalue()}\nstderr: {buf_err.getvalue()}"
            )
            self.assertNotIn('Traceback', buf_err.getvalue())
        finally:
            sys.stdin = original_stdin
            os.unlink(dirty_file)

    def test_stdin_check_exits_0_no_violations(self):
        """reveal --stdin --check must exit 0 when no violations found in any file."""
        import tempfile, os
        from io import StringIO
        from contextlib import redirect_stdout, redirect_stderr
        from reveal.main import main

        with tempfile.NamedTemporaryFile(suffix='.py', mode='w', delete=False) as f:
            f.write('def add(a, b):\n    return a + b\n')
            clean_file = f.name
        original_stdin = sys.stdin
        try:
            sys.argv = ['reveal', '--stdin', '--check']
            sys.stdin = StringIO(clean_file + '\n')
            buf_out, buf_err = StringIO(), StringIO()
            rc = 0
            with redirect_stdout(buf_out), redirect_stderr(buf_err):
                try:
                    main()
                except SystemExit as e:
                    rc = e.code if isinstance(e.code, int) else 0
            self.assertEqual(
                rc, 0,
                f"Expected exit 0 (no violations via stdin), got {rc}:\n"
                f"stdout: {buf_out.getvalue()}\nstderr: {buf_err.getvalue()}"
            )
        finally:
            sys.stdin = original_stdin
            os.unlink(clean_file)

    def test_outline_on_test_file_works(self):
        """Test `reveal <file> --outline` works."""
        # Use this test file itself
        test_file = Path(__file__)

        result = self.run_reveal_on_file(test_file, "--outline")

        # Should exit successfully
        self.assertEqual(
            result.returncode, 0,
            f"reveal --outline failed:\nstdout: {result.stdout}\nstderr: {result.stderr}"
        )

        # Should show structure (test classes will be listed)
        self.assertIn('TestCLI', result.stdout)

    def test_outline_with_class_method_syntax(self):
        """reveal file.py ClassName.method_name --view flow should work."""
        import tempfile
        import os
        code = (
            'class MyProcessor:\n'
            '    def run(self, items):\n'
            '        for item in items:\n'
            '            if item:\n'
            '                print(item)\n'
            '        return items\n'
        )
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write(code)
            temp_file = f.name
        try:
            result = self.run_reveal_on_file(temp_file, 'MyProcessor.run', '--view', 'flow')
            self.assertEqual(
                result.returncode, 0,
                f'Class.method --view flow failed:\nstdout: {result.stdout}\nstderr: {result.stderr}',
            )
            self.assertIn('run', result.stdout)
        finally:
            os.unlink(temp_file)

    def test_outline_with_class_method_not_found_shows_hint(self):
        """reveal file.py Class.bad_method --view flow should show Class.method hint."""
        import tempfile
        import os
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write('class Foo:\n    def bar(self): pass\n')
            temp_file = f.name
        try:
            result = self.run_reveal_on_file(temp_file, 'Foo.missing', '--view', 'flow')
            self.assertEqual(result.returncode, 2)
            self.assertIn('Class.method', result.stderr)
        finally:
            os.unlink(temp_file)

    def test_nav_dispatch_scope_with_line_ref(self):
        """reveal file.py :LINE --scope should print scope chain and exit 0."""
        import tempfile
        import os
        # Line 4 is inside `if` inside `for` — scope chain should show both blocks
        code = (
            'def process(items):\n'
            '    for item in items:\n'
            '        if item:\n'
            '            print(item)\n'
        )
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write(code)
            temp_file = f.name
        try:
            result = self.run_reveal_on_file(temp_file, ':4', '--scope')
            self.assertEqual(
                result.returncode, 0,
                f'--scope with :LINE failed:\nstdout: {result.stdout}\nstderr: {result.stderr}',
            )
            self.assertIn('L4', result.stdout)
        finally:
            os.unlink(temp_file)

    def test_nav_dispatch_scope_without_element_exits_error(self):
        """reveal file.py --scope (no element) is an invalid request: exit 2 with a clear error (D6, BACK-2627 E9)."""
        import tempfile
        import os
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write('def foo(): pass\n')
            temp_file = f.name
        try:
            result = self.run_reveal_on_file(temp_file, '--scope')
            self.assertEqual(result.returncode, 2)
            self.assertIn('--scope', result.stderr)
        finally:
            os.unlink(temp_file)

    def test_nav_dispatch_outline_with_element_is_control_flow(self):
        """reveal file.py myfunc --view flow should produce nav control-flow output, not file-level tree."""
        import tempfile
        import os
        code = (
            'def process(items):\n'
            '    for item in items:\n'
            '        if item:\n'
            '            print(item)\n'
            '    return items\n'
        )
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write(code)
            temp_file = f.name
        try:
            result = self.run_reveal_on_file(temp_file, 'process', '--view', 'flow')
            self.assertEqual(
                result.returncode, 0,
                f'element --view flow failed:\nstdout: {result.stdout}\nstderr: {result.stderr}',
            )
            # Nav outline renders branch/loop keywords in uppercase, not just the function name
            self.assertIn('FOR', result.stdout)
            self.assertIn('IF', result.stdout)
        finally:
            os.unlink(temp_file)


class TestParseLineRange(unittest.TestCase):
    """Unit tests for _parse_line_range edge cases."""

    def setUp(self):
        from reveal.file_handler import _parse_line_range
        self.parse = _parse_line_range

    def test_valid_range(self):
        self.assertEqual(self.parse('10-20', 1, 100), (10, 20))

    def test_single_number_uses_default_end(self):
        self.assertEqual(self.parse('15', 1, 100), (15, 100))

    def test_negative_number_falls_back_to_defaults(self):
        # Negative numbers don't match \d+ regex → falls through to defaults
        self.assertEqual(self.parse('-5', 1, 100), (1, 100))

    def test_start_greater_than_end_returned_as_is(self):
        # _parse_line_range does not validate ordering — callers are responsible
        self.assertEqual(self.parse('50-10', 1, 100), (50, 10))

    def test_out_of_bounds_returned_as_is(self):
        # Values beyond function bounds are returned without clamping
        self.assertEqual(self.parse('1-9999', 10, 50), (1, 9999))

    def test_invalid_string_falls_back_to_defaults(self):
        self.assertEqual(self.parse('abc', 5, 20), (5, 20))

    def test_empty_string_falls_back_to_defaults(self):
        self.assertEqual(self.parse('', 5, 20), (5, 20))


if __name__ == '__main__':
    unittest.main()
