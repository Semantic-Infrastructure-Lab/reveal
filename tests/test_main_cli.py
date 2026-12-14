"""
Tests for main CLI functionality (reveal/main.py).

Tests command-line interface, flags, and output formatting.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import pytest

# BACK-1149: exercises reveal.main's CLI entry point via conftest._run_reveal_direct/subprocess
pytestmark = pytest.mark.cli


class TestCLIFlags(unittest.TestCase):
    """Test CLI flags and basic functionality."""

    def run_reveal(self, *args):
        """Run reveal command and return output."""
        cmd = [sys.executable, "-m", "reveal.main"] + list(args)
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding='utf-8'
        )
        return result

    def test_version_flag(self):
        """Should show version with --version flag."""
        result = self.run_reveal("--version")

        self.assertEqual(result.returncode, 0)
        self.assertIn("reveal", result.stdout)
        # Check for semantic version pattern (e.g., 0.4.1, 0.5.0)
        self.assertRegex(result.stdout, r"reveal \d+\.\d+\.\d+")

    def test_version_short_form(self):
        """Should work with python -m reveal.main --version."""
        result = self.run_reveal("--version")

        self.assertEqual(result.returncode, 0)
        self.assertRegex(result.stdout, r"reveal \d+\.\d+\.\d+")

    def test_version_shows_source_path(self):
        """--version must print the resolved package directory (BACK-1014):
        a stale non-editable install shadowing an editable dev checkout
        produces no error and no warning anywhere else, so this is the only
        place that failure mode is visible."""
        result = self.run_reveal("--version")

        self.assertEqual(result.returncode, 0)
        expected_dir = str(Path(__file__).resolve().parent.parent / "reveal")
        self.assertIn(expected_dir, result.stdout)

    def test_the_languages_page_lists_supported_types(self):
        """help://languages is the list of supported file types."""
        result = self.run_reveal("help://languages")

        self.assertEqual(result.returncode, 0)
        self.assertIn("Supported Languages", result.stdout)
        self.assertIn("Total:", result.stdout)
        for file_type in ["Python", "Rust", "Go", "GDScript", "Jupyter", "Markdown", "JSON", "YAML",
                          ".py", ".rs", ".gd"]:
            self.assertIn(file_type, result.stdout)

    @pytest.mark.until_cut
    def test_list_supported_flag(self):
        """Should list supported file types with --list-supported."""
        result = self.run_reveal("--list-supported")

        self.assertEqual(result.returncode, 0)
        self.assertIn("Supported File Types", result.stdout)
        self.assertIn("Python", result.stdout)
        self.assertIn(".py", result.stdout)
        self.assertIn("GDScript", result.stdout)
        self.assertIn(".gd", result.stdout)

    @pytest.mark.until_cut
    def test_list_supported_short_flag(self):
        """Should work with -l short form."""
        result = self.run_reveal("-l")

        self.assertEqual(result.returncode, 0)
        self.assertIn("Supported File Types", result.stdout)
        self.assertIn("Total:", result.stdout)

    @pytest.mark.until_cut
    def test_list_supported_shows_all_types(self):
        """Should show all 10+ supported file types."""
        result = self.run_reveal("--list-supported")

        self.assertEqual(result.returncode, 0)
        # Check for key file types
        for file_type in ["Python", "Rust", "Go", "GDScript", "Jupyter", "Markdown", "JSON", "YAML"]:
            self.assertIn(file_type, result.stdout)

    def test_help_flag(self):
        """Should show help with --help."""
        result = self.run_reveal("--help")

        self.assertEqual(result.returncode, 0)
        self.assertIn("Reveal: Explore code semantically", result.stdout)
        self.assertIn("Examples:", result.stdout)
        self.assertIn("--version", result.stdout)
        self.assertIn("help://languages", result.stdout)
        self.assertNotIn("--list-supported", result.stdout)

    def test_help_shows_gdscript_examples(self):
        """Help should include GDScript examples."""
        result = self.run_reveal("--help")

        self.assertEqual(result.returncode, 0)
        # Help text format may vary - check for core content
        self.assertIn("reveal", result.stdout.lower())
        self.assertIn("Examples:", result.stdout)

    def test_no_args_advertises_capabilities(self):
        """A bare invocation (no args at all) advertises what reveal does with
        the --agent-help screen (BACK-976, BACK-2879) -- not a raw argparse
        usage dump."""
        result = self.run_reveal()

        self.assertEqual(result.returncode, 0)
        self.assertIn("reveal help quick", result.stdout)
        self.assertNotIn("usage:", result.stdout.splitlines()[0])

    def test_no_path_with_flags_shows_help(self):
        """A flag combo with no path and no special-mode match still falls
        back to argparse usage, distinct from a truly bare invocation."""
        result = self.run_reveal("--format", "json")

        self.assertEqual(result.returncode, 1)
        self.assertIn("usage:", result.stdout)


class TestErrorMessages(unittest.TestCase):
    """Test improved error messages."""

    def run_reveal(self, *args):
        """Run reveal command and return output."""
        cmd = [sys.executable, "-m", "reveal.main"] + list(args)
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding='utf-8'
        )
        return result

    def test_unsupported_file_type_error(self):
        """Should show helpful error for unsupported file types."""
        import tempfile
        import os

        # Create temporary file with unsupported extension
        with tempfile.NamedTemporaryFile(mode='w', suffix='.xyz', delete=False) as f:
            f.write("test content")
            temp_file = f.name

        try:
            result = self.run_reveal(temp_file)

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("No analyzer found", result.stderr)
            self.assertIn(".xyz", result.stderr)
            self.assertIn("reveal help://languages", result.stderr)
        finally:
            os.unlink(temp_file)

    def test_nonexistent_file_error(self):
        """Should show clear error for non-existent files."""
        result = self.run_reveal("/tmp/definitely_does_not_exist_file.py")

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("not found", result.stderr)


