"""Stdin and batch processing handlers for reveal CLI.

Implements --stdin mode, --batch aggregation, SSL batch checks,
and multi-URI result rendering.
"""

import os
import shlex
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Optional, Dict, List, Any, Literal, NoReturn, Tuple, Iterable, cast
from ...utils.path_utils import failure_of

from ..invocation import Invocation, current_invocation, is_command_word
from ...utils.request_cache import host_request
from ...utils.results import outcome_of

if TYPE_CHECKING:
    from argparse import Namespace
    from ..routing.uri import Answer
    from ...checks import CheckSinkCollection

# Flags this driver applies itself, so each URI's flag ledger (BACK-1514) does not report
# them as having no effect on the adapter: --stdin for every URI, and whatever renders the
# aggregate for --batch and the legacy ssl:// --check batch.
_STDIN_FLAGS = ('stdin',)
_BATCH_FLAGS = ('stdin', 'batch', 'format', 'summary', 'only_failures')
_SSL_BATCH_FLAGS = ('stdin', 'format', 'summary', 'only_failures', 'expiring_within')


def _command_line_of(target: str) -> Optional[List[str]]:
    """The words of a batch line that is a command line (BACK-2707): not an existing path, and its first word is
    a reveal command or a URI (``calls src --callers X``, ``git://app.py@HEAD --limit 5``). A removed command is
    still a command, so its line exits 2 with its row's text (BACK-2771). None for a path line, which is taken whole
    because a path may hold spaces. A line with quotes is split as a POSIX shell splits it; an unbalanced quote
    leaves it a path line."""
    if os.path.lexists(target):
        return None
    try:
        words = shlex.split(target) if ('"' in target or "'" in target) else target.split()
    except ValueError:
        return None
    if words and (is_command_word(words[0]) or '://' in words[0]):
        return words
    return None


def _batch_flags(args: 'Namespace') -> List[str]:
    """The batch's own command line minus what makes it a batch (``--stdin``, an ``@FILE`` list): the options
    every command line joins, as ``reveal LINE BATCH-FLAGS``."""
    invocation = current_invocation()
    listed = getattr(args, 'path', None)
    at_file = listed if isinstance(listed, str) and listed.startswith('@') else None
    return [word for word in (invocation.argv if invocation is not None else ())
            if word != '--stdin' and word != at_file]


def _process_stdin_command(words: List[str], target: str, args: 'Namespace',
                           run_line: Callable[[Invocation], Optional[int]]) -> int:
    """One command line, answered as the direct request ``reveal LINE BATCH-FLAGS`` (BACK-2707): the CLI's own
    parse and dispatch, so the line's flags meet the batch's under "Conflicting values"; returns its exit code."""
    if '--stdin' in words:
        print(f"Error: {target}: a batch line cannot read --stdin itself", file=sys.stderr)
        return 2
    code = run_line(Invocation.parse(['reveal', *words, *_batch_flags(args)])) or 0
    if code and not getattr(args, 'check', False):
        print(f"Warning: {target} failed (exit {code}); continuing", file=sys.stderr)
    return code


def _batch_line_error(target: str, words: List[str]) -> dict:
    """A ``--batch`` row for a command line: --batch aggregates one URI per line."""
    scheme = words[0].split('://', 1)[0] if '://' in words[0] else words[0]
    return {'uri': target, 'scheme': scheme, 'status': 'error', 'exit_code': 2,
            'error': '--batch aggregates one URI per line; run the command lines without --batch'}


def _process_stdin_request(target: str, args: 'Namespace', run_line: Optional[Callable[[Invocation], Optional[int]]],
                           is_batch_mode: bool, is_check_mode: bool, batch_results: list,
                           ssl_check_results: list) -> Optional[int]:
    """Answer a line that is a command line or a URI and return its exit code; None for a path line. A command
    line answers as its direct request (BACK-2707); --batch rows and the --check aggregate keep a one-URI line on
    the aggregating route, and --batch reports a command line as an error row."""
    words = _command_line_of(target) if run_line is not None else None
    if run_line is not None and words is not None and (len(words) > 1 or not (is_batch_mode or is_check_mode)):
        if is_batch_mode:
            batch_results.append(_batch_line_error(target, words))
            return 0
        return _process_stdin_command(words, target, args, run_line)
    if '://' in target:
        return _process_stdin_uri(target, args, is_batch_mode, is_check_mode and not is_batch_mode,
                                  batch_results, ssl_check_results)
    return None


