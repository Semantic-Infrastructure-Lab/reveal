"""Stdin and batch processing handlers for reveal CLI.

Implements --stdin mode: a list of paths, URIs and command lines, answered one at a time or, with
``--format json``, as one ``batch`` document (BACK-3054).
"""

import os
import shlex
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Optional, Dict, List, Any, NoReturn, Tuple, Iterable, Iterator
from ...base import FileAnalyzer
from ...utils.path_utils import failure_of

from ..defaults import _parser_defaults
from ..invocation import Invocation, current_invocation, invocation_scope, is_command_word, record_spelling, typed_spellings
from ..request_exit import request_exit
from ...utils.invocation_log import json_answer_running, record_warning
from ...utils.request_cache import host_request
from ...utils.request_masking import note_request, request_masking
from ...utils.results import outcome_of

if TYPE_CHECKING:
    from argparse import Namespace
    from ...checks import CheckSinkCollection

# What the list applies itself, so no path line has it: --stdin for every line, --ext (which lines are answered), and what
# shapes the one JSON document.
_LIST_OPTIONS = ('stdin', 'ext')
_DOCUMENT_OPTIONS = ('summary', 'only_failures')
_DOCUMENT_FLAGS = tuple('--' + dest.replace('_', '-') for dest in _DOCUMENT_OPTIONS)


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


def _request_words(target: str) -> Optional[List[str]]:
    """The words of a line that is a request of its own, a command line or a URI; None for a path line."""
    words = _command_line_of(target)
    return [target] if words is None and '://' in target else words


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
        return _refused_line(target)
    return _said_failed(target, run_line(Invocation.parse(['reveal', *words, *_batch_flags(args)])) or 0, args)


def _said_failed(target: str, code: int, args: 'Namespace') -> int:
    """*code*, a line's exit, said on stderr when it is a failure: the list goes on past it."""
    if code and not getattr(args, 'check', False):
        print(f"Warning: {target} failed (exit {code}); continuing", file=sys.stderr)
    return code


def _process_stdin_request(target: str, args: 'Namespace', run_line: Callable[[Invocation], Optional[int]],
                           is_check_mode: bool) -> Optional[int]:
    """Answer a line that is a command line or a URI and return its exit code; None for a path line. A command
    line answers as its direct request (BACK-2707)."""
    words = _request_words(target)
    if words is None or (is_check_mode and len(words) == 1 and '://' not in target):
        return None
    if is_check_mode and len(words) == 1:  # reveal check --stdin checks files; a list of URIs is health's
        print(f"Error: {target}: reveal check --stdin checks file paths; health-check a list of URIs with "
              f"reveal health --stdin", file=sys.stderr)
        return 2
    return _process_stdin_command(words, target, args, run_line)


def _passes_ext_filter(target: str, ext_filter: Optional[str]) -> bool:
    """Return True if target passes the extension filter (or no filter is set)."""
    if not ext_filter:
        return True
    allowed = {e.strip().lower().lstrip('.') for e in ext_filter.split(',') if e.strip()}
    return Path(target).suffix.lower().lstrip('.') in allowed


def _line_args(target: str, args: 'Namespace', *also_lists: str) -> 'Namespace':
    """The run's parsed options as ``reveal TARGET OPTIONS`` parses them: one parse serves the whole list. What the list
    applies itself is at its default (*also_lists*: what shapes a JSON list's document)."""
    from argparse import Namespace
    defaults = _parser_defaults()
    return Namespace(**{**vars(args), **{dest: defaults[dest] for dest in (*_LIST_OPTIONS, *also_lists)},
                        'path': target, 'element': None})


def _answer_path_line(target: str, args: 'Namespace', flags: List[str]) -> int:
    """One path line answered by the route its direct request takes, with *args* (``_line_args``): the same refusals, the
    same options applied, one note per option it does not use (BACK-3244). Returns its exit code. *flags*: the options
    as typed, for what names the request."""
    from ..routing.file import handle_file_or_directory
    typed = typed_spellings()

    def run() -> None:
        with invocation_scope(Invocation((target, *flags))):
            for dest, option in typed.items():
                record_spelling(dest, option)
            handle_file_or_directory(target, args)
    return request_exit(run) or 0


def _over_limit(path: Path) -> bool:
    try:
        return path.stat().st_size > FileAnalyzer.MAX_INPUT_SIZE
    except OSError:
        return False  # the read says why


