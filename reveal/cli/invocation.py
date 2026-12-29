"""One Invocation, parsed once, for every CLI form (BACK-1058).

The command line used to be read in eight places. main.py indexed ``sys.argv`` for the
subcommand name, ``--perf``, ``--copy`` and ``--sort -field``. ``--help-all``, "was --format
typed?" and the provenance manifest's ``command`` each re-read it deeper in the stack.
Each reader parsed it a little differently, and that is how flags got lost between
forms. ``argv[1]`` was the only place a subcommand could be named, so
``reveal --format json overview .`` answered "overview not found". The raw ``'-c' in argv``
check missed ``-qc``, which argparse accepts, so nothing was copied and nothing was said.
Under the MCP server, ``sys.argv`` is the server's own command line, so a provenance
manifest named ``reveal-mcp`` as the command that produced a query's result.

Here the command line is read once: :meth:`Invocation.parse` takes the entry point's
argv, and every later question asks the Invocation. The entry point publishes it with
:func:`invocation_scope`. Code below the CLI reads it with :func:`current_invocation`.
The MCP server publishes the CLI command equivalent to each call it runs.
"""

from __future__ import annotations

import importlib
import re
import shlex
from argparse import ArgumentParser, Namespace
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Dict, Iterator, NamedTuple, Optional, Sequence, Tuple

from ..utils.invocation_log import current_log, log_scope, noted_for_json
from ..utils.query_binding import install_retired_controls
from ..utils.query_parser import install_retired_rows


class CommandSpec(NamedTuple):
    """A named subcommand: where its parser and runner live, and what it renders."""
    module: str
    parser_factory: str
    runner: str
    # --format values the runner renders when no same-named adapter declares them.
    # None: the same-named adapter's declaration applies.
    formats: Optional[Tuple[str, ...]] = None
    # How the command is invoked and what it is for: the one home for the subcommand
    # listing in `--help-all`; AGENT_HELP.md's table is checked against it (BACK-1055).
    usage: str = ''
    summary: str = ''
    # The reveal/docs guide help://<name> opens, when that is not the same-named
    # adapter's guide. '' leaves help://<name> to the adapter guide, if any (BACK-1055).
    help_guide: str = ''

    declared_adapter: str = ''
    # Whether the command writes the --also-json artifact. The one declaration: a command that
    # does not rejects the flag with exit 2 and leaves it out of its --help (BACK-2094).
    also_json: bool = False
    # Where `--agent-help` teaches the command (BACK-1055; COMMAND_MODEL rule 6): its COMMAND_ROLES
    # entry, its rung on the plan's ladder (0 orient .. 5 judgment inputs; None: not a ladder rung)
    # and one runnable subcommand-form starter, which the executable-docs harness runs. A retired
    # command declares none of the three, so no generated screen teaches it.
    role: str = ''
    rung: Optional[int] = None
    starter: str = ''

    def load(self) -> Tuple[ArgumentParser, Callable[[Namespace], None]]:
        if self.declared_adapter:
            from functools import partial
            from .routing.declared import create_declared_parser, run_declared_command
            return create_declared_parser(self.declared_adapter), partial(
                run_declared_command, self.declared_adapter)
        mod = importlib.import_module(self.module)
        return getattr(mod, self.parser_factory)(), getattr(mod, self.runner)


def _spec(name: str, usage: str, summary: str, formats: Optional[Tuple[str, ...]] = None,
          help_guide: str = '', also_json: bool = False,
          role: str = '', rung: Optional[int] = None, starter: str = '') -> CommandSpec:
    return CommandSpec(f'reveal.cli.commands.{name}', f'create_{name}_parser', f'run_{name}',
                       formats, usage, summary, help_guide, also_json=also_json,
                       role=role, rung=rung, starter=starter)


def _declared(name: str, usage: str, summary: str, help_guide: str = '',
              role: str = '', rung: Optional[int] = None, starter: str = '') -> CommandSpec:
    """A noun the same-named adapter declares: no module of its own, `load()` builds both from the declaration."""
    return CommandSpec('', '', '', None, usage, summary, help_guide, declared_adapter=name, also_json=True,
                       role=role, rung=rung, starter=starter)


# What a command is on the `--agent-help` screen (COMMAND_MODEL rule 1): a code noun answers on the ladder,
# a verb acts on any target, a resource reads a data or session store, ops probes hosts, tooling maintains
# reveal itself. The screen renders the roles in this order (BACK-1055).
COMMAND_ROLES: Tuple[str, ...] = ('noun', 'verb', 'resource', 'ops', 'tooling')


_SUBCOMMANDS_GUIDE = 'guides/SUBCOMMANDS_GUIDE.md'


# Every subcommand. help://schemas/<name> also reads this table to tell a CLI-only command
# from an unknown name (BACK-1028). health has no same-named adapter, and its
# runner renders only these formats (measured: grep/typed output matched text byte for byte).
COMMANDS: Dict[str, CommandSpec] = {
    'ast':         _declared('ast', 'reveal ast [path] [--where EXPR] [--kind KIND]',
                     'Find code elements by properties; repeated --where expressions are ANDed',
                     role='noun', rung=1, starter="reveal ast src/ --where 'complexity>10' --sort=-complexity --limit 10"),
    'calls':        _declared('calls',
                     'reveal calls --callers FUNC',
                     'Call graph: callers, callees (--depth N, --detail full), --sort=-callers',
                     role='noun', rung=3, starter='reveal calls src/ --callers main'),
    'check':        _spec('check',
                     'reveal check <path>',
                     'Run quality rules on a file or directory (--changed RANGE: only the files a git range changed)',
                     ('text', 'json', 'grep'),  # also PATH --check (BACK-1644)
                     help_guide=_SUBCOMMANDS_GUIDE, also_json=True,
                     role='verb', rung=5, starter='reveal check src/'),
    'claude':       _declared('claude', 'reveal claude [RESOURCE] [--view VIEW] [--match TEXT]',
                     'Search and read past Claude Code sessions, plans, memory and settings',
                     role='resource', starter='reveal claude sessions --match auth'),
    'codex':        _declared('codex', 'reveal codex [RESOURCE] [--since DATE] [--limit N]',
                     'Search and read past Codex CLI sessions and settings',
                     role='resource', starter='reveal codex sessions'),
    'contracts':    _declared('contracts',
                     'reveal contracts [path]',
                     'Architectural seams: ABCs, Protocols/interfaces, TypedDicts, dataclasses',
                     role='noun', rung=5, starter='reveal contracts src/'),
    'diff':         _declared('diff', 'reveal diff LEFT RIGHT[/ELEMENT]',
                     'Compare the structure of two files, directories or git versions, or one element across them',
                     role='verb', rung=5, starter='reveal diff v1.py v2.py'),
    'help':         _declared('help', 'reveal help [TOPIC] [--match TEXT] [--limit N]',
                     "Reveal's own help: a guide, an adapter or a topic (help://TOPIC), or a full-text search with --match",
                     role='verb', starter='reveal help quick'),
    'dev':          _spec('dev',
                     'reveal dev <command>',
                     'Scaffold adapters/analyzers/rules; inspect effective `.reveal.yaml` config',
                     help_guide=_SUBCOMMANDS_GUIDE,
                     role='tooling', starter='reveal dev inspect-config'),
    'health':       _spec('health',
                     'reveal health [URI...]',
                     'Health of live resources: SSL, DNS, databases, nginx',
                     ('text', 'json'), help_guide=_SUBCOMMANDS_GUIDE,
                     role='ops', starter='reveal health sqlite://app.db'),
    'imports':      _declared('imports',
                     'reveal imports [path]',
                     'Import graph: who imports what (--importers), fan-in, cycles, unused imports, layer violations',
                     role='noun', rung=3, starter='reveal imports src/ --importers src/validators.py'),
    'git':          _declared('git', 'reveal git [path[@REF]] [--view VIEW] [--where EXPR]',
                             'Inspect repository history and historical files',
                     role='noun', rung=3, starter='reveal git src/app.py --view history'),
    'json':         _declared('json', 'reveal json FILE[/KEY] [--where EXPR] [--view VIEW]',
                     'Navigate JSON data, filter array elements or inspect schema, keys and types',
                     role='resource', starter='reveal json package.json/scripts'),
    'markdown':     _declared('markdown', 'reveal markdown [path] [--where EXPR] [--match TEXT]',
                     'Find documents by frontmatter/body; inspect links and aggregate fields',
                     role='noun', rung=3, starter='reveal markdown docs/ --backlinks docs/auth.md'),
    'metrics':      _declared('metrics',
                     'reveal metrics [path]',
                     'Per-file lines, complexity and quality; --view hotspots ranks files; --view provenance tags every file',
                     role='noun', rung=5, starter='reveal metrics src/ --view hotspots'),
    'offline':      _spec('offline',
                     'reveal offline',
                     'Pre-download tree-sitter grammars for offline/air-gapped use',
                     role='tooling', starter='reveal offline --help'),
    'overview':     _declared('overview',
                     'reveal overview [path]',
                     'Compact project map: scope, components, import relationships',
                     role='noun', rung=0, starter='reveal overview src/'),
    'pack':         _declared('pack',
                     'reveal pack <path>',
                     'Token-budgeted file list for LLM context; --architecture ranks by import fan-in, --focus TOPIC by relevance (plain pack: file name and recency)',
                     help_guide=_SUBCOMMANDS_GUIDE,
                     role='verb', starter='reveal pack src/ --architecture'),  # pack:// guide is a pointer stub
    'patches':      _declared('patches',
                     'reveal patches [path]',
                     'Mock/patch pressure in tests, grouped by target; --view pressure joins it with production boundary fan-out',
                     role='noun', rung=5, starter='reveal patches tests/'),
    'env':          _declared('env', 'reveal env [NAME]',
                     'Inspect environment variables, or one variable, with sensitive values redacted',
                     role='resource', starter='reveal env PATH'),
    'sqlite':       _declared('sqlite', 'reveal sqlite DB[/TABLE] [--view health]',
                     'Inspect a SQLite database: tables, views, rows, schema and integrity',
                     role='resource', starter='reveal sqlite app.db'),
    'xlsx':         _declared('xlsx', 'reveal xlsx FILE [--sheet NAME] [--match TEXT] [--powerpivot MODE] ...',
                     'Inspect an Excel workbook: sheets, cells, search, Power Pivot, Power Query, names, connections',
                     role='resource', starter='reveal xlsx file.xlsx'),
    'surface':      _declared('surface',
                     'reveal surface [path]',
                     'External surfaces: CLI commands, HTTP routes, env vars, network calls, FS writes, subprocess calls',
                     role='noun', rung=5, starter='reveal surface src/'),
}


