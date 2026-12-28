"""Clean, simple CLI for reveal."""

import sys
import os
import io
import re
import shlex
import json
import time
try:
    import resource  # POSIX-only; used for --perf RSS reporting
except ImportError:  # Windows CPython has no `resource` module
    resource = None  # type: ignore[assignment]
from pathlib import Path
from argparse import SUPPRESS, Namespace
from contextlib import contextmanager
from typing import Optional, Tuple, Any, List, TextIO, cast
from collections.abc import Callable, Iterator, Sequence


from .logging_setup import configure_stderr_logging
from .registry import FALLBACK_SUPPORT_NOTE, display_name_for_extension, fallback_languages, get_all_analyzers
from . import __version__
from .utils import copy_to_clipboard, check_for_updates
from .cli.global_flags import apply_global_flags
from .cli.routing.formats import (OutputSinkError, apply_output_sinks, drop_file_sinks, exit_on_sink_error,
                                  require_format_default, show_subcommand_formats)
from .cli.invocation import (COMMANDS, Invocation, RetiredSpellingError, invocation_scope, note_discovery_flags,
                             refused_noun_row,
                             note_path_read_flags, record_typed_spellings, retirement_note)
from .cli.lost_output import detach_stdout, is_closed_reader, open_closed_streams, settle_stdout
from .config import disable_breadcrumbs_permanently
from .utils.env_settings import env_on, env_text


PERF_LOG_PATH = Path(env_text('REVEAL_PERF_LOG_PATH') or Path.home() / '.reveal' / 'perf.jsonl')


# BACK-1231: moved to reveal/logging_setup.py so pool workers can call it
# without importing the CLI. Re-exported here for any caller using the old name.
_configure_stderr_logging = configure_stderr_logging


def _log_perf(start: float, argv_snapshot: List[str], exit_code: int) -> None:
    """Append one JSON line describing this invocation to PERF_LOG_PATH.

    Never raises — perf logging must not break normal operation.
    """
    try:
        if resource is None:
            peak_rss_kb = None  # Windows: no resource-usage API
        else:
            ru_self = resource.getrusage(resource.RUSAGE_SELF)
            ru_children = resource.getrusage(resource.RUSAGE_CHILDREN)
            peak_rss_kb = ru_self.ru_maxrss + ru_children.ru_maxrss
            if sys.platform == 'darwin':
                peak_rss_kb //= 1024  # macOS reports ru_maxrss in bytes, not KB
    except Exception:  # boundary-ok: broad-except -- peak-RSS telemetry sidecar: a platform without resource usage reports no peak
        peak_rss_kb = None

    record = {
        'ts': time.time(),
        'pid': os.getpid(),
        'argv': [mask_url_passwords(word) for word in argv_snapshot],
        'elapsed_s': round(time.perf_counter() - start, 3),
        'peak_rss_kb': peak_rss_kb,
        'exit_code': exit_code,
        'max_workers_env': env_text('REVEAL_MAX_WORKERS'),
    }

    try:
        PERF_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(PERF_LOG_PATH, 'a', encoding='utf-8') as f:
            f.write(json.dumps(record) + '\n')
    except OSError:
        # Perf log is a best-effort diagnostic sidecar — disk full, permission
        # denied, or a read-only filesystem must never fail the actual command.
        pass


class TeeWriter:
    """Write to both original stdout and a capture buffer (for --copy mode)."""
    def __init__(self, original: Any, capture: io.StringIO) -> None:
        self.original = original
        self.capture = capture

    def write(self, data: str) -> None:
        self.original.write(data)
        self.capture.write(data)

    def flush(self) -> None:
        self.original.flush()
        self.capture.flush()

    def __getattr__(self, name: str) -> Any:
        return getattr(self.original, name)


from .cli import (
    create_argument_parser,
    validate_navigation_args,
    handle_list_supported,
    handle_languages,
    handle_adapters,
    handle_explain_file,
    handle_capabilities,
    handle_show_ast,
    handle_language_info,
    handle_agent_help,
    handle_rules_list,
    handle_profiles_list,
    handle_schema,
    handle_explain_rule,
    handle_list_schemas,
    handle_discover,
    handle_stdin_mode,
    check_stdin_paths,
    handle_decorator_stats,
    handle_uri,
    handle_file_or_directory,
    reject_ignored_element,
    reject_ignored_path,
    reject_stdin_for_path_mode,
    reject_stdin_check,
    handle_file,
)
from .utils.path_utils import failure_of
from .utils.request_masking import request_masking
from .utils.secrets import mask_url_passwords
from .errors import ConfigLoadError, ConfigValidationError, NavRequestValidationError, TestLayoutValidationError