def _note_skipped(message: str, lost: bool = False) -> None:
    """A listed path that was not answered: said on stderr, and in ``meta.warnings`` of the run's JSON document
    (BACK-3163). *lost*: it is there and could not be read, so the answer is incomplete."""
    print(f'Warning: {message}', file=sys.stderr)
    if json_answer_running():
        kind = 'analysis_failed' if lost else 'input_skipped'
        record_warning({'type': kind, 'code': kind, 'message': message})


def _passed_over(target: str, args: 'Namespace') -> bool:
    """Whether a path line is left out of any list with a warning: it is gone (a deleted path of ``git diff --name-only``,
    BACK-1426), no regular file, or one reveal does not read (an added image, BACK-3240, BACK-3514)."""
    from reveal.file_handler import analyzer_class_for
    path = Path(target)
    if not path.exists():
        _note_skipped(f"{target} not found, skipping")
        return True
    if path.is_dir():
        _note_skipped(f"{target} is a directory, skipping (use reveal {target}/ directly)")
        return True
    if not path.is_file():
        _note_skipped(f"{target} is not a regular file, skipping")
        return True
    if os.access(path, os.R_OK) and analyzer_class_for(str(path), getattr(args, 'fallback', None) is not False) is None:
        _note_skipped(f"{target} is not a file reveal reads, skipping")  # `check DIR` passes it over too
        return True
    return False


def _unanswered(target: str, args: 'Namespace') -> Optional[bool]:
    """None when a path line of a text list is a file to answer; else it was left out with a warning, and True says the
    answer lacks it.

    An unreadable file is skipped, but unlike a missing one it is required input the answer lacks: the run is
    incomplete (exit 3) without ending the whole list (BACK-1424, BACK-2527).
    """
    if _passed_over(target, args):
        return False
    if not os.access(target, os.R_OK):
        _note_skipped(f"{target} is not readable, skipping", lost=True)
        return True
    if _over_limit(Path(target)):
        _note_skipped(f"{target} is over the {FileAnalyzer.MAX_INPUT_SIZE:,}-byte limit, skipping", lost=True)
        return True
    return None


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


def _check_sink_collection(args: 'Namespace', is_check_mode: bool) -> Optional['CheckSinkCollection']:
    """The run's one check document: for its file sinks, and for ``--format json`` on stdout (BACK-1907)."""
    from reveal.checks import CheckSinkCollection
    from reveal.utils.json_utils import file_sinks
    stdout_json = is_check_mode and getattr(args, 'format', None) == 'json'
    return CheckSinkCollection(stdout_json=stdout_json) if file_sinks(args) or stdout_json else None


def _has_file_sinks(args: 'Namespace') -> bool:
    from reveal.utils.json_utils import file_sinks
    return bool(file_sinks(args))


def _request_lines() -> Iterator[str]:
    """The lines of stdin, each a request: a password in its address is not printed back."""
    for line in sys.stdin:
        note_request(line)
        yield line


def _stdin_check_inputs(is_check_mode: bool, has_file_sinks: bool) -> Iterable[str]:
    """Validate unsupported URI sink transport before any native file analysis or write."""
    if not (is_check_mode and has_file_sinks):
        return _request_lines()
    inputs = list(_request_lines())
    if any('://' in line.strip() for line in inputs):
        print("Error: check --stdin file sinks support file paths only, not URI targets", file=sys.stderr)
        sys.exit(2)
    return inputs


def check_stdin_paths(args: 'Namespace', run_line: Callable[[Invocation], Optional[int]]) -> None:
    """``reveal check --stdin``: the quality rules over the file paths piped in, one report and one exit code for the list
    (BACK-3042; it was ``reveal --stdin --check``). The list is the request, so a PATH, ``--changed`` or ``--profile-rules``
    beside it is refused. The batch is the main parser's: the flags the check parser read are handed over with its
    defaults for the rest."""
    from argparse import Namespace
    from ..routing.declared import refuse_request
    for dest, spelling in (('path', 'a PATH'), ('changed', '--changed'), ('profile_rules', '--profile-rules')):
        if getattr(args, dest, None):
            refuse_request('check', getattr(args, 'path', None) or '.',
                           f'--stdin checks the paths piped in, so {spelling} would be ignored: give one of them', args)
    handle_stdin_mode(Namespace(**{**_parser_defaults(), **vars(args), 'check': True}), run_line, checking=True)


def handle_stdin_mode(args: 'Namespace', run_line: Callable[[Invocation], Optional[int]], *,
                      checking: bool = False) -> None:
    """Run a --stdin batch as one host request (BACK-2474).

    A batch is a long-lived entry point: one request lets the request-owned caches (the calls
    callers index, the import graph) be reused across its lines, revalidated on entry and
    sealed on exit, instead of read without revalidation or rebuilt per line.
    """
    with host_request(), request_masking((), late=True):
        _run_stdin_mode(args, run_line, checking)


