"""Stdin and batch processing handlers for reveal CLI.

Implements --stdin mode: a list of paths, URIs and command lines, answered one at a time or, with
``--format json``, as one ``batch`` document (BACK-3054).
"""

import os
import shlex
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Optional, Dict, List, Any, NoReturn, Iterator, Tuple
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
    from ..check_document import CheckedFile, CheckTally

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


def refused_as_file(target: str, form: str) -> Optional[str]:
    """Why a line of a list *form* reads as files is refused, a URI or a command line; None for a path (an existing one is
    never refused)."""
    words = _request_words(target)
    if words is None or (len(words) == 1 and '://' not in target):
        return None
    instead = 'health-check a list of URIs with reveal health --stdin' if '://' in words[0] else \
        'answer a list of command lines with reveal --stdin'
    return f'{target}: {form} checks file paths; {instead}'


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


def _process_stdin_request(target: str, args: 'Namespace', run_line: Callable[[Invocation], Optional[int]]) -> Optional[int]:
    """Answer a line that is a command line or a URI and return its exit code; None for a path line. A command
    line answers as its direct request (BACK-2707)."""
    words = _request_words(target)
    return None if words is None else _process_stdin_command(words, target, args, run_line)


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


def _passed_over(target: str, args: 'Namespace', passed: List[str]) -> bool:
    """Whether a path line is left out of any list with a warning: it is gone (a deleted path of ``git diff --name-only``,
    BACK-1426), no regular file, or one reveal does not read (an added image, BACK-3240, BACK-3514). Its reason joins
    *passed*, which ``none_read`` judges when the list ends."""
    from reveal.file_handler import analyzer_class_for
    path = Path(target)
    why = instead = ''
    if not path.exists():
        why = f'{target} not found'
    elif path.is_dir():
        why, instead = f'{target} is a directory', f' (use reveal {target}/ directly)'
    elif not path.is_file():
        why = f'{target} is not a regular file'
    elif os.access(path, os.R_OK) and analyzer_class_for(str(path), getattr(args, 'fallback', None) is not False) is None:
        why = f'{target} is not a file reveal reads'  # `check DIR` passes it over too
    if why:
        _note_skipped(f'{why}, skipping{instead}')
        passed.append(why)
    return bool(why)


def none_read(passed: List[str], taken: int) -> str:
    """The error of a list that named paths and read none, or '': every line is in *passed*, the reasons it was passed over
    for, and *taken*, the lines answered, refused or lost, is 0. It is an invalid request, exit 2, as each path is as an
    argument; a list with no line is not (BACK-3571)."""
    if taken or not passed:
        return ''
    return f'No listed path was read: {passed[0]}' + (f' (and {len(passed) - 1} more)' if len(passed) > 1 else '')


def _unanswered(target: str, args: 'Namespace', passed: List[str]) -> Optional[str]:
    """None when a path line of a text list is a file to answer; else it was left out with a warning, and a text that is
    not empty says why the answer lacks it.

    An unreadable file is skipped, but unlike a missing one it is required input the answer lacks: the run is
    incomplete (exit 3) without ending the whole list (BACK-1424, BACK-2527).
    """
    if _passed_over(target, args, passed):
        return ''
    why = None
    if not os.access(target, os.R_OK):
        why = f'{target} is not readable'
    elif _over_limit(Path(target)):
        why = f'{target} is over the {FileAnalyzer.MAX_INPUT_SIZE:,}-byte limit'
    if why:
        _note_skipped(f'{why}, skipping', lost=True)
    return why


def _request_lines() -> Iterator[str]:
    """The lines of stdin, each a request: a password in its address is not printed back."""
    for line in sys.stdin:
        note_request(line)
        yield line


def handle_stdin_mode(args: 'Namespace', run_line: Callable[[Invocation], Optional[int]]) -> None:
    """Run a --stdin batch as one host request (BACK-2474).

    A batch is a long-lived entry point: one request lets the request-owned caches (the calls
    callers index, the import graph) be reused across its lines, revalidated on entry and
    sealed on exit, instead of read without revalidation or rebuilt per line.
    """
    with host_request(), request_masking((), late=True):
        _run_stdin_mode(args, run_line)


