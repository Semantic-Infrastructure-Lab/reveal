"""Tests for reveal/cli/commands/health.py."""

import io
import json
import sys
import unittest
import tempfile
from argparse import Namespace
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from reveal.cli.commands.health import (
    _check_target,
    _check_uri,
    _check_nginx,
    _render_results,
    run_health,
    HealthResult,
)

# BACK-1149: exercises reveal.main's CLI entry point via conftest's _run_reveal_direct/subprocess
pytestmark = pytest.mark.cli


# ---------------------------------------------------------------------------
# _check_target
# ---------------------------------------------------------------------------

class TestCheckTarget(unittest.TestCase):

    def test_nonexistent_path_returns_1(self):
        args = Namespace(select=None)
        result = _check_target('/nonexistent/path/xyz', args)
        code, summary = result.exit_code, result.summary
        self.assertEqual(code, 1)
        self.assertIn('not found', summary)

    def test_uri_routes_to_check_uri(self):
        args = Namespace(select=None)
        with patch('reveal.cli.commands.health._check_uri', return_value=HealthResult(0, 'ok')) as mock:
            result = _check_target('ssl://example.com', args)
            code, summary = result.exit_code, result.summary
            mock.assert_called_once()
            self.assertEqual(code, 0)

    def test_nginx_conf_routes_to_nginx(self):
        with tempfile.NamedTemporaryFile(suffix='.conf', delete=False) as f:
            conf_path = f.name
        args = Namespace(select=None)
        with patch('reveal.cli.commands.health._check_nginx', return_value=(0, 'nginx: healthy')) as mock:
            result = _check_target(conf_path, args)
            code, _ = result.exit_code, result.summary
            mock.assert_called_once()

class TestChildProcess(unittest.TestCase):

    @patch('subprocess.run')
    def test_children_run_under_the_parents_interpreter(self, mock_run):
        # BACK-2125: a bare 'reveal' resolves through PATH, which can be another venv or version.
        mock_run.return_value = MagicMock(returncode=0, stdout='{}', stderr='')
        _check_uri('custom', 'custom://host', Namespace())
        self.assertEqual(mock_run.call_args[0][0][:4], [sys.executable, '-P', '-m', 'reveal'])  # -P: BACK-3155

# ---------------------------------------------------------------------------
# _check_uri
# ---------------------------------------------------------------------------

class TestCheckUri(unittest.TestCase):

    @patch('subprocess.run')
    def test_returncode_0_is_healthy(self, mock_run):
        mock_run.return_value = MagicMock(returncode=0, stdout='{}', stderr='')
        result = _check_uri('ssl', 'ssl://example.com', Namespace())
        code, summary = result.exit_code, result.summary
        self.assertEqual(code, 0)
        self.assertIn('healthy', summary)

    @patch('subprocess.run')
    def test_returncode_1_is_warning(self, mock_run):
        mock_run.return_value = MagicMock(returncode=1, stdout='{}', stderr='')
        result = _check_uri('ssl', 'ssl://example.com', Namespace())
        code, summary = result.exit_code, result.summary
        self.assertEqual(code, 1)
        self.assertIn('ssl', summary)

    @patch('subprocess.run')
    def test_returncode_2_is_critical(self, mock_run):
        mock_run.return_value = MagicMock(returncode=2, stdout='', stderr='connection refused')
        result = _check_uri('ssl', 'ssl://example.com', Namespace())
        code, summary = result.exit_code, result.summary
        self.assertEqual(code, 2)
        self.assertIn('critical', summary)

    @patch('subprocess.run')
    def test_unknown_scheme_passes_no_flags(self, mock_run):
        mock_run.return_value = MagicMock(returncode=0, stdout='{}', stderr='')
        _check_uri('custom', 'custom://host', Namespace())
        cmd = mock_run.call_args[0][0]
        self.assertIn('custom://host', cmd)

    @patch('subprocess.run')
    def test_subprocess_called_with_timeout(self, mock_run):
        # A hung remote host (ssl://, mysql://, domain://) must not block this
        # call forever -- matches _check_code's timeout=120 posture.
        mock_run.return_value = MagicMock(returncode=0, stdout='{}', stderr='')
        _check_uri('ssl', 'ssl://example.com', Namespace())
        self.assertEqual(mock_run.call_args.kwargs.get('timeout'), 120)

    @patch('subprocess.run')
    def test_timeout_expired_returns_critical(self, mock_run):
        import subprocess
        mock_run.side_effect = subprocess.TimeoutExpired(cmd='reveal', timeout=120)
        result = _check_uri('ssl', 'ssl://example.com', Namespace())
        code, summary = result.exit_code, result.summary
        self.assertEqual(code, 2)
        self.assertIn('timed out', summary)


# ---------------------------------------------------------------------------
# _check_nginx
# ---------------------------------------------------------------------------

class TestCheckNginx(unittest.TestCase):

    @patch('reveal.rules.RuleRegistry.check_file', return_value=[])
    def test_clean_returns_0(self, mock_check):
        with tempfile.NamedTemporaryFile(suffix='.conf', mode='w', delete=False) as f:
            f.write('server { listen 80; }\n')
            tmp = Path(f.name)
        try:
            code, summary = _check_nginx(tmp, Namespace())
            self.assertEqual(code, 0)
            self.assertIn('healthy', summary)
        finally:
            tmp.unlink()

    @patch('reveal.rules.RuleRegistry.check_file')
    def test_violations_returns_1(self, mock_check):
        mock_check.return_value = [MagicMock(), MagicMock()]  # 2 detections
        with tempfile.NamedTemporaryFile(suffix='.conf', mode='w', delete=False) as f:
            f.write('server { listen 80; }\n')
            tmp = Path(f.name)
        try:
            code, summary = _check_nginx(tmp, Namespace())
            self.assertEqual(code, 1)
            self.assertIn('2', summary)
        finally:
            tmp.unlink()

    def test_unreadable_file_returns_1(self):
        code, summary = _check_nginx(Path('/nonexistent/path.conf'), Namespace())
        self.assertEqual(code, 1)
        self.assertIn('nginx:', summary)