# Order of the `--help-all` subcommand listing: task entry points first, tooling last.
EPILOG_ORDER = ('ast', 'overview', 'imports', 'git', 'claude', 'codex', 'json', 'sqlite', 'xlsx', 'env', 'markdown', 'metrics', 'contracts', 'surface',
                'patches', 'calls', 'diff', 'check', 'health', 'pack', 'help', 'dev',
                'offline')


# What each exit code means for a command on the D6 outcome policy (the exit-code contract). The one
# home for the wording help prints; a command words a code more specifically in EXIT_CODE_WORDING.
EXIT_CODES: Dict[int, str] = {
    0: 'completed; no enabled findings gate matched',
    1: 'a findings gate matched',
    2: 'request rejected before analysis (usage error, missing path)',
    3: 'required analysis or output failed or was incomplete',
}
EXIT_CODE_WORDING: Dict[str, Dict[int, str]] = {
    'check': {0: 'no enabled severity gate matched (default: high)',
              1: 'findings at or above --fail-on (default: high)',
              3: 'scan incomplete (a file could not be parsed/checked), or a requested '
                 '--output json=PATH artifact could not be written'},
    'health': {0: 'all pass', 1: 'findings (warnings or failing checks)', 2: 'usage error (no target)',
               3: 'a check could not reach or read its target (a refused connection, a host that does not '
                  'resolve, a missing local path), could not run, or was incomplete'},
    'imports': {1: 'the --circular, --unused or --violations view had a row and --fail-on findings was given '
                   '(default: none)'},
    'metrics': {1: 'with --view hotspots, an analysed file with quality below 70 or a function with complexity '
                   'above 20 matched --fail-on findings (default: none)'},
}
# Commands whose findings gate is on unless --fail-on none says otherwise.
FINDINGS_BY_DEFAULT = ('check', 'health')

# The retired spellings (surface program ground rule 7, release strategy D5): the one table every
# kind of retired name goes into, so a later phase adds a row instead of a print. A key is
# namespaced by the kind of spelling, so a subcommand, a scheme and a parameter of the same name
# cannot collide, and ``depends://?root=`` stays apart from ``calls://?root=``:
#   subcommand:<name>            reveal trace ...
#   scheme:<name>                trace://...
#   param:<scheme>.<param>       calls://...?root=
#   value:<scheme>.<param>=<v>   ast://...?show=calls
#   flag:<--flag>                --search
#   flag:<noun>.<--flag>         reveal ast ... --head (a main-parser flag a declared noun keeps, LEGACY_CLI_MODIFIERS; check's discovery flags)
#   mcp:<tool>                   reveal_trace
#   python:<function>.<keyword>  reveal.api.element(..., element_type=) (a keyword only the Python API spells)
# A row's stage says what the spelling does: ``note`` prints the note and answers as before (a deprecation after
# 1.0 uses it and works until 2.0), ``phase7`` is recorded and prints nothing, ``error``
# is a retired spelling: exit 2 with the same text. A ``removed`` row is a spelling deleted outright
# rather than renamed (python://): it is at ``error`` from the day it lands and its text says it was
# removed. retirement_note() is the one reader.
STAGES = ('note', 'phase7', 'error')
RETIREMENT_KEY = re.compile(
    r'^(?:subcommand:[a-z][a-z0-9-]*'
    r'|scheme:[a-z][a-z0-9+.-]*'
    r'|param:[a-z][a-z0-9+.-]*\.[^.=\s]+'
    r'|value:[a-z][a-z0-9+.-]*\.[^.=\s]+=.*'
    r'|flag:--[a-z][a-z0-9-]*(?:=[a-z]+)?'  # a flag, or one value of it
    r'|flag:[a-z][a-z0-9-]*\.--[a-z][a-z0-9-]*'
    r'|target:[a-z][a-z0-9-]*\.[a-z][a-z0-9-]*'  # a kind of target a subcommand stops taking
    r'|mcp:[a-z][a-z0-9_]*'
    r'|python:[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*)$')


# ``NOUN ?key... (--flag ...)``: a row that names an old URI key and the flag that spelled the same control.
_URI_AND_FLAG = re.compile(r'^(?P<noun>\S+) \?\S+ \((?P<flag>--[^)]+)\)$')


@dataclass(frozen=True)
class Retirement:
    """One retired spelling: *old* as the user types it, what replaces it, and its stage.
    ``removed`` marks a spelling deleted outright (no adapter answers it any more)."""
    old: str
    replacement: str
    stage: str = 'error'
    removed: bool = False
    # The replacement is another noun or nothing, or answers differently (a legacy operation: Calls root, Claude
    # tail, Metrics hotspots; or a legacy cap or detail level: Metrics top, Claude full/raw): the spelling stays a
    # parameter of its own rather than a legacy entry on a canonical control (COMMAND_MODEL "Retirement
    # notes", "Legacy operations", BACK-2654).
    standalone: bool = False
    # The refusal came from a URI query string: it says the URI key the user typed (``spelled_old``), not only the flag.
    via_uri: bool = field(default=False, compare=False)

    def __post_init__(self) -> None:
        if not self.old or not self.replacement:
            raise ValueError('a retirement names the old spelling and its replacement')
        if self.stage not in STAGES:
            raise ValueError(f'retirement stage {self.stage!r} is not one of {STAGES}')
        if self.removed and self.stage != 'error':
            raise ValueError('a removed spelling cannot answer: its stage is error')

    @property
    def text(self) -> str:
        """The one wording, for the note, the error and the JSON warning."""
        # A refused spelling is gone, whether its capability moved or was deleted: "deprecated" would read as still
        # working (BACK-3008). A deprecation after 1.0 answers until the next major version (D13/D14).
        state = 'is deprecated and works until 2.0' if self.stage == 'note' else 'was removed'
        # A replacement ending in a path such as '.' takes no second full stop ('use reveal ast .', not '..').
        return f'{self.spelled_old} {state}; use {self.replacement}' + ('' if self.replacement.endswith('.') else '.')

    @property
    def spelled_old(self) -> str:
        """*old* as a refusal says it: a row naming an old URI key and its flag (``calls ?top=N (--top N)``) says
        ``calls --top N`` to someone who typed the flag (BACK-2971), and both to a URI request (``via_uri``). The table
        keeps both for the migration table."""
        both = _URI_AND_FLAG.match(self.old)
        return f'{both["noun"]} {both["flag"]}' if both and not self.via_uri else self.old

    def with_target(self, target: Optional[str]) -> 'Retirement':
        """This row with ``<path>`` in its replacement filled by the target the user named, shell-quoted, so a refusal is
        a command to run (BACK-2971); unchanged when no target was named."""
        if not target or '<path>' not in self.replacement:
            return self
        return replace(self, replacement=self.replacement.replace('<path>', shlex.quote(target)))


@dataclass(frozen=True)
class Switch:
    """A presentation switch (COMMAND_MODEL "Switches", BACK-2654 rule 15): ``--NAME on|off``. ``--no-NAME`` is its
    legacy spelling of off (a ``flag:--no-NAME`` RETIREMENTS row, generated from SWITCHES); ``short_off`` are short
    spellings of off, the same word, so they carry no note."""
    name: str
    help: str
    short_off: Tuple[str, ...] = ()
    # The old flag for off when it is not --no-NAME (respect-gitignore's --no-gitignore), named here explicitly.
    legacy: str = ''
    # The value when the switch is not typed; None lets a later default decide (config/env for breadcrumbs).
    default: Optional[bool] = None
    # The switch typed without a value means on: respect-gitignore's old no-value --respect-gitignore.
    bare_on: bool = False

    @property
    def dest(self) -> str:
        return self.name.replace('-', '_')

    @property
    def legacy_flag(self) -> str:
        return self.legacy or f'--no-{self.name}'


# The one declaration: each parser that carries a switch calls global_flags.add_switch_argument, and RETIREMENTS
# below generates each switch's flag:--no-NAME row from it. The namespace holds the switch's boolean under NAME, or
# None when it was not typed (the default applies: config/env for breadcrumbs, on for the others); respect-gitignore
# keeps its old dest and default (respect_gitignore=True), which every walker reads.
SWITCHES: Dict[str, Switch] = {switch.name: switch for switch in (
    Switch('breadcrumbs', 'Navigation hints after the output: on, or off for scripting (default: on in a terminal, '
           'off when piped; REVEAL_BREADCRUMBS and display.breadcrumbs set the default)', short_off=('-q',)),
    Switch('fallback', 'TreeSitter fallback for file types without an analyzer: on (default) or off'),
    Switch('group', 'Collapse a rule repeated many times in one file into one line: on (default), or off to show '
           'every check result'),
    Switch('snippets', 'The source-code excerpt in each violation (the 📝 line / JSON "context" field): on (default), '
           'or off to keep only rule/file/line/severity/suggestion, so the output embeds no source'),
    Switch('respect-gitignore', 'Skip files git ignores: on (default; tracked files are never skipped) or off to '
           'include them', legacy='--no-gitignore', default=True, bare_on=True),
)}


