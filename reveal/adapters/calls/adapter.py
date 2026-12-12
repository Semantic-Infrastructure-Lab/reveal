"""calls:// adapter — cross-file call graph queries.

Supported URIs (one mode per request; ``reveal calls <path> --callers NAME`` is the same request):

    calls://src/?callers=validate_item           # who calls validate_item? (target= is its older name)
    calls://src/?callers=validate_item&depth=2  # callers-of-callers too
    calls://src/?callers=validate_item&format=dot  # graphviz dot output
    calls://src/?callees=validate_item&depth=2  # what it calls, level by level

The adapter builds a project-level callers index from the code under *path*,
then looks up the requested name.  Results are cached per-directory with
mtime-based invalidation.

Limitations (static analysis):
- Dynamic dispatch (callbacks, metaclasses) is not resolved.
- Method resolution order (MRO) is not considered.
- Builtins and stdlib calls appear in raw call lists but will rarely be
  targets anyone queries for.
"""

import os
from pathlib import Path
from dataclasses import replace
from typing import Any, Callable, Dict, List, Optional, Tuple
from reveal.reveal_types import CONTRACT_VERSION, ErrorEntry, RevealResult, WarningEntry

from ..base import ResourceAdapter, register_adapter, register_renderer
from .confidence import build_meta as _call_graph_meta
from .index import (find_callers, find_callees, find_uncalled, rank_by_callers, module_graph_from_importers,
                    walk_callees, callee_levels, callee_source, source_directory, CalleeWalk, _bare_callee_name,
                    _split_root)
from ..ast.analysis import collect_structures
from ...core.definition_names import name_matches
from .renderer import render_calls_structure
from ...utils.query_binding import bound_constructor_params, boolean_value, detail_level
from ...utils.query_parser import (WALK_DEPTH, CliBinding, LegacySpelling, ParamSpec, ParamValueError, ResourceSpec,
                                   depth_param, exclude_param, nonempty_scalar, nonnegative_display_limit,
                                   param_schema, peek_query_items, legacy_slices)
from ...config import RevealConfig
from ...utils.path_utils import TestLayout, to_posix, named_path_candidates, to_relative_display
from ...errors import RequestValidationError

TEST_CHOICES = ('include', 'exclude')
from ...utils.results import LOST_EVIDENCE, ResultBuilder, analysis_failure_text, note_truncation


def _name_value(name: str):
    """A function-name parameter: any nonempty string, never coerced (``target=123`` is a name)."""
    def convert(value: Any) -> str:
        if value is True:  # a bare `?callees` used to crash deep in the index (BACK-1488)
            raise ParamValueError(f"'{name}' needs a function name: {name}=<name>")
        return nonempty_scalar(value)
    return convert


def _calls_top(value: Any) -> int:
    if isinstance(value, bool):
        raise ValueError('limit requires a whole number, not a boolean')
    try:
        return nonnegative_display_limit(value, 'limit')
    except ValueError as exc:  # its message names limit and the rule (BACK-1839)
        raise ParamValueError(str(exc)) from None


def _calls_rank(value: Any) -> Any:
    """Legacy ``rank=callers`` is ``sort=-callers``."""
    if value != 'callers':
        raise ParamValueError('rank requires callers; use sort=-callers (--sort=-callers)')
    return '-callers'


def _calls_sort(value: Any) -> str:
    if value != '-callers':
        raise ParamValueError('sort supports -callers only; use --sort=-callers (legacy rank=callers)')
    return '-callers'


# The answer each mode selects (_MODE_TYPES); a control declares the ones that read it (COMMAND_MODEL "Applicability",
# BACK-2656). The callers answer is also what a request with no mode is typed as (it answers the missing-mode error).
_Q, _C, _R = 'calls_query', 'calls_callees', 'calls_callees_recursive'
_K, _U, _M = 'calls_ranking', 'calls_uncalled', 'calls_module_graph'


def _name_spec(name: str, description: str, example: str) -> ParamSpec:
    return ParamSpec(name, 'string', description, None, _name_value(name), examples=(example,),
                     role='operation', uri_codec='percent', names='symbol',
                     cli=CliBinding((f'--{name}',), metavar='NAME'))


def _flag_spec(name: str, description: str, role: str = 'analysis', dest: Optional[str] = None,
               answers: Tuple[str, ...] = ()) -> ParamSpec:
    return ParamSpec(name, 'boolean', description, False, boolean_value, examples=(f'--{name}',),
                     role=role, cli=CliBinding((f'--{name}',), dest=dest, action='store_true'), answers=answers)


_CALLERS = _name_spec('callers', 'Function name to find callers of (reverse lookup): a bare NAME, since the '
                      'callers index has no file filter (FILE:NAME exits 2); reveal calls <path>:<name> is shorthand '
                      'when no mode is given', '--callers validate_item')
# target is callers' older word: the same mode and answer (the parity probe proves it), noted (BACK-2654).
_CALLERS = replace(_CALLERS, legacy=(LegacySpelling('target', flag='--target'),))
_CALLEES = _name_spec('callees', 'Function name, or FILE:NAME for one file\'s definitions, to find callees of: '
                      'at depth 1 what every definition calls (matches); at depth 2-5 a level-by-level walk '
                      '(levels, definitions), each definition expanded once at its shallowest level, every call '
                      'site an edge; builtins hidden', '--callees validate_item')
_ROOT = _name_spec('root', 'Retired (use callees=NAME&depth=N, the same walk; prints a replaced-by note): '
                   'function name (or FILE:NAME) for a level-by-level callee walk: each definition is '
                   'expanded once, at the shallowest level it is reached, and every '
                   'call site of an expanded definition is an edge (call_expr), one to a definition already '
                   'reached with expanded: false. Totals count edges: total_edges = total_resolved (ambiguous '
                   'included, also counted in total_ambiguous) + total_unresolved', '--root main')
_DEPTH = depth_param('levels to walk: callers (default 1), callees (default 1; beyond 1 is not measured, W-CALLS-9), '
                     'the retired root (default 2); other modes refuse it', examples=('--depth 2',),
                     answers=(_Q, _C, _R))
_RANK = ParamSpec('sort', 'string', 'Select caller ranking, most-called first: -callers (legacy --rank callers)', None,
                  _calls_sort, examples=('--sort=-callers',), choices=('-callers',), role='operation',
                  legacy=(LegacySpelling('rank', codec=_calls_rank, flag='--rank'),),
                  cli=CliBinding(('--sort',), metavar='-callers'))
_TOP = ParamSpec('limit', 'integer', 'Max entries for rank (default 10) or uncalled (default all); 0 = all; '
                 'other modes refuse it', None, _calls_top, examples=('--limit 20',), minimum=0,
                 zero_policy='all', role='analysis', legacy=(LegacySpelling('top', codec=_calls_top, flag='--top'),),
                 cli=CliBinding(('--limit',), dest='top', metavar='N'), answers=(_K, _U))
_UNCALLED = _flag_spec('uncalled', 'List every function/method with no callers (retired, D8: ?callers=NAME for one '
                       'function, the language\'s own dead-code tool for the rest; prints no confidence)',
                       role='operation')
_TYPE = ParamSpec('kind', 'string', 'For uncalled: function selects module-level functions; '
                 'legacy method keeps the unfiltered function-and-method population', None,
                  nonempty_scalar, examples=('--kind function',), choices=('function', 'method'), role='analysis',
                  legacy=(LegacySpelling('type', flag='--type'),), cli=CliBinding(('--kind',), dest='type', metavar='KIND'),
                  answers=(_U,))
_MODULES = _flag_spec('modules', 'Module-level dependency graph: one edge per import that resolves under the path '
                      '(retired: the same edges as reveal imports <path> --importers --scope path)', role='operation')