def _warn_if_subcommand_shadows_path(name: str) -> None:
    """Hint on stderr when a bare verb (e.g. `reveal overview`) silently
    shadows a same-named file/dir in cwd (BACK-1112).

    The precedence itself (bare word = verb, `./x` or `x/` = path) is
    intentional and correct -- this only makes the shadowing visible
    instead of silent.
    """
    if not os.path.exists(name):
        return
    target = f'./{name}/' if os.path.isdir(name) else f'./{name}'
    print(
        f"note: {target} exists — use ./{name} or {name}/ to target it",
        file=sys.stderr,
    )


def _subcommand_formats(name: str) -> Optional[Tuple[str, ...]]:
    """The --format values ``reveal <name>`` renders: its same-named adapter's declaration,
    else its COMMANDS entry. None: nothing to enforce."""
    from . import adapters as _adapters  # noqa: F401 -- registers every adapter
    from .adapters.base import get_adapter_class
    from .cli.routing.formats import declared_output_formats
    adapter_class = get_adapter_class(name)
    return (declared_output_formats(adapter_class) if adapter_class is not None
            else COMMANDS[name].formats)


def _show_subcommand_options(parser: Any, name: str) -> None:
    """Leave out of ``reveal <name> --help`` and its usage the global options the command
    rejects: ``--also-json`` unless its ``CommandSpec.also_json`` says it writes one (BACK-2094)."""
    if COMMANDS[name].also_json:
        return
    for action in parser._actions:
        if '--also-json' in action.option_strings:
            action.help = SUPPRESS


def _require_subcommand_format(name: str, args: Any,
                               formats: Optional[Tuple[str, ...]] = None) -> None:
    """A subcommand renders what its adapter (or its COMMANDS entry) declares;
    any other --format is rejected, not printed as text (BACK-1425)."""
    from .cli.routing.formats import reject_unhonored_also_json, require_supported_format
    supported = formats if formats is not None else _subcommand_formats(name)
    require_supported_format(args, supported, f"reveal {name}")
    if not COMMANDS[name].also_json:
        reject_unhonored_also_json(args, f"reveal {name}")


def _setup_console() -> None:
    """Make stdout/stderr unable to crash on non-ASCII output.

    Windows: force UTF-8 (emoji/box-drawing support).  Elsewhere: keep the stream's
    declared encoding but never raise on an unencodable character -- a C/POSIX locale
    or a cp1252 pipe would otherwise die with UnicodeEncodeError on '→' or '✅'
    (BACK-1351).  Unencodable characters print as '?'.
    """
    windows = sys.platform == 'win32'
    if windows:
        os.environ.setdefault('PYTHONIOENCODING', 'utf-8')
    for stream in (sys.stdout, sys.stderr):
        if not hasattr(stream, 'reconfigure'):
            continue
        if windows:
            stream.reconfigure(encoding='utf-8', errors='replace')
        elif (getattr(stream, 'encoding', None) or '').lower().replace('_', '-') not in ('utf-8', 'utf8'):
            stream.reconfigure(errors='replace')


def _handle_clipboard_copy(captured_output: io.StringIO, original_stdout: Any) -> None:
    """Handle clipboard copy after command execution.

    Args:
        captured_output: StringIO buffer containing captured stdout
        original_stdout: Original stdout stream
    """
    sys.stdout = original_stdout
    output_text = captured_output.getvalue()
    if not output_text:
        return

    if copy_to_clipboard(output_text):
        print(f"\n📋 Copied {len(output_text)} chars to clipboard", file=sys.stderr)
    else:
        msg = "Could not copy to clipboard (no clipboard utility found)"
        print(f"\n⚠️  {msg}", file=sys.stderr)
        print("   Install xclip, xsel (Linux), or use pbcopy (macOS)", file=sys.stderr)