# The main parser's flags a declared noun once kept, typed after its URI or on its subcommand (Scott
# 2026-11-19, BACK-2706 and BACK-2708; COMMAND_MODEL "Flags after a URI", BACK-2673): noun -> flag -> what replaces it.
# One flag:<noun>.<flag> row each, generated below; the noun declares each flag as a flag-only modifier
# (ParamSpec.flag_only) on the answers that read it, and tests/test_legacy_cli_modifiers_back2673.py holds the two to
# each other. They answer differently from the replacements (a slice of the shown rows, no offset on some nouns), so
# every row is standalone.
_LIMIT_N = '--limit N'
_OFFSET = '--offset START-1 --limit END-START+1'
_LAST = 'a descending --sort with --limit N (the last N rows have no spelling of their own)'
_SLICED = {'--head': _LIMIT_N, '--tail': _LAST, '--range': _OFFSET}


def _no_check(noun: str) -> Dict[str, str]:
    """--check and its --lint alias on a noun whose answers they never changed (BACK-2708 ruling 2)."""
    return dict.fromkeys(('--check', '--lint'),
                         f'reveal check <path> to check files (the flag never changed a {noun}:// answer)')

LEGACY_CLI_MODIFIERS: Dict[str, Dict[str, str]] = {
    **{noun: _SLICED for noun in ('ast', 'markdown', 'metrics')},
    'json': {**_SLICED, **_no_check('json')},
    # A file at a ref reads its lines as a window only with --detail raw (BACK-3058).
    'git': {'--head': f'{_LIMIT_N} (on a file at a ref, with --detail raw)',
            '--tail': _LAST,
            '--range': f'{_OFFSET} (on a file at a ref, with --detail raw)', **_no_check('git')},
    'xlsx': _no_check('xlsx'),  # --head/--tail/--range never sliced an xlsx answer: they exit 2
    'env': _no_check('env'),  # --head/--tail/--range never sliced an env answer: they exit 2
    'calls': {'--head': '--limit N on a ranking (--sort=-callers --limit N); --depth N on a callers or callees walk',
              '--tail': 'a descending --sort with --limit N on a ranking (the last N rows have no spelling of their own)',
              '--range': '--limit N on a ranking (calls has no offset)'},
    # --tail as on every noun (Scott 2026-11-19, BACK-2709). --type/--name/--search: supported legacy (D18).
    'claude': {'--head': _LIMIT_N, '--tail': _LAST, '--range': _OFFSET,
               '--type': '--where tool==TYPE on the workflow view',
               **dict.fromkeys(('--name', '--search'), '--match TEXT on the workflow view and history; '
                                                       '--where session~=TEXT on the session list'),
               **_no_check('claude')},
    # Codex pages its list answers with --limit/--offset (ruling Q6) and has no sort.
    'codex': {'--head': _LIMIT_N, '--range': _OFFSET,
              '--tail': '--offset TOTAL-N --limit N (the last N rows have no spelling of their own)',
              **_no_check('codex')},
    'imports': {'--head': '--limit N on a ranking or the entrypoints',
                '--tail': 'a descending --sort with --limit N (the last N rows have no spelling of their own)',
                '--range': '--limit N on a ranking (imports has no offset)'},
    'pack': {flag: '--budget N, which sizes the pack (it has no row slice)' for flag in ('--head', '--tail', '--range')},
    'patches': {'--head': '--limit N',
                '--tail': '--limit N, which keeps the first N groups (the groups are ranked)',
                '--range': '--limit N, which caps the groups (patches has no offset)'},
}


# The discovery flags D22 folds into help:// (17 entry points become 3, plan 3.4; BACK-1055 H7): the main parser's
# dest -> (flag, replacement). Each had its own answer and exit (ruling S5), so every row is standalone.
DISCOVERY_FLAGS: Dict[str, Tuple[str, str]] = {
    'adapters': ('--adapters', 'reveal help://adapters (per-adapter detail: reveal help://schemas/all)'),
    'discover': ('--discover', 'reveal help://schemas/all'),
    'languages': ('--languages', 'reveal help://languages'),
    'list_supported': ('--list-supported', 'reveal help://languages'),
    'language_info': ('--language-info', 'reveal help://languages/LANG'),
    'rules': ('--rules', 'reveal help://rules'),
    'explain': ('--explain', 'reveal help://rules/CODE'),
    'profiles': ('--profiles', 'reveal help://profiles'),
    'schema': ('--schema', 'reveal help://output'),
    'list_schemas': ('--list-schemas', 'reveal help://schema'),
    'explain_file': ('--explain-file', 'reveal help://capabilities/PATH'),
    'capabilities': ('--capabilities', 'reveal help://capabilities/PATH'),
    'help_all': ('--help-all', 'reveal help://flags'),
}
# --all beside a discovery flag added the internal rows (ruling S6): its own row, said instead of the flag's, naming
# where those rows are now. The old combined list is two requests.
_ALL_REPLACEMENTS: Dict[str, str] = {
    'rules': 'reveal help://rules --where internal=true (the internal rules --all added) and reveal help://rules',
    'adapters': 'reveal help://adapters --where internal=true (the internal adapter --all added) and reveal '
                'help://adapters',
    'discover': 'reveal help://schemas/reveal (the internal adapter --all added) and reveal help://schemas/all',
}


def discovery_retirement_keys() -> list:
    """The table keys of the folded discovery flags and their --all forms."""
    return [f'flag:{flag}' for flag, _ in DISCOVERY_FLAGS.values()] + [f'target:{dest}.all' for dest in _ALL_REPLACEMENTS]


def note_discovery_flags(args: Namespace, invocation: 'Invocation') -> None:
    """Note the discovery flag the main parser read (``--help-all`` says its own, while argparse reads it), a typed
    ``--format typed`` and the retired ``--batch``, which read as no flag on every route."""
    if getattr(args, 'format', None) == 'typed' and invocation.typed('--format'):
        retirement_note('flag:--format=typed')
    if getattr(args, 'batch', False):
        retirement_note('flag:--batch')
    for dest, (flag, _) in DISCOVERY_FLAGS.items():
        if getattr(args, dest, None):
            with_all = dest in _ALL_REPLACEMENTS and getattr(args, 'all', False)
            retirement_note(f'target:{dest}.all' if with_all else f'flag:{flag}')
            return  # the one special mode that answers