_EXTERNAL = _flag_spec('external', 'With modules: also count importers from the rest of the project root '
                       '(imports scope=root; retired with modules)', answers=(_M,))
_BUILTINS = _flag_spec('builtins', 'Include language builtins (len, str, ValueError, ...) in callees (every '
                       'depth), root and rank output; in rank, also names the scan does not define '
                       '(library methods such as dict.get) (default: false)', answers=(_C, _R, _K))
# detail is a level of the one scale (COMMAND_MODEL "How much of it"; BACK-2774 ruling S1). Its older two-level spelling
# answers until the cut: the valueless --detail/?detail and the keyword detail=True through the shared codec, true/false
# as value entries; each is noted under value:calls.detail=true|false (a bare flag carries its const, true).
_DETAIL = ParamSpec('detail', 'string', 'Callees only: normal (default) or full; full adds params/effects to every '
                    'definition the walk reaches (not measured, W-CALLS-9)',
                    'normal', detail_level, examples=('--detail full',), choices=('normal', 'full'), role='analysis',
                    legacy=(LegacySpelling('detail', value='true', codec=lambda _: 'full'),
                            LegacySpelling('detail', value='false', codec=lambda _: 'normal')),
                    cli=CliBinding(('--detail',), nargs='?', const=True, metavar='LEVEL'), answers=(_C,))
_TEST_FRAMEWORK = _flag_spec('test-framework', 'Include test-framework entrypoints: as callers in rank, and as '
                             'dead-code candidates in uncalled (default: false)', dest='test_framework', answers=(_K, _U))
_TESTS = ParamSpec('tests', 'string',
                   'Test/support files, selected by the project test/support policy (conventional names plus '
                   'test_layout.additional_paths): include them (default) or exclude them from callers, callees, '
                   'and uncalled answers',
                   'include', nonempty_scalar, examples=('--tests exclude',), choices=TEST_CHOICES, role='analysis',
                   cli=CliBinding(('--tests',), metavar='{include,exclude}'), answers=(_Q, _C, _R, _U))
_FORMAT = ParamSpec('format', 'string', 'Output format: text, json or dot (Graphviz, --format dot; it draws '
                    'callers, a callees walk, root and modules, and exits 2 on the other views)', None, nonempty_scalar, examples=('--format dot',), choices=('text', 'json', 'dot'),
                    role='presentation', answers=(_Q, _C, _R, _U, _M))

_RESOURCE = ResourceSpec(uri_codec='existing-path-first')
# One callee-walk edge (levels[].callees[]): both definition lines, and the lines of the call in the caller
# (`call_lines`, a list as on a callers record; a JSX use: `reference_lines`), BACK-2781.
_CALLEE_EDGE_SCHEMA = {'type': 'object', 'properties': {
    'caller': {'type': 'string'}, 'caller_file': {'type': 'string'}, 'caller_def_line': {'type': 'integer'},
    'call_lines': {'type': 'array', 'items': {'type': 'integer'}}, 'call_expr': {'type': 'string'},
    'callee': {'type': 'string'}, 'resolved': {'type': 'boolean'},
    'callee_file': {'type': 'string'}, 'callee_def_line': {'type': 'integer'},
    'relationship': {'type': 'string'}, 'reference_lines': {'type': 'array', 'items': {'type': 'integer'}},
    'expanded': {'type': 'boolean'}, 'ambiguous': {'type': 'boolean'}, 'candidates': {'type': 'array'}}}
# exclude: the shared walk control every walking noun declares (BACK-2730); the walk's scope applies it.
_PARAM_SPECS: Tuple[ParamSpec, ...] = (_CALLERS, _CALLEES, _ROOT, _DEPTH, _DETAIL, _RANK, _TOP, _UNCALLED, _TYPE, _MODULES,
                _EXTERNAL, _BUILTINS, _TEST_FRAMEWORK, _TESTS, _FORMAT, exclude_param())
# --head/--tail/--range slice this noun's rows today: flag-only legacy modifiers until the cut, read by the answers named
# (BACK-2673; their notes are the flag:<noun>.<flag> RETIREMENTS rows).
_SLICED = ('calls_query', 'calls_callees', 'calls_callees_recursive', 'calls_ranking', 'calls_uncalled')
_PARAM_SPECS = (*_PARAM_SPECS, *legacy_slices(head=_SLICED, tail=_SLICED, range=_SLICED))

# The mode selectors: exactly one per request. The order is the one messages name them in; target binds as
# callers (a legacy word), so naming both is one mode given twice.
_MODES = ('callers', 'callees', 'root', 'rank', 'uncalled', 'modules')
# The result type each mode answers with. A rejected request with several modes is typed by the
# first of them in this order, the precedence get_structure applied before modes were exclusive.
_MODE_TYPES = {'modules': 'calls_module_graph', 'rank': 'calls_ranking', 'uncalled': 'calls_uncalled',
               'root': 'calls_callees_recursive', 'callees': 'calls_callees', 'callers': 'calls_query'}
# Only the current flags: a retired mode (target, root, uncalled, modules) still answers with its own note, but a
# request naming no mode is taught the spelling that survives 1.0 (BACK-2896).
_MISSING_MODE = 'calls needs a question: --callers NAME, --callees NAME (--depth N to walk) or --sort=-callers'
_PRESENCE_FLAGS = ('uncalled', 'modules')


def _selects(name: str, value: Any) -> bool:
    """Whether a supplied mode key selects its mode: ``uncalled=false`` does not."""
    if value is None:
        return False
    if name in _PRESENCE_FLAGS:
        return not (value is False or isinstance(value, str) and value.strip().lower() in ('false', 'no', '0'))
    return True


def _selected_modes(params: Any) -> List[str]:
    """The modes a request selects, read without counting any key as applied."""
    supplied = dict(peek_query_items(params))
    return [name for name in _MODES
            if _selects(name, supplied.get(_RANK.name if name == 'rank' else name))]


# The views format=dot draws a graph for. Callees at depth 1 (a per-definition call list without edge
# resolution), rank and uncalled (tables) have no dot renderer and printed text under format=dot (BACK-2108).
_DOT_REJECTION = ('format=dot draws a graph for callers, a callees walk (depth=2-5 or detail=full), root and modules; '
                  '{view} has none: use format=text or format=json')


def _dot_rejection(mode: str, supplied: Dict[str, Any]) -> Optional[str]:
    """Why format=dot cannot answer *mode* as supplied, or None when the view draws a graph."""
    if mode == 'callees':
        walked = ('detail' in supplied and _DETAIL.validate(_DETAIL.canonical_value('detail', supplied['detail'])) == 'full'
                  or 'depth' in supplied and _DEPTH.validate(supplied['depth']) > 1)
        return None if walked else _DOT_REJECTION.format(view='callees at depth 1')
    if mode == 'uncalled':  # the ranking does not read format at all (its declaration refuses it)
        return _DOT_REJECTION.format(view=mode)
    return None