def _run_stdin_mode(args: 'Namespace', run_line: Callable[[Invocation], Optional[int]], is_check_mode: bool) -> None:
    """Handle --stdin mode to process files/URIs from stdin.

    Args:
        args: Parsed arguments
        run_line: Runs one command line as ``reveal`` does and returns its exit code (``main.run_contained``)
        is_check_mode: ``reveal check --stdin``. ``reveal @FILE --check`` is not: each line answers as ``reveal LINE
            --check``, which a URI may take and a path refuses

    Supports file paths, URIs (scheme://resource) and command lines (BACK-2707): a line that is not an
    existing path and starts with a command or a URI answers as ``reveal LINE BATCH-FLAGS``, and a file path as
    ``reveal PATH BATCH-FLAGS`` (BACK-3244). The exit is the most severe of the lines' (COMMAND_MODEL 'Transports'),
    3 > 2 > 1 > 0; a file the answer lacks is 3 (D6, BACK-2527), a missing one is not counted (BACK-1426).

    With ``--format json`` the whole list is one ``batch`` document: every line answered as its direct request, each
    entry with the exit code that request has alone (BACK-3054). ``reveal check --stdin`` checks file paths only: a URI
    line is an error, exit 2. A list of URIs to health-check is ``reveal health --stdin`` (BACK-3049).
    """
    from ..routing.file import reject_stdin_element_flag
    reject_stdin_element_flag(args)  # --section, or `@list NAME`, names one element of one file (BACK-1765)

    if getattr(args, 'validate_schema', None) and not getattr(args, 'check', False):
        _handle_schema_batch(args)
        return

    if args.format == 'json' and not is_check_mode:
        _stdin_document(args, run_line)  # exits
    total_file_violations = 0
    # BACK-1099: at least one --check'd file didn't parse cleanly / a rule
    # raised. total_file_violations alone isn't a trustworthy signal when
    # this is True — same shape as the directory-mode bug already fixed in
    # reveal/cli/file_checker.py.
    any_file_degraded = False
    any_artifact_failed = False  # BACK-1939: a requested artifact write failed (exit 3, even under --exit-zero)
    worst_exit = 0  # of the lines answered as their direct requests (BACK-1556, BACK-3244)
    check_results = _check_sink_collection(args, is_check_mode)
    inputs = _stdin_check_inputs(is_check_mode, _has_file_sinks(args))

    # Read paths/URIs from stdin (one per line)
    first_line_checked = False
    answered_lines = False
    for line in inputs:
        target = line.strip()
        if not target:
            continue  # Skip empty lines

        if not first_line_checked:
            first_line_checked = True
            _refuse_patch_input(target)

        line_exit = _process_stdin_request(target, args, run_line, is_check_mode)
        if line_exit is not None:
            answered_lines = True  # a URI or command line answered with its own document
        elif not _passes_ext_filter(target, getattr(args, 'ext', None)):
            continue
        elif is_check_mode:
            violations, degraded, artifact_failed = _check_stdin_file(target, args, check_results)
            total_file_violations += violations
            any_file_degraded = any_file_degraded or degraded
            any_artifact_failed = any_artifact_failed or artifact_failed
        else:
            line_exit = _answer_stdin_file(target, args)
        worst_exit = max(worst_exit, line_exit or 0)

    if is_check_mode:
        _finish_stdin_check(args, check_results, answered_lines, total_file_violations, any_file_degraded,
                            any_artifact_failed, worst_exit)
    sys.exit(worst_exit)


def _answer_stdin_file(target: str, args: 'Namespace') -> int:
    """A path line of the text list: its answer or its refusal, in its place, and its exit code."""
    lost = _unanswered(target, args)
    if lost is not None:
        return 3 if lost else 0
    return _said_failed(target, _answer_path_line(target, _line_args(target, args), _batch_flags(args)), args)


def _refuse_patch_input(first_line: str) -> None:
    """Detect the common mistake of piping a git diff patch instead of file names (exit 2)."""
    if first_line.startswith('diff --git ') or first_line.startswith('--- a/'):
        print("Error: stdin looks like a git diff patch, not a list of file paths.\n"
              "Use 'git diff --name-only' to get file names:\n"
              "  git diff --name-only | reveal --stdin", file=sys.stderr)
        sys.exit(2)