# The two older BACK-1906 notes, then Phase 2b's call-graph spellings (BACK-2066). A param:
# row covers the URI parameter and the same parameter typed as a declared subcommand's flag.
RETIREMENTS: Dict[str, Retirement] = {
    **{f'flag:{flag}': Retirement(flag, replacement, standalone=True) for flag, replacement in DISCOVERY_FLAGS.values()},
    **{f'target:{dest}.all': Retirement(f'--{dest} --all', replacement, standalone=True)
       for dest, replacement in _ALL_REPLACEMENTS.items()},
    # --format typed and --output typed=PATH are --typed beside json (ruling S4, BACK-1055): the same document.
    'flag:--format=typed': Retirement('--format typed', '--typed --format json, the same answer'),
    'flag:--output=typed': Retirement('--output typed=PATH', '--typed --format json > PATH, the same answer'),
    **{f'flag:{noun}.{flag}': Retirement(f'{noun} {flag}', replacement, standalone=True)
       for noun, flags in LEGACY_CLI_MODIFIERS.items() for flag, replacement in flags.items()},
    # MCP tools reveal_run replaces (D20, plan W7; BACK-2872).
    # The three tools are deleted (BACK-2939); the rows stay as the migration table.
    'mcp:reveal_query': Retirement('reveal_query', "reveal_run([URI]), the same URI as its one word "
                                   "(reveal_run(['help://quick'])); provenance=True is '--format', 'json', '--provenance'",
                                   stage='error', removed=True),
    'mcp:reveal_trace': Retirement('reveal_trace', "reveal_run(['calls', PATH, '--callees', 'FUNC', '--depth', 'N', "
                                   "'--detail', 'full'])", stage='error', removed=True),
    'mcp:reveal_review': Retirement('reveal_review', "reveal_run(['check', PATH, '--select', RULES]) for a path, "
                                    "reveal_run(['check', '--changed', RANGE]) for a git range, and reveal_run(['diff', "
                                    "'git://A/.', 'git://B/.']) for the structural diff", stage='error', removed=True),
    # check's own spelling of two discovery flags (BACK-2874): the same help:// pages as --rules and --explain.
    'flag:check.--rules': Retirement('check --rules', 'reveal help://rules', standalone=True),
    'flag:check.--explain': Retirement('check --explain', 'reveal help://rules/CODE', standalone=True),
    # Advertised and never read (BACK-2885): REVEAL_CONFIG is the one way to name a config file.
    'flag:check.--config': Retirement('check --config', 'REVEAL_CONFIG=FILE reveal check', standalone=True),
    # reveal:// has no subcommand and no declarations: --max-items is its one cap, and it takes no --limit, which
    # would be a new ?limit= spelling (Scott 2026-12-15, BACK-2963; COMMAND_MODEL "Caps" exception). Noted on the URI
    # route (uri._note_retired_uri_flags).
    **{f'flag:reveal.{flag}': Retirement(f'reveal:// {flag}', replacement, standalone=True) for flag, replacement in (
        ('--head', '--max-items N, which cuts each list'),
        ('--tail', '--max-items N, which keeps the first N of each list (the last N rows have no spelling of their own)'),
        ('--range', '--max-items N, which keeps the first N of each list (reveal:// has no offset)'))},
    'subcommand:scaffold': Retirement('reveal scaffold', 'reveal dev new-adapter NAME (or new-analyzer/new-rule)',
                                      stage='error', removed=True),
    # D9: one compact map and comparison owner; pack --architecture is a separate live control.
    'subcommand:architecture': Retirement('reveal architecture', 'reveal overview <path> [--against REF]',
                                          stage='error', removed=True),
    'scheme:architecture': Retirement('architecture://', 'reveal overview <path> [--against REF]',
                                      stage='error', removed=True),
    'flag:--deps': Retirement('--deps', '--inputs'),
    'flag:--mutations': Retirement('--mutations', '--outputs'),
    'flag:--writes': Retirement('--writes', '--outputs'),
    'flag:--calls': Retirement('--calls', '--callsites'),
    # The element views (BACK-2627, D20): one --view; structural depth is --nesting-depth (COMMAND_MODEL Depth row).
    'target:nav.outline': Retirement('code-element --outline', '--view flow (its --depth is --nesting-depth); '
                                                               'file and Markdown outlines remain --outline'),
    'flag:--ifmap': Retirement('--ifmap', '--view flow --kind if (its --depth is --nesting-depth)'),
    'flag:--loopmap': Retirement('--loopmap', '--view flow --kind loop (its --depth is --nesting-depth)'),
    'flag:--catchmap': Retirement('--catchmap', '--view flow --kind try (its --depth is --nesting-depth)'),
    'flag:--returns': Retirement('--returns', '--view exits'),
    'flag:--sideeffects': Retirement('--sideeffects', '--view effects'),
    'flag:--fanout': Retirement('--fanout', '--view effects --in-loops (its --depth is --nesting-depth)'),
    'flag:--statewrites': Retirement('--statewrites', '--view effects --state'),
    'flag:--flowto': Retirement('--flowto', '--view exits for static exit sites; the former reachability verdict is '
                                            'retired'),
    'flag:--boundary': Retirement('--boundary', '--view boundary'),
    'flag:--effects': Retirement('--effects', '--view effects (with --in-loops its --depth is --nesting-depth)'),
    'flag:--flow': Retirement('--flow', '--view flow; selectors are --kind if|loop|try, repeated to combine; its '
                                        '--depth is --nesting-depth'),
    'flag:--exits': Retirement('--exits', '--view exits'),
    'flag:--search': Retirement('--search', '--name PATTERN (regex)'),
    # One row for the file route's --check and its --lint alias.
    'flag:--check': Retirement('file --check/--lint', 'reveal check <path>'),
    # --stdin --format json answers any list as one `batch` document, so the flag that asked for it is retired.
    'flag:--batch': Retirement('--stdin --batch', 'reveal --stdin --format json (one batch document for every line)'),
    # --also-json is the one JSON file sink of --output FORMAT[=PATH] (BACK-2089 slice 5a); the flag is retired.
    'flag:--also-json': Retirement('--also-json PATH', '--output json=PATH'),
    # Rule 4 (COMMAND_MODEL "Detail", BACK-2654): the global --verbose on a declared noun is --detail full; a noun whose
    # verbose lifts its caps declares it as a legacy word of the uncapping control instead (param:<noun>.verbose rows).
    'flag:--verbose': Retirement('--verbose', '--detail full'),
    # Switches (COMMAND_MODEL "Switches", BACK-2654 rule 15): each switch's legacy off flag (--no-NAME, or the one its
    # declaration names) is --NAME off, one row per SWITCHES entry, generated. A short spelling of off (-q): no row.
    **{f'flag:{switch.legacy_flag}': Retirement(switch.legacy_flag, f'--{switch.name} off') for switch in SWITCHES.values()},
    # review folded into check --changed plus the diff:// adapter (D3, BACK-2068 slice 3b) and was deleted at the cut
    # (BACK-2939); its hotspots section is metrics --view hotspots.
    'subcommand:review': Retirement('reveal review', 'reveal check --changed RANGE (rules) and '
                                    'reveal diff git://A/. git://B/. (structure); a directory: reveal check DIR',
                                    stage='error', removed=True),
    # health is the ops entry point (P3-1, BACK-2068 slice 3c): a local code target is refused
    # (D5): code quality is check's. An .conf nginx file is an ops target and stays.
    'target:health.code': Retirement('reveal health on a code path', 'reveal check <path>; health keeps ssl://, '
                                     'domain://, mysql://, sqlite:// and nginx .conf targets'),
    # A positional element on a resource scheme that binds its query (BACK-2764, option B): a retired spelling,
    # where a declared noun without such a row refuses it as unsupported (``element_retirement``). COMMAND_MODEL rule 2 names the
    # topic in the URI; a reveal source file is a path, which ``reveal reveal://FILE`` names.
    'target:help.element': Retirement('help:// TOPIC', 'help://TOPIC'),
    # help's search is the shared match control and its cap the shared limit (D21, BACK-2773; rulings S6, S7): the same
    # hits. A term is an option, not a resource (D20), so the term in the path is the older address.
    'param:help.search': Retirement('help ?search=TEXT (--search TEXT)', '--match TEXT'),
    'param:help.top': Retirement('help ?top=N (--top N)', '--limit N; 0 is uncapped'),
    'target:help.search-term': Retirement('help://search/TERM', 'reveal help://search --match TERM'),
    'target:reveal.element': Retirement('reveal://FILE ELEMENT', 'reveal PATH ELEMENT on that source file '
                                        '(reveal reveal://FILE names its path)'),
    # diff:// names its element in the URI (rule 1 composes addresses; BACK-2768): diff://LEFT:RIGHT/ELEMENT answers
    # for plain-file and git:// sides alike, so the positional element after it is the older spelling.
    'target:diff.element': Retirement('diff://LEFT:RIGHT ELEMENT', 'diff://LEFT:RIGHT/ELEMENT'),
    # trace merged into calls (BACK-2066) and its adapter was deleted at the cut (BACK-2939).
    'subcommand:trace': Retirement('reveal trace', 'reveal calls <path> --callees FUNC --depth N --detail full (resolves across the project)',
                                   stage='error', removed=True),
    'scheme:trace': Retirement('trace://', 'reveal calls <path> --callees FUNC --depth N --detail full (resolves across the project)',
                               stage='error', removed=True),
    'param:calls.root': Retirement('calls ?root= (--root)',
                                   '--callees FUNC --depth N, the same walk', standalone=True),
    # Decision (a): an alias that answered identically.
    'param:calls.target': Retirement('calls ?target= (--target)', '--callers FUNC, the same answer'),
    'param:calls.rank': Retirement('calls ?rank=callers (--rank callers)', '--sort=-callers'),
    'param:calls.top': Retirement('calls ?top=N (--top N)', '--limit N; 0 is uncapped'),
    'param:calls.type': Retirement('calls ?type=KIND (--type KIND)',
                                   '--callers NAME for one function (uncalled was removed; D8)',
                                   stage='error', removed=True),
    # detail was a boolean (BACK-2774 ruling S1): its two-level spelling is the one scale's full and normal. The
    # valueless --detail and ?detail stand for true (a bare flag carries its const, a bare key binds true).
    'value:calls.detail=true': Retirement('calls valueless --detail (?detail, --detail true)', '--detail full, the same answer'),
    'value:calls.detail=false': Retirement('calls --detail false (?detail=false)', '--detail normal, the same answer'),
    # Imports vocabulary (BACK-2620): aliases that answered identically.
    'param:imports.rank': Retirement('imports ?rank=fan-in (--rank fan-in)', '--sort=-fan-in'),
    'param:imports.top': Retirement('imports ?top=N (--top N)', '--limit N; 0 is uncapped'),
    'param:imports.verbose': Retirement('imports ?verbose (--verbose)',
                                        '--detail full; JSON keeps "verbose": true'),
    'param:imports.max_files': Retirement('imports ?max_files=N (--max-files N)',
                                          '--scan-limit N, the same input budget'),
    # verbose where it adds detail (BACK-2654 rule 4) or only lifts caps (note #17): translated, the same answer.
    'param:git.verbose': Retirement('git ?verbose (--verbose)', '--detail full'),
    # Git vocabulary (BACK-2616, D20): type is view's older word (its aggregate limit binds as --scan-limit, so the
    # answer is the same); no_merges and raw are legacy values of the merges switch and the detail level; log and summary
    # are older values of view and detail.
    'param:git.type': Retirement('git ?type=VIEW', '--view VIEW, the same answer'),
    'param:git.no_merges': Retirement('git ?no_merges (--no-merges)', '--merges off'),
    'param:git.raw': Retirement('git ?raw=1', '--detail raw, the historical file text'),
    # Blame's ignore was two controls in one scalar (BACK-2733): its value decides which it is, the same answer.
    'param:git.ignore': Retirement('git ?ignore=SHAS|off (--ignore)',
                                   '--ignore-commits SHAS; ignore=off is --auto-ignore off, the same answer'),
    'value:git.view=log': Retirement('git --view log (?type=log)', '--view history, the same answer'),
    'value:git.detail=summary': Retirement('git --detail summary', '--detail normal, the same answer'),
    'value:git.detail=true': Retirement('git --detail true (detail=True)', '--detail full, the same answer'),
    'value:git.detail=false': Retirement('git --detail false (detail=False)', '--detail normal, the same answer'),
    'param:pack.verbose': Retirement('pack ?verbose (--verbose)',
                                     '--detail full; JSON keeps "verbose": true'),
    'param:pack.since': Retirement('pack ?since=REF (--since REF)', '--against REF'),
    'param:overview.verbose': Retirement('overview ?verbose (--verbose)', '--all, the same uncapped map'),
    # Overview's map sections are its rows, capped by limit (Scott 2026-11-20, BACK-2622 B): top=0 showed no graph rows,
    # which no limit value spells, so top stayed a setting of its own; imports is a switch.
    'param:overview.top': Retirement('overview ?top=N (--top N)', '--limit N, which caps each map section; 0 is uncapped',
                                     standalone=True),
    'param:overview.no_imports': Retirement('overview ?no_imports (--no-imports)', '--imports off'),
    'param:patches.group': Retirement('patches ?group=MODE (--group MODE)', '--view MODE'),
    'param:patches.top': Retirement('the pressure report ?top=N (--top N)', '--limit N; 0 is uncapped'),
    # The pressure report's test roots are --test-paths: --tests is the shared include|exclude test policy on every noun
    # that declares it (one value domain per shared control, D21, BACK-2774).
    'param:patches.tests': Retirement('the pressure report ?tests=PATHS (--tests PATHS)', '--test-paths PATHS'),
    'param:patches.no_suppress': Retirement('patches --no-suppress', '--suppress off'),
    'param:patches.min_patches': Retirement('the pressure report ?min_patches=N (--min-patches N)',
                                            "--where 'patches>=N'"),
    'param:patches.min_categories': Retirement('the pressure report ?min_categories=N (--min-categories N)',
                                               "--where 'categories>=N'"),
    # JSON's first bare selectors are views (BACK-2615, D20): the same answer, one spelling.
    'param:json.schema': Retirement('json ?schema (first bare selector)', '--view schema'),
    'param:json.flatten': Retirement('json ?flatten (first bare selector)', '--view flatten'),
    'param:json.gron': Retirement('json ?gron (first bare selector)', '--view flatten'),
    'param:json.type': Retirement('json ?type (first bare selector)', '--view type'),
    'param:json.keys': Retirement('json ?keys (first bare selector)', '--view keys'),
    'param:json.length': Retirement('json ?length (first bare selector)', '--view length'),
    # data-only answers a bare lines array, not the envelope: a standalone legacy setting (BACK-2725).
    'param:json.data-only': Retirement('json ?data-only (with ?gron or ?flatten)',
                                       '--view flatten --detail raw, the same lines inside the JSON envelope',
                                       standalone=True),
    # SQLite's integrity check is a view (ruling Q4, BACK-2626): the same answer and exit, one spelling.
    'param:sqlite.check': Retirement('sqlite --check (?check)', '--view health'),
    # xlsx's different words (BACK-2626): the cell rectangle is --cells, the search is --match (one term answers
    # exactly as ?search did; repeated terms AND per row).
    'param:xlsx.range': Retirement('xlsx ?range=RANGE', '--cells RANGE'),
    'param:xlsx.search': Retirement('xlsx ?search=TEXT', '--match TEXT'),
    # env's show_secrets returned sensitive values unredacted through api.query; it was removed outright, with no
    # deprecation period (Scott 2026-11-22, BACK-2752), so its row starts at the error stage.
    'param:env.show_secrets': Retirement('env:// show_secrets', 'reveal env NAME, which shows a sensitive value as *** '
                                         '(secret values are redacted on every output; no control discloses them)',
                                         stage='error', removed=True),
    'param:contracts.impls': Retirement('contracts ?impls=N (--impls N)', '--implementations-limit N'),
    'param:contracts.no_implementations': Retirement('contracts --no-implementations', '--implementations off'),
    # Surface's D20 words (BACK-2623): the category is a kind, the test filter is tests, the rollup is a view and its
    # depth dir-depth. top cut the text only where limit cuts the answer, so it stayed a cap of its own.
    'param:surface.type': Retirement('surface ?type=KIND (--type KIND)', '--kind KIND'),
    'param:surface.source_only': Retirement('surface ?source_only (--source-only)', '--tests exclude'),
    'param:surface.by': Retirement('surface ?by=dir (--by dir)', '--view dir'),
    'param:surface.depth': Retirement('surface ?depth=N (--depth N)', '--dir-depth N'),
    'param:surface.top': Retirement('surface ?top=N (--top N)',
                                    '--limit N, which caps each category in JSON and text; 0 is uncapped',
                                    standalone=True),
    # Metrics' vocabulary (BACK-2621, Scott 2026-11-15): the hotspot ranking is a view whose rows limit caps,
    # filters are where (the complexity pair is the file average, avg_complexity), switches take on|off.
    # The row names the parameter, not one value: ?hotspots=false is noted too (it answers as if omitted).
    'param:metrics.hotspots': Retirement('metrics ?hotspots (--hotspots)',
                                         '--view hotspots: the ranked files are the rows; '
                                         'hotspots false is the default, so omit it', standalone=True),
    'param:metrics.top': Retirement('metrics ?top=N (--top N)', '--limit N in --view hotspots; 0 is uncapped', standalone=True),
    'param:metrics.min_lines': Retirement('metrics ?min_lines=N (--min-lines N)', "--where 'lines>=N'"),
    'param:metrics.max_lines': Retirement('metrics ?max_lines=N (--max-lines N)', "--where 'lines<=N'"),
    'param:metrics.min_functions': Retirement('metrics ?min_functions=N (--min-functions N)',
                                              "--where 'functions>=N'"),
    'param:metrics.min_complexity': Retirement('metrics ?min_complexity=N (--min-complexity N)',
                                               "--where 'avg_complexity>=N', the file average"),
    'param:metrics.max_complexity': Retirement('metrics ?max_complexity=N (--max-complexity N)',
                                               "--where 'avg_complexity<=N', the file average"),
    'param:metrics.no_churn': Retirement('metrics --no-churn', '--churn off'),
    'param:metrics.no_merges': Retirement('metrics ?no_merges (--no-merges)', '--merges off'),
    'param:metrics.summary_only': Retirement('metrics ?summary_only (--summary-only)', '--detail summary'),
    # calls?modules folded into imports (BACK-1054 slice S5, Q4/Q8): the module graph is imports' edges, in the
    # old shape without call_count.
    'param:calls.modules': Retirement('calls ?modules (--modules)',
                                      'reveal imports <path> --importers --scope path, the same import edges as '
                                      'each module\'s importers', standalone=True),
    'param:calls.external': Retirement('calls ?external (--external)',
                                       'reveal imports <path> --importers (--scope root, the default), importers '
                                       'from the whole project root', standalone=True),
    # D8 (BACK-2195, BACK-2200): ?uncalled was removed; ?callers=NAME answers "is this used?"
    # and the language's own tool answers the rest.
    'param:calls.uncalled': Retirement('calls ?uncalled (--uncalled)',
                                       '--callers NAME for one function, or the language\'s own '
                                       'dead-code tool (vulture, knip, staticcheck/deadcode, rustc dead_code, '
                                       'Roslyn IDE0051, Periphery, Psalm)',
                                       stage='error', removed=True, standalone=True),
    # Decision (e): ast's call filters are retired, not kept as element filters; calls= matched call
    # text in every scanned file instead of the callers index, so the two could disagree.
    # Claude vocabulary kept its legacy readers/codecs (BACK-2617).
    # summary, search and contains answer differently from their replacements on most resources (BACK-2654 note #12):
    # standalone legacy words; each refusal names the replacement for what the word did.
    'param:claude.summary': Retirement('claude ?summary',
        'claude://session/NAME --detail summary on the session overview; on a session sub-resource '
        'summary answered the overview analytics, and --detail summary there exits 2', standalone=True),
    'param:claude.search': Retirement('claude ?search',
        'claude://session/NAME --match TEXT on the session overview for the session-wide search, or --match TEXT '
        'on sessions, history and search; on a session sub-resource --match filters that view or exits 2', standalone=True),
    'param:claude.contains': Retirement('claude ?contains',
        '--match TEXT on /messages for narrative text, or with --tools/--errors for tool-result text; '
        'where --match is unsupported the request exits 2', standalone=True),
    'param:claude.filter': Retirement('claude ?filter',
        'sessions --where session~=TEXT, a case-insensitive session-name substring'),
    'param:claude.tail': Retirement('claude ?tail',
        '--view messages --sort=-message_index --limit N selects latest-first; the legacy slice stays chronological, zero is empty and negative counts retain all turns; canonical limit=0 is uncapped', standalone=True),
    # last is tail's other spelling (last == tail=1, last=N == tail=N): a legacy entry on tail, not a parameter.
    'param:claude.last': Retirement('claude ?last',
        '--view messages --sort=-message_index --limit N selects latest-first; the legacy slice stays chronological, bare last or zero selects one; canonical limit=0 is uncapped'),
    # full and raw answer differently from detail=full/raw (BACK-2654 note #9): legacy settings of their own.
    'param:claude.full': Retirement('claude ?full',
        '--detail full on a supported expanding view; unsupported views reject', standalone=True),
    'param:claude.raw': Retirement('claude ?raw',
        '--view messages or --view prompts with --detail raw; canonical raw also expands the text display', standalone=True),
    # Codex vocabulary (BACK-2618, rulings Q1-Q4): filter, full and last/tokens/goal answer exactly as their
    # replacements; search answers as --match except that its JSON query stays a string (match echoes a list of terms),
    # so it is a standalone legacy operation. They are URI words only: the codex subcommand has no flag for
    # them, so ?search= (no canonical form) says only its own refusal.
    'param:codex.filter': Retirement('codex ?filter=TEXT',
                                     "--where 'session~=TEXT', the same title or first-message substring"),
    'param:codex.search': Retirement('codex ?search=TEXT',
                                     '--match TEXT, the same content search, whose JSON query is a list of terms; '
                                     'repeated terms AND per session', standalone=True),
    'param:codex.full': Retirement('codex ?full', '--detail full'),
    'param:codex.last': Retirement('codex ?last', '--view last'),
    'param:codex.tokens': Retirement('codex ?tokens', '--view tokens'),
    'param:codex.goal': Retirement('codex ?goal', '--view goal'),
    'param:ast.calls': Retirement('ast://?calls=', "reveal calls <path> --callers NAME, or --grep 'PATTERN' for a pattern", standalone=True),
    # Different words for one control are retired legacy spellings (COMMAND_MODEL "Different words", BACK-2654);
    # Git type is D18-deferred. AST show is --view (D20, BACK-2613).
    'param:ast.type': Retirement('ast ?type=KIND (--type KIND, or the where field type)',
                                 "--kind KIND, or the where field kind (--where 'kind!=KIND'), the same element kind"),
    'param:ast.show': Retirement('ast ?show=VIEW (--show VIEW)', '--view VIEW, the same answer (dict-heatmap or '
                                                                 'dict-schemas; the calls view retired to reveal calls)'),
    # A bare shared control name is never a field (BACK-2654 rule 8): AST's bare depth is its where term, and depth is
    # nesting_depth's retired field word (BACK-2613 Q10).
    'param:ast.depth': Retirement('ast ?depth OP N (bare, or the where field depth)', "--where 'nesting_depth OP N', "
                                                                                     'the same nesting-depth filter'),
    'param:markdown.body-contains': Retirement('markdown ?body-contains=TEXT (--body-contains TEXT)',
                                               '--match TEXT, the same body match; repeats AND'),
    'param:markdown.fields': Retirement('markdown ?fields=A,B', '--columns A,B, the same frontmatter columns'),
    'param:markdown.link-graph': Retirement('markdown ?link-graph (--link-graph)', '--view links, the same link graph'),
    'param:markdown.lint': Retirement('markdown ?lint (--lint)', '--view lint, the same front-matter queue'),
    # aggregate=F is two controls, --field F and --view aggregate (LegacySpelling.sets, ruling Q2-A).
    'param:markdown.aggregate': Retirement('markdown ?aggregate=FIELD (--aggregate FIELD)',
                                           '--view aggregate --field FIELD, the same frequency table'),
    'param:ast.callee_of': Retirement('ast://?callee_of=', 'reveal calls <path> --callees NAME', standalone=True),
    # The within-file call graph view retired to the calls noun: a retired value of view, with
    # no canonical form (standalone; the request says no request note).
    'value:ast.show=calls': Retirement('ast ?show=calls (--show calls)',
                                       "reveal calls <path> --callers NAME or --callees NAME, or --grep 'PATTERN'",
                                       standalone=True),
    'value:ast.view=calls': Retirement('ast ?view=calls (--view calls)',
                                       "reveal calls <path> --callers NAME or --callees NAME, or --grep 'PATTERN'",
                                       standalone=True),
    # stats became metrics and absorbed classify (D2, BACK-2069): both old schemes are refused.
    # File hotspots are metrics' --view hotspots ranking.
    'scheme:stats': Retirement('stats://', 'reveal metrics <path> (the same figures; exits 3 on a partial scan)',
                               stage='error', removed=True),
    # hotspots retired into two commands (BACK-2149, Scott 2026-11-06): files and the --fail-on findings gate are
    # metrics' hotspots ranking, functions are ast's complexity sort. Both spellings are refused
    # (BACK-2770 moved the due-diligence script off hotspots://). has_test_hint is retired
    # with no replacement field (the D8 pattern of ?uncalled).
    'subcommand:hotspots': Retirement('reveal hotspots',
                                      "reveal metrics <path> --view hotspots [--fail-on findings] (files) and "
                                      "reveal ast <path> --where 'complexity>=10' --sort=-complexity --limit 10 "
                                      '(functions); has_test_hint, an unmeasured test-name heuristic, has no '
                                      'replacement field (use a coverage tool)',
                                      stage='error', removed=True),
    'scheme:hotspots': Retirement('hotspots://', 'reveal metrics <path> --view hotspots (files) and '
                                  "reveal ast <path> --where 'complexity>=10' --sort=-complexity --limit 10 (functions); has_test_hint, "
                                  'an unmeasured test-name heuristic, has no replacement field (use a coverage tool)',
                                  stage='error', removed=True),
    # testability became patches ?view=pressure (D2, Q-P4-2, BACK-2160); its adapter was deleted at the cut (BACK-2939).
    'subcommand:testability': Retirement('reveal testability', 'reveal patches <path> --view pressure (the same answer)',
                                         stage='error', removed=True),
    'scheme:testability': Retirement('testability://', 'reveal patches <path> --view pressure (the same answer)',
                                     stage='error', removed=True),
    'scheme:classify': Retirement('classify://', 'reveal metrics <path> --view provenance (the same figures; exits 3 on a partial scan)',
                                  stage='error', removed=True),
    # depends folded into imports (BACK-1054 slice S6, Q8); its adapter was deleted at the cut (BACK-2939).
    'scheme:depends': Retirement('depends://', 'reveal imports <path> --importers (one file: --importers FILE; exits 3 on a partial scan)',
                                 stage='error', removed=True),
    # deps folded into imports (BACK-1054 slice S4, Q5/Q8); its adapter was deleted at the cut (BACK-2939).
    'subcommand:deps': Retirement('reveal deps', 'reveal imports <path> --external, --circular or --unused',
                                  stage='error', removed=True),
    'scheme:deps': Retirement('deps://', 'reveal imports <path> --external, --circular or --unused',
                              stage='error', removed=True),
    # api.element's kind keyword (BACK-2325, ruling S2) was deleted at the cut (BACK-2939): api.element refuses it with
    # this row's text, as api.query refuses a removed control.
    'python:element.element_type': Retirement('api.element(PATH, NAME, element_type=KIND)',
                                              'api.element(PATH, NAME), which names the element as reveal PATH NAME '
                                              'does (Class.method for a method)', stage='error', removed=True),
    # python:// was removed outright, not moved (D4, BACK-2225, Scott 2026-10-25): no reveal scheme answers its
    # questions, so the row names the interpreter's own tools and starts at the error stage.
    'scheme:python': Retirement('python://', 'python -m site (sys.path), python -m pip list or python -m pip show NAME '
                                '(packages); no reveal scheme replaces it', stage='error', removed=True),
}