_HELP: Dict[str, Any] = {
    'name': 'calls',
    'description': 'Cross-file call graph queries — find callers or callees of any function.',
    'syntax': 'reveal calls <path> --callers NAME [--depth N] [--format dot]\n'
              '         reveal calls <path> --callees NAME|FILE:NAME [--depth N] [--detail normal|full] [--format dot]\n'
              '         reveal calls <path> --sort=-callers [--limit N]\n'
              '         reveal calls <path>:<function>           # shorthand for --callers <function>',
    'parameters': {spec.name: spec.description for spec in _PARAM_SPECS},
    'epilog': 'One mode per request: --callers, --callees or --sort. Two modes exit 2. A callee walk beyond '
              'depth 1 and --detail full are not measured (W-CALLS-9). (legacy --target, --root, --uncalled and '
              '--modules still answer, with a note naming the replacement)',
    'examples': [
        {'uri': 'reveal calls src/ --callers validate_item',
         'description': 'Who calls validate_item? (reverse lookup)'},
        {'uri': 'reveal calls src/main.py:main',
         'description': 'Shorthand — who calls main? (the colon infers --callers main)'},
        {'uri': 'reveal calls src/ --callers process_batch --depth 2',
         'description': 'Callers-of-callers too (transitive, 2 levels)'},
        {'uri': 'reveal calls src/ --callees validate_item',
         'description': 'What does validate_item call? (forward lookup, builtins hidden)'},
        {'uri': 'reveal calls src/ --callees validate_item --depth 2 --detail full',
         'description': 'What those call too, level by level, with params and effects (not measured: W-CALLS-9)'},
        {'uri': 'reveal calls src/ --callees validate_item --builtins',
         'description': 'Include builtins (len, str, sorted, exceptions, etc.)'},
        {'uri': 'reveal calls src/ --sort=-callers',
         'description': 'Top 10 most-called functions (coupling hotspot ranking)'},
        {'uri': 'reveal calls src/ --sort=-callers --limit 20',
         'description': 'Top 20 most-called functions'},
        {'uri': 'reveal calls src/ --callers main --format dot',
         'description': 'Output callers graph as Graphviz dot (pipe to dot -Tsvg)'},
        {'uri': 'reveal calls src/ --callers main --format json',
         'description': 'Machine-readable callers result'},
    ],
    'notes': [
        'Static analysis only — dynamic dispatch (callbacks, metaclasses) is not resolved.',
        'Callers indexes use directory-mtime and scope keys; these do not detect every file change.',
        'Callee names are normalised: "self.foo" → "foo" for index lookup.',
        'depth=N expands callers transitively up to N levels (capped at 5).',
        '?callees=X finds every definition of X and shows what it calls — useful for multi-file functions. '
        'depth=2-5 walks level by level under the same calls_callees type (levels, definitions, edge totals, '
        'walk_rule and a Rules: pointer); &detail=full adds params and effects. Neither is measured in any language '
        '(W-CALLS-9).',
        'A scanned language that yields call sources and has no recall snapshot (Elixir, Objective-C) withholds '
        'meta.confidence and is named (W-CALLS-10); shell, SQL and other files with no call edges do not. '
        'A scope with no source file counted withholds it too (W-CALLS-12). '
        '?uncalled is retired (D8) and answers unchanged until the cut, with a note and no meta.confidence in any '
        'language; over JavaScript, TypeScript, TSX, Java or PHP W-CALLS-11 also names the measured precision.',
        '?uncalled: web/CLI framework routes (Flask, FastAPI, Click, …) are dispatched by the '
        'framework, not a static call, so they false-flag as dead code by default. Declare '
        'project-specific entry-point decorators in .reveal.yaml to exclude them: '
        'adapters.calls.entry_points.decorators: [route, get, post, command].',
        'One mode per request: callers (or target, its older name), callees, root, rank, uncalled or modules; '
        'two exit 2 and name both, and so does the path:name shorthand with an explicit mode. '
        'A malformed value (depth=abc, top=-1, rank=other, detail=yes: detail is normal or full), callers=FILE:NAME '
        'or detail outside callees exits 2 naming the parameter; names are never coerced (callers=123 is the name 123).',
        '?modules is retired: it answers from reveal imports <path> --importers --scope path, one edge per '
        'import that resolves under the path (an import used without a call counts too; no call_count), and '
        '&external counts importers from the whole project root (scope=root). A file tree-sitter read only '
        'through error recovery is named in a parse_recovered warning and exits 3, as on every noun.',
        'Exit codes: 0 complete; 2 rejected before analysis (bad request, missing path) or a name that names '
        'nothing (callees: no definition; callers: no definition and no call site); 3 required analysis '
        'or output incomplete (a file or directory could not be read; the answer is still printed). '
        '--fail-on accepts none only.',
    ],
    'see_also': [
        'reveal calls <path> --callers NAME - CLI subcommand form, same parameters',
        'reveal help://patches - Test churn + call-graph together identifies blast radius',
        'dot -Tsvg - Render --format dot output with Graphviz (external tool)',
    ],
    'output_formats': ['text', 'json', 'dot'],
}

