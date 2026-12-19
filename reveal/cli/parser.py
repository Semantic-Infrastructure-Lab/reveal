"""Argument parsing and validation for reveal CLI."""

import os
import sys
import argparse
import shutil
from pathlib import Path
from typing import Any, Optional

# Package root, resolved the same way for both an editable and a physical
# install. Surfaced by --version so a stale/orphaned non-editable copy
# shadowing the editable dev checkout (BACK-1014) shows up immediately as
# an unexpected site-packages path instead of silently resolving.
_PACKAGE_DIR = Path(__file__).resolve().parent.parent
from .argparsing import RevealArgumentParser
from .global_flags import (add_exclude_argument, add_gitignore_arguments, add_switch_argument, nonnegative_count,
                           rule_patterns, rule_selection, severity_level)
from ..utils.query_binding import ScalarOnceAction, is_legacy_flag_action
from ..utils.query_parser import line_range
from .routing.declared import (JsonUsageParser, invalid_path_read, invalid_uri_request, path_read_flag_message,
                               uri_flag_message)
from ..rules.base import category_legend


def _build_core_examples() -> str:
    """The examples the default --help keeps: one per first move (BACK-3030; help://examples holds the recipes)."""
    return '''
Examples:
  reveal src/                    # Directory tree
  reveal app.py                  # Structure: functions, classes, imports
  reveal app.py load_config      # Extract one function (Class.method, :LINE work too)
  reveal app.py --outline        # Hierarchical outline
  reveal check main.py           # Quality rules
  reveal app.py --format=json    # JSON for scripting
  git diff --name-only | reveal check --stdin
'''


def _build_more_examples() -> str:
    """The rest of the examples, in the full help only (--help-all, help://flags)."""
    return '''
More examples:
  reveal app.py --meta                    # File metadata
  reveal conversation.jsonl --head 10     # First 10 records
  reveal conversation.jsonl --range 48-52 # Records 48-52 (1-indexed)
  reveal doc.md --tail 3                  # Last 3 headings
  reveal conversation.jsonl 42            # Record #42
  reveal conversation.jsonl user          # Every record of type 'user'
  reveal check main.py --select=B,S,I,C,M,T  # Categories (B=Bugs, S=Security, I=Imports, C=Complexity, M=Maintainability, T=Types, R=Refactoring)
  reveal check Dockerfile                 # Docker best practices
  reveal app.py --format=grep             # Pipeable format
  reveal app.py --copy                    # Copy output to clipboard
  git diff --name-only | reveal --stdin --outline
  git ls-files "*.ts" | reveal --stdin --format=json
'''


def _build_jq_examples() -> str:
    """Build jq integration examples."""
    return '''
  # Semantic navigation + jq (token-efficient exploration!)
  reveal conversation.jsonl --tail 10 --format=json | jq '.structure.records[] | select(.name | contains("user"))'
  reveal app.py --head 20 --format=json | jq '.structure.functions[] | select(.line_count > 30)'
  reveal log.jsonl --range 100-150 --format=json | jq '.structure.records[] | select(.name | contains("error"))'

  # Advanced filtering with jq (powerful!)
  reveal app.py --format=json | jq '.structure.functions[]? | select(.line_count > 100)'
  reveal app.py --format=json | jq '.structure.functions[]? | select(.depth > 3)'
  reveal app.py --format=json | jq '.structure.functions[]? | select(.line_count > 50 and .depth > 2)'
  find src -name '*.py' | reveal --stdin --format=json | jq -r '.structure.functions[]? | "\\(.file):\\(.line) \\(.name) [\\(.line_count) lines]"'

  # Pipeline + jq (combine the power!)
  find . -name "*.py" | reveal --stdin --format=json | jq '.structure.functions[]? | select(.line_count > 100)'
  git diff --name-only | grep "\\.py$" | reveal check --stdin --format=grep
'''


def _build_adapter_examples() -> str:
    """Build URI adapter and file-specific examples."""
    return '''
  # Markdown-specific features
  reveal doc.md --links                       # Extract all links
  reveal doc.md --links --link-type external  # Only external links
  reveal doc.md --code                        # Extract all code blocks
  reveal doc.md --code --language python      # Only Python code blocks
  reveal doc.md --frontmatter --format json   # Extract YAML front matter

  # HTML-specific features
  reveal page.html --metadata                 # Extract SEO/social metadata
  reveal page.html --semantic navigation      # Extract nav elements
  reveal page.html --semantic content         # Extract main/article/section
  reveal page.html --scripts all              # Extract all script tags
  reveal page.html --styles external          # Extract external stylesheets
  reveal page.html --links                    # Extract all HTML links

  # URI adapters - explore ANY resource!
  reveal help://                              # Discover all help topics
  reveal help://ast                           # Learn about ast:// queries
  reveal help://tricks                        # Cool tricks and hidden features
  reveal help://adapters                      # Summary of all adapters

  reveal env://                               # Show all environment variables
  reveal env://PATH                           # Get specific variable

  reveal reveal://config                      # Show configuration sources and values
  reveal reveal://config --format json        # Config as JSON for scripts

  reveal ast ./src --where 'complexity>10'    # Find complex functions
  reveal ast app.py --where 'lines>50'        # Find long functions
  reveal ast . --kind function --format=json  # All functions as JSON

  # Universal operation flags (work across all adapters with --check)
  reveal ssl://example.com --check --advanced        # SSL deep health check
  reveal domain://example.com --check --advanced     # Domain + DNS validation
  reveal mysql://localhost --check --only-failures   # Show only MySQL problems

  # Batch processing (works with any adapter)
  cat hosts.txt | reveal health --stdin --only-failures   # health-check a list of URIs
  printf 'git://a.py@HEAD\\nenv://HOME\\n' | reveal --stdin --batch --format json   # a list as one document

File-type specific features:
  • Markdown: --links, --code, --frontmatter (extract links/code/metadata)
  • HTML: --metadata, --semantic, --scripts, --styles (extract SEO/elements/scripts)
  • Code files: --check, --outline, --typed (quality checks, hierarchy, containment)
  • URI adapters: help:// (docs), env:// (env vars), reveal://config (config), ast:// (code queries)

  # Type-aware output (shows parent/child relationships!)
  reveal app.py --typed            # See containment hierarchy
  reveal app.py --typed --format=json  # Full typed structure as JSON

Perfect filename:line format - works with vim, git, grep, sed, awk!
Metrics: All code files show [X lines, depth:Y] for complexity analysis
stdin: Reads file paths from stdin (one per line) - works with find, git, ls, etc.
'''


