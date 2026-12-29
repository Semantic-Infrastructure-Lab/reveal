"""``reveal check --stdin``: the quality rules over a list of files, one report and one exit code (BACK-3042).

Each file is checked as ``reveal check FILE`` checks it; ``--limit`` and ``--max-items`` cap the list as they cap a
directory's report (BACK-3242).
"""

import io
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import TYPE_CHECKING, Iterable, NoReturn, Tuple

from .batch import _refuse_patch_input, _request_lines, _request_words, _unanswered
from ..check_caps import CheckCaps
from ..routing.ledger import complete
from ...display.formatting import print_result_control_notes
from ...utils.request_cache import host_request
from ...utils.request_masking import request_masking

if TYPE_CHECKING:
    from argparse import Namespace
    from ...checks import CheckSinkCollection


def check_listed_files(args: 'Namespace') -> NoReturn:
    """Check the paths piped in, report the run and exit. One host request, as a list of requests is (BACK-2474). A line
    that is a URI or a command line is no file: it is refused, exit 2, and the rest are checked."""
    from reveal.checks import CheckSinkCollection
    from reveal.utils.json_utils import file_sinks
    with host_request(), request_masking((), late=True):
        run = CheckSinkCollection(CheckCaps(getattr(args, 'limit', None), getattr(args, 'max_items', None)),
                                  stdout_json=args.format == 'json')
        violations, incomplete, refused = 0, False, False
        for target in _listed(bool(file_sinks(args))):
            if _is_request(target):
                refused = True
                continue
            found, degraded = _check_file(target, args, run)
            violations += found
            incomplete = incomplete or degraded
        _finish(args, run, violations, incomplete, refused)


def _listed(has_file_sinks: bool) -> Iterable[str]:
    """The lines that name something. With a file sink they are all read first: a URI among them is refused before a file
    is checked or written."""
    lines = (line.strip() for line in _request_lines())
    targets: Iterable[str] = (line for line in lines if line)
    if has_file_sinks:
        targets = list(targets)
        if any('://' in target for target in targets):
            print("Error: check --stdin file sinks support file paths only, not URI targets", file=sys.stderr)
            sys.exit(2)
    for number, target in enumerate(targets):
        if not number:
            _refuse_patch_input(target)
        yield target


def _is_request(target: str) -> bool:
    """Whether a line is a URI or a command line (an existing path never is), said on stderr."""
    words = _request_words(target)
    if words is None or (len(words) == 1 and '://' not in target):
        return False
    instead = 'health-check a list of URIs with reveal health --stdin' if '://' in words[0] else \
        'answer a list of command lines with reveal --stdin'
    print(f"Error: {target}: reveal check --stdin checks file paths; {instead}", file=sys.stderr)
    return True


def _check_file(target: str, args: 'Namespace', run: 'CheckSinkCollection') -> Tuple[int, bool]:
    """(findings the gate counts, whether the file could not be checked in full: it is unreadable, did not parse cleanly,
    or a rule raised; BACK-1099, BACK-2527)."""
    lost = _unanswered(target, args)
    if lost is not None:
        return 0, lost
    from reveal.file_handler import _get_analyzer_or_exit, _build_file_cli_overrides
    from reveal.checks import run_pattern_detection
    from reveal.config import RevealConfig
    path = Path(target)
    analyzer = _get_analyzer_or_exit(str(path), getattr(args, 'fallback', None) is not False)
    config = RevealConfig.get(start_path=path.parent, cli_overrides=_build_file_cli_overrides(args) or None)
    found, degraded, _ = run_pattern_detection(analyzer, str(path), args.format, args, config=config, collect=run)
    return found, degraded


def _finish(args: 'Namespace', run: 'CheckSinkCollection', violations: int, incomplete: bool, refused: bool) -> NoReturn:
    """Say what the caps left out, write the run's sinks, answer its one JSON document on stdout (BACK-1907) and exit. The
    document's ``exit_code`` is the scan's verdict; a requested output that failed outranks it (3, even under --exit-zero:
    BACK-1939), as for ``check <dir>``. A list whose every line was refused has no document."""
    from reveal.checks import write_check_artifact
    from reveal.utils.json_utils import file_sinks
    from reveal.utils.severity import check_exit_code
    exit_zero = getattr(args, 'exit_zero', False)
    scanned = check_exit_code(violations, files_degraded=int(incomplete), exit_zero=exit_zero,
                              fail_on=getattr(args, 'fail_on', None) or 'findings')
    verdict = 0 if exit_zero else max(scanned, 2 if refused else 0)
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
    elif run.files_checked or not refused:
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