_SCHEMA: Dict[str, Any] = {
    'adapter': 'calls',
    'description': 'Cross-file call graph — who calls X (?callers) or what does X call (?callees)?',
    'uri_syntax': 'reveal calls <path> --callers NAME [--depth N] [--format text|dot|json]\n'
                  '             reveal calls <path> --callees NAME|FILE:NAME [--depth N] [--detail normal|full]\n'
                  '             reveal calls <path> --sort=-callers [--limit N]\n'
                  '             reveal calls <path>:<name>  # shorthand for --callers <name>',
    'resource': _RESOURCE.schema(),
    'execution_policy': {'default_fail_on': 'none', 'fail_on': ['none']},
    'query_params': param_schema(_PARAM_SPECS),
    'elements': {},
    'supports_batch': False,
    'supports_advanced': False,
    'output_types': [
        {
            'type': 'calls_query',
            'description': 'Callers result — all functions/files that call the target',
            'schema': {
                'type': 'object',
                'properties': {
                    'target':        {'type': 'string'},
                    'depth':         {'type': 'integer'},
                    'total_callers': {'type': 'integer'},
                    'definitions':   {'type': 'array', 'description': 'file/line of each definition, present only when the name has several (callers are matched by name)'},
                    'levels': {
                        'type': 'array',
                        'items': {
                            'type': 'object',
                            'properties': {
                                'level':   {'type': 'integer'},
                                'callers': {'type': 'array'},
                            },
                        },
                    },
                },
            },
            'example': {
                'target': 'validate_item',
                'depth': 1,
                'total_callers': 3,
                'levels': [{'level': 1, 'callers': [
                    {'file': 'app/routes.py', 'caller': 'post_item', 'caller_def_line': 42, 'call_expr': 'validate_item',
                     'call_lines': [45]},
                    {'file': 'app/batch.py', 'caller': 'process_batch', 'caller_def_line': 17, 'call_expr': 'validate_item',
                     'call_lines': [20, 24]},
                ]}],
            },
        },
        {
            'type': 'calls_callees',
            'description': 'Callees result — functions/methods called by the target. depth 1: matches only; '
                           'depth 2-5 or detail=full add the callee walk (depth, levels, definitions, edge totals, '
                           'walk_rule), each definition expanded once at its shallowest level',
            'schema': {
                'type': 'object',
                'properties': {
                    'target':      {'type': 'string'},
                    'total_calls': {'type': 'integer'},
                    'matches': {
                        'type': 'array',
                        'items': {
                            'type': 'object',
                            'properties': {
                                'file':     {'type': 'string'},
                                'function': {'type': 'string'},
                                'line':     {'type': 'integer'},
                                'calls':    {'type': 'array', 'items': {'type': 'string'}},
                                'call_lines_by_callee': {'type': 'object', 'additionalProperties': {
                                    'type': 'array', 'items': {'type': 'integer'}}},
                            },
                        },
                    },
                    'depth':            {'type': 'integer'},
                    'levels':           {'type': 'array', 'items': {'type': 'object', 'properties': {
                        'level': {'type': 'integer'}, 'callees': {'type': 'array', 'items': _CALLEE_EDGE_SCHEMA}}}},
                    'definitions':      {'type': 'array', 'items': {'type': 'object', 'properties': {
                        'name': {'type': 'string'}, 'file': {'type': 'string'}, 'line': {'type': 'integer'},
                        'level': {'type': 'integer'}, 'expanded': {'type': 'boolean'},
                        'params': {'type': 'array'}, 'effects': {'type': 'array'}}}},
                    'total_edges':      {'type': 'integer'},
                    'total_resolved':   {'type': 'integer'},
                    'total_unresolved': {'type': 'integer'},
                    'total_ambiguous':  {'type': 'integer'},
                    'walk_rule':        {'type': 'object', 'properties': {
                        'direction': {'type': 'string'}, 'expansion': {'type': 'string'},
                        'edges': {'type': 'string'}, 'resolution': {'type': 'array'},
                        'builtins': {'type': 'string'}, 'depth': {'type': 'integer'},
                        'measured': {'type': 'object'}, 'unmeasured_languages': {'type': 'array'},
                        'text': {'type': 'string'}}},
                },
            },
            'example': {
                'target': 'validate_item',
                'total_calls': 4,
                'matches': [{'file': 'app/validators.py', 'function': 'validate_item', 'line': 55,
                             'calls': ['check_required', 'normalize_value', 'log_validation', 'raise_error'],
                             'call_lines_by_callee': {'check_required': [57], 'normalize_value': [58, 61],
                                                      'log_validation': [63], 'raise_error': [65]}}],
            },
        },
        {
            'type': 'calls_callees_recursive',
            'description': 'Callee walk from the retired ?root (use ?callees=X&depth=N): every edge by level, '
                           'each definition expanded once at the '
                           'shallowest level it is reached',
            'schema': {
                'type': 'object',
                'properties': {
                    'root':             {'type': 'string'},
                    'depth':            {'type': 'integer'},
                    'total_edges':      {'type': 'integer'},
                    'total_resolved':   {'type': 'integer'},
                    'total_unresolved': {'type': 'integer'},
                    'total_ambiguous':  {'type': 'integer'},
                    'levels': {
                        'type': 'array',
                        'items': {
                            'type': 'object',
                            'properties': {
                                'level':   {'type': 'integer'},
                                'callees': {'type': 'array', 'items': _CALLEE_EDGE_SCHEMA},
                            },
                        },
                    },
                },
            },
        },
        # BACK-1000: uncalled/rank/modules were live ResultBuilder result_types
        # (get_structure() above) with no matching output_types entry — any
        # recipe/consumer declaring these against the schema silently failed
        # validation. Minimal entries (no full example payload) close the gap;
        # expand if a consumer needs the detailed shape.
        {
            'type': 'calls_uncalled',
            'description': 'Statically-uncalled functions/files (?uncalled=true) — dead-code candidates',
        },
        {
            'type': 'calls_ranking',
            'description': 'Functions, methods and classes defined under the path, ranked by unique callers '
                           '(?rank=callers), with rule and undefined_callees; builtins=true ranks every called name',
        },
        {
            'type': 'calls_module_graph',
            'description': 'Module-level dependency graph (?modules=true, retired): one edge per import under the '
                           'path, from reveal imports PATH --importers --scope path, with its edge_rule; no call_count',
        },
    ],
    'example_queries': [
        {
            'uri': 'reveal calls src/ --callers validate_item',
            'description': 'Who calls validate_item? (reverse lookup across whole project)',
            'output_type': 'calls_query',
        },
        {
            'uri': 'reveal calls src/ --callers validate_item --depth 2',
            'description': 'Callers and callers-of-callers (transitive, 2 levels)',
            'output_type': 'calls_query',
        },
        {
            'uri': 'reveal calls src/ --callees validate_item',
            'description': 'What does validate_item call? (builtins hidden by default)',
            'output_type': 'calls_callees',
        },
        {
            'uri': 'reveal calls src/ --callees validate_item --builtins',
            'description': 'Include Python builtins (len, str, sorted, ValueError, etc.)',
            'output_type': 'calls_callees',
        },
        {
            'uri': 'reveal calls src/ --callees validate_item --depth 3',
            'description': 'Callee walk, level by level (not measured beyond depth 1: W-CALLS-9)',
            'output_type': 'calls_callees',
        },
        {
            'uri': 'reveal calls src/ --callers main --format dot',
            'description': 'Export callers graph as Graphviz dot format',
            'output_type': 'calls_query',
        },
        {
            'uri': 'reveal calls src/ --callers main --format json',
            'description': 'Machine-readable callers result',
            'output_type': 'calls_query',
        },
    ],
    'notes': [
        'Static analysis only — dynamic dispatch, callbacks, and metaclasses are not resolved.',
        'Callers indexes use directory-mtime and scope keys; these do not detect every file change.',
        'Callee names are normalised: "self.foo" → "foo" for lookup; full dotted form also indexed.',
        '?callers depth=N expands callers transitively up to N levels (capped at 5).',
        'Every callers and callees answer carries walk_rule (its counting rule; text is the Rule: line); '
        'callers measure levels 1 and 2, callees level 1.',
        '?callees=X scans all definitions of X — useful when the name appears in multiple files.',
        '--callees hides Python builtins by default (len, str, sorted, ValueError, etc.); --builtins includes them.',
        '?root (retired; ?callees=X&depth=N is the same walk): every call site of an expanded definition is an '
        'edge with call_expr; expanded is false when its '
        'target was already reached at a shallower or earlier level. total_edges = total_resolved + total_unresolved; '
        'total_ambiguous counts the resolved edges with several candidate definitions.',
        '?callees depth=2-5 and detail=full: the callee walk under calls_callees, every call site of an expanded '
        'definition an edge; not measured in any language (W-CALLS-9 in meta.warnings, walk_rule.measured).',
        'A call-source language with no recall snapshot in scope: no meta.confidence, W-CALLS-10 names it (languages). '
        'No source file counted in scope: no meta.confidence, W-CALLS-12. '
        '?uncalled (retired, D8): no meta.confidence in any language; over JS/TS/TSX, Java or PHP W-CALLS-11 names the language and the measured precision.',
        '?modules is retired: it answers from reveal imports <path> --importers --scope path, one edge per '
        'import that resolves under the path (an import used without a call counts too; no call_count), and '
        '&external counts importers from the whole project root (scope=root). A file tree-sitter read only '
        'through error recovery is named in a parse_recovered warning and exits 3, as on every noun.',
        'Exactly one mode per request (callers, callees, rank, uncalled, modules, or the retired target and '
        'root), else exit 2 '
        'naming both. Exit 0 complete, 2 rejected before analysis or a name with no definition (callers: and '
        'no call site), 3 required analysis or output failed or incomplete.',
    ],
}


# What each answer must carry for its renderer and for the D6 outcome: the name it answers for,
# its lists and its counts. The observation count tells usable incomplete evidence from none.
_ANSWER_FIELDS: Dict[str, Tuple[Tuple[str, ...], Tuple[str, ...], Tuple[str, ...]]] = {
    'calls_query': (('target',), ('levels',), ('total_callers',)),
    'calls_callees': (('target',), ('matches',), ('total_calls',)),
    'calls_callees_recursive': (('root',), ('levels',),
                                ('total_edges', 'total_resolved', 'total_unresolved', 'total_ambiguous')),
    'calls_ranking': ((), ('entries',), ('total_unique_callees',)),
    'calls_uncalled': ((), ('entries',), ('total_uncalled',)),
    'calls_module_graph': ((), ('nodes', 'edges'), ('total_nodes', 'total_edges')),
}


# A name answer that can prove absence: the field it names and its observation count.
_ABSENCE_TYPES = frozenset({'calls_query', 'calls_callees', 'calls_callees_recursive'})
_WALK_TOTALS = ('total_edges', 'total_resolved', 'total_unresolved', 'total_ambiguous')


def _calls_count(value: Any) -> bool:
    return type(value) is int and value >= 0


def _calls_usage_rejection(result: Dict[str, Any]) -> bool:
    """The adapter's own usage answer (no mode selected): an error and only invalid_request diagnostics."""
    meta = result.get('meta')
    errors = meta.get('errors') if isinstance(meta, dict) else None
    return (isinstance(result.get('error'), str) and bool(result['error']) and isinstance(errors, list)
            and bool(errors) and all(isinstance(e, dict) and e.get('code') == 'invalid_request' for e in errors))


