"""Tests for @file syntax feature (Issue #17).

Tests reading URIs/paths from a file using @filename syntax:
    reveal @domains.txt --check
"""

import unittest
import tempfile
import os
from unittest.mock import patch
from conftest import _run_reveal_direct

import pytest

# BACK-1149: exercises reveal.main's CLI entry point via conftest._run_reveal_direct/subprocess
pytestmark = pytest.mark.cli


class TestAtFileSyntax(unittest.TestCase):
    """Test @file syntax for reading URIs from files."""

    def run_reveal(self, *args):
        """Run reveal in-process (no subprocess overhead)."""
        return _run_reveal_direct(*args)

    def test_at_file_with_paths(self):
        """@file should process file paths from file."""
        # Create temp files to analyze
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write('def hello():\n    pass\n')
            py_file = f.name

        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
            f.write('{"name": "test"}')
            json_file = f.name

        # Create file list
        with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False) as f:
            f.write(f'{py_file}\n{json_file}\n')
            list_file = f.name

        try:
            result = self.run_reveal(f'@{list_file}')
            self.assertEqual(result.returncode, 0, f"Failed with: {result.stderr}")
            # Should process both files
            self.assertIn('hello', result.stdout)
            self.assertIn('name', result.stdout)
        finally:
            os.unlink(py_file)
            os.unlink(json_file)
            os.unlink(list_file)

    def test_at_file_with_comments(self):
        """@file should skip comment lines (starting with #)."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write('def hello():\n    pass\n')
            py_file = f.name

        with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False) as f:
            f.write(f'# This is a comment\n{py_file}\n# Another comment\n')
            list_file = f.name

        try:
            result = self.run_reveal(f'@{list_file}')
            self.assertEqual(result.returncode, 0, f"Failed with: {result.stderr}")
            self.assertIn('hello', result.stdout)
        finally:
            os.unlink(py_file)
            os.unlink(list_file)

    def test_at_file_with_blank_lines(self):
        """@file should skip blank lines."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write('def hello():\n    pass\n')
            py_file = f.name

        with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False) as f:
            f.write(f'\n\n{py_file}\n\n\n')
            list_file = f.name

        try:
            result = self.run_reveal(f'@{list_file}')
            self.assertEqual(result.returncode, 0, f"Failed with: {result.stderr}")
            self.assertIn('hello', result.stdout)
        finally:
            os.unlink(py_file)
            os.unlink(list_file)

    def test_at_file_not_found(self):
        """@file should error on missing file."""
        result = self.run_reveal('@/nonexistent/file.txt')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('File not found', result.stderr)

    def test_at_file_empty(self):
        """@file should error on empty file."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False) as f:
            f.write('')  # Empty file
            list_file = f.name

        try:
            result = self.run_reveal(f'@{list_file}')
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('No URIs found', result.stderr)
        finally:
            os.unlink(list_file)

    def test_at_file_with_only_comments(self):
        """@file with only comments should error."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False) as f:
            f.write('# Comment 1\n# Comment 2\n')
            list_file = f.name

        try:
            result = self.run_reveal(f'@{list_file}')
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('No URIs found', result.stderr)
        finally:
            os.unlink(list_file)

    def test_at_file_with_missing_path(self):
        """@file should warn on missing files in list and continue."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write('def hello():\n    pass\n')
            py_file = f.name

        with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False) as f:
            f.write(f'/nonexistent/file.py\n{py_file}\n')
            list_file = f.name

        try:
            result = self.run_reveal(f'@{list_file}')
            # Should succeed (exits 0) despite missing file
            self.assertEqual(result.returncode, 0, f"Failed with: {result.stderr}")
            # Should warn about missing file
            self.assertIn('not found', result.stderr)
            # Should process the valid file
            self.assertIn('hello', result.stdout)
        finally:
            os.unlink(py_file)
            os.unlink(list_file)

    def test_at_file_with_uris(self):
        """@file should handle URI syntax (env://)."""
        # HOME is unset on Windows, and a failed URI now fails the run (BACK-1556),
        # so the second variable is one the test sets on every OS.
        with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False) as f:
            f.write('env://PATH\nenv://REVEAL_AT_FILE_TEST\n')
            list_file = f.name

        try:
            with patch.dict(os.environ, {'REVEAL_AT_FILE_TEST': '1'}):
                result = self.run_reveal(f'@{list_file}')
            self.assertEqual(result.returncode, 0, f"Failed with: {result.stderr}")
            # Should show env var info
            # PATH or HOME should be in output (actual values)
        finally:
            os.unlink(list_file)

    def test_at_file_directory_warning(self):
        """@file should warn on directory paths and skip them."""
        temp_dir = tempfile.mkdtemp()
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write('def hello():\n    pass\n')
            py_file = f.name

        with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False) as f:
            f.write(f'{temp_dir}\n{py_file}\n')
            list_file = f.name

        try:
            result = self.run_reveal(f'@{list_file}')
            self.assertEqual(result.returncode, 0, f"Failed with: {result.stderr}")
            # Should warn about directory
            self.assertIn('directory', result.stderr)
            # Should process the file
            self.assertIn('hello', result.stdout)
        finally:
            os.unlink(py_file)
            os.unlink(list_file)
            os.rmdir(temp_dir)