def current_schemes(*, core_only: bool = False, requests: bool = False) -> list:
    """Registered schemes to teach a reader: every one the RETIREMENTS table does not retire.

    Retired schemes stay registered (a request to one exits 2 naming its replacement), so registry
    consumers that check adapters keep the full list; hints and listings use this one (BACK-2532).
    *requests*: only the schemes a ``NOUN://`` request is taken for, as a list of URIs to type needs: a noun that is a
    command alone (``reveal ast``) has a help topic and a schema under its name, and its URI exits 2 (BACK-3194).
    """
    from ..adapters.registry import OPS_SCHEMES, get_adapter_class, is_internal_scheme, list_supported_schemes
    return [scheme for scheme in list_supported_schemes()
            if f'scheme:{scheme}' not in RETIREMENTS
            and (not core_only or (scheme not in OPS_SCHEMES and not is_internal_scheme(scheme)))
            and not (requests and REQUEST_STAGE == 'error' and get_adapter_class(scheme).ANALYSIS_ONLY)]


class RetiredSpellingError(Exception):
    """A spelling at the ``error`` stage was used: the caller exits 2 with its text."""

    def __init__(self, key: str, entry: Retirement) -> None:
        super().__init__(entry.text)
        self.key = key
        self.entry = entry

    def naming(self, target: Optional[str], *, via_uri: bool = False) -> 'RetiredSpellingError':
        """This refusal with the user's *target* in place of ``<path>`` (``Retirement.with_target``, BACK-2971); *via_uri*:
        it refuses a URI request, so it says the URI key the user typed (``Retirement.spelled_old``)."""
        entry = self.entry.with_target(target)
        if via_uri and not entry.via_uri:
            entry = replace(entry, via_uri=True)
        return self if entry is self.entry else RetiredSpellingError(self.key, entry)


