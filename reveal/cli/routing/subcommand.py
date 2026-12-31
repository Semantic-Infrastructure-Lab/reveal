"""Subcommand dispatch (BACK-1539): what handle_uri gives a URI, given once to ``reveal <name>``.

The ``cli/commands/*`` runners build their adapters directly, so the URI plumbing never
reached them: ``REVEAL_IGNORE`` pruned ``surface://`` but not ``reveal surface``, and a flag a
subcommand's parser accepted but its runner never read (``reveal surface --verbose``) was
dropped without a word, while the same flag on the URI form got a ledger note. Every
subcommand already enters through one call site (``main._prepare``, from the one Invocation,
BACK-1058); this is the seam behind it, so a cross-cutting concern lands here once instead of
in 15 runners.

A runner's result leaves through ``emit_subcommand_result``, the subcommand twin of the URI
router's ``_emit_result``: one place a result's outcome is acted on, so ``reveal overview``
says what ``overview://`` says about a failed or cut answer (BACK-1059, BACK-1544).

What it does not unify, deliberately: the runners keep their own output contracts (a JSON
``type`` named for the subcommand, ``deps``/``hotspots`` exiting 1 on findings as a CI gate --
exit-code contract). Both forms share one parse-and-dispatch path (``main._dispatch_and_run``),
not one handler.
"""

from __future__ import annotations

import sys
from argparse import ArgumentParser, Namespace
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Union

from ...display.formatting import print_result_control_notes
from ...rendering.base import emit_body
from ...utils.exclusions import dispatch_scope, exclusion_scope
from ...utils.json_utils import attach_provenance, attach_invocation_warnings, safe_json_dumps
from ...utils.path_utils import to_posix
from ...utils.shown_names import shown_names
from ...utils.results import add_cli_contract_fields, outcome_of
from .ledger import FlagLedger, peek

# The adapter's own identity keys: a subcommand re-states them with its own name and the
# resolved path it was given. contract_version and meta stay (BACK-1178).
_ADAPTER_IDENTITY_KEYS = ('type', 'source', 'source_type')


def dispatch_subcommand(name: str, parser: ArgumentParser,
                        runner: Callable[[Namespace], None], args: Namespace, resource: str = '') -> None:
    """Run ``reveal <name>`` with the flag ledger and the dispatch walk scope.

    Flags are judged against ``parser``'s own defaults. The scope is ``--exclude`` plus
    REVEAL_IGNORE, rooted at the subcommand's ``path`` when that is an existing path.
    ``health``'s several targets or a ``scaffold`` name has no walk root, so nothing is published. A runner that exits after producing its
    result (a findings exit code) calls ``ledger.complete(args)`` first; an error exit reports
    nothing, since the flags never got the chance to apply. *resource*: ``?QUERY`` of the URI a declared noun's
    request was typed as (BACK-2673), so the ledger tracks its keys as the URI route's does. ``check`` and ``health``
    refuse an option their answer does not read here, before they run (``command_reads``); a declared noun's binder does.
    """
    from .command_reads import refuse_unread_options
    refuse_unread_options(name, parser, args)
    ledger = FlagLedger(args, parser=parser, subcommand=name)
    args = ledger.track(args)
    target = peek(args, 'path') or peek(args, 'target')
    from ..invocation import COMMANDS
    spec = COMMANDS.get(name)
    patterns: list[str]
    if spec is not None and spec.declared_adapter:
        # The qualified runner establishes scope after binding the operation,
        # so inaccessible resources can retain their canonical failure answer.
        walk_root, patterns = None, []
    else:
        walk_root, patterns = dispatch_scope(str(target) if target else '', peek(args, 'exclude'))
    try:
        with exclusion_scope(walk_root, patterns), ledger.dispatching(resource):
            runner(args)
        ledger.complete = True
    finally:
        if ledger.complete:
            ledger.report()


def subcommand_json(result: Dict[str, Any], *, name: str, source: Union[str, Path],
                    source_type: str = 'directory') -> str:
    """The JSON document ``reveal <name> --format json`` prints for *result*.

    The result under the subcommand's own envelope (``type`` = *name*, ``source`` = *source*
    as the user named it, POSIX -- BACK-1366), keeping the adapter's ``contract_version``
    and ``meta``, where a cut is already recorded. A runner that also writes its report to
    a file beside a text render (check's ``--also-json``, BACK-1248) writes this, so the
    artifact is the document ``--format json`` prints.
    """
    report = {k: v for k, v in result.items() if k not in _ADAPTER_IDENTITY_KEYS}
    return safe_json_dumps(
        attach_provenance(attach_invocation_warnings(add_cli_contract_fields(
            report, result_type=name, source=to_posix(source), source_type=source_type,
        ))),
        default=str,  # a project rule may put any object in a finding: its text, not a crash
    )


def emit_subcommand_result(result: Dict[str, Any], args: Namespace, *, name: str,
                           source: Union[str, Path], render: Callable[[Dict[str, Any]], Optional[str]],
                           source_type: str = 'directory', error_exit_code: int = 1) -> None:
    """Print a subcommand's result and act on its outcome, as ``_emit_result`` does for a URI.

    Each runner printed its own JSON envelope or rendered its own text, and none asked
    whether the answer was failed or cut. Once ``render_meta_warnings`` left cut lists to
    the router, ``reveal overview`` stopped saying its complex-function list was cut, and
    ``reveal hotspots`` never had said so, while their URI forms did (BACK-1544).

    - JSON: ``subcommand_json(result)``, the result under the subcommand's own envelope.
    - Other formats: ``render(result)``, then each cut list and ignored sort field once
      (``print_result_control_notes``).
    - A failed result (top-level ``error``) is reported on stderr and exits 1, after the
      output, as the URI form does.

    ``error_exit_code`` permits an explicit usage error (2); default failures remain 1.
    It returns otherwise, so a runner still applies its own findings exit
    (exit-code contract).
    """
    outcome = outcome_of(result)
    if outcome == 'failed':
        print(f"Error (reveal {name}): {result['error']}", file=sys.stderr)
    if args.format == 'json':
        print(subcommand_json(result, name=name, source=source, source_type=source_type))
    else:
        emit_body(render(shown_names(result)), result, render, args.format)
        print_result_control_notes(result, args.format)
    if outcome == 'failed':
        sys.exit(error_exit_code)