def _run_stdin_mode(args: 'Namespace', run_line: Callable[[Invocation], Optional[int]]) -> None:
    """Handle --stdin mode to process files/URIs from stdin.

    Args:
        args: Parsed arguments
        run_line: Runs one command line as ``reveal`` does and returns its exit code (``main.run_contained``)

    Supports file paths, URIs (scheme://resource) and command lines (BACK-2707): a line that is not an
    existing path and starts with a command or a URI answers as ``reveal LINE BATCH-FLAGS``, and a file path as
    ``reveal PATH BATCH-FLAGS`` (BACK-3244). The exit is the most severe of the lines' (COMMAND_MODEL 'Transports'),
    3 > 2 > 1 > 0; a file the answer lacks is 3 (D6, BACK-2527), a missing one is not counted (BACK-1426) unless the list
    has nothing else (``none_read``).

    With ``--format json`` the whole list is one ``batch`` document: every line answered as its direct request, each
    entry with the exit code that request has alone (BACK-3054). The check of a list of files is ``check_list``'s.
    """
    from ..routing.file import reject_stdin_element_flag
    reject_stdin_element_flag(args)  # --section, or `@list NAME`, names one element of one file (BACK-1765)

    if getattr(args, 'validate_schema', None) and not getattr(args, 'check', False):
        _handle_schema_batch(args)
        return

    if args.format == 'json':
        _stdin_document(args, run_line)  # exits
    worst_exit = taken = 0  # the exit of the lines answered as their direct requests (BACK-1556, BACK-3244), and their number
    passed: List[str] = []

    # Read paths/URIs from stdin (one per line)
    first_line_checked = False
    for line in _request_lines():
        target = line.strip()
        if not target:
            continue  # Skip empty lines

        if not first_line_checked:
            first_line_checked = True
            _refuse_patch_input(target)

        line_exit = _process_stdin_request(target, args, run_line)
        if line_exit is None:
            if not _passes_ext_filter(target, getattr(args, 'ext', None)):
                continue
            line_exit = _answer_stdin_file(target, args, passed)
        taken += line_exit is not None
        worst_exit = max(worst_exit, line_exit or 0)

    unread = none_read(passed, taken)
    if unread:
        print(f'Error: {unread}', file=sys.stderr)
    sys.exit(2 if unread else worst_exit)


def _answer_stdin_file(target: str, args: 'Namespace', passed: List[str]) -> Optional[int]:
    """A path line of the text list: its answer or its refusal, in its place, and its exit code; None when passed over."""
    lost = _unanswered(target, args, passed)
    if lost is not None:
        return 3 if lost else None
    return _said_failed(target, _answer_path_line(target, _line_args(target, args), _batch_flags(args)), args)


def _refuse_patch_input(first_line: str) -> None:
    """Detect the common mistake of piping a git diff patch instead of file names (exit 2)."""
    if first_line.startswith('diff --git ') or first_line.startswith('--- a/'):
        print("Error: stdin looks like a git diff patch, not a list of file paths.\n"
              "Use 'git diff --name-only' to get file names:\n"
              "  git diff --name-only | reveal --stdin", file=sys.stderr)
        sys.exit(2)


def _stdin_line_entry(target: str, args: 'Namespace', run_line: Callable[[Invocation], Optional[int]],
                      passed: List[str]) -> Optional[dict]:
    """The document's entry for one line: a command line or a URI is answered as its direct request, a path line
    after the ``--ext`` filter; None for a line left out."""
    words = _request_words(target)
    if words is not None:
        if '--stdin' in words:
            return _stdin_entry(target, lambda: _refused_line(target))
        return _stdin_entry(target, lambda: run_line(Invocation.parse(['reveal', *words, *_line_flags(args)])))
    if _passes_ext_filter(target, getattr(args, 'ext', None)):
        return _stdin_path_entry(target, args, passed)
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