def _passes_ext_filter(target: str, ext_filter: Optional[str]) -> bool:
    """Return True if target passes the extension filter (or no filter is set)."""
    if not ext_filter:
        return True
    allowed = {e.strip().lower().lstrip('.') for e in ext_filter.split(',') if e.strip()}
    return Path(target).suffix.lower().lstrip('.') in allowed


def _process_stdin_uri(target: str, args: 'Namespace', is_batch_mode: bool,
                       is_ssl_batch_check: bool, batch_results: list,
                       ssl_check_results: list) -> int:
    """Process a URI from stdin; return its exit code (the batch modes report later: 0).

    Args:
        target: URI to process
        args: Parsed arguments
        is_batch_mode: Whether in generic batch mode
        is_ssl_batch_check: Whether in SSL batch check mode
        batch_results: List to collect batch results
        ssl_check_results: List to collect SSL check results
    """
    from ..routing import handle_uri

    # Generic batch mode - collect results from any adapter
    if is_batch_mode:
        batch_results.append(_collect_batch_result(target, args))
        return 0

    # Legacy SSL-specific batch mode for backward compatibility
    if is_ssl_batch_check and target.startswith('ssl://'):
        ssl_check_results.append(_collect_ssl_check_result(target, args))
        return 0

    # Non-batch URIs go through the normal path, which prints the answer or the error.
    # A failure no longer reads as a skip that exits 0 (BACK-1556): the run ends with
    # the worst code, and under --check a verdict (1 warnings, 2 failures) is a verdict.
    from ..invocation import RetiredSpellingError
    try:
        handle_uri(target, None, args, consumed=_STDIN_FLAGS)
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else 1
        if code and not getattr(args, 'check', False):
            print(f"Warning: {target} failed (exit {code}); continuing", file=sys.stderr)
        return code
    except RetiredSpellingError as e:
        # An error-stage spelling refuses this line as it refuses the request alone (exit 2, its replacement named),
        # and the run goes on: it used to end the whole --stdin run unanswered (BACK-2810).
        print(f'error: {e.entry.text}', file=sys.stderr)  # boundary-ok: print -- the invalid-invocation error line
        return 2
    return 0


def _process_stdin_file(
    target: str, args: 'Namespace', handle_file_func, is_check_mode: bool = False,
    collect: Optional['CheckSinkCollection'] = None,
) -> Tuple[int, bool, bool]:
    """Process a file path from stdin.

    Args:
        target: File path to process
        args: Parsed arguments
        handle_file_func: Function to handle individual files
        is_check_mode: When True, run quality check and return violation count
        collect: The run's canonical results and rendered streams, written once per destination
            (BACK-2095) instead of once per file here.

    Returns:
        (violation count, degraded, artifact_failed). violations and artifact_failed are 0/False
        outside check mode; degraded is also True there for an unreadable file, which leaves the
        batch's answer incomplete (exit 3, BACK-2527).
        degraded mirrors run_pattern_detection()'s BACK-1099 signal: the file
        didn't parse cleanly or a rule raised, so `violations` on its own
        isn't a trustworthy signal for this file. artifact_failed is run_pattern_detection()'s
        BACK-1939 signal: a requested --also-json artifact could not be written (exit 3).
    """
    path = Path(target)

    # Skip if path doesn't exist (graceful degradation)
    if not path.exists():
        print(f"Warning: {target} not found, skipping", file=sys.stderr)
        return 0, False, False

    # Skip directories (only process files)
    if path.is_dir():
        print(f"Warning: {target} is a directory, skipping (use reveal {target}/ directly)", file=sys.stderr)
        return 0, False, False

    # Process the file
    if not path.is_file():
        return 0, False, False

    # An unreadable file is skipped, but unlike a missing one (a deleted path from
    # `git diff --name-only`, BACK-1426) it is required input the answer lacks: the run
    # is degraded (exit 3) without ending the whole batch (BACK-1424, BACK-2527).
    if not os.access(path, os.R_OK):
        print(f"Warning: {target} is not readable, skipping", file=sys.stderr)
        return 0, True, False

    if is_check_mode:
        from reveal.file_handler import _get_analyzer_or_exit, _build_file_cli_overrides
        from reveal.checks import run_pattern_detection
        from reveal.config import RevealConfig
        allow_fallback = getattr(args, 'fallback', None) is not False
        analyzer = _get_analyzer_or_exit(str(path), allow_fallback)
        cli_overrides = _build_file_cli_overrides(args)
        config = RevealConfig.get(start_path=path.parent, cli_overrides=cli_overrides or None)
        violations, degraded, artifact_failed = run_pattern_detection(
            analyzer, str(path), getattr(args, 'format', 'text'), args, config=config, collect=collect
        )
        return violations, degraded, artifact_failed

    handle_file_func(str(path), None, args.meta, args.format, args)
    return 0, False, False