@contextmanager
def _copy_scope(enabled: bool) -> Iterator[None]:
    """--copy: tee stdout while the command runs, then copy what it printed."""
    if not enabled:
        yield
        return
    captured_output = io.StringIO()
    original_stdout = sys.stdout
    sys.stdout = cast(TextIO, TeeWriter(original_stdout, captured_output))  # duck-typed stream
    try:
        yield
    finally:
        _handle_clipboard_copy(captured_output, original_stdout)


def _begin_invocation_caches() -> None:
    """Each ``main()`` is one invocation: outside a host request, drop the validated (tree-stamped) entries an earlier
    invocation built without a stamp, which nothing would revalidate (the I002 graph served a removed cycle). Inside a
    host request (MCP's ``reveal_run``) the request owns the caches. A fresh process has nothing to drop
    (BACK-2523, BACK-2054)."""
    from .utils.request_cache import drop_unstamped_validated, in_host_request
    if not in_host_request():
        drop_unstamped_validated()


def main(argv: Optional[Sequence[str]] = None) -> None:
    """Main CLI entry point. ``argv`` defaults to the process's own (``argv[0]`` is the program)."""
    open_closed_streams()
    _configure_stderr_logging()
    _setup_console()
    _begin_invocation_caches()
    invocation = Invocation.parse(sys.argv if argv is None else argv)

    perf_enabled = invocation.perf or env_on('REVEAL_PERF_LOG')
    start = time.perf_counter()
    exit_code = 0
    exited = None
    try:
        exited = _settled(run_contained(invocation))
        exit_code = exited or 0
    except BaseException:  # boundary-ok: broad-except -- records the exit code for telemetry and re-raises; nothing is swallowed
        exit_code = 1
        raise
    finally:
        if perf_enabled:
            _log_perf(start, list(invocation.argv), exit_code)
    if exited is not None:
        raise SystemExit(exited)


def _settled(exited: Optional[int]) -> Optional[int]:
    """The run's exit code once its output is out: 3 when stdout could not take it (a full disk), whatever it was."""
    lost = settle_stdout()
    if lost is None:
        return exited
    print(lost, file=sys.stderr)  # boundary-ok: print -- the requested output could not be written
    return 3


def run_contained(invocation: Invocation) -> Optional[int]:
    """One command line run and ended by :func:`_run_to_exit`, with no password its target spells printed back."""
    with request_masking(invocation.argv):
        return _run_to_exit(invocation)


def _run_to_exit(invocation: Invocation) -> Optional[int]:
    """Run one command line as ``reveal`` does and return the code it exited with instead of exiting (None when
    it returned without exiting): the process entry point and each ``--stdin`` command line (BACK-2707) end
    the same way."""
    try:
        with invocation_scope(invocation):
            _dispatch_and_run(invocation)
    except (RetiredSpellingError, NavRequestValidationError, TestLayoutValidationError, ConfigValidationError) as exc:
        # Each owner supplies an explicit invalid-request origin and public diagnostic.
        message = exc.entry.text if isinstance(exc, RetiredSpellingError) else str(exc)
        print(f'error: {message}', file=sys.stderr)  # boundary-ok: print -- the invalid-invocation error line
        return 2
    except ConfigLoadError as exc:  # test_layout's required source included (TestLayoutConfigError)
        print(f'error: {exc}', file=sys.stderr)  # boundary-ok: print -- required selected configuration failure
        return 3
    except OSError as exc:
        if is_closed_reader(exc):  # `reveal --help | head`: the parser printed it, before anything ran
            detach_stdout()
            return 0
        lost = settle_stdout(exc)
        if lost is None:  # some other file's error
            raise
        print(lost, file=sys.stderr)  # boundary-ok: print -- the requested output could not be written
        return 3
    except SystemExit as e:
        if e.code is None or isinstance(e.code, int):
            return e.code or 0
        print(e.code, file=sys.stderr)  # boundary-ok: print -- what the interpreter prints for a non-integer exit
        return 1
    return None


