"""``reveal check --stdin``: the quality rules over a list of files, one report and one exit code (BACK-3042).

Each file is checked as ``reveal check FILE`` checks it; ``--limit`` and ``--max-items`` cap the list as they cap a
directory's report (BACK-3242).
"""

import io
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import TYPE_CHECKING, Iterable, NoReturn, Optional, Tuple

from .batch import _refuse_patch_input, _request_lines, _request_words, _unanswered
from ..check_caps import CheckCaps
from ..routing.declared import refuse_request
from ..routing.formats import drop_file_sinks
from ..routing.ledger import complete
from ...display.formatting import print_result_control_notes
from ...utils.json_utils import file_sinks
from ...utils.request_cache import host_request
from ...utils.request_masking import request_masking
from ...utils.severity import check_fail_on

if TYPE_CHECKING:
    from argparse import Namespace
    from ...checks import CheckSinkCollection


def check_listed_files(args: 'Namespace') -> NoReturn:
    """Check the paths piped in, report the run and exit. One host request, as a list of requests is (BACK-2474). A line
    that is a URI or a command line is no file: it is refused, exit 2, and the rest are checked."""
    from reveal.checks import CheckSinkCollection
    with host_request(), request_masking((), late=True):
        run = CheckSinkCollection(CheckCaps(getattr(args, 'limit', None), getattr(args, 'max_items', None)),
                                  stdout_json=args.format == 'json',
                                  gate=(getattr(args, 'severity', None) or 'medium', check_fail_on(args)))
        violations = 0
        for target in _listed(args):
            refusal = _refusal_of(target)
            if refusal:
                run.refused.append(refusal)
                print(f'Error: {refusal}', file=sys.stderr)
                continue
            violations += _check_file(target, args, run)
        _finish(args, run, violations)


def _listed(args: 'Namespace') -> Iterable[str]:
    """The lines that name something. With a file sink they are all read first: a URI among them is refused before a file
    is checked or written."""
    lines = (line.strip() for line in _request_lines())
    targets: Iterable[str] = (line for line in lines if line)
    if file_sinks(args):
        targets = list(targets)
        if any('://' in target for target in targets):
            drop_file_sinks(args)
            refuse_request('check', 'stdin', 'check --stdin file sinks support file paths only, not URI targets', args)
    for number, target in enumerate(targets):
        if not number:
            _refuse_patch_input(target)
        yield target


def _refusal_of(target: str) -> Optional[str]:
    """Why a line is refused, a URI or a command line; None for a path (an existing one is never refused)."""
    words = _request_words(target)
    if words is None or (len(words) == 1 and '://' not in target):
        return None
    instead = 'health-check a list of URIs with reveal health --stdin' if '://' in words[0] else \
        'answer a list of command lines with reveal --stdin'
    return f'{target}: reveal check --stdin checks file paths; {instead}'


def _check_file(target: str, args: 'Namespace', run: 'CheckSinkCollection') -> int:
    """The findings the gate counts. A file that could not be checked in full makes *run* incomplete: it is unreadable,
    did not parse cleanly, or a rule raised (BACK-1099, BACK-2527)."""
    lost = _unanswered(target, args)
    if lost is not None:
        if lost:
            run.lose(target, lost)
        return 0
    from reveal.file_handler import _get_analyzer_or_exit, _build_file_cli_overrides
    from reveal.checks import run_pattern_detection
    from reveal.config import RevealConfig
    path = Path(target)
    analyzer = _get_analyzer_or_exit(str(path), getattr(args, 'fallback', None) is not False)
    config = RevealConfig.get(start_path=path.parent, cli_overrides=_build_file_cli_overrides(args) or None)
    found, _, _ = run_pattern_detection(analyzer, str(path), args.format, args, config=config, collect=run)
    return found


def _finish(args: 'Namespace', run: 'CheckSinkCollection', violations: int) -> NoReturn:
    """Say what the caps left out, write the run's sinks, answer its one JSON document on stdout (BACK-1907) and exit. The
    document's ``exit_code`` is the scan's verdict; a requested output that failed outranks it (3, even under --exit-zero:
    BACK-1939), as for ``check <dir>``. A refused line is an invalid request, 2, which --exit-zero does not forgive."""
    from reveal.checks import write_check_artifact
    from reveal.utils.severity import check_exit_code
    scanned = check_exit_code(violations, files_degraded=int(run.incomplete), exit_zero=getattr(args, 'exit_zero', False),
                              fail_on=getattr(args, 'fail_on', None) or 'findings')
    verdict = max(scanned, 2 if run.refused else 0)
    sinks = file_sinks(args)
    for fmt in dict.fromkeys(fmt for fmt, _ in sinks if fmt != 'json'):
        run.chunks.setdefault(fmt, []).append(_said_last(run, fmt)[0])
    failed = False
    for fmt, path in sinks:
        failed = write_check_artifact(fmt, path, run.document(fmt, exit_code=verdict)) or failed
    if not run.stdout_json:
        out, err = _said_last(run, args.format)
        print(out, end='')
        print(err, end='', file=sys.stderr)
    else:
        # boundary-ok: print -- the run's one JSON document (BACK-1907).
        print(run.document('json', exit_code=verdict))
    complete(args)  # the exit code is the result: the flag ledger still reports
    sys.exit(3 if failed else verdict)


def _said_last(run: 'CheckSinkCollection', fmt: str) -> Tuple[str, str]:
    """(stdout, stderr) of what follows the last file of a text or grep list when a cap cut it, as a directory's report
    says it: --limit's footer and the --max-items note in text; the --limit note on stderr in grep, which lists every
    finding of a file."""
    noted: dict = {}
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        if fmt == 'text':
            footer = run.caps.footer()
            if footer:
                print(f'\n{footer}')
            run.caps.note_items(noted)
        else:
            run.caps.note_files(noted)
        print_result_control_notes(noted, fmt)
    return out.getvalue(), err.getvalue()
