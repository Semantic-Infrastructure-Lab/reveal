"""Every retired spelling and what replaces it: the one ``RETIREMENTS`` table and the declarations its rows are generated
from. Data only: ``cli/invocation.py`` reads it (``retirement_note`` is the one reader that notes or refuses a spelling) and
gives every name here to its own importers."""

from __future__ import annotations

import re
import shlex
from dataclasses import dataclass, field, replace
from typing import Dict, Optional, Tuple

# The retired spellings (surface program ground rule 7, release strategy D5): the one table every
# kind of retired name goes into, so a later phase adds a row instead of a print. A key is
# namespaced by the kind of spelling, so a subcommand, a scheme and a parameter of the same name
# cannot collide, and ``depends://?root=`` stays apart from ``calls://?root=``:
#   subcommand:<name>            reveal trace ...
#   scheme:<name>                trace://...
#   param:<scheme>.<param>       calls://...?root=, or a field of the noun's rows that --where refuses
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
    r'|param:[a-z][a-z0-9+-]*\.[^=\s]+'  # the name may be a field with a dotted path (metrics.quality.check_issues)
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
    # Fields of the row, renamed: a term on one is refused with its row, a sort on one in the same words (BACK-3543).
    'param:metrics.quality.check_issues': Retirement('metrics field quality.check_issues',
                                                     "--where 'quality.local_check_issues OP N', the same count"),
    'param:metrics.quality.long_functions': Retirement('metrics field quality.long_functions',
                                                       "--where 'quality.long_functions_count OP N', the same count"),
    'param:metrics.quality.deep_nesting': Retirement('metrics field quality.deep_nesting',
                                                     "--where 'quality.deep_nesting_count OP N', the same count"),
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
    **{f'param:claude.{word}': Retirement(f'claude ?{word} (--{word})', f'--view {word}, the same answer') for word in ('tokens', 'timeline', 'digest')},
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