def effects_requested(args) -> bool:
    """Whether a parsed path request asks for the effects view by a D10 spelling (``--effects``, ``--view effects``)."""
    return bool(getattr(args, 'effects', False)) or getattr(args, 'view', None) == 'effects'


def refuse_effects_beside(args, spelling: str) -> None:
    """D10's effects target rule, kept as it was (BACK-2627 R5): the effects view answers one code file, so a special
    mode that preempts the file route (``--stdin``, ``--rules``, ...) beside it is an invalid request, exit 2. The other
    D10 rules (exclusive modes, depth, slices, other views) come from the element declarations."""
    from ..errors import NavRequestValidationError

    if effects_requested(args):
        raise NavRequestValidationError(f'--effects cannot combine with the {spelling} view.')


def retired_flag_key(option: str) -> Optional[str]:
    """The ``flag:`` RETIREMENTS key of a typed long option, or None. Exact: a long option is spelled in full, so an
    abbreviation never reaches here (BACK-2705)."""
    key = 'flag:' + option
    return key if key in RETIREMENTS else None


# dest -> the option string the user typed for it, for controls with several spellings (a switch's --NAME, its legacy
# flag and its short spelling): notes name a flag as typed (BACK-2654, the item F principle). One per invocation.
_TYPED: ContextVar[Optional[Dict[str, str]]] = ContextVar('reveal_typed_spellings', default=None)


def record_spelling(dest: str, option: str) -> None:
    """The parser saw *option* for *dest* in this invocation; the first spelling typed is the one notes name."""
    typed = _TYPED.get()
    if typed is not None:
        typed.setdefault(dest, option)


def _typed_options(token: str, actions: Dict[str, Any]) -> list:
    """The (option string, value attached) pairs *token* spells, as argparse resolves it: an exact option, ``--x=v``,
    or a cluster of short options (``-ic``; a value-taking short option ends it). A long option is spelled in full on
    every reveal parser (BACK-2705), so no prefix is resolved."""
    if not token.startswith('-') or token == '-':
        return []
    if token.startswith('--'):
        name, eq, _ = token.partition('=')
        return [(name, bool(eq))] if name in actions else []
    if token in actions:
        return [(token, False)]
    found, rest = [], token[1:]
    while rest and f'-{rest[0]}' in actions:
        option, rest = f'-{rest[0]}', rest[1:]
        takes_value = getattr(actions[option], 'nargs', None) != 0
        found.append((option, takes_value and bool(rest)))
        if takes_value:
            break
    return found


def record_typed_spellings(parser: ArgumentParser, argv: Sequence[str]) -> None:
    """After a parse: for each flag *parser* spells more than one way (a switch's --NAME, its legacy off flag and -q;
    --check/--lint; --top/--limit; -i/--ignore-case), record the spelling *argv* typed, so notes and errors name it
    (BACK-2654 item D3). The spellings come from the parser's own actions; a flag's value is never read as a flag."""
    actions = parser._option_string_actions
    count: Dict[str, int] = {}
    for action in parser._actions:
        count[action.dest] = count.get(action.dest, 0) + len(action.option_strings)
    expect_value = False
    for token in argv:
        if token == '--':
            break
        if expect_value:
            expect_value = False
            continue
        for option, attached in _typed_options(token, actions):
            action = actions[option]
            if count.get(action.dest, 0) > 1:
                record_spelling(action.dest, option)
            expect_value = action.nargs not in (0, '?', '*') and not attached


def note_path_read_flags(invocation: 'Invocation') -> None:
    """The retired flags of the main parser's path read that no route notes where it reads them (``--search``, which
    the parser reads as a name pattern), noted once: the CLI's path read and the Python API's (``api.analyze``) say
    the same note (D21, BACK-2325)."""
    if invocation.typed('--search'):
        retirement_note('flag:--search')