def _stdin_check_exit(args: 'Namespace', violations: int, degraded: bool, artifact_failed: bool,
                      ssl_exit: int, uri_exit: int) -> int:
    """The exit code of ``--stdin --check``.

    BACK-1099: reuse `reveal check`'s own 0/1/3 contract instead of this path's previous
    0/1-only exit, so a degraded/unparseable file piped through --stdin --check is
    distinguishable from a clean run at the shell level, same as the directory-mode fix.
    The ssl:// batch's own exit (2 on a failed domain, as `reveal ssl://HOST --check`)
    counts too: it used to be printed as "Exit code: 2" while the process exited 0
    (BACK-1554). BACK-1939: a requested artifact that could not be written is 3 even under
    --exit-zero, like the other check forms.
    """
    from reveal.cli.file_checker import check_exit_code
    exit_zero = getattr(args, 'exit_zero', False)
    file_exit = check_exit_code(
        violations, files_degraded=1 if degraded else 0, exit_zero=exit_zero,
        output_failed=artifact_failed,
    )
    return 0 if exit_zero and not artifact_failed else max(file_exit, ssl_exit, uri_exit)


def _stdin_answer_exit(degraded: bool, uri_exit: int) -> int:
    """The exit code of ``--stdin`` without ``--check``: the most severe outcome of its requests
    (COMMAND_MODEL 'Transports'), 3 > 2 > 1 > 0 as ``--stdin --check`` already combines them.

    An unreadable file left the batch answer incomplete: 3 (D6, BACK-2527). A URI keeps its own
    code (an incomplete answer is 3, not 1; BACK-2325). A missing file is not counted (BACK-1426).
    """
    return max(3 if degraded else 0, uri_exit)


def _finish_stdin_check(args: 'Namespace', results: Optional['CheckSinkCollection'], answered_lines: bool,
                        violations: int, degraded: bool, artifact_failed: bool, ssl_exit: int, uri_exit: int) -> NoReturn:
    """Write the run's sinks, answer its one JSON document on stdout (BACK-1907) and exit. The document's
    ``exit_code`` is the scan's verdict; a requested output that failed outranks it (3), as for ``check <dir>``. A
    list whose every line was a URI or a command line already answered them, so no empty file document follows."""
    verdict = _stdin_check_exit(args, violations, degraded, artifact_failed, ssl_exit, uri_exit)
    artifact_failed = _write_stdin_check_artifact(args, results, artifact_failed, verdict)
    if results is not None and results.stdout_json and (results.results or not answered_lines):
        # boundary-ok: print -- the run's one JSON document (BACK-1907).
        print(results.document('json', exit_code=verdict))
    sys.exit(_stdin_check_exit(args, violations, degraded, artifact_failed, ssl_exit, uri_exit))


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


def _check_sink_collection(args: 'Namespace', is_check_mode: bool) -> Optional['CheckSinkCollection']:
    """The run's one check document: for its file sinks, and for ``--format json`` on stdout (BACK-1907)."""
    from reveal.checks import CheckSinkCollection
    from reveal.utils.json_utils import file_sinks
    stdout_json = is_check_mode and getattr(args, 'format', None) == 'json'
    return CheckSinkCollection(stdout_json=stdout_json) if file_sinks(args) or stdout_json else None


def _has_file_sinks(args: 'Namespace') -> bool:
    from reveal.utils.json_utils import file_sinks
    return bool(file_sinks(args))


