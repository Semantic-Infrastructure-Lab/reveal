"""reveal check subcommand — run quality rules on code.

Canonical implementation of check mode. The deprecated `--check` flag in the
main parser emits a hint and delegates here, so the logic lives exactly once.

Usage:
    reveal check ./src              # directory (recursive)
    reveal check file.py            # single file
    reveal check ./src --select B   # only bug rules
    reveal check ./src --format json
"""

import sys
import argparse
import textwrap
from pathlib import Path
from argparse import Namespace
from ..argparsing import AppendListAction
from ..routing.declared import CommandUsageParser, hide_retired_flags
from ..global_flags import (add_exclude_argument, add_gitignore_arguments, add_switch_argument, nonnegative_count,
                            rule_patterns, rule_selection, severity_level)
from ...utils.uri import lower_scheme
from ...rules.base import category_legend
from ..invocation import retirement_note
from ..routing.ledger import complete


def create_check_parser() -> argparse.ArgumentParser:
    """Create a standalone argument parser for `reveal check`.

    Uses _build_global_options_parser() via parents= so the check subcommand
    automatically inherits --format, --copy, --verbose, --breadcrumbs, etc.
    """
    from reveal.cli.parser import _build_global_options_parser
    from reveal.cli.invocation import exit_codes_text
    global_opts = _build_global_options_parser()
    parser = CommandUsageParser(
        prog='reveal check',
        parents=[global_opts],
        description=(
            'Run reveal quality rules on a file or directory.\n\n'
            'Checks for bugs, security issues, complexity problems, and more.\n'
            + exit_codes_text('check')
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            'Examples:\n'
            '  reveal check ./src                  # check directory (recursive)\n'
            '  reveal check file.py                # check single file\n'
            '  reveal check ./src --select B,S     # bugs and security only\n'
            '  reveal check ./src --format json    # machine-readable output\n'
            '  reveal check ./src --fail-on none   # report issues; exit 0 unless the scan is incomplete\n'
            '  git diff --name-only | reveal check --stdin   # a list of files, one report and one exit code\n'
            '\n'
            + textwrap.fill(f'Rule categories: {category_legend()}', width=78,
                            subsequent_indent=' ' * 17) + '\n'
            '\n'
            'See also: reveal help://rules        (list all rules)\n'
            '          reveal help://rules/B001   (explain one)'
        ),
    )
    add_arguments(parser)
    hide_retired_flags(parser, 'check', ())  # its help lists current spellings only, as a declared noun's (BACK-2961)
    parser._option_string_actions['--fail-on'].help = (
        'Exit 1 at or above this severity (default: high); none disables findings only. '
        'findings gates on displayed findings before pagination. Incomplete analysis/output exits 3.')
    return parser


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Add check-specific arguments to the subcommand parser."""
    parser.add_argument('path', nargs='?', help='File or directory to check')
    parser.add_argument(
        '--stdin', action='store_true',
        help='Check the file paths piped on stdin, one per line (git diff --name-only | reveal check --stdin): one '
             'report, and one exit code for the whole list. Takes no PATH.',
    )
    parser.add_argument(
        '--select', type=rule_selection, metavar='RULES', action=AppendListAction,
        help='Select specific rules or categories (e.g., "B,S,T" or "B001,S701"). Repeatable. '
             f'Categories: {category_legend()}',
    )
    parser.add_argument(
        '--ignore', type=rule_patterns, metavar='RULES', action=AppendListAction,
        help='Ignore specific rules or categories (e.g., "E501" or "C"). Repeatable.',
    )
    parser.add_argument(
        '--changed', type=str, metavar='RANGE',
        help='Check only the files a git range changed (e.g. main..HEAD; a single ref such as HEAD '
             'means uncommitted changes). PATH, default ., still bounds the search; the report '
             'states the range in scope.changed. Replaces the rule pass of reveal review.',
    )
    parser.add_argument(
        '--profile', type=str, metavar='NAME',
        help='Apply a named rule preset (e.g., maintenance, security, ci-strict). '
             'Use reveal help://profiles to list available profiles.',
    )
    # --only-failures and --advanced are accepted, so an existing script keeps working,
    # but not advertised: check prints only violations (there are no passing checks to
    # hide) and has no advanced rule tier, so both always printed "has no effect"
    # (BACK-1606). The flag ledger still notes them when set.
    parser.add_argument('--only-failures', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument(
        '--recursive', '-r', action='store_true',
        help='Process directory recursively (default: on for directories)',
    )
    parser.add_argument('--advanced', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument(
        '--config', type=str, metavar='FILE',
        help=argparse.SUPPRESS,  # never read; retired for REVEAL_CONFIG=FILE (BACK-2885)
    )
    add_exclude_argument(
        parser,
        help='Exclude files/directories matching pattern from analysis entirely '
             '(e.g., --exclude "*.min.js" --exclude "wp-includes/js/dist/*"). '
             'Repeatable. Excluded files are never parsed or checked. '
             'Vendored, minified and generated files are already skipped and counted; name one, or its folder, '
             'to check it.',
    )
    add_gitignore_arguments(parser)
    add_switch_argument(parser, 'group')
    parser.add_argument(
        '--severity', type=severity_level, metavar='LEVEL',
        help='Minimum severity level to report: low, medium, high, critical. Default: medium and above',
    )
    parser.add_argument(
        '--limit', type=nonnegative_count, metavar='N', default=50,
        help='Cap text output to the first N files with issues, then print a "+N more files" '
             'summary footer. Set to 0 to disable the cap. Ignored for --format json.',
    )
    parser.add_argument(
        '--profile-rules', action='store_true', dest='profile_rules',
        help='Print a per-rule wall-time cost breakdown instead of the normal issue report '
             'showing which rules dominate check\'s cost on this tree. Runs serially, in one pass.',
    )
    parser.add_argument(
        '--rules', action='store_true',
        help=argparse.SUPPRESS,  # retired for reveal help://rules (BACK-2874)
    )
    parser.add_argument(
        '--explain', type=str, metavar='CODE',
        help=argparse.SUPPRESS,  # retired for reveal help://rules/CODE (BACK-2874)
    )
    parser.add_argument(
        '--max-items', type=nonnegative_count, metavar='N', dest='max_items',
        help='Stop after N violations total (budget mode). Totals and the exit '
             'code still count every violation, and the cut is disclosed (a directory: a '
             '"truncated" meta.warnings entry plus summary.items_truncated in JSON, a '
             '"⚠ Truncated" line in text; a single file: total_available).',
    )
    parser.add_argument(
        '--max-snippet-chars', type=nonnegative_count, metavar='N', dest='max_snippet_chars',
        help='Truncate the embedded source-code excerpt (the 📝 line / JSON "context" '
             'field) to N characters. rule/file/line/severity/suggestion are '
             'never truncated. See also --snippets off to omit the excerpt entirely.',
    )
    add_switch_argument(parser, 'snippets')
    parser.add_argument(
        '--exit-zero', action='store_true', dest='exit_zero',
        help='Always exit 0 once the scan itself completed, regardless of findings or '
             'degraded/unparseable files -- moves "were there issues" into the JSON/text '
             'output only (meta/summary), matching how every other reveal adapter behaves. '
             'A genuine usage error (exit 2, e.g. bad arguments) still exits nonzero. '
             'Makes check safe to drop into a set -e / CI pipeline. Legacy: it also '
             'hides incomplete analysis, so prefer --fail-on none, which reports findings '
             'without failing but still exits 3 when the scan is incomplete. Cannot be '
             'combined with --fail-on.',
    )


def _uri_check_spelling(uri: str) -> str:
    """How a URI's noun spells its own check: the declared control its legacy ``--check`` stands for (sqlite's
    ``--view health``, BACK-2626), else ``--check``."""
    from ..routing.declared import declared_adapter_class
    adapter = declared_adapter_class(uri.partition('://')[0])
    for spec in getattr(adapter, 'PARAM_SPECS', ()):
        entry = spec.legacy_entry('--check')
        if entry is not None and entry.flag_value is not None and spec.cli is not None:
            return f'{spec.cli.flags[0]} {entry.translate(entry.flag_value)[spec.name]}'
    return '--check'


def _resolve_check_path(args: Namespace) -> Path:
    """The path ``run_check`` checks, or exit 2: required, not a URI, existing, and a directory
    when ``--changed`` bounds it to a git range (BACK-2068)."""
    from ..routing.declared import refuse_request
    changed_range = getattr(args, 'changed', None)
    path_str = getattr(args, 'path', None) or ('.' if changed_range else None)
    if not path_str:
        refuse_request('check', '.', 'path is required', args)
    args.path = path_str

    # BACK-261: detect URI where a file path was expected
    import re as _re
    if _re.match(r'^[a-z][a-z0-9+\-.]+://', path_str, _re.IGNORECASE):
        path_str = lower_scheme(path_str)
        refuse_request('check', path_str, f"'{path_str}' looks like a URI, not a file path.\n"
                                          f"  Did you mean: reveal {path_str} {_uri_check_spelling(path_str)}", args)

    path = Path(path_str)
    if not path.exists():
        refuse_request('check', path_str, f'{path_str}: no such file or directory', args)

    if changed_range:
        _require_changed_range(changed_range, path, path_str, args)
    return path


def _require_changed_range(changed_range: str, path: Path, path_str: str, args) -> None:
    """Refuse a ``--changed`` that names no range of this repository (exit 2), and answer a git that cannot say
    (absent, slow) as a failed analysis (exit 3, plan D6; BACK-3157)."""
    from ..routing.declared import refuse_request
    from ...errors import AnalysisFailedError
    from ...utils.git_range import git_range_error
    lost = False
    try:
        problem = (git_range_error(changed_range) if path.is_dir()
                   else f"{path_str} is a file; --changed bounds a directory")
    except AnalysisFailedError as error:
        problem, lost = str(error), True
    if problem:
        refuse_request('check', path_str, f'cannot check --changed {changed_range!r}: {problem}', args, lost_analysis=lost)


def _require_single_file_sinks(args) -> None:
    """A single-file check writes text, grep and json file sinks only; another is a usage error (exit 2)."""
    from reveal.cli.routing.formats import OutputSinkError, exit_on_sink_error, require_check_sink_formats
    from reveal.utils.json_utils import file_sinks
    try:
        require_check_sink_formats(file_sinks(args), 'a single-file check')
    except OutputSinkError as error:
        exit_on_sink_error(error)


def _answer_retired_flags(args: Namespace) -> bool:
    """Say each retired flag's note; True when the flag was the whole request (``--rules``, ``--explain``)."""
    if getattr(args, 'verbose', False) is True:  # --detail full, which check has no levels of (BACK-2961)
        from ..invocation import typed_spelling
        from ..routing.declared import refuse_request
        from ...utils.query_binding import verbose_without_detail
        refuse_request('check', getattr(args, 'path', None) or '.',
                       verbose_without_detail("'reveal check'", typed_spelling('verbose', '--verbose')), args)
    if getattr(args, 'config', None):  # never read (BACK-2885)
        retirement_note('flag:check.--config')
    if getattr(args, 'rules', False):
        retirement_note('flag:check.--rules')
        from reveal.cli.handlers import handle_rules_list
        from reveal.version import __version__
        handle_rules_list(__version__, getattr(args, 'all', False), args.format)
        return True
    if getattr(args, 'explain', None):
        retirement_note('flag:check.--explain')
        from reveal.cli.handlers import handle_explain_rule
        handle_explain_rule(args.explain)
        return True
    return False