def _stdin_path_entry(target: str, args: 'Namespace', passed: List[str]) -> Optional[dict]:
    """A path line, as the document answers it: ``reveal PATH``. A missing path, a directory or a file reveal does not
    read is left out with a warning, as in the text list; an unreadable file is required input the answer lacks (exit
    3, BACK-2527)."""
    if _passed_over(target, args, passed):
        return None
    if not os.access(target, os.R_OK):
        _note_skipped(f"{target} is not readable, skipping", lost=True)
        return {'request': target, 'exit_code': 3, 'outcome': 'failed', 'data': None, 'error': f'{target} is not readable'}
    line_args = _line_args(target, args, *_DOCUMENT_OPTIONS)
    return _stdin_entry(target, lambda: _answer_path_line(target, line_args, _line_flags(args)))


def _stdin_document(args: 'Namespace', run_line: Callable[[Invocation], Optional[int]]) -> NoReturn:
    """Answer every line of stdin as its direct request and print them as one ``batch`` document (BACK-3054): the
    entries in input order, a count of entries per exit code, and ``overall_exit``, the exit of the most severe
    request, which is the exit of this command, or 2 for a list that read none of its paths. ``--only-failures`` keeps the entries that exited non-zero and
    ``--summary`` drops the entries."""
    from ..routing.subcommand import subcommand_json
    entries: List[dict] = []
    passed: List[str] = []
    for line in _request_lines():
        target = line.strip()
        if not target:
            continue
        if not entries:
            _refuse_patch_input(target)
        entry = _stdin_line_entry(target, args, run_line, passed)
        if entry is not None:
            entries.append(entry)
    codes = [entry['exit_code'] for entry in entries]
    unread = none_read(passed, len(entries))
    overall_exit = 2 if unread else max([0, *codes])
    document: Dict[str, Any] = {
        'results': [e for e in entries if e['exit_code']] if getattr(args, 'only_failures', False) else entries,
        'summary': {'total': len(entries), 'by_exit': {str(c): codes.count(c) for c in sorted({0, 1, 2, 3, *codes})}},
        'overall_exit': overall_exit,
    }
    if getattr(args, 'summary', False):
        del document['results']
    if unread:
        document.update(error=unread, meta={'errors': [{'code': 'invalid_request', 'message': unread}]})
    # boundary-ok: print -- the run's one JSON document.
    print(subcommand_json(document, name='batch', source='stdin', source_type='stdin'))
    sys.exit(overall_exit)


def _validated_file(target: str, schema: dict, args: 'Namespace') -> 'CheckedFile':
    """One Markdown file's validation, as ``reveal check`` keeps a file's result; one that cannot be read is an ``error``."""
    from ..check_document import CheckedFile
    from ...checks import collect_schema_detections, parse_status
    from ...registry import get_analyzer
    from ...utils.path_utils import to_posix

    detections: List[Any] = []
    problem = 'No analyzer available for input'
    try:
        analyzer_class = get_analyzer(target, allow_fallback=getattr(args, 'fallback', None) is not False)
        if analyzer_class is not None:
            detections, degraded, errors = collect_schema_detections(analyzer_class(target), target, schema, args)
            return CheckedFile(to_posix(target), detections, parse_status(degraded, None, None, errors))
    except (OSError, ValueError) as exc:
        problem = failure_of(exc).cause
    return CheckedFile(to_posix(target), detections, {'status': 'error', 'detail': problem})


def _lines_to_validate(args: 'Namespace') -> Tuple[List[str], List[str], List[str]]:
    """(Markdown files, refusals, why each line passed over was) of stdin, each line taken as ``reveal check --stdin`` takes it
    (BACK-3559): a request is refused, and a line that is gone, a directory or not Markdown is left out with a warning."""
    from ...registry import get_markdown_extensions
    files: List[str] = []
    refused: List[str] = []
    passed: List[str] = []
    lines = [line.strip() for line in _request_lines()]
    targets = [line for line in lines if line]
    if targets:
        _refuse_patch_input(targets[0])
    for target in targets:
        refusal = refused_as_file(target, 'reveal --stdin --validate-schema')
        if refusal:
            refused.append(refusal)
            print(f'Error: {refusal}', file=sys.stderr)
        elif not _passes_ext_filter(target, getattr(args, 'ext', None)):
            continue
        elif _passed_over(target, args, passed):
            continue
        elif Path(target).suffix.lower() not in get_markdown_extensions():
            passed.append(f'{target} is not a Markdown file')
            _note_skipped(f'{passed[-1]}, skipping')
        else:
            files.append(target)
    return files, refused, passed