def _stdin_check_inputs(is_check_mode: bool, has_file_sinks: bool) -> Iterable[str]:
    """Validate unsupported URI sink transport before any native file analysis or write."""
    if not (is_check_mode and has_file_sinks):
        return sys.stdin
    inputs = list(sys.stdin)
    if any('://' in line.strip() for line in inputs):
        print("Error: --stdin --check file sinks support file paths only, not URI targets", file=sys.stderr)
        sys.exit(2)
    return inputs


def handle_stdin_mode(args: 'Namespace', handle_file_func, run_line: Optional[Callable[[Invocation], Optional[int]]] = None):
    """Run a --stdin batch as one host request (BACK-2474).

    A batch is a long-lived entry point: one request lets the request-owned caches (the calls
    callers index, the import graph) be reused across its lines, revalidated on entry and
    sealed on exit, instead of read without revalidation or rebuilt per line.
    """
    with host_request():
        _run_stdin_mode(args, handle_file_func, run_line)


def _run_stdin_mode(args: 'Namespace', handle_file_func, run_line: Optional[Callable[[Invocation], Optional[int]]] = None):
    """Handle --stdin mode to process files/URIs from stdin.

    Args:
        args: Parsed arguments
        handle_file_func: Function to handle individual files
        run_line: Runs one command line as ``reveal`` does and returns its exit code (``main.run_contained``)

    Supports file paths, URIs (scheme://resource) and command lines (BACK-2707): a line that is not an
    existing path and starts with a command or a URI answers as ``reveal LINE BATCH-FLAGS``.
    URIs are routed to the appropriate adapter handler.

    When --batch is used, results are aggregated across all adapters.
    When --check is used with SSL URIs, results are aggregated and
    batch flags (--summary, --only-failures, --expiring-within) are applied.
    """
    from ..routing.file import reject_stdin_element_flag
    reject_stdin_element_flag(args)  # --section names one element of one file (BACK-1765)
    if args.element:
        print("Error: Cannot use element extraction with --stdin", file=sys.stderr)
        sys.exit(1)

    if getattr(args, 'validate_schema', None) and not getattr(args, 'check', False):
        _handle_schema_batch(args)
        return

    # Check if we're in batch mode (explicit --batch or SSL batch checks)
    is_batch_mode = getattr(args, 'batch', False)
    is_check_mode = getattr(args, 'check', False)

    # Collect results for batch aggregation
    ssl_check_results: List[Dict[str, Any]] = []
    batch_results: List[dict] = []
    total_file_violations = 0
    # BACK-1099: at least one --check'd file didn't parse cleanly / a rule
    # raised. total_file_violations alone isn't a trustworthy signal when
    # this is True — same shape as the directory-mode bug already fixed in
    # reveal/cli/file_checker.py.
    any_file_degraded = False
    any_artifact_failed = False  # BACK-1939: a requested artifact write failed (exit 3, even under --exit-zero)
    uri_exit = 0  # the worst exit of a URI answered one at a time (BACK-1556)
    check_results = _check_sink_collection(args, is_check_mode)
    inputs = _stdin_check_inputs(is_check_mode, _has_file_sinks(args))

    # Read paths/URIs from stdin (one per line)
    first_line_checked = False
    answered_lines = False
    for line in inputs:
        target = line.strip()
        if not target:
            continue  # Skip empty lines

        # Detect common mistake: piping a git diff patch instead of file names
        if not first_line_checked:
            first_line_checked = True
            if target.startswith('diff --git ') or target.startswith('--- a/'):
                print(
                    "Error: stdin looks like a git diff patch, not a list of file paths.\n"
                    "Use 'git diff --name-only' to get file names:\n"
                    "  git diff --name-only | reveal --stdin",
                    file=sys.stderr
                )
                sys.exit(1)

        line_exit = _process_stdin_request(target, args, run_line, is_batch_mode, is_check_mode,
                                           batch_results, ssl_check_results)
        if line_exit is not None:
            uri_exit = max(uri_exit, line_exit)
            answered_lines = True  # a URI or command line answered with its own document
        else:
            # Apply --ext filter for file paths
            if _passes_ext_filter(target, getattr(args, 'ext', None)):
                violations, degraded, artifact_failed = _process_stdin_file(
                    target, args, handle_file_func, is_check_mode=is_check_mode, collect=check_results
                )
                total_file_violations += violations
                any_file_degraded = any_file_degraded or degraded
                any_artifact_failed = any_artifact_failed or artifact_failed

    # Render aggregated batch results
    if batch_results:
        _render_batch_results(batch_results, args)
        # _render_batch_results handles exit
        return

    # Render aggregated SSL batch results if we collected any (legacy path)
    ssl_exit = _render_ssl_batch_results(ssl_check_results, args) if ssl_check_results else 0

    if is_check_mode:
        _finish_stdin_check(args, check_results, answered_lines, total_file_violations, any_file_degraded,
                            any_artifact_failed, ssl_exit, uri_exit)

    sys.exit(_stdin_answer_exit(any_file_degraded, uri_exit))