def _calls_absence_message(result: Dict[str, Any]) -> str:
    return f"Function '{result.get('target', result.get('root'))}' not found in {result['path']}"


def _unestablished_text(result: Any) -> Optional[str]:
    """reveal's sentence for an answer that found nothing while evidence is missing, so it establishes nothing
    (BACK-2878): it quotes the lost-evidence warnings, which reveal writes. None for any other answer, and where an
    ``analysis_failed`` warning already gives the shared text (``analysis_failure_text``)."""
    if (_calls_proof_error(result) or not _calls_missing_evidence(result) or _calls_observations(result)
            or analysis_failure_text(result)):
        return None
    lost = [w['message'] for w in (result.get('meta') or {}).get('warnings', [])
            if w.get('type') in LOST_EVIDENCE and w.get('message')]
    if not lost:
        return None
    return 'nothing was found, but the analysis is incomplete, so that is not established: ' + '; '.join(lost)


def _calls_proof_error(result: Any) -> Optional[str]:
    if not isinstance(result, dict):
        return 'Calls required answer must be an object'
    if _calls_usage_rejection(result):
        return None
    fields = _answer_fields(result)
    if fields is None:
        return 'Calls answer is not a completed calls result'
    names, lists, counts = fields
    if not all(isinstance(result.get(field), str) and result[field] for field in names):
        return 'Calls required name identity is missing or malformed'
    if not all(isinstance(result.get(field), list) for field in lists):
        return 'Calls required result lists are missing or malformed'
    if not all(_calls_count(result.get(field)) for field in counts):
        return 'Calls required totals are missing or malformed'
    return _calls_depth_or_error(result)


def _calls_depth_or_error(result: Dict[str, Any]) -> Optional[str]:
    """A depth outside WALK_DEPTH, or an error that is not the canonical absence of the answer's name."""
    low, high = WALK_DEPTH
    if 'depth' in result and not (type(result['depth']) is int and low <= result['depth'] <= high):
        return 'Calls required depth is missing or malformed'
    if result.get('error') and not _calls_absence_claimed(result):
        return 'Calls answer is not a completed calls result'
    return None


def _answer_fields(result: Dict[str, Any]) -> Optional[Tuple[Tuple[str, ...], Tuple[str, ...], Tuple[str, ...]]]:
    """The names, lists and counts this answer type must carry; the callee walk (depth 2-5,
    detail=full) adds its levels, definitions and edge totals to calls_callees."""
    fields = _ANSWER_FIELDS.get(str(result.get('type')))
    if fields is None or result.get('type') != 'calls_callees' or 'levels' not in result:
        return fields
    names, lists, counts = fields
    return names, (*lists, 'levels', 'definitions'), (*counts, *_WALK_TOTALS)


def _calls_absence_claimed(result: Dict[str, Any]) -> bool:
    """The answer says its name has no definition: the canonical message on an empty answer."""
    return (result.get('type') in _ABSENCE_TYPES and isinstance(result.get('path'), str)
            and result.get('error') == _calls_absence_message(result) and _calls_observations(result) == 0)


def _calls_observations(result: Dict[str, Any]) -> int:
    if result['type'] == 'calls_callees':
        return len(result['matches'])
    count: int = result[_ANSWER_FIELDS[result['type']][2][0]]
    return count


def _calls_missing_evidence(result: Dict[str, Any]) -> bool:
    meta = result.get('meta') or {}
    if not isinstance(meta, dict):
        return True
    errors, warnings = meta.get('errors', []), meta.get('warnings', [])
    if not isinstance(errors, list) or not isinstance(warnings, list):
        return True
    return bool(errors) or any(isinstance(w, dict) and w.get('type') in LOST_EVIDENCE for w in warnings)


def _calls_absent(result: Any) -> bool:
    """A complete answer for a name with no definition (decision d, trace's BACK-1996 rule): usage, exit 2.
    Lost evidence keeps it a failed answer (exit 3); a tree gitignore hid is never absent."""
    if _calls_proof_error(result) or _calls_usage_rejection(result) or not _calls_absence_claimed(result):
        return False
    hidden = any(isinstance(w, dict) and w.get('type') == 'scope_hidden'
                 for w in (result.get('meta') or {}).get('warnings', []))
    return not hidden and not _calls_missing_evidence(result)


class CallsRenderer:
    """Renderer shim so the adapter works with the standard render pipeline.

    Note: render_structure / render_element are called as *class methods* by
    the routing layer (``renderer_class.render_structure(result, args.format)``),
    so the first positional parameter is the result dict, NOT ``self``.  This
    mirrors the pattern used by ImportsRenderer and other adapters.

    The ``format`` control (``?format=dot``, or ``--format dot``, which binds it,
    BACK-2722) takes precedence over the presentation ``--format``: ``dot`` is a
    format only this noun draws.  The adapter stores the chosen format in
    result[``_query_format``] so the renderer can pick it up.
    """

    ACCEPTS_DETAIL = True

    def render_structure(result: Dict[str, Any], format: str = 'text', *, detail: str = 'normal') -> None:  # noqa: N805
        # Query-string format= (e.g. format=dot) takes precedence over CLI --format
        effective_format = result.get('_query_format') or format
        render_calls_structure(result, effective_format, detail=detail == 'full')