class TestAtFileWithFlags(unittest.TestCase):
    """Test @file syntax combined with CLI flags."""

    def run_reveal(self, *args):
        """Run reveal in-process (no subprocess overhead)."""
        return _run_reveal_direct(*args)

    def test_at_file_check_exits_1_with_violations(self):
        """@file --check must exit 1 when any listed file has violations."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write('def add(a, b):\n    try:\n        return a + b\n    except:\n        return None\n')
            dirty_file = f.name

        with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False) as f:
            f.write(f'{dirty_file}\n')
            list_file = f.name

        try:
            result = self.run_reveal(f'@{list_file}', '--check')
            self.assertEqual(
                result.returncode, 1,
                f"Expected exit 1 (violations found), got {result.returncode}:\n"
                f"stdout: {result.stdout}\nstderr: {result.stderr}"
            )
            self.assertNotIn('Traceback', result.stderr)
        finally:
            os.unlink(dirty_file)
            os.unlink(list_file)

    def test_at_file_check_exits_0_no_violations(self):
        """@file --check must exit 0 when no listed file has violations."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write('def add(a, b):\n    return a + b\n')
            clean_file = f.name

        with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False) as f:
            f.write(f'{clean_file}\n')
            list_file = f.name

        try:
            result = self.run_reveal(f'@{list_file}', '--check')
            self.assertEqual(
                result.returncode, 0,
                f"Expected exit 0 (no violations), got {result.returncode}:\n"
                f"stdout: {result.stdout}\nstderr: {result.stderr}"
            )
        finally:
            os.unlink(clean_file)
            os.unlink(list_file)

    def test_at_file_with_json_format(self):
        """@file should work with --format=json."""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write('def hello():\n    pass\n')
            py_file = f.name

        with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False) as f:
            f.write(f'{py_file}\n')
            list_file = f.name

        try:
            result = self.run_reveal(f'@{list_file}', '--format=json')
            self.assertEqual(result.returncode, 0, f"Failed with: {result.stderr}")
            # Output should be valid JSON structure
            import json
            # May have multiple JSON objects for multiple files
            self.assertIn('"hello"', result.stdout)
        finally:
            os.unlink(py_file)
            os.unlink(list_file)


class TestAtFileBatchEquivalence(unittest.TestCase):
    """BACK-062, BACK-3054: ``@file --format json`` answers the list as one ``batch`` document, as ``--stdin`` does."""

    # Variables these tests set, not HOME/USER/SHELL/TERM: Windows has none of those, so
    # there the URIs failed and assertions about their lines held vacuously.
    VARS = ('REVEAL_AT_FILE_B', 'REVEAL_AT_FILE_C', 'REVEAL_AT_FILE_D', 'REVEAL_AT_FILE_E')

    def setUp(self):
        env = patch.dict(os.environ, {name: '1' for name in self.VARS})
        env.start()
        self.addCleanup(env.stop)

    def run_reveal(self, *args):
        """Run reveal in-process (no subprocess overhead)."""
        return _run_reveal_direct(*args)

    def _document(self, lines, *flags):
        import json
        with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False) as f:
            f.write(''.join(f'{line}\n' for line in lines))
            list_file = f.name
        try:
            result = self.run_reveal(f'@{list_file}', '--format', 'json', *flags)
        finally:
            os.unlink(list_file)
        return result, json.loads(result.stdout)

    def test_at_file_json_is_one_batch_document(self):
        result, doc = self._document(['env://PATH', 'env://REVEAL_AT_FILE_B'])
        self.assertEqual(doc['type'], 'batch')
        self.assertEqual(doc['summary']['total'], 2)
        self.assertEqual([e['request'] for e in doc['results']], ['env://PATH', 'env://REVEAL_AT_FILE_B'])
        self.assertEqual(result.returncode, doc['overall_exit'])

    def test_at_file_json_counts_every_line(self):
        _, doc = self._document(['env://PATH', 'env://REVEAL_AT_FILE_B', 'env://REVEAL_AT_FILE_C'])
        self.assertEqual(doc['summary']['total'], 3)

    def test_at_file_summary_drops_the_entries(self):
        """BACK-060: --summary must NOT emit one entry per request (counts only)."""
        _, doc = self._document(['env://PATH', 'env://REVEAL_AT_FILE_B', 'env://REVEAL_AT_FILE_C',
                                 'env://REVEAL_AT_FILE_D', 'env://REVEAL_AT_FILE_E'], '--summary')
        self.assertNotIn('results', doc)
        self.assertEqual(doc['summary']['total'], 5)

    def test_at_file_without_summary_keeps_every_entry(self):
        _, doc = self._document(['env://PATH', 'env://REVEAL_AT_FILE_B'])
        self.assertEqual(len(doc['results']), 2)


if __name__ == '__main__':
    unittest.main()