def _build_subcommands_section(full: bool = True) -> str:
    """Build the subcommands reference section; the discovery list is the full help's (the default help's "More:"
    names the same tiers)."""
    from .invocation import render_subcommand_lines
    subcommands = f'''
Subcommands (reveal <subcommand> --help for details):
{render_subcommand_lines()}
'''
    return subcommands + (_build_discovery_section() if full else '')


def _build_discovery_section() -> str:
    return '''
Discovery (find what reveal can do):
  reveal help://adapters      List all URI adapters (env://, ast://, git://, claude://, ...)
  reveal help://languages     List all supported languages
  reveal help://schemas/all   Dump full adapter registry (schemas, params; --format json)
  reveal help://              List help topics
  reveal help://<topic>       Read a topic (e.g. help://ast, help://schemas/ast)
  reveal --agent-help         Agent orientation (task summary; reveal help://agent/full for all)
'''


def build_help_epilog(full: bool = True) -> str:
    """Build dynamic help with conditional jq examples.

    Args:
        full: Include the adapter and jq example blocks. The default ``--help``
            omits them — the adapter examples restate what ``help://quick`` and
            ``help://adapters`` already serve on demand, so carrying them here
            charges every reader for a second copy.
    """
    has_jq = shutil.which('jq') is not None

    help_text = _build_subcommands_section(full)
    help_text += _build_core_examples()
    help_text += ("\nFile structure exits: 0 completed, 2 invalid resource, "
                  "3 required analysis/output failed or incomplete.\n")
    if not full:
        return help_text + _build_more_help_pointer()
    help_text += _build_more_examples()
    if has_jq:
        help_text += _build_jq_examples()
    help_text += _build_adapter_examples()

    return help_text


def _build_more_help_pointer() -> str:
    """Point at the tiers that hold what the collapsed help leaves out."""
    return '''
More:
  reveal help://flags            # every flag, including adapter-specific groups
  reveal help://quick            # which adapter/flag fits what you want to do
  reveal help://examples         # task-based query recipes
  reveal --agent-help            # orientation written for AI agents
  reveal help://adapters         # every adapter (git://, claude://, sqlite://, ...)
  reveal help://languages        # every supported language
  reveal help://search --match <term>  # full-text search when nothing above matches your phrasing
'''


def _format_default() -> str:
    """BACK-1362: REVEAL_FORMAT was documented (CONFIGURATION_GUIDE.md) and merged into
    RevealConfig's dict, but nothing ever read config['output']['format'] back out --
    a fully dead env var, confirmed by `test_reveal_format` only asserting the config
    dict got populated, never that any output changed. Wired here as the parser default
    (shared by every subcommand via _build_global_options_parser, plus the main parser),
    the same seam --format itself already uses; an explicit --format on the command line
    still wins (argparse defaults only apply when the flag is absent)."""
    _CHOICES = ('text', 'json', 'typed', 'grep')
    value = os.environ.get('REVEAL_FORMAT')
    if not value:
        return 'text'
    if value not in _CHOICES:
        print(f"Note: REVEAL_FORMAT={value!r} is not one of {_CHOICES} -- ignoring, using 'text'",
              file=sys.stderr)
        return 'text'
    return value


def _add_global_options(target, *, main_modes: bool = True, compact: bool = False) -> None:
    """Add global output flags to a parser or argument group.

    Called by both _build_global_options_parser() (for subcommand inheritance),
    create_declared_parser() (compact=True: shared options as one-line entries after the noun's own,
    COMMAND_MODEL rule 6), and create_argument_parser() (for the main parser's named group). *main_modes*
    False leaves out the main command's modes that answer no request of their own (``--disable-breadcrumbs``
    writes the user's config): a declared noun's parser does not take them, so they exit 2 there as any
    unknown option (BACK-2673; a URI's flags are its noun's).
    """
    target.add_argument('--format', choices=['text', 'json', 'typed', 'grep'], metavar='{text,json,grep}',
                        default=_format_default(),
                        help=('Output format (text, json, grep). Defaults to $REVEAL_FORMAT if set.' if compact else
                              'Output format (text, json, grep). '
                              'Each target accepts only the formats it renders (help://schemas/<adapter>); '
                              'another value exits 2 with the supported list. Defaults to $REVEAL_FORMAT if set.'))
    # The --stdin sentence is the main parser's only: a declared noun has no --stdin.
    stdin_sinks = (' With --stdin it needs reveal check --stdin (file paths only): JSON holds one aggregate '
                   'document; text/grep hold the corresponding per-file stdout stream.') if main_modes else ''
    output_help = ('Output sink, repeatable (FORMAT or FORMAT=PATH); '
                   'a write that fails exits 3 with the answer printed and the other sinks written.'
                   if compact else
                   'An output sink, repeatable. FORMAT alone is the stdout sink (the same as --format); '
                   'FORMAT=PATH also writes the result to PATH in that format, one invocation and '
                   'one parse for a human report plus a machine artifact; give several for several '
                   'files. scheme://resource URIs, `reveal check` and declared adapter commands only; '
                   'explicit JSON destinations are written even with JSON stdout. A format the '
                   'command does not render exits 2 before the '
                   'scan; a write that fails exits 3 with the answer printed and the other sinks '
                   'written.' + stdin_sinks)
    target.add_argument('--output', metavar='FORMAT[=PATH]', action='append', default=None, help=output_help)
    target.add_argument('--also-json', metavar='PATH', default=None,
                        help='Retired: use --output json=PATH. Also write the result as JSON to PATH, in addition to '
                             '--format\'s primary output -- one invocation, one parse, both a '
                             'human-readable report and a machine-readable artifact. '
                             'scheme://resource URIs, `reveal check` and declared adapter commands only; '
                             'also written when --format is json. A write that fails exits 3.')
    target.add_argument('--fail-on', choices=['none', 'findings', 'low', 'medium', 'high'], default=None,
                        help=('Findings gate (default: none); unsupported values exit 2.' if compact else
                              'Findings gate: Check defaults to high (low/medium/high); other qualified commands use findings. none suppresses findings only; '
                              'required analysis/output failures remain errors. Unsupported operations reject it.'))
    target.add_argument('--copy', '-c', action='store_true',
                        help='Copy output to clipboard' if compact else 'Copy output to clipboard (also prints normally)')
    target.add_argument('--verbose', '-v', action='store_true',
                        help='Show detailed output (e.g., all results instead of a truncated summary for imports)')
    add_switch_argument(target, 'breadcrumbs')
    if main_modes:
        target.add_argument('--disable-breadcrumbs', action='store_true',
                            help='Permanently disable breadcrumbs in user config')
    target.add_argument('--provenance', action='store_true',
                        help=('Attach execution provenance block to JSON output' if compact else
                              'Attach an "execution" block (reveal_version, repo commit/dirty '
                              'state, config digest, platform) to JSON adapter results'))
    target.add_argument('--perf', action='store_true',
                        help=('Append one JSON timing line to ~/.reveal/perf.jsonl ($REVEAL_PERF_LOG_PATH)' if compact else
                              'Append one JSON line (elapsed_s, peak_rss_kb, argv, exit_code) '
                              'to ~/.reveal/perf.jsonl (override: REVEAL_PERF_LOG_PATH; enable globally: REVEAL_PERF_LOG=1)'))


