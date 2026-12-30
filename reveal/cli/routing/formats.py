"""--format is honored or rejected, never silently replaced by text (BACK-1425).

`reveal surface://x --format grep` (and calls://, imports://, git://, a
directory listing, most subcommands) printed the text rendering and exited 0,
so a caller asking for grep-able lines got a table it could not parse and no
sign of it. Only overview said so (BACK-1035). An adapter's get_help()
`output_formats` is its declaration; this module enforces it at the routing
seams (URI rendering, adapter-backed subcommands, the directory view).
"""

import logging
import sys
from typing import Any, Optional, Sequence, Tuple

from ...utils.env_settings import env_text, require_env_word

logger = logging.getLogger(__name__)

DEFAULT_OUTPUT_FORMATS: Tuple[str, ...] = ('text', 'json')


def declared_output_formats(adapter_class: Any) -> Optional[Tuple[str, ...]]:
    """The formats an adapter declares in get_help()['output_formats'];
    text and json when it declares none. None when there is no usable
    declaration to enforce (no dict from get_help, e.g. a test double)."""
    get_help = getattr(adapter_class, 'get_help', None)
    if get_help is None:
        return DEFAULT_OUTPUT_FORMATS
    try:
        help_data = get_help()
    except Exception as e:  # boundary-ok: broad-except -- get_help() is adapter code; a broken help dict must not block output and is logged at warning
        logger.warning("%s.get_help() failed (%s); output format not checked",
                       getattr(adapter_class, '__name__', adapter_class), e)
        return None
    if not isinstance(help_data, dict):
        return None
    formats = help_data.get('output_formats')
    if formats is None:
        return DEFAULT_OUTPUT_FORMATS
    return tuple(formats) if isinstance(formats, (list, tuple)) else None


def show_subcommand_formats(parser: Any, formats: Optional[Tuple[str, ...]]) -> None:
    """Usage and --help list the formats the subcommand renders, from the same source the
    check below enforces. Every subcommand inherited the global {text,json,typed,grep}, so
    10 usage lines advertised two values that exit 2 (BACK-1606). The choices stay wide so
    an unsupported value gets the error that names the supported list."""
    if formats is None:
        return
    for action in parser._actions:
        if '--format' in action.option_strings:
            action.metavar = '{' + ','.join(formats) + '}'
            action.help = (f"Output format: {', '.join(formats)}. Another value exits 2. "
                           "Defaults to $REVEAL_FORMAT if set.")


def noun_formats(adapter_class: Any) -> Tuple[str, ...]:
    """The output formats *adapter_class* declares that the presentation layer does not render itself (calls and
    imports ``dot``, Graphviz): only the noun's answer can draw them, so its ``--format`` offers them and a typed one is
    the noun's own ``format`` control, as the URI spells it (BACK-2722). Empty for every other adapter."""
    return tuple(fmt for fmt in declared_output_formats(adapter_class) or () if fmt not in _SINK_FORMATS)


def _require_supported_sinks(args: Any, supported: Sequence[str], label: str) -> None:
    """Exit 2 when a file sink names a format `label` does not render (``--output grep=PATH`` on a
    command that renders text and json): the same check, and the same list, as --format."""
    from ...utils.json_utils import file_sinks
    for fmt, target in file_sinks(args):
        if fmt not in supported:
            print(f"Error: --output {fmt}={target}: {fmt} is not supported by {label} "
                  f"(supported: {', '.join(supported)}).", file=sys.stderr)
            sys.exit(2)


def require_supported_format(args: Any, supported: Optional[Sequence[str]], label: str) -> None:
    """Exit 2 when --format or a file sink names a format `label` does not render.

    A format that came from REVEAL_FORMAT rather than the command line falls
    back to text with a note instead: a session-wide preference should not
    turn every other command into an error.
    """
    if supported is None:
        return
    _require_supported_sinks(args, supported, label)
    message = unsupported_format(args, supported, label)
    if message:
        print(message, file=sys.stderr)  # boundary-ok: print -- the unsupported-format error line
        sys.exit(2)