def _collect_ssl_check_result(uri: str, args: 'Namespace') -> Dict[str, Any]:
    """One ssl:// check for the legacy ``--stdin --check`` batch, answered by the router
    (resolve_uri): the check gets the same arguments as ``reveal ssl://HOST --check``
    (``--expiring-within``, ``--advanced``, ...). A failed answer, raised or returned, is
    a failed domain in the batch."""
    from ..routing.uri import resolve_uri

    result = resolve_uri(uri, args, consumed=_SSL_BATCH_FLAGS).result
    if outcome_of(result) != 'failed':
        return result  # type: ignore[no-any-return]
    return {
        'host': uri.replace('ssl://', ''),
        'port': 443,
        'status': 'failure',
        'error': result['error'],
        'summary': {'total': 1, 'passed': 0, 'warnings': 0, 'failures': 1},
        'exit_code': 2,
    }


def _render_ssl_batch_results(results: list, args: 'Namespace') -> int:
    """Render collected SSL check results as a batch.

    Args:
        results: List of individual check results
        args: CLI arguments with batch flags

    Returns:
        The batch's exit code: 2 when any domain failed, 1 when any warned, else 0
    """
    from ...adapters.ssl.renderer import SSLRenderer

    # Build batch result structure
    total = len(results)
    passed = sum(1 for r in results if r.get('status') == 'pass')
    warnings = sum(1 for r in results if r.get('status') == 'warning')
    failures = sum(1 for r in results if r.get('status') == 'failure')
    exit_code = _calculate_batch_exit_code(failures, warnings)

    batch_result = {
        'type': 'ssl_batch_check',
        'source': 'stdin',
        'domains_checked': total,
        'status': 'pass' if failures == 0 and warnings == 0 else (
            'warning' if failures == 0 else 'failure'
        ),
        'summary': {
            'total': total,
            'passed': passed,
            'warnings': warnings,
            'failures': failures,
        },
        'results': results,
        'exit_code': exit_code,
    }

    # Get batch flags from args
    only_failures = getattr(args, 'only_failures', False)
    summary = getattr(args, 'summary', False)
    expiring_within = getattr(args, 'expiring_within', None)

    # Render using SSLRenderer which handles all batch flags
    SSLRenderer.render_check(
        batch_result, args.format,
        only_failures=only_failures,
        summary=summary,
        expiring_within=expiring_within
    )
    return exit_code


def _collect_batch_result(uri: str, args: 'Namespace') -> dict:
    """One ``--batch`` entry: the URI's answer from the router (resolve_uri), not rendered.

    The answer is the one ``reveal URI`` prints: the adapter built by from_uri, the
    missing-path check, element lookup, --check arguments, the flag ledger. The status
    comes from its outcome, so an error result is an error here, and ``exit_code`` is the
    exit ``reveal URI`` has alone (COMMAND_MODEL 'Transports', BACK-2660).
    This used to build the adapter itself as adapter_class(uri), with the whole URI as its
    resource and get_structure() only, and label every returned result 'success'
    (BACK-1554): ast:// found nothing on any path, env://HOME listed the whole environment,
    and a missing path or parameter counted as successful with exit 0.

    Returns:
        {uri, scheme, status, data, exit_code} plus ``error`` when the answer failed
    """
    from ..invocation import RetiredSpellingError
    from ..routing.uri import UriUsageError, resolve_uri

    scheme = uri.split('://', 1)[0]
    try:
        answer = resolve_uri(uri, args, consumed=_BATCH_FLAGS)
    except UriUsageError as e:
        return {'uri': uri, 'scheme': scheme, 'status': 'error', 'exit_code': e.exit_code, 'error': e.message}
    except RetiredSpellingError as e:  # an error-stage spelling is this line's refusal, as alone (BACK-2810)
        return {'uri': uri, 'scheme': scheme, 'status': 'error', 'exit_code': 2, 'error': e.entry.text}
    from ...utils.results import note_completeness
    note_completeness(answer.result, answer.execution_facts)  # what the emit boundary adds to the same answer alone
    entry = {'uri': uri, 'scheme': scheme, 'status': _batch_status(answer), 'data': answer.result,
             'exit_code': _entry_exit(answer, scheme, args)}
    if entry['status'] == 'error':
        entry['error'] = answer.result.get('error') or _declared_failure_text(answer)
    return entry