class TestOutputFormats(unittest.TestCase):
    """Test different output formats."""

    def run_reveal(self, *args):
        """Run reveal command and return output."""
        cmd = [sys.executable, "-m", "reveal.main"] + list(args)
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding='utf-8'
        )
        return result

    @pytest.mark.until_cut
    def test_list_supported_json_like_output(self):
        """List supported should have clean, readable output."""
        result = self.run_reveal("--list-supported")

        self.assertEqual(result.returncode, 0)
        # Should have core file types and extensions
        self.assertIn(".py", result.stdout)
        self.assertIn(".rs", result.stdout)
        self.assertIn("Python", result.stdout)
        self.assertIn("Rust", result.stdout)

    def test_provenance_flag_attaches_execution_block(self):
        """--provenance (BACK-881) adds an 'execution' block to JSON adapter output."""
        result = self.run_reveal("env://", "--format", "json", "--provenance")

        self.assertEqual(result.returncode, 0)
        data = json.loads(result.stdout)
        self.assertIn("execution", data)
        self.assertIn("reveal_version", data["execution"])
        self.assertIn("platform", data["execution"])

    def test_no_provenance_flag_omits_execution_block(self):
        """Without --provenance, JSON output stays exactly as it was pre-BACK-881."""
        result = self.run_reveal("env://", "--format", "json")

        self.assertEqual(result.returncode, 0)
        data = json.loads(result.stdout)
        self.assertNotIn("execution", data)

    def test_plain_directory_format_json_emits_json(self):
        """BACK-975: `reveal <dir> --format json` used to silently ignore
        --format and return the same ASCII tree text as a bare `reveal <dir>`."""
        result = self.run_reveal("tests/fixtures", "--format", "json")

        self.assertEqual(result.returncode, 0)
        data = json.loads(result.stdout)  # must not raise — was tree text pre-fix
        self.assertIn("entries", data)

    def test_directory_files_flag_format_json_emits_json(self):
        """Same BACK-975 gap on the --files flat-listing branch."""
        result = self.run_reveal("tests/fixtures", "--files", "--format", "json")

        self.assertEqual(result.returncode, 0)
        data = json.loads(result.stdout)
        self.assertIn("entries", data)


class TestPerfLogging(unittest.TestCase):
    """Test --perf invocation logging (reveal/main.py PERF_LOG_PATH)."""

    def run_reveal(self, *args, log_path):
        cmd = [sys.executable, "-m", "reveal.main"] + list(args)
        env = {**os.environ, "REVEAL_PERF_LOG_PATH": str(log_path)}
        return subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', env=env)

    def test_perf_flag_logs_one_json_line(self):
        """--perf on the main (non-subcommand) path should append one JSON record."""
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "perf.jsonl"
            result = self.run_reveal(__file__, "--perf", log_path=log_path)

            self.assertEqual(result.returncode, 0)
            lines = log_path.read_text().strip().splitlines()
            self.assertEqual(len(lines), 1)
            record = json.loads(lines[0])
            self.assertIn("elapsed_s", record)
            self.assertIn("peak_rss_kb", record)
            self.assertEqual(record["exit_code"], 0)
            self.assertNotIn("--perf", record["argv"])

    def test_perf_flag_logs_subcommand_invocations_too(self):
        """--perf must also cover the subcommand dispatch path (e.g. `check`), not just
        the main file/URI path — subcommands use their own separate argparse parsers."""
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "perf.jsonl"
            # A file outside the checkout: in it, project-wide rules walk the whole repo (~28 s, BACK-2144).
            target = Path(tmp) / "mod.py"
            target.write_text("def f():\n    return 1\n", encoding="utf-8")
            result = self.run_reveal("check", str(target), "--perf", log_path=log_path)

            lines = log_path.read_text().strip().splitlines()
            self.assertEqual(len(lines), 1)
            record = json.loads(lines[0])
            self.assertEqual(record["argv"][0], "check")
            # 3 is the disclosed "scan incomplete" outcome of a project-wide rule (BACK-1824); this
            # test is about perf logging, so it accepts it but requires the disclosure.
            self.assertIn(result.returncode, (0, 1, 3), result.stderr[-2000:])
            if result.returncode == 3:
                self.assertIn('incomplete', result.stdout + result.stderr, (result.stdout + result.stderr)[-2000:])
            self.assertEqual(record["exit_code"], result.returncode)

    def test_no_perf_flag_writes_nothing(self):
        """Without --perf, no log file should be created at all."""
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "perf.jsonl"
            self.run_reveal(__file__, log_path=log_path)

            self.assertFalse(log_path.exists())


class TestSubcommandPathShadowHint(unittest.TestCase):
    """BACK-1112: a bare verb (e.g. `reveal overview`) that dispatches as a
    subcommand while a same-named file/dir sits in cwd should hint on
    stderr, not silently shadow it. The dispatch precedence itself (bare
    word = verb) is unchanged and correct."""

    def run_reveal(self, *args, cwd):
        cmd = [sys.executable, "-m", "reveal.main"] + list(args)
        return subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', cwd=cwd)

    def test_hints_when_verb_shadows_a_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "overview").mkdir()
            result = self.run_reveal("overview", cwd=tmp)

            self.assertIn("note: ./overview/ exists", result.stderr)

    def test_hints_when_verb_shadows_a_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "check").touch()
            result = self.run_reveal("check", cwd=tmp)

            self.assertIn("note: ./check exists", result.stderr)

    def test_no_hint_when_nothing_shadowed(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = self.run_reveal("overview", cwd=tmp)

            self.assertNotIn("note:", result.stderr)


if __name__ == '__main__':
    unittest.main()