def unsupported_format(args: Any, supported: Sequence[str], label: str) -> Optional[str]:
    """The refusal of a typed --format `label` does not render, or None. One REVEAL_FORMAT set falls back to text, noted."""
    fmt = getattr(args, 'format', None) or 'text'
    if fmt in supported:
        return None
    if env_text('REVEAL_FORMAT') == fmt and not _format_flag_given():
        print(f"Note: REVEAL_FORMAT={fmt} is not supported by {label}; using text", file=sys.stderr)
        args.format = 'text'
        return None
    return f"Error: --format {fmt} is not supported by {label} (supported: {', '.join(supported)})."


def require_format_default(args: Any, invocation: Any) -> None:
    """Exit 2 when the request takes its format from ``REVEAL_FORMAT`` and that is no format (BACK-3435). Called once the
    stdout sinks are resolved: a typed ``--format`` or ``--output FORMAT`` means the variable is not read."""
    if getattr(args, 'format', None) == env_text('REVEAL_FORMAT') and not invocation.typed('--format'):
        require_env_word('REVEAL_FORMAT')


def _format_flag_given() -> bool:
    from ..invocation import current_invocation
    invocation = current_invocation()
    return invocation is not None and invocation.typed('--format')


_SINK_FORMATS = ('text', 'json', 'typed', 'grep')  # what the presentation layer renders: --output's and --format's own


class OutputSinkError(ValueError):
    """A malformed ``--output`` request: a usage error (exit 2) the caller's parser answers, in JSON mode with the
    invalid-request document (COMMAND_MODEL "Transports"), else with ``exit_on_sink_error``'s line."""


def _sink_error(message: str) -> None:
    raise OutputSinkError(f'--output: {message}')


def drop_file_sinks(args: Any) -> None:
    """After a malformed ``--output`` request, nothing is written to a file: only the bare stdout specs stay on
    ``args.output`` (they still say whether the request asked for JSON), and ``--also-json`` goes."""
    specs = [spec for spec in getattr(args, 'output', None) or () if isinstance(spec, str) and '=' not in spec]
    args.output = specs or None
    if getattr(args, 'also_json', None) is not None:
        args.also_json = None


def exit_on_sink_error(error: OutputSinkError) -> None:
    """The text answer to a malformed ``--output`` request."""
    print(f'Error: {error}', file=sys.stderr)  # boundary-ok: print -- the sink usage error line
    sys.exit(2)


def _parse_sinks(specs: Sequence[str]) -> Tuple[list, list]:
    """Split ``--output`` specs into (stdout sinks, file sinks) as (format, path) pairs; exit 2 on a malformed one."""
    stdout_sinks: list = []
    file_sinks: list = []
    for spec in specs:
        fmt, sep, target = spec.partition('=')
        if fmt not in _SINK_FORMATS:
            _sink_error(f"unknown format {fmt!r} in {spec!r}; use one of {', '.join(_SINK_FORMATS)}")
        if sep and not target.strip():
            _sink_error(f'{spec!r} names no PATH; write FORMAT=PATH, or FORMAT alone for stdout')
        (file_sinks if sep else stdout_sinks).append((fmt, target))
    return stdout_sinks, file_sinks


def _stdout_sink(args: Any, invocation: Any, stdout_sinks: list) -> None:
    if len(stdout_sinks) > 1:
        _sink_error('two stdout sinks: '
                    + ' and '.join(f'--output {f}' for f, _ in stdout_sinks) + '; give a path to all but one')
    if stdout_sinks:
        fmt = stdout_sinks[0][0]
        if invocation.typed('--format') and args.format != fmt:
            _sink_error(f'--output {fmt} disagrees with --format {args.format}; they are the same sink')
        args.format = fmt


def _answered_per_line(args: Any, invocation: Any) -> Optional[str]:
    """The list, as typed, whose lines are each a request with an answer of its own, or None. ``reveal @FILE`` is never
    the check of a list, whatever its lines are given (BACK-3244)."""
    if invocation.command is None and str(getattr(args, 'path', None) or '').startswith('@'):
        return '@FILE'
    checking = getattr(args, 'check', False) or invocation.command == 'check'  # reveal check --stdin (BACK-3042)
    return '--stdin' if getattr(args, 'stdin', False) and not checking else None