def _declared_failure_text(answer: 'Answer') -> str:
    """A failed declared answer's reason when its result has no ``error`` field: its first meta error or warning."""
    meta = answer.result.get('meta') if isinstance(answer.result, dict) else None
    for field in ('errors', 'warnings'):
        for entry in (meta or {}).get(field) or []:
            if isinstance(entry, dict) and entry.get('message'):
                return str(entry['message'])
    return answer.public_diagnostic or 'Required analysis failed'


def _batch_status(answer: 'Answer') -> str:
    """A batch entry's status: a failed answer is 'error' and a not-applicable one
    'not_applicable' (outcome_of); a check reports its own status; anything else ran.
    A declared answer's own execution facts decide first, as they decide the same request's exit
    alone (COMMAND_MODEL 'Transports', BACK-2325): built from partial input is 'incomplete', never
    'success'; failed or never started is 'error' even when the result carries no ``error`` text."""
    from ...utils.results import AnalysisCompleteness
    outcome = outcome_of(answer.result)
    if outcome == 'failed':
        return 'error'
    if outcome == 'not_applicable':
        return 'not_applicable'
    facts = answer.execution_facts
    if facts is not None and facts.completeness is AnalysisCompleteness.INCOMPLETE:
        return 'incomplete'
    if facts is not None and facts.completeness in (AnalysisCompleteness.FAILED, AnalysisCompleteness.NOT_STARTED):
        return 'error'
    if answer.kind == 'check':
        return str(answer.result.get('status', 'unknown'))
    return 'success'


def _entry_exit(answer: 'Answer', scheme: str, args: 'Namespace') -> int:
    """The exit the same request alone would have: emit_declared_result's mapping and findings policy for an answer
    with execution facts, else the legacy emitters' (``legacy_exit_code``: a check its verdict, a failed answer 1, a
    renderer's findings code). A legacy failed entry used to exit 2 here where its URI form exits 1 (BACK-2660)."""
    if answer.execution_facts is None:
        from ...adapters.base import get_renderer_class
        from ..routing.uri import legacy_exit_code
        hook = getattr(get_renderer_class(scheme), 'exit_code', None) if answer.kind in ('structure', 'element') else None
        return legacy_exit_code(answer.result, answer.kind, hook, args.format)
    from ..routing.declared import declared_adapter_class
    from ...utils.results import execution_exit_code
    declared = declared_adapter_class(scheme)
    policy = getattr(args, 'fail_on', None) or getattr(declared, 'DEFAULT_FAIL_ON', None) or 'none'
    return execution_exit_code(answer.execution_facts, fail_on=cast(Literal['none', 'findings'], policy))


def _aggregate_batch_stats(results: list) -> dict:
    """Aggregate batch statistics.

    Args:
        results: List of individual results

    Returns:
        Dict with total, successful, warnings, failures, not_applicable counts
    """
    return {
        'total': len(results),
        'successful': sum(1 for r in results if r['status'] in ('success', 'pass')),
        'warnings': sum(1 for r in results if r['status'] == 'warning'),
        'failures': sum(1 for r in results if r['status'] in ('failure', 'error')),
        'incomplete': sum(1 for r in results if r['status'] == 'incomplete'),
        'not_applicable': sum(1 for r in results if r['status'] == 'not_applicable'),
    }