def typed_spelling(dest: str, default: str) -> str:
    """The option string the user typed for *dest*, else *default* (outside an invocation, or not typed)."""
    return (_TYPED.get() or {}).get(dest, default)


def typed_spellings() -> Dict[str, str]:
    """Every dest -> typed option string recorded in this invocation."""
    return dict(_TYPED.get() or {})


def _shared_name_retirement(key: str) -> Optional[Retirement]:
    """The one generated row family (BACK-2654 rule 8): ``param:NOUN.NAME`` for a bare key named like a shared control
    that an open-field noun does not declare, a retired spelling of the identical where term. Generated
    from the noun's declarations (``shared_name_is_legacy_field``), never typed per key."""
    from ..utils.query_parser import SHARED_CONTROL_NAMES
    scheme, _, name = key[len('param:'):].partition('.') if key.startswith('param:') else ('', '', '')
    if name not in SHARED_CONTROL_NAMES:
        return None
    from ..adapters.registry import get_adapter_class
    from ..utils.query_binding import shared_name_is_legacy_field
    declarations = getattr(get_adapter_class(scheme), 'PARAM_SPECS', None)
    if not isinstance(declarations, tuple) or not shared_name_is_legacy_field(declarations, name):
        return None
    return Retirement(f'{scheme} bare ?{name} (a shared control name)',
                      f"--where '{name} OP VALUE', the same field filter")


def retired_control_rows(declarations: tuple) -> Dict[str, 'Retirement']:
    """The controls of a noun's *declarations* that a note- or error-stage ``param:NOUN.NAME`` row retires, each with its
    row, under any registered noun that declares exactly these controls (a retired twin such as ``architecture`` shares
    ``overview``'s). Empty when no registered noun declares them (element views, a plugin)."""
    from ..adapters.registry import get_adapter_class, list_supported_schemes
    declared = {scheme: getattr(get_adapter_class(scheme), 'PARAM_SPECS', None) or ()
                for scheme in list_supported_schemes()}
    given = {id(spec) for spec in declarations}
    # exactly these controls first; else the nouns declaring every one of them (a caller that left flag-only ones out)
    schemes = ([scheme for scheme, specs in declared.items() if specs == declarations]
               or [scheme for scheme, specs in declared.items()
                   if declarations and given <= {id(spec) for spec in specs}])
    rows: Dict[str, 'Retirement'] = {}
    for spec in declarations:
        for scheme in schemes:
            row = RETIREMENTS.get(f'param:{scheme}.{spec.name}')
            if row is not None and row.stage in ('note', 'error'):
                rows.setdefault(spec.name, row)
    return rows


def retired_control_names(declarations: tuple) -> frozenset:
    """The names of ``retired_control_rows``. The unsupported-control refusal leaves them out of its supported list: each
    one is refused with its own text, which teaches its replacement (BACK-2855)."""
    return frozenset(retired_control_rows(declarations))


install_retired_controls(retired_control_names)
install_retired_rows(retired_control_rows)


def generated_retirements() -> Dict[str, Retirement]:
    """Every row of the generated family, by key, for the teaching-surface checks: RETIREMENTS does not hold them, so
    a scan of its keys alone never sees a doc that teaches ``markdown://docs?kind=guide``."""
    from ..adapters.registry import list_supported_schemes
    from ..utils.query_parser import SHARED_CONTROL_NAMES
    rows = {}
    for scheme in sorted(list_supported_schemes()):
        for name in SHARED_CONTROL_NAMES:
            row = _shared_name_retirement(f'param:{scheme}.{name}')
            if row is not None:
                rows[f'param:{scheme}.{name}'] = row
    return rows


def orphaned_retirements() -> list:
    """Sorted ``subcommand:``/``scheme:`` row keys whose ``removed`` mark disagrees with the code, for the guard test
    (BACK-2771): a row not marked removed whose CommandSpec or adapter is gone (the word would fall to the path read
    and its row would never be read), or a removed row whose CommandSpec or adapter still answers (dead code)."""
    from ..adapters.registry import list_supported_schemes
    live = {'subcommand': set(COMMANDS), 'scheme': set(list_supported_schemes())}
    orphans = []
    for key, entry in RETIREMENTS.items():
        kind, _, word = key.partition(':')
        if kind in live and (word in live[kind]) == entry.removed:
            orphans.append(key)
    return sorted(orphans)


def retirement_note(key: str) -> Optional[Retirement]:
    """The one hook: consulted where each kind of spelling is parsed. Returns the table row for
    *key*, or None when it is not retired (nothing printed). A ``note`` row joins the invocation's
    log: a JSON answer carries it as a ``meta.warnings`` entry, and otherwise its note is printed on
    stderr once, after the answer (when a host asked for stderr; ``utils.invocation_log``);
    ``phase7`` is only recorded; ``error`` raises RetiredSpellingError."""
    entry = RETIREMENTS.get(key) or _shared_name_retirement(key)
    if entry is None:
        return None
    if entry.stage == 'error':
        raise RetiredSpellingError(key, entry)
    log = current_log()
    if log is None:  # a library call outside any invocation: nobody to tell
        return entry
    if entry.stage == 'phase7':
        log.recorded[key] = entry
    else:
        # Said once, by the log: in a JSON answer's meta.warnings, else on stderr after the answer.
        log.noted.setdefault(key, entry)
    return entry


# The stage of the one request note (``request_note``): a URI request to an analysis-only scheme, or a URI with a query
# string, is a retired spelling of its canonical request (D20): refused since 1.0 (BACK-2718).
REQUEST_STAGE = 'error'
REQUEST_FORMS = ('cli', 'mcp', 'python')
_FORM: ContextVar[str] = ContextVar('reveal_request_form', default='cli')


def element_retirement(scheme: str) -> Optional[str]:
    """The ``target:SCHEME.element`` row of a scheme whose positional element is a retired spelling, or
    None: the one check every transport's unread-element refusal consults (the CLI's URI route and ``api.query``), so
    a bound noun with no such row refuses the element as before (BACK-2764)."""
    key = f'target:{scheme}.element'
    return key if retirement_note(key) is not None else None


def request_form() -> str:
    """The transport the running request came in on: ``cli`` (also a ``--stdin`` line), ``mcp`` or ``python``."""
    return _FORM.get()


_INTERNAL: ContextVar[bool] = ContextVar('reveal_internal_request', default=False)


@contextmanager
def internal_request() -> Iterator[None]:
    """Mark the request a router builds for a spelling the user did not type as its own (``reveal a.py --name X`` runs
    an ``ast://`` URI internally): it says no request note, since the user's actual spelling has its own note."""
    token = _INTERNAL.set(True)
    try:
        yield
    finally:
        _INTERNAL.reset(token)


def _article(scheme: str) -> str:
    """The indefinite article a scheme is spoken with: ``an`` before a vowel sound (``an ast://``, ``an imports://``,
    and ``an xlsx://``, whose x before a consonant is said "ex"), ``a`` before the others (``a markdown://``)."""
    vowel = scheme[:1] in tuple('aeiou') or (scheme[:1] == 'x' and scheme[1:2] not in tuple('aeiou'))
    return 'an' if vowel else 'a'


def request_note(scheme: str, replacement_for: Callable[[str], str], *, query_only: bool = False) -> Optional[Retirement]:
    """The one note of a retiring URI request: *replacement_for(form)* is the executable canonical request rendered from
    the bound request in the running transport's own form. Keyed ``request:<scheme>`` so it is said once per scheme per
    invocation; at the ``error`` stage it raises like any retired spelling (exit 2, the same text). A request a router
    built itself (``internal_request``) says nothing. *query_only*: the scheme names a resource and stays; only its
    query string retires, and the note says so (``a git:// query string``, BACK-2734)."""
    if _INTERNAL.get():
        return None
    from .routing.canonical import UnrenderableRequest
    try:
        replacement = replacement_for(request_form())
    except UnrenderableRequest:
        _say_covered_notes()  # no canonical form to recommend: each covered spelling says its own row
        return None
    entry = Retirement(f'{_article(scheme)} {scheme}:// {"query string" if query_only else "request"}', replacement,
                       REQUEST_STAGE)
    key = f'request:{scheme}'
    if entry.stage == 'error':
        raise RetiredSpellingError(key, entry)
    log = current_log()
    if log is not None:
        log.covered.clear()  # this note says them
        (log.recorded if entry.stage == 'phase7' else log.noted).setdefault(key, entry)
    return entry


def begin_uri_request() -> None:
    """A URI request starts: no covered spelling of an earlier request in the same invocation carries over."""
    log = current_log()
    if log is not None:
        log.covered.clear()


def note_uri_spelling(key: str) -> None:
    """A retired spelling a URI request spells: said now (``retirement_note``), or, a per-key row the request note covers,
    kept on the log until the request note renders. A request with a canonical form drops it (the one note says it); one
    with none (a control no flag spells) says it after all; a rejected request says neither."""
    if not request_note_covers(key):
        retirement_note(key)
        return
    log = current_log()
    if log is not None:
        log.covered.append(key)


def _say_covered_notes() -> None:
    log = current_log()
    if log is None:
        return
    covered, log.covered = log.covered, []
    for key in covered:
        retirement_note(key)


def request_noted(scheme: str) -> bool:
    """Whether a URI request of *scheme* says the one request note: a declared noun (its URI runs the declared route that
    binds the request) that is not a retired twin (architecture, stats, trace...: its own ``scheme:`` row is its note)."""
    spec = COMMANDS.get(scheme)
    return spec is not None and bool(spec.declared_adapter) and f'scheme:{scheme}' not in RETIREMENTS


def request_note_covers(key: str) -> bool:
    """Whether a per-key note is the spelling of a request that ``request_note`` replaces: a ``param:``/``value:`` row at
    the note stage, of a scheme that says the request note, naming a replacement for this noun's own control. A
    standalone row (a legacy operation with no identical canonical form) and every error-stage row keep their own
    note."""
    if not key.startswith(('param:', 'value:')):
        return False
    if not request_noted(key.partition(':')[2].partition('.')[0]):
        return False
    entry = RETIREMENTS.get(key) or _shared_name_retirement(key)
    return entry is not None and entry.stage == 'note' and not entry.standalone and not entry.removed


