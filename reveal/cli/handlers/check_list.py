"""``reveal check --stdin``: the quality rules over a list of files, one report and one exit code (BACK-3042)."""

import sys
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Iterable, NoReturn, Optional, Tuple

from .batch import _process_stdin_command, _refuse_patch_input, _request_lines, _request_words, _unanswered
from ..defaults import _parser_defaults
from ..invocation import Invocation
from ...utils.request_cache import host_request
from ...utils.request_masking import request_masking

if TYPE_CHECKING:
    from argparse import Namespace
    from ...checks import CheckSinkCollection


def _check_stdin_file(target: str, args: 'Namespace',
                      collect: Optional['CheckSinkCollection'] = None) -> Tuple[int, bool, bool]:
    """Run the quality rules on one file of ``reveal check --stdin``.

    Args:
        target: File path to check
        args: Parsed arguments
        collect: The run's canonical results and rendered streams, written once per destination
            (BACK-2095) instead of once per file here.

    Returns:
        (violation count, degraded, artifact_failed). degraded is also True for an unreadable file, which leaves the
        batch's answer incomplete (exit 3, BACK-2527).
        degraded mirrors run_pattern_detection()'s BACK-1099 signal: the file
        didn't parse cleanly or a rule raised, so `violations` on its own
        isn't a trustworthy signal for this file. artifact_failed is run_pattern_detection()'s
        BACK-1939 signal: a requested --also-json artifact could not be written (exit 3).
    """
    lost = _unanswered(target, args)
    if lost is not None:
        return 0, lost, False
    from reveal.file_handler import _get_analyzer_or_exit, _build_file_cli_overrides
    from reveal.checks import run_pattern_detection
    from reveal.config import RevealConfig
    path = Path(target)
    allow_fallback = getattr(args, 'fallback', None) is not False
    analyzer = _get_analyzer_or_exit(str(path), allow_fallback)
    cli_overrides = _build_file_cli_overrides(args)
    config = RevealConfig.get(start_path=path.parent, cli_overrides=cli_overrides or None)
    return run_pattern_detection(
        analyzer, str(path), getattr(args, 'format', 'text'), args, config=config, collect=collect
    )


def _stdin_check_exit(args: 'Namespace', violations: int, degraded: bool, artifact_failed: bool,
                      uri_exit: int) -> int:
    """The exit code of ``--stdin --check``.

    BACK-1099: reuse `reveal check`'s own 0/1/3 contract instead of this path's previous
    0/1-only exit, so a degraded/unparseable file piped through --stdin --check is
    distinguishable from a clean run at the shell level, same as the directory-mode fix.
    A command line's own exit counts too (BACK-1554). BACK-1939: a requested artifact that could not be written is 3 even under
    --exit-zero, like the other check forms.
    """
    from reveal.cli.file_checker import check_exit_code
    exit_zero = getattr(args, 'exit_zero', False)
    file_exit = check_exit_code(
        violations, files_degraded=1 if degraded else 0, exit_zero=exit_zero,
        output_failed=artifact_failed, fail_on=getattr(args, 'fail_on', None) or 'findings',
    )
    return 0 if exit_zero and not artifact_failed else max(file_exit, uri_exit)


def _finish_stdin_check(args: 'Namespace', results: Optional['CheckSinkCollection'], answered_lines: bool,
                        violations: int, degraded: bool, artifact_failed: bool, uri_exit: int) -> NoReturn:
    """Write the run's sinks, answer its one JSON document on stdout (BACK-1907) and exit. The document's
    ``exit_code`` is the scan's verdict; a requested output that failed outranks it (3), as for ``check <dir>``. A
    list whose every line was a URI or a command line already answered them, so no empty file document follows."""
    verdict = _stdin_check_exit(args, violations, degraded, artifact_failed, uri_exit)
    artifact_failed = _write_stdin_check_artifact(args, results, artifact_failed, verdict)
    if results is not None and results.stdout_json and (results.results or not answered_lines):
        # boundary-ok: print -- the run's one JSON document (BACK-1907).
        print(results.document('json', exit_code=verdict))
    sys.exit(_stdin_check_exit(args, violations, degraded, artifact_failed, uri_exit))