def _group_results_by_scheme(results: list) -> dict:
    """Group results by adapter scheme.

    Args:
        results: List of individual results

    Returns:
        Dict mapping scheme to list of results
    """
    by_scheme: Dict[str, List[Any]] = {}
    for result in results:
        scheme = result.get('scheme', 'unknown')
        if scheme not in by_scheme:
            by_scheme[scheme] = []
        by_scheme[scheme].append(result)
    return by_scheme


def _filter_batch_display_results(results: list, only_failures: bool) -> list:
    """Filter results to failures/warnings if requested.

    Args:
        results: All results
        only_failures: Whether to filter to failures only

    Returns:
        Filtered or original results
    """
    if only_failures:
        return [r for r in results if r['status'] in ('failure', 'error', 'incomplete', 'warning')]
    return results


def _determine_batch_overall_status(failures: int, warnings: int, incomplete: int = 0) -> str:
    """Determine overall batch status.

    Args:
        failures: Number of failures
        warnings: Number of warnings
        incomplete: Number of answers built from partial input

    Returns:
        Status string: 'pass', 'warning', 'incomplete', or 'failure'
    """
    if failures:
        return 'failure'
    if incomplete:
        return 'incomplete'
    return 'warning' if warnings else 'pass'


def _get_status_indicator(status: str) -> str:
    """Get status indicator emoji.

    Args:
        status: Status string

    Returns:
        Emoji indicator
    """
    if status in ('success', 'pass'):
        return '✓'
    elif status in ('warning', 'incomplete'):
        return '⚠'
    elif status == 'not_applicable':
        return '–'
    else:
        return '✗'


def _render_batch_text_output(stats: dict, overall_status: str,
                               by_scheme: dict, display_results: list,
                               summary_only: bool = False) -> None:
    """Render batch results in text format.

    Args:
        stats: Statistics dict
        overall_status: Overall status string
        by_scheme: Results grouped by scheme
        display_results: Filtered results to display
        summary_only: When True, skip per-URI lines (show header only)
    """
    print(f"\n{'='*60}")
    print("BATCH CHECK RESULTS")
    print(f"{'='*60}")
    print(f"Total URIs: {stats['total']}")
    print(f"Successful: {stats['successful']} ✓")
    if stats['warnings'] > 0:
        print(f"Warnings: {stats['warnings']} ⚠")
    if stats['failures'] > 0:
        print(f"Failures: {stats['failures']} ✗")
    if stats['incomplete'] > 0:
        print(f"Incomplete (built from partial input): {stats['incomplete']} ⚠")
    if stats['not_applicable'] > 0:
        print(f"Not applicable: {stats['not_applicable']} –")
    print(f"Overall Status: {overall_status.upper()}")

    if len(by_scheme) > 1:
        print(f"\nAdapters used: {', '.join(by_scheme.keys())}")

    print(f"{'='*60}\n")

    # Skip per-URI lines when --summary is requested
    if summary_only:
        return

    if display_results:
        for result in display_results:
            uri = result['uri']
            status = result['status']
            indicator = _get_status_indicator(status)

            print(f"{indicator} {uri}: {status.upper()}")

            # Show error details
            if 'error' in result:
                print(f"  Error: {result['error']}")
            elif status == 'not_applicable':
                print(f"  Reason: {result['data'].get('reason', '')}")


def _calculate_batch_exit_code(failures: int, warnings: int) -> int:
    """Calculate appropriate exit code.

    Args:
        failures: Number of failures
        warnings: Number of warnings

    Returns:
        Exit code (0, 1, or 2)
    """
    if failures > 0:
        return 2
    # A warning (a cert inside --expiring-within) exits 1, as the same check of one
    # host does; batches returned 0, so a CI gate on them never fired (BACK-1557).
    if warnings > 0:
        return 1
    return 0