def noted_retirements() -> Dict[str, Retirement]:
    """The ``note``-stage spellings this invocation used, by key."""
    log = current_log()
    return dict(log.noted) if log is not None else {}


def retirement_warnings() -> list:
    """meta.warnings entries for the noted retirements, for a JSON document (which then carries the
    note: it is not printed on stderr beside a JSON answer): code ``retired_spelling``. ``field`` is
    the key, so two retired spellings are two entries under note_warning's (type, code, field) dedupe."""
    return [{'type': 'retired_spelling', 'code': 'retired_spelling', 'message': entry.text, 'field': key, 'old': entry.old,
             'replacement': entry.replacement, 'stage': entry.stage}
            for key, entry in noted_for_json().items()]


_QUERY_OPERATOR = re.compile(r'!=|~=|>=|<=|=|>|<')


def _row_spelling(scheme: str, name: str) -> str:
    """*name* as the RETIREMENTS rows spell it: a key's hyphen and underscore spellings are one key (COMMAND_MODEL
    'Key spelling'), so ``?source-only`` meets the ``param:surface.source_only`` row and gets its teaching (BACK-2743)."""
    if f'param:{scheme}.{name}' in RETIREMENTS:
        return name
    for other in (name.replace('-', '_'), name.replace('_', '-')):
        if f'param:{scheme}.{other}' in RETIREMENTS:
            return other
    return name


def uri_retirement_keys(uri: str) -> list:
    """The table keys a URI spells: its scheme, each query parameter, each parameter value."""
    from urllib.parse import unquote_plus
    scheme, sep, rest = uri.partition('://')
    if not sep:
        return []
    scheme = scheme.lower()
    keys = [f'scheme:{scheme}']
    for pair in rest.partition('?')[2].partition('#')[0].split('&'):
        if not pair:
            continue
        # The parameter is the text before its operator: ``calls~=x`` and ``calls!=x`` spell
        # ``calls`` as ``calls=x`` does; only ``=`` names a value.
        match = _QUERY_OPERATOR.search(pair)
        name, op, value = (pair[:match.start()], match.group(0), pair[match.end():]) if match else (pair, '', '')
        name = _row_spelling(scheme, unquote_plus(name))
        keys.append(f'param:{scheme}.{name}')
        if op == '=':
            keys.append(f'value:{scheme}.{name}={unquote_plus(value)}')
    return keys


def exit_codes_text(command: str, gates: Sequence[str] = ('none', 'findings')) -> str:
    """The exit-code lines `reveal <command> --help` prints, from EXIT_CODES. *gates* are the
    --fail-on values the command supports: without 'findings' it never exits 1."""
    wording = {**EXIT_CODES, **EXIT_CODE_WORDING.get(command, {})}
    codes = [c for c in wording if c != 1 or 'findings' in gates]
    lines = ['Exit codes:'] + [f'  {c}  {wording[c]}' for c in codes]
    if command in FINDINGS_BY_DEFAULT:
        lines.append('--fail-on none reports findings without exit 1; lost analysis still exits 3.')
    return '\n'.join(lines)


def subcommand_help_guides() -> Dict[str, str]:
    """help:// topic -> reveal/docs guide for each subcommand that declares its own guide."""
    return {name: spec.help_guide for name, spec in COMMANDS.items() if spec.help_guide}


def render_subcommand_lines() -> str:
    """The `--help-all` subcommand rows, generated from COMMANDS."""
    return '\n'.join(f'  {COMMANDS[n].usage:<26}  {COMMANDS[n].summary}' for n in EPILOG_ORDER
                     if f'subcommand:{n}' not in RETIREMENTS)


# A descending sort field: one dash, then a name that may hold hyphens (imports' fan-in, BACK-2849). Never two
# leading dashes, so a real long option after a valueless --sort is left for argparse to report.
_DESC_SORT = re.compile(r'^-[a-zA-Z_][a-zA-Z0-9_-]*$')


def _normalize(tokens: Sequence[str]) -> Tuple[Tuple[str, ...], bool]:
    """(tokens with --perf removed and ``--sort -field`` joined, whether --perf was given).

    ``--perf`` is handled at the process boundary, since it has to time the whole run. So it
    is taken out here, and a command whose parser doesn't declare it still accepts it.
    argparse rejects ``--sort -modified`` because ``-modified`` looks like a flag, but it
    accepts ``--sort=-modified``, so the space form is joined. Tokens after ``--`` are
    positional and are left alone.
    """
    out: list = []
    perf = False
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok == '--':
            out.extend(tokens[i:])
            break
        if tok == '--perf':
            perf = True
        elif tok == '--sort' and i + 1 < len(tokens) and _DESC_SORT.match(tokens[i + 1]):
            out.append(f'--sort={tokens[i + 1]}')
            i += 1
        else:
            out.append(tok)
        i += 1
    return tuple(out), perf


def _global_option_arity() -> Dict[str, int]:
    """Option string -> number of values, for the options every command accepts."""
    from .parser import _build_global_options_parser

    arity = {}
    for action in _build_global_options_parser()._actions:
        takes = 0 if action.nargs == 0 else 1
        for opt in action.option_strings:
            arity[opt] = takes
    return arity


def is_command_word(word: str) -> bool:
    """Whether *word* in command position is a reveal command: a COMMANDS key, or a command removed in 1.0, whose
    ``subcommand:`` row is marked removed (BACK-2771). A removed word stays a command, so it is refused with its row's
    text (``_prepare`` reads the row before any parser) instead of falling to the path read or a silent ``--stdin``
    skip; ``./WORD`` is the path, as for a live command (BACK-1112). The one predicate for the router, the ``--stdin``
    line classifier and the Python API's noun lookup."""
    if word in COMMANDS:
        return True
    entry = RETIREMENTS.get(f'subcommand:{word}')
    return entry is not None and entry.removed


def refused_noun_row(word: str) -> Optional[str]:
    """The key of *word*'s ``scheme:`` or ``subcommand:`` row when that row is at the error stage (the scheme's first), or
    None. Every address of such a noun, ``help://NOUN`` and ``help://schemas/NOUN`` included, is refused with that row's
    text through ``retirement_note``, whether or not a page of that name is left: a deleted noun (BACK-2771, ruling 3)
    and a retired one whose pages would teach spellings that no longer run (BACK-2937)."""
    for key in (f'scheme:{word}', f'subcommand:{word}'):
        entry = RETIREMENTS.get(key)
        if entry is not None and entry.stage == 'error':
            return key
    return None


def _find_command(tokens: Tuple[str, ...]) -> Optional[int]:
    """Index of the subcommand name, or None for the path/URI form.

    The name is the first positional token. Only global options (the ones every
    subcommand also accepts) may come before it. After any other option, or after ``--``,
    the invocation is the path form, as it always was.
    """
    if not tokens:
        return None
    if not tokens[0].startswith('-'):
        return 0 if is_command_word(tokens[0]) else None
    arity = _global_option_arity()
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if not tok.startswith('-') or tok == '-':
            return i if is_command_word(tok) else None
        opt, has_value = tok.split('=', 1)[0], '=' in tok
        if opt not in arity:
            return None
        i += 1 + (arity[opt] if not has_value else 0)
    return None


@dataclass(frozen=True)
class Invocation:
    """One command line, parsed once."""

    argv: Tuple[str, ...]                  # after the program name, normalized
    program: str = 'reveal'
    perf: bool = False
    command_index: Optional[int] = field(default=None, compare=False)

    @classmethod
    def parse(cls, argv: Sequence[str]) -> 'Invocation':
        """Build from a full argv (``argv[0]`` is the program)."""
        program = argv[0] if argv else 'reveal'
        tokens, perf = _normalize(list(argv[1:]))
        return cls(tokens, program, perf, _find_command(tokens))

    @property
    def command(self) -> Optional[str]:
        """The subcommand name, or None for the path/URI form."""
        return None if self.command_index is None else self.argv[self.command_index]

    @property
    def command_argv(self) -> list:
        """What the command's parser parses: every token except the subcommand name."""
        if self.command_index is None:
            return list(self.argv)
        return list(self.argv[:self.command_index] + self.argv[self.command_index + 1:])

    @property
    def bare(self) -> bool:
        """``reveal`` with nothing after it (``--perf`` aside)."""
        return not self.argv

    def typed(self, option: str) -> bool:
        """Whether ``option`` was typed on the command line (``--x`` or ``--x=value``)."""
        for tok in self.argv:
            if tok == '--':
                return False
            if tok == option or tok.startswith(option + '='):
                return True
        return False

    @property
    def display(self) -> str:
        """The command line as one string, for a provenance manifest."""
        return ' '.join((self.program,) + self.argv)


_CURRENT: ContextVar[Optional[Invocation]] = ContextVar('reveal_invocation', default=None)


def current_invocation() -> Optional[Invocation]:
    """The invocation being run, or None outside one (a library call, a unit test)."""
    return _CURRENT.get()


@contextmanager
def invocation_scope(invocation: Invocation, *, retirements_to_stderr: bool = True,
                     form: str = 'cli') -> Iterator[Invocation]:
    """Publish ``invocation`` for the code it runs, and restore the previous one on exit. It
    also opens the invocation's log (``utils.invocation_log``); the MCP server passes
    ``retirements_to_stderr=False`` and returns the fact in the tool result; *form* names the transport a request note
    renders its replacement for (``cli``, ``mcp`` or ``python``)."""
    if form not in REQUEST_FORMS:
        raise ValueError(f'form is one of {REQUEST_FORMS}, not {form!r}')
    token = _CURRENT.set(invocation)
    typed_token = _TYPED.set({})
    form_token = _FORM.set(form)
    try:
        with log_scope(retirements_to_stderr):
            yield invocation
    finally:
        _FORM.reset(form_token)
        _TYPED.reset(typed_token)
        _CURRENT.reset(token)