def _dispatch_and_run(invocation: Invocation, admit: Optional[Callable[[Namespace, Optional[str]], None]] = None) -> None:
    """Parse the invocation once, apply its global flags, and run it (BACK-1058).

    The subcommand and path/URI forms differ only in which parser reads the command line
    and what runs the result. Everything else is applied here, once, for both. *admit*, from a
    host that runs this dispatch (MCP ``reveal_run``), sees the parsed request and the command
    that reads it before anything runs, and raises to refuse it.
    """
    args, run, command = _prepare(invocation)
    if admit is not None:
        admit(args, command)
    from .cli.routing.declared import validate_execution_policy
    validate_execution_policy(args, command)
    apply_global_flags(args)
    # --copy comes from the parsed args, so every spelling argparse accepts (-c, -qc,
    # --copy) is honored. A raw scan of argv missed the combined short form.
    with _copy_scope(bool(getattr(args, 'copy', False))):
        try:
            try:
                run()
            except SystemExit:
                # A special mode ends in sys.exit(0) after printing (--rules, --discover): flush
                # before the exit leaves this try, or `| head` fails at interpreter exit (BACK-1767).
                sys.stdout.flush()
                raise
            # Flush here so a reader that closed early (`| head`) raises inside this
            # try: output smaller than the buffer otherwise failed at interpreter exit
            # with "Exception ignored ... BrokenPipeError" and exit 120 (BACK-1510).
            sys.stdout.flush()
        except OSError as exc:
            if not is_closed_reader(exc):
                raise
            detach_stdout()
            sys.exit(0)


def _apply_output_sinks(parser, args: Namespace, invocation: Invocation) -> None:
    """Resolve the request's ``--output`` sinks; a malformed one is the parser's usage error (in JSON mode, the
    invalid-request document, where the parser answers one). A retired sink spelling at the error stage (``--also-json``)
    answers as the parser's other refusals do (``answer_retired_spelling``, BACK-2627). The format is settled after this,
    so a ``REVEAL_FORMAT`` it comes from is judged here."""
    invalid_request = getattr(parser, 'invalid_request', None)  # the main and declared parsers; not every command's
    try:
        apply_output_sinks(args, invocation)
    except RetiredSpellingError as error:
        from .cli.routing.declared import answer_retired_spelling
        answer_retired_spelling(error, args, lambda text: invalid_request(text, args) if invalid_request else None)
    except OutputSinkError as error:
        drop_file_sinks(args)
        answer_in_json = getattr(parser, 'answer_in_json', None)  # the main and declared parsers; not every command's
        if answer_in_json is not None:
            answer_in_json(str(error), args)
        exit_on_sink_error(error)
    require_format_default(args, invocation)


# Modes that print one format whatever --format asks, by the values the flag ledger cannot see: --help-all
# exits inside the parse, and an always-JSON mode's `--format text` equals the default (BACK-2821).
_UNSEEN_FORMATS: Tuple[Tuple[str, str, Tuple[str, ...]], ...] = (
    ('--help-all', 'text', ('json', 'typed', 'grep')),
    ('--discover', 'JSON', ('text',)),
    ('--capabilities', 'JSON', ('text',)),
)


def _note_fixed_format(invocation: Invocation) -> None:
    asked = None
    for index, token in enumerate(invocation.argv):
        if token == '--':
            break
        if token.startswith('--format='):
            asked = token.partition('=')[2]
        elif token == '--format':
            asked = next(iter(invocation.argv[index + 1:index + 2]), None)
    for mode, prints, dropped in _UNSEEN_FORMATS:
        if asked in dropped and invocation.typed(mode):
            print(f'Note: --format has no effect on {mode} -- it prints {prints}.', file=sys.stderr)
            return


