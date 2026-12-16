"""``reveal://`` refuses every control it does not read (BACK-2983, COMMAND_MODEL "Unsupported controls").

It has no subcommand, so the main parser reads its flags. ``--where``, ``--match``, ``--tests``, ``--limit``, ``--sort``
and ``--since`` already exited 2 naming the supported controls, ``(none)``; ``--kind`` and ``--view`` (the element
views' controls) were dropped without a word, and ``--depth``, ``--exclude`` and ``--respect-gitignore off`` exited 0
with a "has no effect" note. What it reads stays: ``--format``, ``--max-items``, ``--check``, ``--select``/``--ignore``.
"""
import json

import pytest

from conftest import _run_reveal_direct
from undeclared_plugin import undeclared_plugin  # noqa: F401  (a fixture)

pytestmark = [pytest.mark.unit]

URI = 'reveal://analyzers'
REFUSED = [
    ('--kind', 'function'),
    ('--view', 'flow'),
    ('--depth', '1'),
    ('--exclude', 'tests'),
    ('--respect-gitignore', 'off'),
    ('--since', '2026-01-01'),
    ('--sort', 'name'),
    ('--limit', '3'),
    ('--where', 'name=x'),
    ('--match', 'x'),
    ('--tests', 'exclude'),
]


def _flag(flag, value):
    return [flag] if value is None else [flag, value]


@pytest.mark.parametrize('flag,value', REFUSED, ids=[flag for flag, _ in REFUSED])
def test_a_control_reveal_does_not_read_exits_2_naming_no_controls(flag, value):
    run = _run_reveal_direct(URI, *_flag(flag, value))
    assert run.returncode == 2, (run.returncode, run.stdout[:200], run.stderr[:300])
    assert 'unsupported control' in run.stderr and 'supported controls: (none)' in run.stderr, run.stderr
    assert 'has no effect' not in run.stderr and run.stdout.strip() == ''


@pytest.mark.parametrize('flag,value', [('--kind', 'function'), ('--depth', '1'), ('--exclude', 'tests')])
def test_the_refusal_is_a_json_document_in_json_mode(flag, value):
    run = _run_reveal_direct(URI, *_flag(flag, value), '--format', 'json')
    assert run.returncode == 2
    assert 'unsupported control' in json.dumps(json.loads(run.stdout)['error'])


# Negative controls: what reveal:// reads still answers, quietly.
@pytest.mark.parametrize('flags', [['--format', 'json'], ['--max-items', '2'], ['--all'], []], ids=str)
def test_what_reveal_reads_still_answers(flags):
    run = _run_reveal_direct(URI, *flags)
    assert run.returncode == 0, (run.returncode, run.stderr[:300])
    assert 'has no effect' not in run.stderr and 'unsupported control' not in run.stderr


def test_a_sibling_noun_that_declares_the_control_is_unchanged():
    run = _run_reveal_direct('help://adapters', '--where', 'internal=false', '--format', 'json')
    assert run.returncode == 0, run.stderr[:300]
    assert 'unsupported control' not in run.stderr


def test_an_undeclared_adapter_is_not_judged(undeclared_plugin):
    """Negative control on the seam: a plugin that declares nothing reads whatever it is given (it keeps the ledger's
    note), and a walking declared noun carries ``--exclude`` as its parser does (rule 26)."""
    from reveal.adapters.base import get_adapter_class
    from reveal.cli.defaults import _default_args
    from reveal.cli.routing.flag_specs import reject_unreceived_controls
    args = _default_args(depth=1, exclude=['x'], kind=['function'], view='flow')
    reject_unreceived_controls(get_adapter_class(undeclared_plugin), args)
    reject_unreceived_controls(get_adapter_class('imports'), _default_args(exclude=['x']))


@pytest.mark.parametrize('flags', [['--depth', '2'], ['--kind', 'function'], ['--exclude', 'x'], ['--where', 'x=1']],
                         ids=lambda f: f[0])
@pytest.mark.parametrize('fmt', ['text', 'json'])
def test_a_refused_control_is_exit_2_with_check_too(flags, fmt):
    """D6: a refused control is an invalid request with or without --check (it exited 1, the findings code, because the
    check route's failed-answer boundary classified the refusal as an analysis failure)."""
    run = _run_reveal_direct('reveal://', '--check', *flags, '--format', fmt)
    assert run.returncode == 2, (run.returncode, run.stdout[:200], run.stderr[:300])
    assert 'supported controls: (none)' in run.stderr + run.stdout
    if fmt == 'json':
        assert json.loads(run.stdout)['meta']['errors'][0]['code'] == 'invalid_request'
