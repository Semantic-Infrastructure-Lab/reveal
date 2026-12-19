"""BACK-1554: stdin answers each URI through the router, not a dispatcher of its own.

``--stdin --batch`` (now ``--stdin --format json``) built each adapter itself as ``adapter_class(uri)``, with the whole URI as
its resource, called only ``get_structure()``, and labelled every returned result 'success'.
The legacy ``--stdin --check`` ssl:// batch called ``check()`` with no arguments and exited 0
while printing "Exit code: 2". Both now take the router's answer (``resolve_uri``).

Invariant 9 of the contract harness (``test_output_contract_compliance.py``) compares every
adapter's batch entry with its URI form. These tests cover what it can't run: ssl:// checks,
the flag ledger's view of the driver's own flags, a usage error inside a batch, and a static
check that batch never calls an adapter itself. A list of URIs to health-check is ``reveal health --stdin``
(BACK-3049), tested with health.
"""

import ast
import io
import json
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import pytest

from reveal.cli.handlers import batch
from reveal.main import main

pytestmark = pytest.mark.component

# A variable this module sets, not HOME: Windows runners have no HOME, so env://HOME failed
# there, and a failed URI skips the flag ledger, so the ledger tests passed without checking.
_VAR = 'REVEAL_BACK1554_PROBE'


@pytest.fixture(autouse=True)
def _probe_var(monkeypatch):
    monkeypatch.setenv(_VAR, 'x')


def _run(stdin: str, *argv: str):
    """(exit code, stdout, stderr) for `reveal <argv>` with `stdin` piped in."""
    out, err, code = io.StringIO(), io.StringIO(), 0
    with redirect_stdout(out), redirect_stderr(err), patch('sys.stdin', io.StringIO(stdin)):
        try:
            main(['reveal', *argv])
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else 1
    return code, out.getvalue(), err.getvalue()


def test_check_stdin_refuses_a_uri_line_and_the_run_goes_on():
    """`reveal check --stdin` checks file paths; a URI list to health-check is `reveal health --stdin` (BACK-3049)."""
    code, out, err = _run('ssl://ok.example\n', 'check', '--stdin')
    assert code == 2 and 'ssl://ok.example' in err and 'reveal health --stdin' in err, (code, err)


def test_stdin_check_without_batch_is_refused_naming_both_spellings():
    code, _, err = _run('ssl://ok.example\n', '--stdin', '--check')
    assert code == 2 and 'reveal check --stdin' in err and 'reveal health --stdin' in err, err


def test_a_usage_error_is_one_failed_entry_and_the_batch_goes_on():
    code, out, _ = _run(f'nope://x\nenv://{_VAR}\n', '--stdin', '--format', 'json')
    first, second = json.loads(out)['results']
    assert first['outcome'] == 'failed' and 'Unsupported URI scheme: nope://' in first['data']['error']
    assert second['outcome'] == 'ok' and second['data']['name'] == _VAR
    assert code == 2


@pytest.mark.parametrize('argv', [['--stdin'], ['--stdin', '--format', 'json', '--summary']],
                         ids=['stdin', 'document'])
def test_the_drivers_own_flags_are_not_reported_unused(argv):
    _, _, err = _run(f'env://{_VAR}\n', *argv)
    assert 'has no effect' not in err, err


@pytest.mark.parametrize('argv', [['--stdin'], ['--stdin', '--format', 'json']], ids=['stdin', 'document'])
def test_a_flag_nothing_applies_is_still_reported(argv):
    """Positive control for the test above: the ledger still runs per URI, under both drivers."""
    _, out, err = _run(f'env://{_VAR}\n', *argv, '--max-items', '3')
    # each driver words it its own way: a note on stderr, or in the JSON entry's warnings
    assert ('--max-items has no effect on' in err and 'env' in err) or '--max-items has no effect' in out, (out, err)


def test_batch_never_calls_an_adapter_itself():
    """Every stdin URI is answered by the router; batch.py builds and calls no adapter."""
    from test_router_failure_seam_back1553 import _ADAPTER_CALLS

    tree = ast.parse(Path(batch.__file__).read_text(encoding='utf-8'))

    def name(call):
        return call.func.attr if isinstance(call.func, ast.Attribute) else getattr(call.func, 'id', None)

    calls = [f'line {n.lineno}: {name(n)}()' for n in ast.walk(tree) if isinstance(n, ast.Call)
             and name(n) in _ADAPTER_CALLS | {'get_adapter_class'}]
    assert not calls, f'batch.py calls adapters outside the router: {calls}'