@register_adapter('calls')
@register_renderer(CallsRenderer)
class CallsAdapter(ResourceAdapter):
    """Adapter for cross-file call graph queries via calls:// URIs.

    Examples:
        calls://src/?callers=validate_item
        calls://src/?callers=process_batch&depth=2
        calls://src/?callees=main&depth=2&detail=full
    """

    # Names a path and selects an analysis (COMMAND_MODEL rule 2): its request is `reveal NOUN TARGET --flags`; the
    # scheme and its query-string options are retired spellings of it (D20, BACK-2716).
    ANALYSIS_ONLY = True
    HELP_CLUSTER = 'Code Analysis'

    BUDGET_LIST_FIELD = ('levels', 'entries')  # ?target= depth levels; ?rank=callers / ?uncalled entries (BACK-1497)
    BUDGET_COUNT_FIELDS = {'entries': ('top',)}  # ?rank=callers: 'top' is the number shown (BACK-2653)
    LEGACY_INIT = False  # canonical (resource, query) signature — BACK-907
    RESOURCE_IS_PATH = True  # a nonexistent path is an error, not an empty result (BACK-1321)
    # limit caps ranking/uncalled only; --all keeps its finite expansion, spelled with the canonical limit (top is
    # limit's legacy word, deleted at the cut: BACK-2654 Step 5).
    CLI_QUERY_FLAGS = {'all': 'limit=1000000', 'limit': 'limit={value}', 'respect_gitignore': 'respect_gitignore=false'}

    RESULT_TYPE = 'calls_query'
    FINDINGS_POLICIES = ('none',)
    DEFAULT_FAIL_ON = 'none'
    RESOURCE_SPEC = _RESOURCE
    PARAM_SPECS = _PARAM_SPECS
    BOUND_QUERY_CALL = True

    @staticmethod
    def get_help() -> Dict[str, Any]:
        """Get help documentation for calls:// adapter."""
        return _HELP

    @staticmethod
    def get_schema() -> Dict[str, Any]:
        """Get machine-readable schema for calls:// adapter."""
        return _SCHEMA

    def __init__(self, resource: str, query: Optional[str] = None, *,
                 params: Optional[Dict[str, Any]] = None):
        expanded = os.path.expanduser(resource)  # raises TypeError for non-str path (contract)
        self.query_params = bound_constructor_params(self.PARAM_SPECS, query if isinstance(query, str) else None,
                                                     params)
        path, name = self._split_name_shorthand(expanded)
        # path:name is the callers mode: with an explicit mode it is a second one (BACK-2102).
        self._shorthand_conflict = resource if name and _selected_modes(self.query_params) else None
        if name and not self._shorthand_conflict:
            self.query_params.set_normalized(_CALLERS, _CALLERS.validate(name))
        self.path = path

    @staticmethod
    def result_type_for(params: Any) -> str:
        """The answer type the selected mode produces, from key presence before conversion."""
        modes = _selected_modes(params)
        return next((_MODE_TYPES[name] for name in _MODE_TYPES if name in modes), 'calls_query')

    @staticmethod
    def validate_request(params: Any, args: Any = None) -> None:
        """Exactly one mode per request: two used to resolve by a hidden precedence (BACK-2066).
        callers takes no FILE:NAME, a new capability. format=dot on a view with no graph is rejected, not answered in
        text (BACK-2108). Which answers read detail, depth, limit and the rest is their declaration's (BACK-2656)."""
        modes = _selected_modes(params)  # one mode per request is the binder's (role='operation', BACK-2654)
        supplied = dict(peek_query_items(params))
        for key in ('callers',):
            value = supplied.get(key)
            if isinstance(value, str) and _split_root(value)[0]:
                raise ValueError(f'{key}={value}: callers takes a bare NAME, not FILE:NAME; the callers index '
                                 f'has no file filter (callees=FILE:NAME selects one file\'s definitions)')
        dot_rejection = _dot_rejection(modes[0], supplied) if modes and supplied.get('format') == 'dot' else None
        if dot_rejection:
            raise ValueError(dot_rejection)

    def answer_requirement_error(self, result: Any, expected_type: str, prior_facts: Any = None) -> Optional[str]:
        error = _calls_proof_error(result)
        if error or _calls_usage_rejection(result):
            return error
        from ...utils.results import AnalysisCompleteness, FailureCause
        supplied = dict(peek_query_items(self.query_params))
        kind = result['type']
        requested = {'calls_query': ('target', ('callers',), 1), 'calls_callees': ('target', ('callees',), 1),
                     'calls_callees_recursive': ('root', ('root',), 2)}.get(kind)
        if requested is not None:
            field, keys, depth = requested
            name = next((supplied[key] for key in keys if key in supplied), None)
            if result[field] != name or ('depth' in result and result['depth'] != supplied.get('depth', depth)):
                return 'Calls answer identity differs from the validated request'
        if _calls_absent(result) and prior_facts is not None:
            prior_usage = (prior_facts.completeness is AnalysisCompleteness.COMPLETE
                           and prior_facts.failures == frozenset({FailureCause.INVALID_REQUEST}))
            if not prior_usage:
                return 'Calls postprocessing cannot establish an absent name from prior analysis'
        return None

    @staticmethod
    def public_diagnostic(result: Dict[str, Any]) -> Optional[str]:
        if _calls_usage_rejection(result) or _calls_absent(result):
            return str(result['error'])
        return _unestablished_text(result)

    @staticmethod
    def execution_facts(result: Any):
        from ...utils.results import (AnalysisCompleteness, ExecutionFacts, FailureCause, failure_execution_facts,
                                      result_execution_facts)
        if _calls_proof_error(result):
            return failure_execution_facts(FailureCause.ANALYSIS)
        if _calls_usage_rejection(result):
            return failure_execution_facts(FailureCause.INVALID_REQUEST)
        if _calls_absent(result):
            return ExecutionFacts(AnalysisCompleteness.COMPLETE, failures=frozenset({FailureCause.INVALID_REQUEST}))
        state = AnalysisCompleteness.COMPLETE
        if _calls_missing_evidence(result):
            # The answer is a lower bound: usable when it still lists something, failed when not.
            state = (AnalysisCompleteness.INCOMPLETE if _calls_observations(result)
                     else AnalysisCompleteness.FAILED)
        return result_execution_facts(result, completeness=state)

    @staticmethod
    def _split_name_shorthand(resource: str) -> Tuple[str, Optional[str]]:
        """Split the 'path:target' colon shorthand (calls://src/file.py:my_fn).

        Only when the part before ':' is an existing path and the part after it
        looks like a bare name (no slashes, so not a file path)."""
        if ':' in resource and '?' not in resource:
            before, _, after = resource.rpartition(':')
            if after and '/' not in after and os.path.exists(before):
                return before, after
        return resource, None

    @classmethod
    def resource_path(cls, resource: str) -> str:
        """The path part of `path:name`, so the router's missing-path check does
        not reject the shorthand (BACK-1499)."""
        return cls._split_name_shorthand(os.path.expanduser(resource))[0]

    def get_structure(self) -> RevealResult:
        with self.composition_run():
            return self._get_structure()

    def _get_structure(self) -> RevealResult:
        self.validate_request(self.query_params)
        params = self.query_params
        # Every mode key is read here, whichever mode answers: the flag ledger counts each as applied.
        callers, callees_target, root, rank = (spec.read(params) or ''
                                               for spec in (_CALLERS, _CALLEES, _ROOT, _RANK))
        uncalled, modules, detail = _UNCALLED.read(params), _MODULES.read(params), _DETAIL.read(params) == 'full'
        if self._shorthand_conflict:
            return self._usage(f'calls://{self._shorthand_conflict} is shorthand for callers=NAME, so with '
                               f'{_selected_modes(params)[0]}= it names two modes: calls takes one mode per request')
        if modules:
            return self._module_graph()
        if rank == '-callers':
            return self._ranking()
        if uncalled:
            return self._uncalled()
        if root:
            return self._callee_walk(root)
        if not callers and not callees_target:
            return self._usage(_MISSING_MODE)
        query_format = _FORMAT.read(params) or ''
        if callees_target:
            return self._callees(callees_target, query_format, detail)
        return self._callers(callers, query_format)

    def _answer(self, result_type: str, data: Dict[str, Any], *, query_format: str = '',
                uncalled: bool = False, unmeasured_walk: bool = False,
                census: Optional[Dict[str, int]] = None,
                absent: Optional[Callable[[], bool]] = None,
                rule: Optional[Callable[[List[str]], Dict[str, Any]]] = None) -> RevealResult:
        """One envelope for every mode: the index's loss evidence becomes the shared meta warnings.

        *absent* says whether an empty name answer's name has no definition; it is asked only when the
        evidence is complete and nothing was hidden, and a yes is the canonical absence error (exit 2).
        *rule* builds the answer's ``walk_rule`` from the languages the confidence declined.
        *census* is the language census a stored callee source already holds for this path (BACK-2132)."""
        if query_format:
            # Query-string format= (dot/json) applies whatever the CLI --format flag says.
            data['_query_format'] = query_format
        dropped = data.pop('function_values_dropped', None)
        analysis_capped = data.pop('import_analysis_capped', None)
        meta = _call_graph_meta(self.path, uncalled=uncalled, unmeasured_walk=unmeasured_walk,
                                skipped=data.pop('analysis_skipped', ()),
                                traversal_failures=data.pop('analysis_traversal_failures', ()),
                                recovered=data.pop('analysis_recovered', ()), census=census, dropped=dropped)
        if analysis_capped:  # not a loss of evidence: what the answer's resolution did not cover (BACK-2570)
            meta['warnings'].append({'type': 'analysis_capped', 'code': 'W-CALLS-13', 'message': analysis_capped})
        if rule is not None:
            declined: List[str] = next((w['languages'] for w in meta['warnings'] if w.get('code') == 'W-CALLS-10'), [])
            data['walk_rule'] = rule(declined)
        clean = not any(w.get('type') in (*LOST_EVIDENCE, 'scope_hidden') for w in meta['warnings'])
        # A queried name the function-value rule left out is declared, just not listed: absence is not claimable (BACK-2229).
        clean = clean and not (dropped and data.get('target') in dropped['names'])
        if 'path' in data:
            data['path'] = to_posix(data['path'])
        if absent is not None and clean and absent():
            data['error'] = _calls_absence_message(data)
        capability_tier = meta.pop('capability_tier', None)
        result = ResultBuilder.create(
            result_type=result_type,
            source=to_posix(self.path),
            contract_version=CONTRACT_VERSION,
            data=data,
            **meta,
        )
        if capability_tier is not None:
            result['meta']['capability_tier'] = capability_tier
        return result

    def _module_graph(self) -> RevealResult:
        """A shim over imports ?importers (BACK-1054 slice S5, Q4/Q8): the import edges under the scanned
        directory, resolved there (``scope=path``); ``&external`` counts importers from the whole project
        root (``scope=root``). One import build, no call structures; the imports answer's warnings and
        errors are the envelope, and a file tree-sitter read only through error recovery is lost evidence
        (``parse_recovered``, COMMAND_MODEL 'Degraded input', BACK-2664), so the exit codes are calls
        ?modules' own (D6: 3 on a lost directory, an unreadable or a recovered file). parse_mode says
        partial on a loss, as every calls answer does; there is no confidence: calls' is its
        call-extraction estimate, and these edges are imports'."""
        from ..imports import ImportsAdapter
        from ...analyzers.imports import service as import_analysis
        params = self.query_params
        directory = to_posix(self._directory())  # every path out of here is '/'-spelled, an error's too (BACK-2188)
        external = _EXTERNAL.read(params)
        query = 'importers' if external else 'importers&scope=path'
        child = ImportsAdapter(directory, query)
        with import_analysis.composed_rules('calls ?modules'):  # BACK-2087
            # A cut of the imports answer's metadata (files_failed, first 50) is about a field this answer lacks.
            answer = self.compose_answer(ImportsAdapter, directory, child.get_structure, default={},
                                         omit_warnings=lambda w: str(w.get('field', '')).startswith('metadata.'))
        data = module_graph_from_importers(answer if isinstance(answer, dict) else {}, directory,
                                           keep_outside=external,
                                           outside_root=0 if external else child.outside_root_edge_count())
        query_format = _FORMAT.read(params) or ''
        if query_format:
            data['_query_format'] = query_format
        # The imports answer's warnings name its lost directories and each failed file under its cause
        # (BACK-2524): a recovered file (its recovered imports are edges), an unreadable file, a lost worker
        # or directory, or a capped walk is lost evidence here (LOST_EVIDENCE), as imports exits 3 on all.
        composed = self.composed_meta()
        warnings: List[WarningEntry] = list(composed.get('warnings', [])) if composed else []
        errors: List[ErrorEntry] = list(composed.get('errors', [])) if composed else []
        lost = bool(errors) or any(w.get('type') in LOST_EVIDENCE for w in warnings)
        return ResultBuilder.create(
            result_type='calls_module_graph',
            source=self.path,
            contract_version=CONTRACT_VERSION,
            data=data,
            parse_mode='tree_sitter_partial' if lost else 'tree_sitter_full',
            warnings=warnings,
            errors=errors,
        )

    def _ranking(self) -> RevealResult:
        params = self.query_params
        top = _TOP.read(params)
        data = rank_by_callers(self.path, top=10 if top is None else top,
                               include_builtins=_BUILTINS.read(params),
                               include_test_framework=_TEST_FRAMEWORK.read(params))
        data['path'] = self.path
        result = self._answer('calls_ranking', data)
        # BACK-1543: 'top'/'total_unique_callees' said it; the marker is what gets printed.
        note_truncation(result, 'entries', len(data['entries']), data['total_unique_callees'], 'limit',
                        hint='raise --limit N (0 = all)')
        return result

    def _uncalled(self) -> RevealResult:
        params = self.query_params
        top = _TOP.read(params)
        tests = _TESTS.read(params)
        data = find_uncalled(self.path, only_functions=_TYPE.read(params) == 'function',
                             top=0 if top is None else top,
                             include_test_framework=_TEST_FRAMEWORK.read(params))
        if tests == 'exclude':
            _filter_uncalled_tests(data, self._directory())
        result = self._answer('calls_uncalled', data, query_format=_FORMAT.read(params) or '', uncalled=True)
        note_truncation(result, 'entries', len(data['entries']), data['total_uncalled'], 'limit',
                        hint='raise --limit N (0 = all)')
        return result

    def _callee_walk(self, root: str) -> RevealResult:
        params = self.query_params
        depth = _DEPTH.read(params)
        tests = _TESTS.read(params)
        source = callee_source(self.path)
        walk = walk_callees(self.path, _qualified_callee_name(root, self._directory()), depth=2 if depth is None else depth,
                            include_builtins=_BUILTINS.read(params), source=source)
        data = callee_levels(walk)
        if tests == 'exclude':
            _filter_walk_tests(data, self._directory())
        data['root'] = root
        data['path'] = self.path
        return self._answer('calls_callees_recursive', data, query_format=_FORMAT.read(params) or '',
                            census=source.language_census(self.path), absent=lambda: not walk.roots)

    def _usage(self, message: str) -> RevealResult:
        """Usage, not analysis: D6 exits 2 (it exited 1 before calls was declared, BACK-2066)."""
        return ResultBuilder.create(
            result_type=self.result_type_for(self.query_params),
            source=self.path,
            contract_version=CONTRACT_VERSION,
            data={'path': self.path, 'error': message,
                  'example': f"reveal calls {self.path} --callers my_function"},
            errors=[{'code': 'invalid_request', 'message': message}],
            **_call_graph_meta(self.path),
        )

    def _directory(self) -> Path:
        """The directory every engine scans for this path (a file scans its parent)."""
        return source_directory(self.path)

    def _callees(self, name: str, query_format: str, detail: bool) -> RevealResult:
        """Depth 1 is find_callees' per-definition answer, as before; depth 2-5 and detail=full add the
        callee walk (walk_callees) to the same answer type, read from one callee_source."""
        params = self.query_params
        depth = _DEPTH.read(params) or 1
        include_builtins = _BUILTINS.read(params)
        tests = _TESTS.read(params)
        walked = depth > 1 or detail
        lookup = _qualified_callee_name(name, self._directory())
        file_filter, bare = _split_root(lookup)
        source = callee_source(self.path)
        if not walked and not file_filter:
            data = find_callees(self.path, name, include_builtins=include_builtins, source=source)
        else:
            data = find_callees(self.path, bare, include_builtins=include_builtins,
                                source=source.in_file(file_filter) if file_filter else source)
            data['target'] = name
            if walked:
                data.update(_walk_view(walk_callees(self.path, lookup, depth=depth, include_builtins=include_builtins,
                                                    source=source), detail))
        unfiltered_matches = len(data.get('matches') or ())
        if tests == 'exclude':
            _filter_callees_tests(data, self._directory())
        data['path'] = self.path
        return self._answer('calls_callees', data, query_format=query_format, unmeasured_walk=walked,
                            census=source.language_census(self.path),
                            absent=lambda: unfiltered_matches == 0,
                            rule=lambda declined: _callees_rule(depth, include_builtins, declined, tests=tests))

    def _callers(self, name: str, query_format: str) -> RevealResult:
        depth = _DEPTH.read(self.query_params) or 1
        tests = _TESTS.read(self.query_params)
        data = find_callers(self.path, name, depth=depth)
        unfiltered_total = data['total_callers']
        if tests == 'exclude':
            _filter_callers_tests(data, self._directory())
        data['path'] = self.path
        # No caller and no definition: the name names nothing here. A name with call sites and
        # no definition (a library function) has an answer.
        return self._answer('calls_query', data, query_format=query_format,
                            absent=lambda: unfiltered_total == 0 and not self._defines(name),
                            rule=lambda declined: _callers_rule(name, depth, declined, tests=tests))

    def _defines(self, name: str) -> bool:
        """Any element of any kind (a class too: `Foo()` calls it) is named *name* or its bare tail."""
        wanted = {name, _bare_callee_name(name)}
        return any(name_matches(elem.get('name'), want)
                   for file_struct in collect_structures(str(self._directory()))
                   for elem in file_struct.get('elements', []) for want in wanted)