def _stdin_line_entry(target: str, args: 'Namespace',
                      run_line: Callable[[Invocation], Optional[int]]) -> Optional[dict]:
    """The document's entry for one line: a command line or a URI is answered as its direct request, a path line
    after the ``--ext`` filter; None for a line left out."""
    words = _request_words(target)
    if words is not None:
        if '--stdin' in words:
            return _stdin_entry(target, lambda: _refused_line(target))
        return _stdin_entry(target, lambda: run_line(Invocation.parse(['reveal', *words, *_line_flags(args)])))
    if _passes_ext_filter(target, getattr(args, 'ext', None)):
        return _stdin_path_entry(target, args)
    return None


def _refused_line(target: str) -> int:
    print(f"Error: {target}: a batch line cannot read --stdin itself", file=sys.stderr)
    return 2


def _line_flags(args: 'Namespace') -> List[str]:
    """The flags every line of the document joins: the run's own, minus those that shape the document."""
    return [word for word in _batch_flags(args) if word not in _DOCUMENT_FLAGS]


def _stdin_entry(target: str, run: Callable[[], Optional[int]]) -> dict:
    """One request of the list answered by *run* as the direct request ``reveal LINE FLAGS``, captured: its exit code and
    its JSON answer. The error line a failed request prints still reaches stderr, as it does alone."""
    import io
    import json
    from contextlib import redirect_stderr, redirect_stdout
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = run() or 0
    diagnostic = err.getvalue().strip()
    if err.getvalue():
        sys.stderr.write(err.getvalue())
    try:
        data = json.loads(out.getvalue())
    except ValueError:
        data = None
    entry: Dict[str, Any] = {'request': target, 'exit_code': code,
                             'outcome': outcome_of(data) if isinstance(data, dict) else ('failed' if code else 'ok'),
                             'data': data}
    if data is None and diagnostic:
        entry['error'] = diagnostic.partition('\n')[0]
    return entry


def _stdin_path_entry(target: str, args: 'Namespace') -> Optional[dict]:
    """A path line, as the document answers it: ``reveal PATH``. A missing path, a directory or a file reveal does not
    read is left out with a warning, as in the text list; an unreadable file is required input the answer lacks (exit
    3, BACK-2527)."""
    if _passed_over(target, args):
        return None
    if not os.access(target, os.R_OK):
        _note_skipped(f"{target} is not readable, skipping", lost=True)
        return {'request': target, 'exit_code': 3, 'outcome': 'failed', 'data': None, 'error': f'{target} is not readable'}
    line_args = _line_args(target, args, *_DOCUMENT_OPTIONS)
    return _stdin_entry(target, lambda: _answer_path_line(target, line_args, _line_flags(args)))


def _stdin_document(args: 'Namespace', run_line: Callable[[Invocation], Optional[int]]) -> NoReturn:
    """Answer every line of stdin as its direct request and print them as one ``batch`` document (BACK-3054): the
    entries in input order, a count of entries per exit code, and ``overall_exit``, the exit of the most severe
    request, which is the exit of this command. ``--only-failures`` keeps the entries that exited non-zero and
    ``--summary`` drops the entries."""
    from ..routing.subcommand import subcommand_json
    entries: List[dict] = []
    for line in _request_lines():
        target = line.strip()
        if not target:
            continue
        if not entries:
            _refuse_patch_input(target)
        entry = _stdin_line_entry(target, args, run_line)
        if entry is not None:
            entries.append(entry)
    codes = [entry['exit_code'] for entry in entries]
    overall_exit = max([0, *codes])
    document: Dict[str, Any] = {
        'results': [e for e in entries if e['exit_code']] if getattr(args, 'only_failures', False) else entries,
        'summary': {'total': len(entries), 'by_exit': {str(c): codes.count(c) for c in sorted({0, 1, 2, 3, *codes})}},
        'overall_exit': overall_exit,
    }
    if getattr(args, 'summary', False):
        del document['results']
    # boundary-ok: print -- the run's one JSON document.
    print(subcommand_json(document, name='batch', source='stdin', source_type='stdin'))
    sys.exit(overall_exit)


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
    from ...checks import require_schema
    from ...utils.results import ResultBuilder
    from ...rendering.schema import schema_batch_text
    from ..routing.subcommand import emit_subcommand_result

    schema_name = args.validate_schema
    schema = require_schema(schema_name, args, result_type='schema_validation_batch', source='stdin',
                            source_type='runtime', render=lambda r: schema_batch_text(r, args.format))
    results = [_schema_batch_entry(target, schema, args)
               for line in _request_lines() if (target := line.strip())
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