def _build_global_options_parser(*, main_modes: bool = True) -> argparse.ArgumentParser:
    """Build a parent parser with flags inherited by all subcommands.

    These flags are universal — they make sense for every subcommand and for
    the main path-based interface. Using parents=[_build_global_options_parser()]
    ensures subcommands inherit them without re-declaration. A declared noun's parser passes
    ``main_modes=False`` (``_add_global_options``).

    Call this function once per consumer (argparse parents= consumes the instance).
    """
    p = RevealArgumentParser(add_help=False)
    scalar_settings(p)
    _add_global_options(p, main_modes=main_modes)
    return p


def scalar_settings(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    """Every plain value option of *parser* is a setting: typed twice with different values it is an invalid
    request naming both, not last-wins (COMMAND_MODEL "Conflicting values", BACK-2654). Repeatable options
    declare ``append`` and switches ``store_true``, so they are unaffected."""
    parser.register('action', None, ScalarOnceAction)  # an add_argument with no action names None
    parser.register('action', 'store', ScalarOnceAction)
    return parser


def _add_positional_arguments(parser: argparse.ArgumentParser, version: str) -> None:
    """Add positional arguments and --version (must go on the parser, not a group)."""
    parser.add_argument('path', nargs='?', help='File or directory to reveal')
    parser.add_argument('element', nargs='?', help='Element to extract: name (load_config), Class.method, :N or bare integer (line number → enclosing element), :N-M (line range), @N (Nth element)')
    parser.add_argument('--version', action='version',
                        version=f'reveal {version} ({_PACKAGE_DIR})')
    parser.add_argument('--help-all', action=_HelpAllAction, nargs=0,
                        help=argparse.SUPPRESS)  # retired: help:// (DISCOVERY_FLAGS)


class _HelpAllAction(argparse.Action):
    """``--help-all``: print the uncollapsed help.

    The parser is built uncollapsed whenever ``--help-all`` appears in argv (see
    ``create_parser``), so plain ``print_help()`` already renders every group.
    """

    # type: ignore[no-untyped-def]
    def __call__(self, parser, namespace, values, option_string=None):
        from .invocation import retirement_note
        retirement_note('flag:--help-all')
        parser.print_help()
        parser.exit()


# Groups kept fully expanded in the default --help. Everything else collapses to
# a title + one-line flag digest, because a flat dump of every file- and
# adapter-specific flag made --help the most expensive help tier reveal has
# (~8,200 tokens, 532 lines) — the opposite of the progressive disclosure the
# rest of the help system is built on.
_ALWAYS_EXPANDED_GROUPS = (
    'Output',
    'Discovery',
    'Navigation',
)


def _collapse_specialized_groups(parser: argparse.ArgumentParser) -> None:
    """Hide specialized groups' individual flags behind a one-line digest.

    Suppressed actions still parse normally — they only stop being *printed*,
    which also drops them from argparse's usage block (the bulk of the old
    output). ``--help-all`` rebuilds the parser without this pass. The digest
    teaches: an old flag a declaration generates (``is_legacy_flag_action``, such as
    the element views' ``--boundary`` and ``--deps``) still parses and ``--help-all``
    lists it, but the digest names only the taught flags (BACK-2627, BACK-2755).
    """
    for group in parser._action_groups:
        title = (group.title or '')
        if title.split(' ')[0] in _ALWAYS_EXPANDED_GROUPS:
            continue
        if title in ('positional arguments', 'options'):
            continue
        flags = [
            action.option_strings[0]
            for action in group._group_actions
            if action.option_strings and action.help is not argparse.SUPPRESS
            and not is_legacy_flag_action(action)
        ]
        if not flags:
            continue
        shown, rest = flags[:4], flags[4:]
        digest = ', '.join(shown)
        if rest:
            digest += f', +{len(rest)} more'
        group.description = f'  {digest}\n  (reveal help://flags to expand)'
        for action in group._group_actions:
            action.help = argparse.SUPPRESS


def _add_discovery_options(group) -> None:
    """Add discovery flags (what reveal can analyze and how)."""
    group.add_argument('--list-supported', '-l', action='store_true',
                       help=argparse.SUPPRESS)  # retired: help:// (DISCOVERY_FLAGS)
    group.add_argument('--languages', action='store_true',
                       help=argparse.SUPPRESS)  # retired: help:// (DISCOVERY_FLAGS)
    group.add_argument('--adapters', action='store_true',
                       help=argparse.SUPPRESS)  # retired: help:// (DISCOVERY_FLAGS)
    group.add_argument('--explain-file', action='store_true',
                       help=argparse.SUPPRESS)  # retired: help:// (DISCOVERY_FLAGS)
    group.add_argument('--capabilities', action='store_true',
                       help=argparse.SUPPRESS)  # retired: help:// (DISCOVERY_FLAGS)
    group.add_argument('--show-ast', action='store_true',
                       help='Show tree-sitter AST for a file (for tree-sitter based analyzers)')
    group.add_argument('--language-info', type=str, metavar='LANG',
                       help=argparse.SUPPRESS)  # retired: help:// (DISCOVERY_FLAGS)
    group.add_argument('--agent-help', action='store_true',
                       help='Agent orientation (task summary; reveal help://agent/full for the complete task-pattern reference). Complements --help (raw flag listing).')
    group.add_argument('--discover', action='store_true',
                       help=argparse.SUPPRESS)  # retired: help:// (DISCOVERY_FLAGS)


def _add_input_output_options(parser: argparse.ArgumentParser) -> None:
    """Add input/output and formatting options."""
    parser.add_argument('--stdin', action='store_true',
                        help='Read paths, URIs or command lines from stdin, one per line; a command line '
                             '(calls src --callers main) answers as reveal LINE plus these options; '
                             'quality-check a list of files with reveal check --stdin, health-check a list of '
                             'URIs with reveal health --stdin; --batch answers the list as one document')
    parser.add_argument('--meta', action='store_true', help='Show metadata only')


def _add_type_aware_options(parser: argparse.ArgumentParser) -> None:
    """Add type-aware output options."""
    parser.add_argument('--typed', action='store_true',
                        help='Enable type-aware output with containment navigation (Pythonic structure)')
    parser.add_argument('--filter', type=str, metavar='CATEGORY',
                        help='Filter --typed output by category (property, staticmethod, classmethod, method, function, class)')
    parser.add_argument('--decorator-stats', action='store_true',
                        help='Show decorator usage statistics across codebase (works on directories)')


def _add_display_options(parser: argparse.ArgumentParser) -> None:
    """Add display and visualization options."""
    add_switch_argument(parser, 'fallback')
    parser.add_argument('--depth', type=int, default=None,
                        help='Directory tree depth (default: 3); also overrides the markdown '
                             'heading outline collapse level when set; on an element view with '
                             '--transitive, the call hops to follow (1..5, default 2); an element '
                             "view's structural depth is --nesting-depth")
    parser.add_argument('--max-entries', type=nonnegative_count, default=200,
                        help='Maximum entries to show in directory tree (default: 200, 0=unlimited)')
    parser.add_argument('--dir-limit', type=nonnegative_count, default=50,
                        help='Maximum entries per directory before snipping (default: 50, 0=unlimited). '
                             'When a directory exceeds this limit, shows first entries then "[snipped N more]" '
                             'and continues with sibling directories.')
    parser.add_argument('--fast', action='store_true',
                        help='Fast mode: skip line counting for better performance')
    add_gitignore_arguments(parser)
    add_exclude_argument(parser, help='Exclude files/directories matching pattern (e.g., --exclude "*.log" --exclude "tmp/")')
    parser.add_argument('--ext', type=str, metavar='EXTS',
                        help='Filter to files with these extensions, comma-separated (e.g., --ext md or --ext py,md). '
                             'Works on directory trees and --stdin pipelines.')
    parser.add_argument('--files', action='store_true',
                        help='Flat file list with timestamps sorted by mtime — replaces find|sort. '
                             'Combine with --ext to filter by type, --sort name/size/mtime, --desc.')
    parser.add_argument('--hotspots', action='store_true',
                        help='Retired: exits 2 naming reveal metrics PATH --view hotspots')
    parser.add_argument('--code-only', action='store_true',
                        help='Exclude data/config files from analysis (requires reveal metrics, filters .json>10KB, .yaml, .xml, .csv, .toml)')


def _add_pattern_detection_options(parser: argparse.ArgumentParser) -> None:
    """Add pattern detection (linting) options."""
    parser.add_argument('--check', '--lint', action='store_true',
                        help='URI health checks; for code quality use reveal check <path> (file --check was removed; a list of URIs is reveal health --stdin, a list of files reveal check --stdin)')
    parser.add_argument('--config', type=str, metavar='FILE',
                        help='Configuration file to use (.reveal.yaml or pyproject.toml)')
    parser.add_argument('--select', type=rule_selection, metavar='RULES',
                        help=f'Select specific rules or categories (e.g., "B,S,T" or "B001,S701"). Categories: {category_legend()}')
    parser.add_argument('--ignore', type=rule_patterns, metavar='RULES',
                        help='Ignore specific rules or categories (e.g., "E501" or "C")')
    add_switch_argument(parser, 'group')
    parser.add_argument('--recursive', '-r', action='store_true',
                        help='Process directory recursively (with --check)')
    parser.add_argument('--rules', action='store_true',
                        help=argparse.SUPPRESS)  # retired: help:// (DISCOVERY_FLAGS)
    parser.add_argument('--profiles', action='store_true',
                        help=argparse.SUPPRESS)  # retired: help:// (DISCOVERY_FLAGS)
    parser.add_argument('--schema', action='store_true',
                        help=argparse.SUPPRESS)  # retired: help:// (DISCOVERY_FLAGS)
    parser.add_argument('--explain', type=str, metavar='CODE',
                        help=argparse.SUPPRESS)  # retired: help:// (DISCOVERY_FLAGS)
    parser.add_argument('--severity', type=severity_level, metavar='LEVEL',
                        help='Minimum severity level to report: low, medium, high, critical. Default: medium and above')


def _strip_path_quotes(value: str) -> str:
    """Strip surrounding shell quotes from a path argument.

    On Windows cmd.exe, single quotes are not shell metacharacters — they pass
    through literally.  A user who types --base-path 'C:/foo' gets the string
    "'C:/foo'" (with quotes), making Path() resolve to a nonexistent location.
    Strip them here at the input boundary so every consumer gets a clean value.
    """
    return value.strip("'\"")


def _add_navigation_options(parser: argparse.ArgumentParser) -> None:
    """Add general navigation options (browsing, filtering, sorting)."""
    parser.add_argument('--head', type=int, metavar='N',
                        help='Show the first N semantic units of a file (records, functions, sections); on an '
                             'extracted element or section, its first N lines. A noun or URI caps its rows with '
                             '--limit N')
    parser.add_argument('--tail', type=int, metavar='N',
                        help='Show last N semantic units (records, functions, sections; lines of an extracted element)')
    parser.add_argument('--range', type=str, metavar='START-END',
                        help='Show semantic units in range (e.g., 10-20, 1-indexed; lines of an extracted element)')
    parser.add_argument('--name', dest='name', type=str, metavar='PATTERN',
                        help='Filter structural output to named elements (functions, classes, headings) whose name matches PATTERN (regex). Does NOT search text content — use --grep for that.')
    # --search is --name's removed word: it still parses so its refusal names --name, and help never lists it.
    parser.add_argument('--search', dest='name', type=str, metavar='PATTERN', help=argparse.SUPPRESS)
    parser.add_argument('--grep', type=str, metavar='PATTERN',
                        help="Text search over file content: each matching line, grouped by enclosing structural element (heading, function, class). Accepts Python re syntax (e.g. 'foo|bar' for alternation, not the BRE '\\|'). Use --ignore-case / -i for case-insensitive search. The text view shows the first 100 hits; --all shows every hit, --max-items N sets the cap. On a directory, --ext limits the file types searched.")
    parser.add_argument('--ignore-case', '-i', dest='ignore_case', action='store_true',
                        help='Case-insensitive match for --grep')
    parser.add_argument('--sort', type=str, metavar='FIELD', action=ScalarOnceAction,
                        help='Sort results by field (e.g., modified, size, name, complexity); --sort=-FIELD or --desc '
                             'sorts descending. On a file it lists the elements sorted, as reveal ast FILE --sort does; '
                             '--files sorts a directory\'s files; a noun reads it where help://schemas/<noun> lists it, '
                             'and an answer that does not read it exits 2 naming the answers that do.')
    parser.add_argument('--desc', action='store_true',
                        help='Sort descending (use with --sort, e.g., --sort modified --desc)')
    parser.add_argument('--asc', action='store_true',
                        help='Sort ascending (use with --files to reverse its default newest-first order)')
    parser.add_argument('--type', type=str, metavar='TYPE',
                        help='Filter by element type (function, class, method, etc.)')
    parser.add_argument('--all', action='store_true',
                        help='Show all results (no limit, e.g., reveal claude:// --all; on a file, lifts the '
                             '500-per-category outline cap)')
    # Navigation, not Quality checks: that group collapses in --help, which hid the one
    # cap flag shared by URI adapters and --check.
    parser.add_argument('--limit', type=int, metavar='N', default=None, action=ScalarOnceAction,
                        help='Cap the selected answer at N rows where supported (help://schemas/<noun>; 0 is '
                             'uncapped); an answer that does not read it exits 2 naming the answers that do. With '
                             'reveal check --stdin, caps text output at the '
                             'first N files with issues and prints a "+N more files" footer (default 50, '
                             '0 disables; ignored with --format json).')
    parser.add_argument('--since', type=str, metavar='DATE', action=ScalarOnceAction,
                        help='Filter results since date (YYYY-MM-DD, e.g., reveal claude:// --since 2026-02-27)')
    parser.add_argument('--until', type=str, metavar='DATE', action=ScalarOnceAction,
                        help='Filter results until date (YYYY-MM-DD, e.g., reveal claude:// --until 2026-06-18)')


def _add_session_stats_option(parser):
    """Existing optional session-row annotation flag, shared by both spellings."""
    parser.add_argument('--with-stats', dest='with_stats', action='store_true',
                        help='Show duration and message count for each listed session (reads session files)')


def add_declared_presentation_options(parser, names):
    adders = {'with_stats': _add_session_stats_option}
    for name in names:
        adders[name](parser)


def _add_base_path_option(parser):
    """The store override shared by URI navigation and capable declared nouns."""
    parser.add_argument('--base-path', dest='base_path', type=_strip_path_quotes, metavar='DIR',
                        help='Point claude:// at a different Claude install — pass the projects dir and all paths (history, config, plans) derive from it (e.g., --base-path /mnt/wsl/.claude/projects)')


def _add_code_analysis_options(parser: argparse.ArgumentParser) -> None:
    """The element views' flags, generated from their declarations (``nav_params.ELEMENT_VIEW_SPECS``, BACK-2627 X1):
    ``--view`` and its modifiers, the standalone legacy operations and every old flag. They need a named element or a
    :LINE range as the second positional, or answer for the whole file. The main parser keeps its own ``--depth``,
    ``--range``, ``--head``, ``--tail``, ``--name``, ``--grep``, ``--type`` and ``--sort`` (other path-read answers read
    them), so it must own them before this runs; ``--outline`` stays the file and Markdown outline."""
    from ..nav_params import ELEMENT_VIEW_SPECS  # noqa: I006
    from ..utils.query_binding import add_declared_arguments
    parser.add_argument('--outline', action='store_true',
                        help='File-level hierarchy or Markdown section headings. '
                             'Code-element outline was removed; use --view flow. '
                             'Example: reveal file.py --outline; reveal file.py myfunc --view flow')
    add_declared_arguments(parser, ELEMENT_VIEW_SPECS, None)


def _add_markdown_options(parser: argparse.ArgumentParser) -> None:
    """Add markdown-specific extraction options."""
    parser.add_argument('--links', action='store_true',
                        help='Extract links from markdown files')
    parser.add_argument('--link-type', choices=['internal', 'external', 'email', 'all'],
                        help='Filter links by type (requires --links)')
    parser.add_argument('--broken-only', action='store_true', dest='broken_only',
                        help='Show only broken internal links (requires --links or implies it)')
    parser.add_argument('--domain', type=str,
                        help='Filter links by domain (requires --links)')
    parser.add_argument('--code', action='store_true',
                        help='Extract code blocks from markdown files')
    parser.add_argument('--language', type=str,
                        help='Filter code blocks by language (requires --code)')
    parser.add_argument('--inline', action='store_true',
                        help='Include inline code snippets (requires --code)')
    parser.add_argument('--frontmatter', action='store_true',
                        help='Extract YAML front matter from markdown files')
    parser.add_argument('--related', action='store_true',
                        help='Show related documents from front matter (related, related_docs, see_also, references)')
    parser.add_argument('--related-depth', type=nonnegative_count, default=1,
                        help='Depth for --related traversal (default: 1, 0=unlimited)')
    parser.add_argument('--related-all', action='store_true',
                        help='Follow all related links (sets --related --related-depth 0)')
    parser.add_argument('--related-flat', action='store_true',
                        help='Output related docs as flat path list (grep-friendly)')
    parser.add_argument('--related-limit', type=nonnegative_count, default=100,
                        help='Max files to traverse for --related (default: 100)')
    parser.add_argument('--section', type=str, metavar='NAME',
                        help='Extract section by heading name (e.g., --section "Installation")')


def _add_html_options(parser: argparse.ArgumentParser) -> None:
    """Add HTML-specific extraction options."""
    parser.add_argument('--metadata', action='store_true',
                        help='Extract HTML head metadata (SEO, OpenGraph, Twitter cards)')
    parser.add_argument('--semantic', type=str,
                        choices=['navigation', 'content', 'forms', 'media', 'all'],
                        help='Extract semantic HTML elements (nav, main, article, forms, etc.)')
    parser.add_argument('--scripts', type=str,
                        choices=['inline', 'external', 'all'],
                        help='Extract script tags from HTML files')
    parser.add_argument('--styles', type=str,
                        choices=['inline', 'external', 'all'],
                        help='Extract stylesheets from HTML files')


def _add_schema_validation_options(parser: argparse.ArgumentParser) -> None:
    """Add schema validation options."""
    parser.add_argument('--validate-schema', type=str, metavar='SCHEMA',
                        help='Validate front matter against schema (built-in: session, hugo, obsidian; or path to custom schema)')
    parser.add_argument('--list-schemas', action='store_true',
                        help=argparse.SUPPRESS)  # retired: help:// (DISCOVERY_FLAGS)


def _add_universal_operation_flags(parser: argparse.ArgumentParser) -> None:
    """Add the operation flags URI adapters share by name.

    Each adapter reads the ones it supports; on any other target the flag ledger
    names the flag as having no effect (BACK-1606: the group was titled "work with
    any URI adapter", and most adapters ignore --advanced and --only-failures).
    """
    parser.add_argument('--advanced', action='store_true',
                        help='With --check, on an adapter that has a deeper check tier: run it')
    parser.add_argument('--only-failures', action='store_true',
                        help='On an adapter that reports health checks: hide the passing ones')
    parser.add_argument('--batch', action='store_true',
                        help='With --stdin: answer the URI list as one document, each entry with the exit code its '
                             'request has alone (a list to health-check is reveal health --stdin)')


def _add_universal_filter_flags(parser: Any, *, compact: bool = False) -> None:
    """Add filtering flags for field selection and budget constraints.

    These flags enable token reduction through field selection and explicit
    budget constraints for AI agent loops. Not every adapter reads them; one
    that does not prints a note (BACK-1606).
    """
    # Field selection
    parser.add_argument('--fields', type=str, metavar='FIELDS',
                        help=('Keep only these JSON fields (comma-separated; help://fields)' if compact else
                              'Keep only these fields of a URI adapter\'s JSON result (with --format json; '
                              'comma-separated; top-level keys, list.key, or a key of each list item; '
                              'nested: field.subfield). See help://fields'))

    # Budget constraints
    parser.add_argument('--max-items', type=nonnegative_count, metavar='N',
                        help=('Stop after N results (budget mode)' if compact else
                              'Stop after N results (budget mode); on a file, caps each outline category and says so'))
    parser.add_argument('--max-snippet-chars', type=nonnegative_count, metavar='N',
                        help='Truncate long string values to N characters')


def _add_ssl_options(parser: argparse.ArgumentParser) -> None:
    """Add the SSL-specific options an ssl:// request reads."""
    parser.add_argument('--summary', action='store_true',
                        help='Show aggregated summary instead of full details (URI form: ?summary)')
    parser.add_argument('--expiring-within', type=str, metavar='DAYS',
                        help='Only show certificates expiring within N days (e.g., 7, 30) (URI form: ?expiring-within=30)')
    parser.add_argument('--validate-nginx', action='store_true',
                        help='Cross-validate SSL certificates against nginx configuration')
    parser.add_argument('--local-certs', action='store_true', dest='local_certs',
                        help='Validate SSL cert files referenced in nginx config locally (no network); '
                             'requires ssl://nginx:///path/to/config --check')


def _add_extraction_options(parser: argparse.ArgumentParser) -> None:
    """Add extraction options for composable pipelines."""
    parser.add_argument('--extract', type=str, metavar='TYPE',
                        help='Extract specific data for piping (nginx: "domains" extracts SSL domains as ssl:// URIs; "acme-roots" extracts ACME challenge roots with nobody ACL status)')
    parser.add_argument('--canonical-only', action='store_true', dest='canonical_only',
                        help='With --extract domains: return one URI per vhost (primary server_name only) instead of all aliases; eliminates www/mail/alias expansion')
    parser.add_argument('--server-name', type=str, dest='server_name',
                        help='Filter nginx config output to the server block(s) matching this server_name directive (nginx only)')
    parser.add_argument('--check-acl', action='store_true', dest='check_acl',
                        help='Check nobody user ACL access for all root directives (nginx only)')
    parser.add_argument('--validate-nginx-acme', action='store_true', dest='validate_nginx_acme',
                        help='Full ACME pipeline audit: per-domain table of acme root path, nobody ACL status, and live SSL cert status (nginx only)')
    parser.add_argument('--check-conflicts', action='store_true', dest='check_conflicts',
                        help='Detect nginx location block prefix overlaps and regex/prefix conflicts (nginx only)')
    parser.add_argument('--global-audit', action='store_true', dest='global_audit',
                        help='Audit the http{} block and main context in nginx.conf for missing security '
                             'and operational directives (server_tokens, HSTS, ssl_protocols, etc.) (nginx only)')
    parser.add_argument('--audit', action='store_true', dest='audit',
                        help='Fleet consistency matrix: cross-site analysis of nginx directives across all '
                             'enabled vhosts — surfaces consolidation opportunities and missing security '
                             'directives fleet-wide (nginx:// only)')
    parser.add_argument('--check-orphans', action='store_true', dest='check_orphans',
                        help='Find Let\'s Encrypt certs not referenced by any nginx ssl_certificate directive '
                             '(letsencrypt:// only)')
    parser.add_argument('--check-duplicates', action='store_true', dest='check_duplicates',
                        help='Find Let\'s Encrypt certs with identical SANs (letsencrypt:// only)')
    parser.add_argument('--probe-http', action='store_true', dest='probe_http',
                        help='Issue a live HTTP probe: follow redirect chain from port 80 and verify '
                             'the server redirects to HTTPS; report HSTS, X-Content-Type-Options, '
                             'X-Frame-Options headers at the HTTPS endpoint (ssl:// only)')
    parser.add_argument('--probe', action='store_true', dest='probe',
                        help='Issue a live HTTP probe alongside the static config analysis: '
                             'verify redirect chain and security headers at the live endpoint '
                             '(nginx:// with domain only)')
    parser.add_argument('--cpanel-certs', action='store_true', dest='cpanel_certs',
                        help='Compare cPanel on-disk certs (/var/cpanel/ssl/apache_tls/DOMAIN/combined) against live certs; flags domains where nginx has not reloaded after AutoSSL renewal (nginx only)')
    parser.add_argument('--diagnose', action='store_true',
                        help='Scan the nginx error log for ACME/SSL failure patterns (Permission Denied, ENOENT on /.well-known/, SSL cert errors) grouped by SSL domain; identifies the root cause of AutoSSL failures (nginx only)')
    parser.add_argument('--log-path', type=_strip_path_quotes, dest='log_path', metavar='PATH',
                        help='Path to nginx error log for --diagnose (overrides auto-detection from config and default paths)')
    parser.add_argument('--dns-verified', action='store_true', dest='dns_verified',
                        help='cpanel://USERNAME/ssl: resolve each domain in DNS before reporting; NXDOMAIN domains are shown but excluded from critical/expiring summary counts (eliminates false alarms from domains that have moved away)')
    parser.add_argument('--check-live', action='store_true', dest='check_live',
                        help='cpanel://USERNAME/ssl: for each non-ok disk cert, also fetch the live cert via ssl:// and show disk-vs-live comparison; surfaces CDN/edge renewals where disk cert is stale')
    parser.add_argument('--user', type=str, metavar='USERNAME',
                        help='autossl://: filter output to a single named user')


class _ScopedErrorArgumentParser(JsonUsageParser):
    """ArgumentParser that gives unrecognized-argument errors a short, scoped
    usage line instead of the full flat usage block.

    All adapter-specific flag groups (nginx/cpanel/ssl/markdown/...) live on
    one parser (BACK-522) since there are no real per-command subparsers, so
    the default argparse usage dump lists every flag from every subsystem
    regardless of what was actually invoked — misleading for a plain `.py`
    file error. This only narrows the *unrecognized arguments* case; other
    argparse errors (bad choice, missing value) keep the default behavior
    since their usage context is still relevant to the flag involved. A URI target whose noun is declared, and an
    element request of a path read (BACK-2756), get rule 3's one message for an unknown flag instead, and in JSON
    mode the invalid-request document (``JsonUsageParser``).
    """

    def invalid_request(self, message: str, args):
        target = getattr(args, 'path', None)  # a declared noun's URI, else a path read (BACK-2756), else discovery
        return (invalid_uri_request(target, message, args)
                or invalid_path_read(target, message, args)
                or self._invalid_discovery_request(message, args))

    def _invalid_discovery_request(self, message: str, args):
        """A pathless discovery flag at error stage (--rules, --adapters, --help-all, ...) answers a JSON
        invalid-request document rather than bare text (BACK-1055)."""
        from .invocation import DISCOVERY_FLAGS
        if not (any(getattr(args, dest, None) for dest in DISCOVERY_FLAGS)
                or '--help-all' in (self._argv or ())):
            return None
        from .routing.declared import _invalid_answer
        return _invalid_answer(None, 'help', '', message, args, result_type='help',
                               default_fail_on='none', label='reveal')

    def error(self, message: str) -> None:
        self.stop_tolerant_reread(message)
        args = self._typed_request()
        taught = uri_flag_message(getattr(args, 'path', None), message)  # rule 3's one message (BACK-2654)
        if taught is None:  # an element request of a path read names its declarations (BACK-2756)
            taught = path_read_flag_message(args, message)
        if taught is None:  # a first guess that is no reveal command names the one that answers (BACK-2990)
            from .first_guess import unrecognized_teaching
            taught = unrecognized_teaching(args, message)
        self.raise_if_asked(taught or message)  # the Python API's path read (BACK-2325)
        self.answer_in_json(taught or message, args)
        if taught is not None:
            self._print_message(f'{self.prog}: error: {taught}\n', sys.stderr)
            self.exit(2)
        if message.startswith('unrecognized arguments:'):
            positional_usage = ' '.join(
                self._format_positional_usage(action)
                for action in self._actions
                if not action.option_strings
            )
            self._print_message(
                f'usage: {self.prog} [options] {positional_usage}\n',
                sys.stderr,
            )
            self._print_message(
                f'{self.prog}: error: {message}\n'
                f'Full flag reference: {self.prog} --help  |  Quick examples: {self.prog} help://quick\n',
                sys.stderr,
            )
            self.exit(2)
        super().error(message)

    def _format_positional_usage(self, action: argparse.Action) -> str:
        metavar = action.metavar or action.dest
        return f'[{metavar}]' if action.nargs == '?' else metavar


def create_argument_parser(
    version: str, full_help: Optional[bool] = None
) -> argparse.ArgumentParser:
    """Create and configure the command-line argument parser.

    Args:
        version: Version string to display with --version
        full_help: Render every flag group instead of collapsing the specialized
            ones. Defaults to whether ``--help-all`` appears in argv, so the
            expanded parser exists by the time that flag's action fires.

    Returns:
        Configured ArgumentParser instance
    """
    if full_help is None:
        from .invocation import current_invocation
        invocation = current_invocation()
        full_help = invocation is not None and invocation.typed('--help-all')
    parser = _ScopedErrorArgumentParser(
        # Named, not taken from sys.argv[0]: under MCP reveal_run, python -m reveal or a wrapper the usage line and the
        # error's "Full flag reference" said '-', 'reveal-mcp' or '__main__.py' (BACK-2828).
        prog='reveal',
        # The agents' pointer leads, above every option (BACK-3030): --help is what a tool user tries first.
        description=('Reveal: Explore code semantically - The simplest way to understand code\n\n'
                     'Agents: reveal --agent-help  ·  Task routing: reveal help://quick'),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=build_help_epilog(full=full_help),
    )
    scalar_settings(parser)

    # Positionals and --version go on the parser directly (not in any group)
    _add_positional_arguments(parser, version)

    # ── Global ────────────────────────────────────────────────────────────────
    # Every target and subcommand takes these flags; --format/--also-json values
    # are then honored or rejected per target (BACK-1425).
    g_output = parser.add_argument_group('Output  [global — formats vary by target]')
    _add_global_options(g_output)
    _add_input_output_options(g_output)

    # ── Discovery ─────────────────────────────────────────────────────────────
    g_discovery = parser.add_argument_group('Discovery  [global — introspection, agent helpers]')
    _add_discovery_options(g_discovery)

    # ── Navigation ────────────────────────────────────────────────────────────
    g_nav = parser.add_argument_group('Navigation  [global — browse, filter, sort]')
    _add_navigation_options(g_nav)

    # ── Code analysis ─────────────────────────────────────────────────────────
    g_analysis = parser.add_argument_group(
        'Code analysis  [element-scoped — use with a named function or :LINE range]\n'
        '  Start with --view flow or --view boundary. Add --format json for structured output.\n'
        '  Full guide: reveal help://nav')

    # ── Display ───────────────────────────────────────────────────────────────
    g_display = parser.add_argument_group('Display  [global — tree depth, filtering, layout]')
    _add_display_options(g_display)
    _add_code_analysis_options(g_analysis)  # after --depth exists: the element declarations reuse the parser's own

    # ── Type-aware output ─────────────────────────────────────────────────────
    g_typed = parser.add_argument_group('Type-aware output  [file-specific — --typed, Python containment]')
    _add_type_aware_options(g_typed)

    # ── Quality checks ────────────────────────────────────────────────────────
    g_quality = parser.add_argument_group('Quality checks  [reveal check PATH: rules, config, severity]')
    _add_pattern_detection_options(g_quality)

    # ── Shared adapter options ────────────────────────────────────────────────
    # Shared by name across URI adapters; each adapter reads the ones it supports,
    # and the flag ledger names one it ignores (BACK-1606).
    g_universal = parser.add_argument_group(
        'Adapter options  [shared by name; each adapter reads the ones it supports, '
        'and names one it ignores]'
    )
    _add_universal_operation_flags(g_universal)
    _add_universal_filter_flags(g_universal)
    # claude://'s session rows and install root: adapter options, not navigation (BACK-3030)
    _add_session_stats_option(g_universal)
    _add_base_path_option(g_universal)

    # ── File-type specific ────────────────────────────────────────────────────
    g_md = parser.add_argument_group('Markdown  [file-specific — --links, --frontmatter, --section]')
    _add_markdown_options(g_md)

    g_html = parser.add_argument_group('HTML  [file-specific — --metadata, --semantic, --scripts]')
    _add_html_options(g_html)

    g_schema = parser.add_argument_group('Schema validation  [file-specific — YAML front matter validation]')
    _add_schema_validation_options(g_schema)

    # ── Adapter-specific ──────────────────────────────────────────────────────
    # Only meaningful for a specific URI adapter. Silently ignored on wrong targets.
    g_resources = parser.add_argument_group(
        'Other resources  [hosting operations and nginx config; reveal help://adapters]')
    _add_ssl_options(g_resources)
    _add_extraction_options(g_resources)

    if not full_help:
        from .routing.declared import hide_retired_flags
        hide_retired_flags(parser, '', ())  # first, so a collapsed group's digest never names a retired flag
        _collapse_specialized_groups(parser)
        for action in parser._actions:
            if '--hotspots' in action.option_strings:
                action.help = argparse.SUPPRESS

    return parser


def check_navigation_args(args) -> None:
    """Check and parse the navigation arguments (--head, --tail, --range, --limit) and the element views' variable
    names, raising instead of printing: the one check every reader of the path read runs (the CLI prints it,
    ``validate_navigation_args``; the Python API raises it, BACK-2325). ``--range`` is stored parsed, as (start, end).

    Raises:
        NavRequestValidationError: an element view names an empty variable.
        RequestValidationError: two of --head/--tail/--range, a negative count or a malformed range; the message is
            the CLI's text without its ``Error: `` prefix, a malformed range's expected format on its second line.
    """
    from ..errors import NavRequestValidationError, RequestValidationError

    # Given and empty is not absent: `--varflow ''` used to drop the view and print the element's source.
    for option in ('varflow', 'keys', 'narrow'):
        if getattr(args, option, None) == '':
            raise NavRequestValidationError(f"--{option} takes a variable name; got an empty value.")

    # Check mutual exclusivity
    nav_args = [args.head, args.tail, args.range]
    nav_count = sum(1 for arg in nav_args if arg is not None)
    if nav_count > 1:
        raise RequestValidationError("--head, --tail, and --range are mutually exclusive")

    # A negative count slices from the wrong end (--head -1 = all but the last,
    # --limit -1 on hotspots:// = top=-1 = drops each list's last item).
    caps = ['limit', 'max_items', 'max_snippet_chars', 'dir_limit', 'max_entries', 'related_depth', 'related_limit']
    # An element view and a URI's noun state their own --depth range.
    path = getattr(args, 'path', None) or ''
    if getattr(args, 'element', None) is None and '://' not in path:
        caps.append('depth')
    for option, value in (('--head', args.head), ('--tail', args.tail),
                          *((f"--{name.replace('_', '-')}", getattr(args, name, None)) for name in caps)):
        if value is not None and value < 0:
            raise RequestValidationError(f"{option} must be 0 or more, got {value}")

    # Parse and validate range if provided
    if args.range:
        try:
            args.range = line_range(args.range)  # stored parsed, as (start, end)
        except ValueError as e:
            raise RequestValidationError(
                f"Invalid range format '{args.range}': {e}\n"
                "Expected format: START-END or START- for open-ended (e.g., 10-20, 300-, 1-indexed)") from e


def validate_navigation_args(args, parser: Optional[argparse.ArgumentParser] = None):
    """Validate and parse navigation arguments (--head, --tail, --range) and the element views' variable names
    (``check_navigation_args``), printing the CLI's error.

    An invalid value is an invalid request: exit 2 (D6), as every other invalid invocation (BACK-2627 E5, E9).
    *parser*: the parser that read *args*; a request that asks for JSON is answered as its usage errors are
    (``JsonUsageParser.answer_in_json``: a path read's invalid-request document, BACK-2325 B11). Text is unchanged.

    Args:
        args: Parsed argument namespace

    Raises:
        SystemExit: If validation fails
        NavRequestValidationError: If an element view names an empty variable
    """
    from ..errors import NavRequestValidationError, RequestValidationError
    try:
        check_navigation_args(args)
    except NavRequestValidationError:
        raise  # the element view's refusal, answered by its owner
    except RequestValidationError as e:
        answer_in_json = getattr(parser, 'answer_in_json', None)  # the main parser's (JsonUsageParser)
        if answer_in_json is not None:
            answer_in_json(str(e), args)  # exits 2 with the document when the request asks for JSON
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(2)


# Backward compatibility aliases (private names)
_build_help_epilog = build_help_epilog
def _create_argument_parser():  # noqa: E302 (backward compat alias)
    return create_argument_parser('')  # Will be overridden


_validate_navigation_args = validate_navigation_args
_add_basic_arguments = _add_positional_arguments  # renamed in amethyst-prism-0303