def _prepare(invocation: Invocation) -> Tuple[Namespace, Callable[[], None], Optional[str]]:
    """Parse ``invocation`` with its command's parser; return the args, what runs them and the command that reads
    them (a declared noun's URI request is read by that noun's command; None for the path/URI form)."""
    name = invocation.command
    if name is None:
        from .cli.routing import PATHLESS_FLAGS
        from .cli.routing.declared import declared_uri_request
        declared = declared_uri_request(invocation.argv, PATHLESS_FLAGS.values())
        if declared is not None:
            return (*_prepare_declared_uri(invocation, *declared), declared[0])
        _check_ghost_flags(invocation)
        _note_fixed_format(invocation)
        parser = create_argument_parser(__version__, full_help=invocation.typed('--help-all'))
        args = _parse_answering_retired(parser, invocation.argv, lambda: parser.parse_args(invocation.argv))
        record_typed_spellings(parser, invocation.argv)
        try:
            note_path_read_flags(invocation)
            note_discovery_flags(args, invocation)
        except RetiredSpellingError as exc:  # --search: the path read's or the URI's own refusal (BACK-2627)
            from .cli.routing.declared import JsonUsageParser, answer_retired_spelling
            main_parser = cast(JsonUsageParser, parser)  # the main parser is one (cli/parser.py)
            answer_retired_spelling(exc, args, lambda text: main_parser.invalid_request(text, args))
        validate_navigation_args(args, parser)
        _apply_output_sinks(parser, args, invocation)
        return args, lambda: _main_impl(invocation, parser, args), None

    _warn_if_subcommand_shadows_path(name)  # before the row, so an error-stage or removed word still shows it
    try:
        retirement_note(f'subcommand:{name}')  # a removed command (no CommandSpec) raises here, its row at error
    except RetiredSpellingError as exc:
        _answer_retired_command(name, invocation, exc)
    sub_parser, runner = COMMANDS[name].load()
    formats = _subcommand_formats(name)
    show_subcommand_formats(sub_parser, formats)
    _show_subcommand_options(sub_parser, name)
    sub_args = _parse_answering_retired(sub_parser, invocation.command_argv,
                                        lambda: sub_parser.parse_args(invocation.command_argv))
    record_typed_spellings(sub_parser, invocation.command_argv)
    _apply_output_sinks(sub_parser, sub_args, invocation)
    _require_subcommand_format(name, sub_args, formats)
    # BACK-1539: the flag ledger and the REVEAL_IGNORE/--exclude walk scope, once for all.
    from .cli.routing.declared import run_answering_command_refusals
    from .cli.routing.subcommand import dispatch_subcommand

    def run() -> None:
        # A noun checks here as its URI and path forms do; `check` runs its own, and tooling commands
        # (`offline --disable-update-check` among them) read nothing from the network first. Not in
        # dispatch_subcommand: reveal.api answers nouns through it (BACK-2951).
        if COMMANDS[name].declared_adapter:
            check_for_updates()
        if name == 'check' and getattr(sub_args, 'stdin', False):  # the batch quality check (BACK-3042)
            run_answering_command_refusals(
                sub_parser, sub_args, lambda: check_stdin_paths(sub_args, handle_file, run_contained))
            return
        run_answering_command_refusals(
            sub_parser, sub_args, lambda: dispatch_subcommand(name, sub_parser, runner, sub_args))
    return sub_args, run, name


def _parse_answering_retired(parser: Any, argv: Sequence[str], parse: Callable[[], Any]) -> Any:
    """*parse*'s answer: *parser* reading *argv*. A legacy switch spelling at the error stage (``--no-breadcrumbs``)
    says its row while argparse reads it, before any args exist, so the request is read again from its words alone
    (``JsonUsageParser.typed_request``) and answered with the parser's invalid-request document in JSON (BACK-2627); a
    parser with no document (a command that is not declared) and text mode keep the error."""
    try:
        return parse()
    except RetiredSpellingError as exc:
        from .cli.routing.declared import JsonUsageParser, answer_retired_spelling
        if not isinstance(parser, JsonUsageParser):
            raise
        typed = parser.typed_request(argv)
        answer_retired_spelling(exc, typed, lambda text: parser.invalid_request(text, typed))


def _answer_retired_command(name: str, invocation: Invocation, error: RetiredSpellingError) -> None:
    """A subcommand's row at the error stage refuses before any of the request runs (a removed noun has no CommandSpec
    left), so the request is read from its words alone (``JsonUsageParser.typed_request``): by the noun's own declared
    parser while it exists, whose invalid-request document is its usage errors' (BACK-2627); else by the main parser's
    options, the document typed by the noun's name (no adapter is left to predict an answer). In text mode the process's
    ``error:`` line says it (``answer_retired_spelling``)."""
    from .cli.routing.declared import JsonUsageParser, _invalid_answer, answer_retired_spelling
    spec = COMMANDS.get(name)
    parser = spec.load()[0] if spec is not None else None
    if isinstance(parser, JsonUsageParser):
        declared = parser.typed_request(invocation.command_argv)
        error = error.naming(getattr(declared, 'path', None))  # the user's target, not <path> (BACK-2971)
        answer_retired_spelling(error, declared, lambda text: parser.invalid_request(text, declared))
    args = cast(JsonUsageParser, create_argument_parser(__version__)).typed_request(invocation.command_argv)
    error = error.naming(getattr(args, 'path', None))
    answer_retired_spelling(error, args, lambda text: _invalid_answer(
        None, name, getattr(args, 'path', None) or '.', text, args, result_type=name, default_fail_on='none'))