def run_check(args: Namespace) -> None:
    """Run check mode — canonical implementation.

    Called both by `reveal check <path>` (subcommand) and by the deprecated
    `--check` flag via handle_file_or_directory() in routing.py.
    Both paths end up here; logic lives exactly once.
    """
    from reveal.utils import check_for_updates
    check_for_updates()

    if _answer_retired_flags(args):  # introspection flags exit early
        return

    # Resolve --profile into select/ignore before running checks
    profile_name = getattr(args, 'profile', None)
    if profile_name:
        from reveal.rules import RuleRegistry
        from reveal.rules.profiles import resolve_profile
        from reveal.config import RevealConfig

        # Load project profiles from .reveal.yaml (if any) before resolving
        path_for_config = getattr(args, 'path', None) or '.'
        cfg = RevealConfig.get(start_path=Path(path_for_config))
        cfg.require('profiles')
        project_profiles = cfg._config.get('profiles') or None

        try:
            resolved = resolve_profile(profile_name, user_profiles=project_profiles)
        except KeyError as e:
            from ..routing.declared import refuse_request
            refuse_request('check', path_for_config, str(e.args[0]), args)
        RuleRegistry.require_known_rules(cfg, profile_name)
        # Profile values are lower-priority than explicit --select/--ignore
        ignore = args.ignore.split(',') if args.ignore else resolved['ignore']
        if not args.select:
            args.select = ','.join(resolved['select'])
            # A profile's prefix, like rules.select's, never turns on a rule that is off by default (BACK-3258).
            ignore = ignore + RuleRegistry.off_by_default(resolved['select'])
        if ignore:
            args.ignore = ','.join(ignore)

    path = _resolve_check_path(args)

    if path.is_dir():
        args.recursive = True
        if getattr(args, 'profile_rules', False):
            from reveal.cli.file_checker import handle_profile_rules
            handle_profile_rules(path, args)
        else:
            from reveal.cli.file_checker import handle_recursive_check
            handle_recursive_check(path, args)
    else:
        _require_single_file_sinks(args)
        from reveal.cli.routing.declared import PathReadRefused
        from reveal.file_handler import _get_analyzer_or_exit, _build_file_cli_overrides
        from reveal.checks import run_pattern_detection
        from reveal.config import RevealConfig
        allow_fallback = getattr(args, 'fallback', None) is not False
        # An unreadable file could not be checked: exit 3 like a recursive check
        # of the same file, or 0 under --exit-zero (BACK-1424).
        try:
            analyzer = _get_analyzer_or_exit(
                str(path), allow_fallback,
                unreadable_exit_code=0 if getattr(args, 'exit_zero', False) else 3, refusal_args=args,
            )
        except PathReadRefused as refused:
            refused.answer.result['type'] = 'check'  # this command's answer, as the refusal of a missing file is
            refused.answer.emit()
        cli_overrides = _build_file_cli_overrides(args)
        config = RevealConfig.get(start_path=path.parent, cli_overrides=cli_overrides or None)
        violations, degraded, artifact_failed = run_pattern_detection(
            analyzer, str(path), getattr(args, 'format', 'text'), args, config=config
        )
        # BACK-1099: a file that didn't parse cleanly (or a rule that raised)
        # means `violations` isn't a trustworthy signal -- "0 issues" here
        # can mean "clean" or "couldn't actually check it". Exit 3 makes
        # that distinguishable from clean (0) and from real issues (1) at
        # the shell level.
        from reveal.cli.file_checker import check_exit_code
        from reveal.utils.severity import check_fail_on
        complete(args)  # the exit code is the result: the flag ledger still reports
        sys.exit(check_exit_code(
            violations,
            files_degraded=1 if degraded else 0,
            exit_zero=getattr(args, 'exit_zero', False),
            fail_on=check_fail_on(args),
            output_failed=artifact_failed,
        ))
