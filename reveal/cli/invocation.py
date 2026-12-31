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
from argparse import ArgumentParser, Namespace
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Dict, Iterator, NamedTuple, Optional, Sequence, Tuple

from ..utils.invocation_log import current_log, log_scope, noted_for_json
from ..utils.query_binding import install_retired_controls
from ..utils.query_parser import install_retired_rows
from .retirements import (  # noqa: F401 -- the table's names are read from here
    _ALL_REPLACEMENTS, DISCOVERY_FLAGS, LEGACY_CLI_MODIFIERS, RETIREMENT_KEY, RETIREMENTS, STAGES, SWITCHES, Retirement, Switch,
)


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


def current_schemes(*, core_only: bool = False, requests: bool = False) -> list:
    """Registered schemes to teach a reader: every one the RETIREMENTS table does not retire (those stay registered, and a
    request to one exits 2 naming its replacement; BACK-2532). *requests*: only those whose ``NOUN://`` answers, for a
    list of URIs to type: a command-only noun's exits 2 (BACK-3194)."""
    from ..adapters.registry import OPS_SCHEMES, get_adapter_class, is_internal_scheme, list_supported_schemes
    return [scheme for scheme in list_supported_schemes()
            if f'scheme:{scheme}' not in RETIREMENTS
            and (not core_only or (scheme not in OPS_SCHEMES and not is_internal_scheme(scheme)))
            and not (requests and REQUEST_STAGE == 'error' and getattr(get_adapter_class(scheme), 'ANALYSIS_ONLY', False))]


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