def _write_stdin_check_artifact(args: 'Namespace', results: Optional['CheckSinkCollection'], failed: bool,
                                verdict: Optional[int] = None) -> bool:
    """Write each native file-check stream once; JSON retains its aggregate document, with the scan's *verdict*."""
    from reveal.checks import write_check_artifact
    from reveal.utils.json_utils import file_sinks
    if results is None:
        return failed
    sinks = file_sinks(args)
    documents = {fmt: results.document(fmt, exit_code=verdict) for fmt in dict.fromkeys(fmt for fmt, _ in sinks)}
    for fmt, path in sinks:
        failed = write_check_artifact(fmt, path, documents[fmt]) or failed
    return failed


def _check_sink_collection(args: 'Namespace') -> Optional['CheckSinkCollection']:
    """The run's one check document: for its file sinks, and for ``--format json`` on stdout (BACK-1907)."""
    from reveal.checks import CheckSinkCollection
    from reveal.utils.json_utils import file_sinks
    stdout_json = getattr(args, 'format', None) == 'json'
    return CheckSinkCollection(stdout_json=stdout_json) if file_sinks(args) or stdout_json else None


def _has_file_sinks(args: 'Namespace') -> bool:
    from reveal.utils.json_utils import file_sinks
    return bool(file_sinks(args))


def _stdin_check_inputs(has_file_sinks: bool) -> Iterable[str]:
    """Validate unsupported URI sink transport before any native file analysis or write."""
    if not has_file_sinks:
        return _request_lines()
    inputs = list(_request_lines())
    if any('://' in line.strip() for line in inputs):
        print("Error: check --stdin file sinks support file paths only, not URI targets", file=sys.stderr)
        sys.exit(2)
    return inputs


def check_stdin_paths(args: 'Namespace', run_line: Callable[[Invocation], Optional[int]]) -> None:
    """The list is the request, so a PATH, ``--changed`` or ``--profile-rules`` beside it is refused."""
    from argparse import Namespace
    from ..routing.declared import refuse_request
    for dest, spelling in (('path', 'a PATH'), ('changed', '--changed'), ('profile_rules', '--profile-rules')):
        if getattr(args, dest, None):
            refuse_request('check', getattr(args, 'path', None) or '.',
                           f'--stdin checks the paths piped in, so {spelling} would be ignored: give one of them', args)
    with host_request(), request_masking((), late=True):
        _check_list(Namespace(**{**_parser_defaults(), **vars(args), 'check': True}), run_line)


def _check_list(args: 'Namespace', run_line: Callable[[Invocation], Optional[int]]) -> NoReturn:
    total_file_violations = 0
    # BACK-1099: at least one file did not parse cleanly or a rule raised, so the count alone says too little.
    any_file_degraded = False
    any_artifact_failed = False  # BACK-1939: a requested artifact write failed (exit 3, even under --exit-zero)
    worst_exit = 0  # of the lines that are no file
    check_results = _check_sink_collection(args)
    first_line_checked = answered_lines = False
    for line in _stdin_check_inputs(_has_file_sinks(args)):
        target = line.strip()
        if not target:
            continue
        if not first_line_checked:
            first_line_checked = True
            _refuse_patch_input(target)
        words = _request_words(target)
        if words is not None and (len(words) > 1 or '://' in target):
            answered_lines = True
            worst_exit = max(worst_exit, _request_line(words, target, args, run_line))
            continue
        violations, degraded, artifact_failed = _check_stdin_file(target, args, check_results)
        total_file_violations += violations
        any_file_degraded = any_file_degraded or degraded
        any_artifact_failed = any_artifact_failed or artifact_failed
    _finish_stdin_check(args, check_results, answered_lines, total_file_violations, any_file_degraded,
                        any_artifact_failed, worst_exit)


def _request_line(words: list, target: str, args: 'Namespace', run_line: Callable[[Invocation], Optional[int]]) -> int:
    if len(words) > 1:
        return _process_stdin_command(words, target, args, run_line)
    print(f"Error: {target}: reveal check --stdin checks file paths; health-check a list of URIs with "
          f"reveal health --stdin", file=sys.stderr)
    return 2