def _prepare_declared_uri(invocation: Invocation, noun: str, parser: Any, argv: List[str],
                          uri: str) -> Tuple[Namespace, Callable[[], None]]:
    """A declared noun's URI request, read by that noun's own parser: a flag after the URI is the subcommand's flag
    (COMMAND_MODEL "Flags after a URI", BACK-2673). The URI's path is the resource argument; its query is the
    request's second source, joined with the typed flags by the runner. Dispatched as the subcommand is."""
    from .cli.routing.declared import parse_declared_uri_args, run_declared_uri_command
    from .cli.routing.subcommand import dispatch_subcommand

    def parse():
        # A retired scheme's row is read before its parser, as a retired subcommand's is: the parser's own required
        # options (a required flag) must not answer for a spelling that is refused (BACK-2937).
        if refused_noun_row(noun) is not None:
            try:
                retirement_note(f'scheme:{noun}')
            except RetiredSpellingError as exc:  # name the user's resource, not <path> (BACK-2971)
                raise exc.naming(uri.split('://', 1)[-1].split('?', 1)[0]) from None
        return parse_declared_uri_args(parser, argv)

    args, element = _parse_answering_retired(parser, argv, parse)
    record_typed_spellings(parser, argv)
    _apply_output_sinks(parser, args, invocation)

    def run() -> None:
        check_for_updates()
        query = uri.partition('?')[2]
        dispatch_subcommand(noun, parser, lambda typed: run_declared_uri_command(noun, uri, element, typed), args,
                            '?' + query if query else '')
    return args, run


# Special modes that answer and exit: (dest, handler run on the tracked args). Each runs
# under the flag ledger, so a flag it never reads is named instead of dropped
# (`reveal --rules --format json` printed text with no note, BACK-1606). A handler reads
# its options from the args it is handed, which is what counts them as used.
_SPECIAL_MODES: List[Tuple[str, Callable[[Any], Any]]] = [
    ('list_supported', lambda a: handle_list_supported(list_supported_types)),
    ('languages', lambda a: handle_languages(a.format)),
    ('adapters', lambda a: handle_adapters(getattr(a, 'all', False), a.format)),
    ('language_info', lambda a: handle_language_info(a.language_info)),
    ('explain_file', lambda a: handle_explain_file(a.path, a.verbose)),
    ('capabilities', lambda a: handle_capabilities(a.path)),
    ('show_ast', lambda a: handle_show_ast(a.path, args=a)),
    ('agent_help', lambda a: handle_agent_help()),
    ('rules', lambda a: handle_rules_list(__version__, getattr(a, 'all', False), a.format)),
    ('profiles', lambda a: handle_profiles_list()),
    ('schema', lambda a: handle_schema()),
    ('explain', lambda a: handle_explain_rule(a.explain)),
    ('list_schemas', lambda a: handle_list_schemas()),
    ('discover', lambda a: handle_discover(getattr(a, 'all', False))),
    ('decorator_stats', lambda a: handle_decorator_stats(a.path, a)),
    ('stdin', lambda a: handle_stdin_mode(a, handle_file, run_contained)),  # its routes keep their own ledgers
    ('disable_breadcrumbs', lambda a: disable_breadcrumbs_permanently()),
]
# Always-JSON modes: --format json asks for what they print anyway, so it is honoured.
_JSON_ONLY_MODES = frozenset({'discover', 'capabilities'})


def _run_special_mode(dest: str, handler: Callable[[Any], Any], args: Any) -> None:
    from .cli.routing.ledger import FlagLedger, mark, peek
    if not isinstance(args, Namespace):  # a test's Mock: nothing to track
        handler(args)
        return
    ledger = FlagLedger(args, view=f"--{dest.replace('_', '-')}")
    tracked = ledger.track(args)
    mark(tracked, dest)
    if dest in _JSON_ONLY_MODES and peek(tracked, 'format') == 'json':
        mark(tracked, 'format')
    try:
        with ledger.dispatching(''):
            handler(tracked)
        ledger.complete = True
    except SystemExit as exc:
        ledger.complete = not exc.code  # an error exit reports nothing, as elsewhere
        raise
    finally:
        if ledger.complete:
            ledger.report()