# ---------------------------------------------------------------------------
# _render_results
# ---------------------------------------------------------------------------

class TestRenderResults(unittest.TestCase):

    def _capture(self, results):
        buf = io.StringIO()
        with redirect_stdout(buf):
            _render_results(results)
        return buf.getvalue()

    def test_all_pass_shows_pass(self):
        results = [{'target': './src', 'exit_code': 0, 'summary': 'code: healthy'}]
        out = self._capture(results)
        self.assertIn("PASS", out)

    def test_warning_shows_warn(self):
        results = [{'target': './src', 'exit_code': 1, 'summary': 'code: 3 violations'}]
        out = self._capture(results)
        self.assertIn("WARN", out)

    def test_failure_shows_fail(self):
        results = [{'target': './src', 'exit_code': 2, 'summary': 'code: 1 critical'}]
        out = self._capture(results)
        self.assertIn("FAIL", out)

    def test_multiple_targets_shown(self):
        results = [
            {'target': './src', 'exit_code': 0, 'summary': 'code: healthy'},
            {'target': 'ssl://example.com', 'exit_code': 0, 'summary': 'ssl: healthy'},
        ]
        out = self._capture(results)
        self.assertIn('./src', out)
        self.assertIn('ssl://example.com', out)

    def test_empty_results_no_crash(self):
        out = self._capture([])
        self.assertIn("PASS", out)


# ---------------------------------------------------------------------------
# run_health integration
# ---------------------------------------------------------------------------

# A target health keeps: a code path retires to ``check``. _check_target is mocked, so nothing is contacted.
SERVICE = 'ssl://example.invalid'


class TestRunHealth(unittest.TestCase):

    def _args(self, targets, fmt='text', health_all=False, select=None):
        return Namespace(targets=targets, format=fmt, health_all=health_all, select=select)

    def test_no_targets_exits_2(self):
        args = self._args([])
        with redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                run_health(args)
        self.assertEqual(ctx.exception.code, 2)

    @patch('reveal.cli.commands.health._check_target', return_value=HealthResult(0, 'code: healthy'))
    def test_single_target_exits_0(self, mock_check):
        args = self._args([SERVICE])
        buf = io.StringIO()
        with redirect_stdout(buf):
            with self.assertRaises(SystemExit) as ctx:
                run_health(args)
        self.assertEqual(ctx.exception.code, 0)

    @patch('reveal.cli.commands.health._check_target', return_value=HealthResult(2, 'code: critical'))
    def test_critical_finding_exits_1(self, mock_check):
        # A severe finding is still a finding: exit 2 is usage rejection (BACK-2051, D6).
        args = self._args([SERVICE])
        with redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                run_health(args)
        self.assertEqual(ctx.exception.code, 1)

    @patch('reveal.cli.commands.health._check_target', return_value=HealthResult(0, 'code: healthy'))
    def test_json_format(self, mock_check):
        args = self._args([SERVICE], fmt='json')
        buf = io.StringIO()
        with redirect_stdout(buf):
            with self.assertRaises(SystemExit):
                run_health(args)
        data = json.loads(buf.getvalue())
        self.assertIn('results', data)
        self.assertIn('overall_exit', data)

    @patch('reveal.cli.commands.health._configured_targets', return_value=[SERVICE])
    @patch('reveal.cli.commands.health._check_target', return_value=HealthResult(0, 'code: healthy'))
    def test_health_all_flag_checks_the_configured_targets(self, mock_check, mock_configured):
        args = self._args([], health_all=True)
        with redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit):
                run_health(args)
        self.assertEqual([call.args[0] for call in mock_check.call_args_list], [SERVICE])

    @patch('reveal.cli.commands.health._check_target', side_effect=[HealthResult(1, 'warn'), HealthResult(2, 'fail')])
    def test_multiple_findings_are_not_maximized(self, mock_check):
        args = self._args(['./a', './b'])
        with redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                run_health(args)
        self.assertEqual(ctx.exception.code, 1)

    @patch(
        'reveal.cli.commands.health._check_target',
        side_effect=[PermissionError("Permission denied: '/x/.gitignore'"), HealthResult(0, 'code: healthy')],
    )
    def test_one_target_raising_does_not_crash_others(self, mock_check):
        """A single target raising (e.g. permission-denied file scan) must not
        take down the whole `reveal health` run — other targets still get
        reported (BACK-853)."""
        args = self._args(['./bad', './good'], fmt='json')
        buf = io.StringIO()
        with redirect_stdout(buf):
            with self.assertRaises(SystemExit) as ctx:
                run_health(args)
        self.assertEqual(ctx.exception.code, 3)  # a raised check is a failed check (BACK-2051)
        data = json.loads(buf.getvalue())
        self.assertEqual(len(data['results']), 2)
        self.assertEqual(data['results'][0]['exit_code'], 3)  # the entry's own exit under health's contract (BACK-3051)
        self.assertIn('Permission denied', data['results'][0]['summary'])
        self.assertEqual(data['results'][1]['exit_code'], 0)


if __name__ == '__main__':
    unittest.main()