def _request_problems(refusals: List[str], validated: int, passed: List[str], fmt: str) -> Tuple[str, List[str]]:
    """The ``error`` of a validation list that is no valid request, or '', and its ``invalid_request`` entries. In text and
    grep each of *refusals* is on stderr already."""
    if not (validated or refusals):
        unasked = none_read(passed, 0) or 'No files selected for schema validation'
        return unasked, [unasked]
    if fmt != 'json' or not refusals:
        return '', []
    return '' if validated else f'No file was validated: {refusals[0]}', refusals


def _validation_rows(checked: List['CheckedFile'], rules_missing: bool,
                     refused: bool) -> Tuple['CheckTally', List[dict], Dict[str, Any]]:
    """The tally, ``results`` and ``summary`` of a validation list. *rules_missing*: a rule module did not load, so no file was
    validated by all its rules (3); *refused*: a line, or the whole list, is no valid request (2)."""
    from ..check_document import CheckTally, file_entry
    from ...rendering.schema import validation_outcome
    from ...utils.severity import check_exit_code
    tally = CheckTally()
    for one in checked:
        tally.add(one)
    results = [file_entry(one, one.detections) for one in checked]
    outcomes = [validation_outcome(row) for row in results]
    scanned = check_exit_code(tally.total_issues, tally.files_errored, tally.files_degraded, scan_incomplete=rules_missing)
    return tally, results, {
        'total': len(results), 'valid': outcomes.count('valid'), 'invalid': outcomes.count('invalid'),
        'errors': outcomes.count('error'), 'total_issues': tally.total_issues, 'severity_counts': tally.severity_totals,
        'exit_code': max(scanned, 2 if refused else 0)}


def _handle_schema_batch(args: 'Namespace') -> None:
    """Load once, collect every selected input, then emit one result and its exit: each file has the entry ``reveal check``
    gives it (BACK-3543 point 7), and ``meta.warnings`` names what was lost as it does there (BACK-3559). The options are the
    direct request's: one ``reveal FILE.md --validate-schema NAME`` does not read exits 2 before a line is read (BACK-3244)."""
    from ..check_document import note_losses
    from ...checks import require_schema
    from ...reveal_types import CONTRACT_VERSION
    from ...rules import RuleRegistry
    from ...utils.results import ResultBuilder
    from ...rendering.schema import schema_batch_text
    from ..routing.path_reads import refusal_of
    from ..routing.subcommand import emit_subcommand_result

    schema_name = args.validate_schema
    refused = refusal_of(Path('FILE.md'), 'FILE.md', _line_args('FILE.md', args))
    if refused:
        emit_subcommand_result(dict(ResultBuilder.create(
            'schema_validation_batch', 'stdin', source_type='stdin', contract_version=CONTRACT_VERSION,
            errors=[{'code': 'invalid_request', 'message': refused}], error=refused, schema=schema_name, results=[])),
            args, name='schema_validation_batch', source='stdin', source_type='stdin', render=lambda _result: None, error_exit_code=2)
    schema = require_schema(schema_name, args, result_type='schema_validation_batch', source='stdin',
                            source_type='stdin', render=lambda r: schema_batch_text(r, args.format))
    files, refusals, passed = _lines_to_validate(args)
    checked = [_validated_file(target, schema, args) for target in files]
    unloaded = RuleRegistry.load_failures() if files else []
    error, invalid = _request_problems(refusals, len(files), passed, args.format)
    tally, results, summary = _validation_rows(checked, bool(unloaded), bool(error or refusals))
    result = dict(ResultBuilder.create(
        'schema_validation_batch', 'stdin', source_type='stdin',
        errors=[{'code': 'invalid_request', 'message': text} for text in invalid],
        data={'schema': schema_name, 'results': results, 'summary': summary, **({'error': error} if error else {})}))
    if args.format == 'json':  # in text and grep each file's own row says what was lost
        note_losses(result, tally, unloaded, scan_incomplete=bool(unloaded))
    emit_subcommand_result(
        result, args, name='schema_validation_batch', source='stdin', source_type='stdin', error_exit_code=2,
        render=lambda r: schema_batch_text(r, args.format, rules_missing=bool(unloaded)))
    sys.exit(summary['exit_code'])