def _handle_special_modes(args: Any) -> bool:
    """Handle special CLI modes that exit early.

    Args:
        args: Parsed command-line arguments

    Returns:
        bool: True if a special mode was handled (caller should exit)
    """
    for dest, handler in _SPECIAL_MODES:
        if not getattr(args, dest, None):
            continue
        from .cli.invocation import refuse_effects_beside
        refuse_effects_beside(args, '--' + dest.replace('_', '-'))
        if getattr(args, 'fail_on', None) is not None:
            print('Error: --fail-on is not supported by discovery, stdin or special modes.', file=sys.stderr)
            sys.exit(2)
        if dest == 'show_ast' and getattr(args, 'grep', None):  # two answers, one request (BACK-3047)
            print('Error: --show-ast and --grep each select the answer: give one of them', file=sys.stderr)
            sys.exit(2)
        reject_stdin_for_path_mode(args, dest)  # --stdin cannot reach a mode that runs before it (BACK-1764)
        if dest == 'stdin':
            reject_stdin_check(args)  # the batch quality check is `reveal check --stdin` (BACK-3042)
        reject_ignored_path(args, dest)  # a mode that reads no path must not drop one (BACK-1751)
        if dest == 'stdin':  # each piped path or URI is answered by its own route
            handler(args)
        else:
            _run_special_mode(dest, handler, args)
        return True
    return False


def _handle_at_file(file_path: str, args):
    """Handle @file syntax - read URIs/paths from a file.

    Args:
        file_path: Path to file containing URIs (one per line)
        args: Parsed CLI arguments

    Similar to --stdin but reads from a file instead of stdin.
    """
    from pathlib import Path
    from .cli.routing.declared import refuse_mode

    path = Path(file_path)
    if not path.exists():
        refuse_mode(f'@{file_path}', f'Error: File not found: {file_path}', args)

    try:
        with open(path, 'r', encoding='utf-8') as f:
            lines = [line.strip() for line in f if line.strip() and not line.startswith('#')]
    except (OSError, ValueError) as e:  # unreadable or not UTF-8
        refuse_mode(f'@{file_path}', f'Error reading {file_path}: {failure_of(e).cause}', args, exit_code=3)

    if not lines:
        refuse_mode(f'@{file_path}', f'Error: No URIs found in {file_path}', args)

    # `reveal @list` is `reveal --stdin < list`: one path for both, so a URI that fails
    # is reported and counted the same way (BACK-1556; this had its own copy that
    # skipped a failure and exited 0).
    old_stdin = sys.stdin
    sys.stdin = io.StringIO('\n'.join(lines))
    try:
        handle_stdin_mode(args, handle_file, run_contained)
    finally:
        sys.stdin = old_stdin


def _check_ghost_flags(invocation: Invocation) -> None:
    """Intercept unsupported flags before argparse to emit targeted suggestions."""
    argv = invocation.argv
    lines_pattern = re.compile(r'^--lines(?:=\S+)?$')
    for i, arg in enumerate(argv):
        if lines_pattern.match(arg):
            # Extract the range value if present (--lines=N-M or --lines N-M)
            range_val = None
            if '=' in arg:
                range_val = arg.split('=', 1)[1]
            elif i < len(argv) - 1 and not argv[i + 1].startswith('-'):
                range_val = argv[i + 1]
            hint = f" {range_val}" if range_val else " N-M"
            path_hint = shlex.quote(argv[0]) if argv and not argv[0].startswith('-') else "file.py"
            print(
                f"reveal: unknown flag --lines. Did you mean:\n"
                f"  reveal {path_hint}:{hint.strip()}    (line range extraction)\n"
                f"  reveal {path_hint} --range {hint.strip()}  (structure range)",
                file=sys.stderr,
            )
            sys.exit(2)


def _validate_effects_cli_target(args: Namespace) -> None:
    """D10's effects target rule, kept as it was (BACK-2627 R5): the effects view names one code file through the
    file-navigation route, so a URI or batch-list target is an invalid request."""
    from .cli.invocation import effects_requested
    if not effects_requested(args):
        return
    target = getattr(args, 'path', None)
    if not target or '://' in target or target.startswith('@'):
        raise NavRequestValidationError('--effects requires one code file; URI and batch-list targets are unsupported.')