def _qualified_callee_name(name: str, directory: Path) -> str:
    """Resolve FILE:NAME through the same path-spelling boundary as other nouns."""
    file_filter, bare = _split_root(name)
    if not file_filter:
        return name
    candidates = named_path_candidates(file_filter, directory, directory)
    if len(candidates) > 1:
        shown = ' and '.join(to_relative_display(path, Path.cwd()) for path in candidates)
        raise RequestValidationError(f'callees={name} is ambiguous: it names {shown}; spell an absolute path to choose one')
    return f'{to_posix(candidates[0])}:{bare}' if candidates else name


def _walk_view(walk: CalleeWalk, detail: bool) -> Dict[str, Any]:
    """The callee walk's fields of a calls_callees answer: every edge by level, every definition it
    reached (roots at level 0) and the edge totals. *detail* adds params and effects."""
    view = callee_levels(walk)
    definitions: List[Dict[str, Any]] = []
    queue = list(walk.roots)
    for node in queue:  # breadth first: the walk places each definition at its shallowest level
        entry: Dict[str, Any] = {'name': node.name, 'file': node.file, 'line': node.line,
                                 'level': node.level, 'expanded': node.expanded}
        if detail:
            entry.update(params=node.params, effects=node.effects)
        definitions.append(entry)
        queue.extend(child for _edge, child in node.edges if child is not None)
    capped = {'import_analysis_capped': view['import_analysis_capped']} if view.get('import_analysis_capped') else {}
    return {'depth': walk.depth, 'levels': view['levels'], 'definitions': definitions,
            **{key: view[key] for key in _WALK_TOTALS}, **capped}