def _render_batch_results(results: list, args: 'Namespace') -> None:
    """Render collected batch results with aggregation.

    Args:
        results: List of individual results from different adapters
        args: CLI arguments with batch flags
    """
    import json

    # Aggregate statistics
    stats = _aggregate_batch_stats(results)

    # Group by scheme
    by_scheme = _group_results_by_scheme(results)

    # Filter results if requested
    display_results = _filter_batch_display_results(
        results, getattr(args, 'only_failures', False)
    )

    # Determine overall status
    overall_status = _determine_batch_overall_status(
        stats['failures'], stats['warnings'], stats['incomplete']
    )

    # Build batch output
    batch_result = {
        'type': 'batch_check',
        'total': stats['total'],
        'status': overall_status,
        'summary': {
            'successful': stats['successful'],
            'warnings': stats['warnings'],
            'failures': stats['failures'],
            'incomplete': stats['incomplete'],
            'not_applicable': stats['not_applicable'],
        },
        'adapters': list(by_scheme.keys()),
        'results': display_results,
    }

    summary_only = getattr(args, 'summary', False)

    # Render based on format
    if args.format == 'json':
        if summary_only:
            # Drop per-URI results from JSON when --summary is requested
            batch_result = {k: v for k, v in batch_result.items() if k != 'results'}
        print(json.dumps(batch_result, indent=2))
    else:
        _render_batch_text_output(stats, overall_status, by_scheme, display_results,
                                   summary_only=summary_only)

    # The most severe outcome of the batch's requests (COMMAND_MODEL 'Transports'): every entry counts with the
    # exit the same request has alone (BACK-2660).
    sys.exit(max([0, *(r['exit_code'] for r in results if isinstance(r.get('exit_code'), int))]))


def _schema_batch_entry(target: str, schema: dict, args: 'Namespace') -> dict:
    """One file's validation; a missing, unreadable or failed input is an error row."""
    from ...checks import collect_schema_detections, _detections_result
    from ...registry import get_analyzer, get_markdown_extensions
    from ...utils.path_utils import to_posix

    entry: Dict[str, Any] = {'source': to_posix(target), 'status': 'error'}
    try:
        path = Path(target)
        if not path.is_file():
            entry['error'] = 'Input is not a readable file'
            return entry
        if path.suffix.lower() not in get_markdown_extensions():
            entry['error'] = 'Schema validation requires a Markdown file'
            return entry
        analyzer_class = get_analyzer(target, allow_fallback=getattr(args, 'fallback', None) is not False)
        if analyzer_class is None:
            entry['error'] = 'No analyzer available for input'
            return entry
        detections, degraded, errors = collect_schema_detections(analyzer_class(target), target, schema, args)
        entry.update(_detections_result(target, detections, source_degraded=degraded, rule_errors=errors))
        if degraded or errors:
            entry['error'] = 'Validation incomplete: parse or rule failure'
        else:
            entry['status'] = 'invalid' if detections else 'valid'
    except (OSError, ValueError) as exc:
        entry['error'] = failure_of(exc).cause
    return entry


def _handle_schema_batch(args: 'Namespace') -> None:
    """Load once, collect every selected input, then emit one result and its exit."""
    from ...schemas.frontmatter import load_schema
    from ...utils.results import ResultBuilder
    from ...rendering.schema import schema_batch_text
    from ..routing.subcommand import emit_subcommand_result

    schema_name = args.validate_schema
    schema = load_schema(schema_name)
    if not schema:
        result = dict(ResultBuilder.create_error(
            'schema_validation_batch', 'stdin', f"Schema '{schema_name}' not found",
            source_type='runtime', schema=schema_name, results=[]))
        emit_subcommand_result(result, args, name='schema_validation_batch', source='stdin',
                               source_type='runtime', render=schema_batch_text, error_exit_code=2)
        return
    results = [_schema_batch_entry(target, schema, args)
               for line in sys.stdin if (target := line.strip())
               and _passes_ext_filter(target, getattr(args, 'ext', None))]
    summary = {'total': len(results),
               'valid': sum(r['status'] == 'valid' for r in results),
               'invalid': sum(r['status'] == 'invalid' for r in results),
               'errors': sum(r['status'] == 'error' for r in results)}
    result = dict(ResultBuilder.create(
        'schema_validation_batch', 'stdin', source_type='runtime',
        data={'schema': schema_name, 'results': results, 'summary': summary}))
    if not results:
        result['error'] = 'No files selected for schema validation'
    emit_subcommand_result(result, args, name='schema_validation_batch', source='stdin',
                           source_type='runtime', render=lambda r: schema_batch_text(r, args.format))
    sys.exit(1 if summary['invalid'] or summary['errors'] else 0)