def _file_sink(args: Any, invocation: Any, file_sinks: list) -> None:
    listed = _answered_per_line(args, invocation)
    if (file_sinks or getattr(args, 'also_json', None)) and listed:
        _sink_error(f'a file sink with {listed} needs a check: a list of inputs answers once per input and one '
                    'file holds one result; use reveal check --stdin, or run once per input')
    if getattr(args, 'stdin', False) and not listed:
        require_check_sink_formats(file_sinks, 'check --stdin')
    if file_sinks and getattr(args, 'also_json', None):
        _sink_error('--also-json and --output FORMAT=PATH both name the artifact; use --output FORMAT=PATH only')
    # Left on args.output for the writers (utils.json_utils.file_sinks): the stdout sinks were consumed above.
    args.output = [f'{fmt}={target}' for fmt, target in file_sinks] or None


def require_check_sink_formats(sinks: Sequence[Tuple[str, str]], what: str) -> None:
    """Validate native check sink formats before source analysis."""
    other = sorted({fmt for fmt, _ in sinks if fmt not in ('text', 'grep', 'json')})
    if other:
        _sink_error(f"{', '.join(other)}: {what} supports text, grep and json file sinks")


def apply_output_sinks(args: Any, invocation: Any) -> None:
    """Resolve ``--output FORMAT[=PATH]`` before any scan (BACK-2089 slices 5a, 5b).

    A bare FORMAT is the stdout sink and sets ``args.format``. A ``FORMAT=PATH`` file sink stays on
    ``args.output``, where ``utils.json_utils.file_sinks`` reads it (with ``--also-json``, the retired json
    sink) for whichever writer the command reaches: no writer reads a flag of its own. A bad sink raises
    ``OutputSinkError`` here (exit 2 at the caller): an unknown format, an empty PATH, two stdout sinks, a stdout sink that disagrees with a typed
    --format, a file sink with a list (``--stdin``, ``@FILE``) that is not a check, or
    ``--also-json`` mixed with a file sink. A format the target does not render is refused where
    --format is (``require_supported_format``). ``--also-json`` alone is refused as a retired spelling of ``--output json=PATH``.
    """
    from ..invocation import retirement_note
    if invocation.typed('--also-json'):
        retirement_note('flag:--also-json')
    stdout_sinks, file_sinks = _parse_sinks(getattr(args, 'output', None) or ())
    if any(fmt == 'typed' for fmt, _ in file_sinks):
        retirement_note('flag:--output=typed')
    if any(fmt == 'typed' for fmt, _ in stdout_sinks):
        retirement_note('flag:--format=typed')
    _stdout_sink(args, invocation, stdout_sinks)
    _file_sink(args, invocation, file_sinks)


def _also_json_typed() -> bool:
    from ..invocation import current_invocation
    invocation = current_invocation()
    return invocation is not None and invocation.typed('--also-json')


def unhonored_sink(args: Any, label: str) -> Optional[str]:
    """The refusal of a file sink (--output FORMAT=PATH, --also-json) given to an output path that never writes it, or None.

    It is honored by scheme:// URIs (and the file/directory flags that route to
    one), by declared commands and by check; the file view, directory listing, --grep and the other
    subcommands wrote nothing and said nothing (BACK-1425). JSON stdout does not
    make an unsupported explicit file destination valid.
    """
    from ...utils.json_utils import file_sinks
    sinks = file_sinks(args)
    if not sinks:
        return None
    spelling = '--also-json' if _also_json_typed() else f'--output {sinks[0][0]}=PATH'
    return (f"Error: {spelling} is not supported by {label}; it works with analysis "
            "commands, resource URIs and `reveal check`. Use --format json for this command's JSON.")


def reject_unhonored_also_json(args: Any, label: str) -> None:
    """Exit 2 with ``unhonored_sink``'s refusal: a command that is no path read."""
    message = unhonored_sink(args, label)
    if message:
        print(message, file=sys.stderr)  # boundary-ok: print -- the unsupported-sink error line
        sys.exit(2)