def _calls_test_layout(directory: Path) -> TestLayout:
    layout = TestLayout.for_path(directory, fallback_root=directory)
    return RevealConfig.get(layout.anchor).apply_test_layout(layout)


def _is_test_file(file_str: Optional[str], layout: TestLayout, base: Path) -> bool:
    if not file_str:
        return False
    p = Path(file_str)
    if not p.is_absolute():
        p = base / p
    return layout.is_test(p)


def _filter_callers_tests(data: Dict[str, Any], directory: Path) -> None:
    """Exclude test/support caller rows through the shared TestLayout policy (BACK-2919)."""
    layout = _calls_test_layout(directory)
    kept_levels = []
    for lvl in data.get('levels') or ():
        callers = [row for row in lvl.get('callers') or () if not _is_test_file(row.get('file'), layout, directory)]
        if callers:
            kept_levels.append({**lvl, 'callers': callers})
    data['levels'] = kept_levels
    data['total_callers'] = sum(len(lvl['callers']) for lvl in kept_levels)


def _non_test_edges(edges: List[Dict[str, Any]], layout: TestLayout, directory: Path) -> List[Dict[str, Any]]:
    return [e for e in edges
            if not _is_test_file(e.get('caller_file'), layout, directory)
            and not _is_test_file(e.get('callee_file'), layout, directory)]


def _filter_walk_tests(data: Dict[str, Any], directory: Path) -> None:
    """Exclude test/support edges and definitions from a callee walk (BACK-2919)."""
    layout = _calls_test_layout(directory)
    if 'levels' in data:
        kept_levels = []
        all_edges: List[Dict[str, Any]] = []
        for lvl in data['levels']:
            edges = _non_test_edges(lvl.get('callees') or [], layout, directory)
            if edges:
                kept_levels.append({**lvl, 'callees': edges})
                all_edges.extend(edges)
        data['levels'] = kept_levels
        data['total_edges'] = len(all_edges)
        data['total_resolved'] = sum(1 for e in all_edges if e.get('resolved'))
        data['total_unresolved'] = len(all_edges) - data['total_resolved']
        data['total_ambiguous'] = sum(1 for e in all_edges if e.get('ambiguous'))
    if 'definitions' in data:
        data['definitions'] = [d for d in data['definitions'] if not _is_test_file(d.get('file'), layout, directory)]


def _filter_callees_tests(data: Dict[str, Any], directory: Path) -> None:
    """Exclude test/support matches and walk entries from callees answers (BACK-2919)."""
    layout = _calls_test_layout(directory)
    if 'matches' in data:
        data['matches'] = [m for m in data['matches'] if not _is_test_file(m.get('file'), layout, directory)]
        if 'total_matches' in data:
            data['total_matches'] = len(data['matches'])
    _filter_walk_tests(data, directory)


def _filter_uncalled_tests(data: Dict[str, Any], directory: Path) -> None:
    """Exclude test/support entries from uncalled answers (BACK-2919)."""
    layout = _calls_test_layout(directory)
    entries = [e for e in data.get('entries') or () if not _is_test_file(e.get('file'), layout, directory)]
    data['entries'] = entries
    data['total_uncalled'] = len(entries)


def _callers_rule(name: str, depth: int, declined: List[str], *, tests: str = 'include') -> Dict[str, Any]:
    """find_callers' rule, for its JSON and its ``Rule:`` line (ground rule 4). The callers
    and depth-2 snapshots measure levels 1 and 2."""
    text = (f"Rule: callers whose body calls {name} by bare name or import alias, except a call its imports bind "
            f"to no file defining {name} (json.loads is no caller of a project loads); level k+1 looks each caller "
            f"up by name carrying its definition site; explicit imports label module-level function targets without filtering candidates, "
            f"same-named candidates still join; each (file, caller) once; depth {depth} "
            f"({WALK_DEPTH[0]}..{WALK_DEPTH[1]}). Measured: levels 1 and 2.")
    if tests == 'exclude':
        text += ' Test files excluded (--tests exclude).'
    if declined:
        text += f" No recall snapshot: {', '.join(declined)}."
    return {
        'direction': 'callers',
        'match': 'bare_name_or_import_alias',
        'imports': 'bound_elsewhere_excluded',
        'expansion': 'by_name_with_import_target_evidence',
        'once_per': 'file_caller_definition',
        'depth': depth,
        'tests': tests,
        'measured': {'depth_1': True, 'depth_2': True, 'beyond_depth_2': False},
        'unmeasured_languages': declined,
        'text': text,
    }


def _callees_rule(depth: int, include_builtins: bool, declined: List[str], *, tests: str = 'include') -> Dict[str, Any]:
    """The callee walk's rule, for its JSON and its ``Rule:`` line (ground rule 4)."""
    builtins = 'included' if include_builtins else 'hidden'
    text = ("Rule: callees by definition: each definition of the name, then each definition a call reaches, "
            "is expanded once, at its shallowest level; every call site of an expanded definition is an edge "
            "(call text de-duplicated per definition); a call resolves within the caller's language family to "
            "its one definition, except that a call through an import that resolves to no project file is external; "
            "else a same-file one or the one its imports name, else it is ambiguous and "
            f"not expanded; builtins {builtins}{'' if include_builtins else ' (--builtins shows them)'}; "
            f"depth {depth} ({WALK_DEPTH[0]}..{WALK_DEPTH[1]}). Measured: depth-1 call lists only.")
    if tests == 'exclude':
        text += ' Test files excluded (--tests exclude).'
    if declined:
        text += f" No recall snapshot: {', '.join(declined)}."
    return {
        'direction': 'callees',
        'expansion': 'by_definition_shallowest',
        'edges': 'every_call_site_per_definition',
        'resolution': ['language_family', 'same_file_or_import', 'ambiguous'],
        'builtins': builtins,
        'depth': depth,
        'tests': tests,
        'measured': {'depth_1': True, 'beyond_depth_1': False, 'detail': False},
        'unmeasured_languages': declined,
        'text': text,
    }