def _main_impl(invocation: Invocation, parser: Any, args: Namespace) -> None:
    """Run the path/URI form with its parsed ``args``."""
    # Check for updates (once per day, non-blocking, opt-out available)
    check_for_updates()

    reject_ignored_element(args)  # an element-less flag must not drop a second path (BACK-1715)

    # Handle special modes (exit early)
    if _handle_special_modes(args):
        return

    _validate_effects_cli_target(args)

    # Path is required for normal operation. A truly bare invocation (no args
    # at all) advertises what reveal does instead of dumping argparse usage
    # (BACK-976), as the one agent screen --agent-help prints (BACK-2879). Any
    # other no-path case (a flag combo with nothing to act on) keeps the
    # original argparse-usage fallback.
    if not args.path:
        if invocation.bare:
            handle_agent_help()
        parser.error('name what to read: a path, a URI or a command (reveal --help)')

    # Handle @file syntax - read URIs from file
    if args.path.startswith('@'):
        _handle_at_file(args.path[1:], args)
        return

    # Dispatch based on path type
    if '://' in args.path:
        handle_uri(args.path, args.element, args)
    else:
        handle_file_or_directory(args.path, args)


def _get_tree_sitter_fallbacks(registered_analyzers: dict[str, Any]) -> List[Tuple[str, str]]:
    """Probe tree-sitter for additional language support.

    Args:
        registered_analyzers: Dict of already-registered analyzers

    Returns:
        list: Available fallback languages as (display_name, ext) tuples
    """
    # registry.fallback_languages() is the one answer to "what routes to a
    # fallback" (BACK-1255); only the labels are decided here. These three are
    # finer than display_name_for_extension(), which keeps .m/.mm as one name.
    labels = {'.mm': 'Objective-C++', '.sv': 'SystemVerilog', '.svh': 'SystemVerilog'}
    return [
        (labels.get(ext) or display_name_for_extension(ext) or grammar, ext)
        for ext, grammar in fallback_languages().items()
        if ext not in registered_analyzers
    ]


def _print_fallback_languages(fallbacks: List[Tuple[str, str]]) -> None:
    """Print tree-sitter fallback languages.

    Args:
        fallbacks: List of (display_name, extension) tuples
    """
    if not fallbacks:
        return

    print("\nTree-sitter fallback:")
    for name, ext in sorted(fallbacks):
        print(f"  {name:20s} {ext}")
    # Count grammars, not labels: .mm and .sv/.svh carry finer labels above but
    # route to the objc/verilog grammars, as `reveal help://languages` counts them.
    grammars = fallback_languages()
    languages = len({grammars[ext] for _, ext in fallbacks})
    print(f"\nTotal: {languages} fallback languages ({len(fallbacks)} extensions)")
    print(f"Note: {FALLBACK_SUPPORT_NOTE}.")
    print("Note: Contributions for full analyzers welcome!")


def list_supported_types() -> None:
    """List all supported file types."""
    analyzers = get_all_analyzers()

    if not analyzers:
        print("No file types registered")
        return

    print(f"Reveal v{__version__} - Supported File Types\n")

    # Print built-in analyzers
    sorted_analyzers = sorted(analyzers.items(), key=lambda x: x[1]['name'])
    print("Built-in Analyzers:")
    for ext, info in sorted_analyzers:
        marker = " *" if info.get('content_ambiguous') else ""
        print(f"  {info['name']:20s} {ext}{marker}")
    languages = len({info['name'] for info in analyzers.values()})
    print(f"\nTotal: {len(analyzers)} extensions across {languages} explicit analyzers "
          f"(support tiers per language: reveal help://languages)")

    # BACK-583: flag extensions whose actual analyzer is content-dependent —
    # the line above only shows the registry's last-registered winner.
    ambiguous = [(ext, info) for ext, info in sorted_analyzers if info.get('content_ambiguous')]
    if ambiguous:
        print("\n* Content-dependent — actual analyzer chosen per-file, not by extension alone:")
        for ext, info in ambiguous:
            print(f"  {ext}: {info['content_ambiguous']}")

    # Check for tree-sitter fallback support
    fallbacks = _get_tree_sitter_fallbacks(analyzers)
    _print_fallback_languages(fallbacks)

    print("\nUsage: reveal <file>")
    print("Help: reveal --help")


if __name__ == '__main__':
    main()
