"""Sprint 4 real-command controls for renderer usage errors and diagnostics."""

import re
import subprocess
import sys

import pytest


def _run(*args):
    return subprocess.run([sys.executable, '-m', 'reveal', *map(str, args)],
                          capture_output=True, text=True, encoding='utf-8', timeout=60)


@pytest.mark.until_cut
@pytest.mark.parametrize('command,uri', [
    ('deps', 'deps'), ('architecture', 'architecture'),
])
def test_negative_top_is_usage_error_in_both_forms(tmp_path, command, uri):
    (tmp_path / 'a.py').write_text('import b\ndef small():\n    return 1\n', encoding='utf-8')
    (tmp_path / 'b.py').write_text('def other():\n    return 2\n', encoding='utf-8')
    for args in ((command, tmp_path, '--top', '-1'),
                 (f'{uri}://{tmp_path}?top=-1',)):
        result = _run(*args)
        assert result.returncode == 2
        assert 'top' in result.stderr.lower()
        assert 'Traceback' not in result.stderr


def _diagnostic_lines(result):
    """Diagnostics from both streams, prefix-normalised: `⚠ text`, `Warning: text` and central retirement `note: text` lines."""
    lines = result.stdout.splitlines() + result.stderr.splitlines()
    return [re.sub(r'^(?:\s*⚠\s*)+|^(?:Warning|note):\s*', '', line)
            for line in lines if '⚠' in line or line.startswith(('Warning:', 'note:'))]


def _diagnostic_fixture(tmp_path, command):
    # Six .sh files have no import extraction, so every subcommand has something to warn about
    # (the others on stdout). Pack's standing not-requested notice is its Rules pointer now (BACK-2599) and an
    # unusable --since fails the request (BACK-2857), so pack ranks by a graph over a file the parser has to
    # recover, which it warns about. The compact architecture alias
    # supplies a central retirement note independently of assessment diagnostics.
    (tmp_path / 'app.py').write_text('def small():\n    return 1\n', encoding='utf-8')
    for index in range(6):
        (tmp_path / f'foreign_{index}.sh').write_text('echo hi\n', encoding='utf-8')
    if command == 'pack':
        (tmp_path / 'broken.py').write_text('def broken(:\n    return (\n', encoding='utf-8')


def _assert_each_diagnostic_once(command, result):
    assert result.returncode in (0, 1, 3)
    warnings = _diagnostic_lines(result)
    assert warnings, f'{command}: fixture produced no diagnostic, so "once" proves nothing'
    assert len(warnings) == len(set(warnings)), warnings


@pytest.mark.parametrize('command', ['contracts', 'pack', 'surface'])
def test_migrated_subcommands_emit_each_diagnostic_once(tmp_path, command):
    _diagnostic_fixture(tmp_path, command)
    result = _run(command, tmp_path, *(('--architecture',) if command == 'pack' else ()))
    _assert_each_diagnostic_once(command, result)
    if command == 'surface':
        assert result.stdout.count('source files') == 1


@pytest.mark.until_cut
@pytest.mark.parametrize('command', ['deps', 'architecture'])
def test_retiring_subcommands_emit_each_diagnostic_once(tmp_path, command):
    _diagnostic_fixture(tmp_path, command)
    _assert_each_diagnostic_once(command, _run(command, tmp_path))


@pytest.mark.until_cut
def test_the_surface_uri_emits_its_diagnostic_once(tmp_path):
    _diagnostic_fixture(tmp_path, 'surface')
    assert _run(f'surface://{tmp_path}').stdout.count('source files') == 1


def test_renderer_compat_exports_do_not_silently_change_print_semantics():
    from reveal.adapters import deps
    from reveal.adapters import contracts
    assert not hasattr(deps, '_render_deps')
    assert not hasattr(contracts, '_render_report')
