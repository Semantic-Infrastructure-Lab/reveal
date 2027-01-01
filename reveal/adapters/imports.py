"""imports:// adapter - Import graph analysis.

Analyze import relationships in codebases:
- List all imports in a directory
- Detect unused imports (?unused)
- Find circular dependencies (?circular)
- Validate layer violations (?violations)

Usage:
    reveal imports src                       # All imports
    reveal imports src --unused              # Find unused
    reveal imports src --circular            # Find cycles
"""

import difflib
import os
import shlex
import sys
from pathlib import Path
from typing import Callable, Dict, Any, List, Optional, Tuple, cast
from reveal.reveal_types import CONTRACT_VERSION, WarningEntry

from .base import ResourceAdapter, register_adapter, register_renderer
from .help_data import load_help_data
from ..utils.formatting import cwd_path
from ..utils import print_json_result
from ..analyzers.imports import ImportGraph, ImportStatement
from ..analyzers.imports.types import (
    LAZY_EXCLUDE, LAZY_INCLUDE, LAZY_MODES, ImportAnalysis,
)
from ..analyzers.imports.classify import classify_import, local_package_names, package_table
from ..analyzers.imports.unused import describe_unused
from ..conventions import family_for_path
from ..analyzers.imports.layers import layer_root, load_layer_config
from ..utils.query_parser import (CliBinding, LegacySpelling, ParamSpec, ParamValueError, QueryParams, ResourceSpec,
                                  exclude_param, param_schema, peek_query_items, required_value, whole_number, legacy_slices,
                                  respect_gitignore_flag)
from ..errors import RequestValidationError
from ..utils.query_binding import bind_declared_params, bound_constructor_params, boolean_value, verbose_legacy
from ..analyzers.imports import caveats
from ..analyzers.imports.views import SPRING_BOOT, ImportView, _unused_not_checked, detect_autoload_regime  # noqa: F401 -- checks.py imports _unused_not_checked from here (BACK-2255)
from ..analyzers.imports import diagnostics as import_diagnostics
from ..analyzers.imports.diagnostics import file_loss_warnings
from ..analyzers.imports import service as import_analysis
from ..analyzers.imports.build_cache import (  # noqa: F401 -- tests import both from here (BACK-2255)
    _ADAPTER_IMPORT_GRAPH_NAMESPACE, _candidate_set_fingerprint,
)
from ..analyzers.imports.extraction import (  # noqa: F401 -- tests import these aliases from here (BACK-2255)
    extract_one_file as _extract_one_file, lost_extraction as _lost_extraction,
)
from ..analyzers.imports import resolution
from ..registry import get_code_extensions
from ..utils.path_utils import (TestLayout, hidden_entries_warning, to_posix, to_relative_display, unread_excluded_warning,
                                named_path_candidates as _named_candidates)
from ..utils.exclusions import reroot_exclusions
from ..utils.query_control import ScanBudget
from ..utils.results import PARSE_RECOVERED, TEXT_ROWS, ResultBuilder, cap_list, lost_evidence, note_truncation, note_warning, uncut_total
from ..utils.warning_render import meta_warning_lines

def _qualified(result: Dict[str, Any]) -> bool:
    """Whether an empty list is only a lower bound: required input was lost, or a warning says edges may be missing."""
    return (_discovery_incomplete(result) or _incomplete(result)
            or any(w.get('type') in _UNDERCOUNT_WARNINGS for w in result.get('meta', {}).get('warnings', [])))


def _discovery_incomplete(result: Dict[str, Any]) -> bool:
    """Whether the available import graph lost required directory enumeration."""
    return any(w.get('type') == 'analysis_incomplete' for w in result.get('meta', {}).get('warnings', []))


def _languages(result: Dict[str, Any]) -> List[str]:
    return list((result['meta'].get('capability_tier') or {}).get('by_language') or {})


def _module_label(path: str) -> str:
    p = Path(path)
    return '/'.join(p.parts[-2:]) if p.name == '__init__.py' else p.name


def unused_not_checked_line(not_checked: Dict[str, int]) -> str:
    """'Unused imports not checked for X' disclosure (empty if none) -- BACK-1398."""
    if not not_checked:
        return ''
    exts = ', '.join(f'{ext} ({n} file{"s" if n != 1 else ""})' for ext, n in not_checked.items())
    return f"⚠ Unused imports not checked — no unused-import detection for: {exts}"


def coverage_warning_line(unsupported: Dict[str, int]) -> str:
    """One-line 'N files skipped, no import support for X' warning (empty if none).

    Shared by imports:// and every downstream command (architecture, overview)
    that builds an ImportGraph and needs to disclose the same gap (BACK-518
    part 2) instead of silently presenting a partial graph as the whole tree.
    """
    if not unsupported:
        return ''
    skipped_total = sum(unsupported.values())
    exts = ', '.join(f"{ext} ({n})" for ext, n in sorted(unsupported.items()))
    return f"⚠ {skipped_total} code file(s) not analyzed — no import support for: {exts}"


# BACK-1245: cheap, conservative, manifest-only detection of a convention-
# autoloading framework regime. Rails/Django/Laravel load most application
# code by naming convention, not require/import/use -- for these, the
# explicit import graph these adapters build is structurally thin (near-
# meaningless, not just "somewhat approximate"), but the only prior
# disclosure was a generic one-liner ("dynamically loaded files may appear
# as entry points") that reads as a minor edge case regardless of which
# regime is in play. False negatives here (a framework not in this table)
# are safe -- callers just keep seeing the generic caveat; a false positive
# would not be, so detection intentionally requires an unambiguous manifest
# marker, not a guess from file extensions alone.

def autoload_regime_warning(regime: Optional[Dict[str, str]]) -> str:
    """Strong, framework-named disclosure line for when detect_autoload_regime()
    finds a hit -- distinct from the generic 'dynamically loaded files may
    appear as entry points' caveat this is meant to sit alongside, not
    replace (BACK-1245: that caveat reads as a minor edge case even on a
    codebase where it describes almost the entire application).
    """
    return f"⚠ {_autoload_regime_message(regime)}" if regime else ''


def _autoload_regime_message(regime: Dict[str, str]) -> str:
    if regime['framework'] == SPRING_BOOT:  # imports are real edges there; what is missing is the wiring (BACK-1254)
        return (
            f"{SPRING_BOOT} detected ({regime['evidence']}) — the framework finds components by classpath scanning "
            "(@ComponentScan) and injects them, and classes of one package use each other without an import. "
            "A class with no importers can still be in use: read zero fan-in and entry points as candidates, "
            "not as dead code."
        )
    return (
        f"{regime['framework']} detected ({regime['evidence']}) — this framework "
        "loads most application code by naming convention, not require/import. "
        "fan-in/fan-out/circular/entry-point signals below reflect only the small "
        "explicit import graph, not real usage; treat them as unreliable for this "
        "codebase, not merely approximate."
    )


# Warning types under which an empty importer list is not a clean zero (BACK-2944).
_UNDERCOUNT_WARNINGS = frozenset({'autoload_regime', 'convention_autoload', 'unresolved_imports', 'root_inferred',
                                  'excluded_unread'})
# The answers that count or deny what other files import: the unused, external and listing views read one file each.
_JUDGES_OTHER_FILES = frozenset({'fan_in_ranking', 'entrypoints', 'components', 'circular_dependencies',
                                 'importer_summary', 'module_importers'})


def _request_cli(name: str) -> CliBinding:
    """The subcommand flag of a request parameter: ``--lazy`` for ``lazy``."""
    return CliBinding((f'--{name.replace("_", "-")}',), dest=name, metavar=name.upper())


def _text_value(value: Any) -> str:
    if not isinstance(value, str):  # a bare `&lazy` or `&scope` parses as True
        raise TypeError(value)
    return value


# BACK-2077: which edges an edge-derived answer counts, by the scope of the imports behind
# each edge. No default here: every view has its own (cycles leave lazy edges out).
_LAZY = ParamSpec(
    'lazy', 'string',
    'Function-level (lazy) import edges: include them, exclude them (load-time edges only: '
    'the architecture view) or show only them. Default: --circular and has_cycles exclude, '
    'every other view includes. Python, PHP, JavaScript, TypeScript, TSX and Rust record import scope '
    '(a Rust use in a fn body, or a closure inside one, is local; a closure outside every fn stays unclassified). '
    'Ruby qualifies implicit require/require_relative/load with one plain ASCII path literal '
    '([A-Za-z0-9_./-]+), at module level or inside a named method. Standalone blocks/lambdas, '
    'other expressions/receivers/arguments and convention edges remain unclassified: exclude '
    'retains them and only omits them. Scope is lexical, not runtime timing; the printed rule names coverage',
    None, _text_value,
    examples=('reveal imports src --sort=-fan-in --lazy exclude', 'reveal imports src --circular --lazy include'),
    choices=LAZY_MODES, role='analysis', cli=_request_cli('lazy'),
    # Every view that counts edges: --external and --unused read statements and count none (BACK-2440).
    answers=('imports', 'fan_in_ranking', 'module_importers', 'importer_summary', 'entrypoints', 'components',
             'circular_dependencies', 'layer_violations'),
)

def _max_files_value(value: Any) -> int:
    if isinstance(value, bool):
        raise TypeError(value)
    return int(value)


def _importers_value(value: Any) -> Any:
    """A bare ``?importers`` (True) asks for every module under the path; a value names one file."""
    return True if value is True else _text_value(value)


# BACK-1054 (slice S2 of folding depends://, deps:// and calls?modules into imports://): where an
# answer is resolved, which rows it shows and which importers count. Each is read where it is
# applied; none of them enters a cache key (the root does).
SCOPE_ROOT, SCOPE_PATH = 'root', 'path'
_SCOPE = ParamSpec(
    'scope', 'string',
    'root (default): resolve at the project root the climb finds (--root, .reveal.yaml root: true, '
    'package marker, VCS root, else the requested directory) and show rows under the requested path, '
    'counting importers from anywhere under the root. path: the requested path is the scan root, '
    'as imports resolved before (architecture, overview, pack and diff pass it)',
    SCOPE_ROOT, _text_value,
    examples=('reveal imports src --sort=-fan-in --scope path',), choices=(SCOPE_ROOT, SCOPE_PATH),
    role='analysis', cli=_request_cli('scope'),
)
_TESTS = ParamSpec(
    'tests', 'string',
    'Importers under a project-relative test path (tests/ or test/ directories, '
    'test_*.py, *_test.go, *.spec.ts, ...): include them (default) or exclude them from every count. '
    'Checkout ancestors and the selected project name are ignored; a disclosed markerless '
    'scan-root fallback retains its own directory name',
    'include', _text_value,
    examples=('reveal imports src --sort=-fan-in --tests exclude',), choices=('include', 'exclude'),
    role='analysis', cli=_request_cli('tests'),
)
_ROOT = ParamSpec(
    'root', 'string',
    'Pin the scan root to DIR (beats .reveal.yaml, package and VCS markers): resolved against cwd, '
    'must be an existing directory containing the path, not a filesystem/home/system root; a refused '
    'value says why and the climb decides. Needs scope=root (the default): under scope=path the path is the scan '
    'root, so the two conflict (exit 2)',
    None, required_value('root', '--root DIR', _text_value), examples=('reveal imports src/app.py --importers --root ./',),
    role='analysis', cli=_request_cli('root'),
    # The climb's pin: scope=path never climbs, so root there is a conflicting request (BACK-2656 requires, BACK-2697).
    requires=(f'scope={SCOPE_ROOT}',),
)
# An input budget, not a row cap (limit cuts rows): a walk it cuts is incomplete analysis, exit 3.
_SCAN_LIMIT = ParamSpec(
    'scan-limit', 'integer',
    'Source files the walk may keep (default 20000, minimum 1): an input budget, not a row cap; a capped walk '
    'is incomplete (exit 3), disclosed in metadata.scan_budget and as a warning, never silently partial',
    import_analysis.DEFAULT_FILE_CAP, _max_files_value, examples=('reveal imports . --importers --scan-limit 50000',), minimum=1,
    role='analysis', aliases=('scan_limit',), legacy=(LegacySpelling('max_files', flag='--max-files'),),
    cli=CliBinding(('--scan-limit',), dest='scan_limit', metavar='N'),
)
_IMPORTERS = ParamSpec(
    'importers', 'string',
    'Who imports what: bare (or on a directory) lists every module under the path with its sorted '
    'importers; =FILE (relative to the path) or a file path lists that file\'s importers with the import '
    'line, scope and the cascade stage (via) of each edge',
    None, required_value('importers', '--importers FILE', _importers_value), names='file',
    examples=('reveal imports src --importers', 'reveal imports src --importers utils.py', 'reveal imports src/utils.py --importers'),
    role='operation', cli=CliBinding(('--importers',), nargs='?', const=True, metavar='FILE'),
)

# Component cohesion (internal / (internal + outgoing) imports) is declined, not computed, for a component whose
# files are mostly in a language where one package/module sees its own files with no import (BACK-1428).


# BACK-2194: the Graphviz module view, the replacement for calls ?modules &format=dot. --format dot is
# its flag form, as on calls (BACK-2722); it draws the edges ?importers lists for a directory.
_FORMAT = ParamSpec(
    'format', 'string',
    'Output format for --importers on a directory: dot (--format dot) draws one importer -> module edge per '
    'listed importer as Graphviz (pipe to dot -Tsvg); text and json follow --format. Any other view refuses it',
    None, _text_value, examples=('reveal imports src --importers --scope path --format dot',),
    choices=('text', 'json', 'dot'), role='presentation', answers=('importer_summary',),
)


def _flag(name: str, description: str) -> ParamSpec:
    return ParamSpec(name, 'boolean', description, False, boolean_value, (f'reveal imports src --{name}',),
                     role='operation', cli=CliBinding((f'--{name}',), action='store_true'))


def _selects(value: Any) -> bool:
    """Whether a supplied view flag (or verbose) is on, read bound or raw: absent, False and the false
    spellings boolean_value accepts (false, no, 0) are off, so ``?unused=false`` selects no view
    (BACK-2620 B1). A spelling boolean_value rejects counts as on: binding rejects it under that view."""
    if value is None:
        return False
    try:
        return boolean_value(value)
    except ValueError:
        return True


def _limit_value(value: Any) -> int:
    if isinstance(value, bool):
        raise TypeError(value)
    return whole_number(value)


# The one owner of the ranking's value domain: sort binds these fields, rank's legacy values are
# them without the direction (fan-in), and the schema's choices are generated from them.
_SORT_FIELDS: Tuple[str, ...] = ('-fan-in',)


def _sort_value(value: Any) -> str:
    if not isinstance(value, str) or value not in _SORT_FIELDS:
        raise ParamValueError(f"sort must be one of {', '.join(_SORT_FIELDS)}, got {value!r}: the ranking orders files "
                              f'by fan-in, most imported first (--sort={_SORT_FIELDS[0]})')
    return value


def _rank_value(value: Any) -> Any:
    """``rank=fan-in`` is ``sort=-fan-in`` under its retired name (D5); a wrong value names the supported one."""
    legacy = {field.lstrip('-'): field for field in _SORT_FIELDS}
    if not isinstance(value, str):
        raise ParamValueError(f'rank must be a valid string, got {value!r}: use --sort={_SORT_FIELDS[0]}')
    if value not in legacy:
        raise ParamValueError(f"rank must be one of {', '.join(legacy)}, got {value!r}: use --sort={_SORT_FIELDS[0]}")
    return legacy[value]


_DETAIL_LEVELS = ('normal', 'full')


def _detail_value(value: Any) -> str:
    if value not in _DETAIL_LEVELS:
        raise ParamValueError(f'detail must be normal or full, got {value!r}')
    return str(value)


# The answer types detail=full expands (the renderers that take it): the answers that read detail (BACK-2656).
_VERBOSE_VIEW_TYPES = ('unused_imports', 'circular_dependencies', 'layer_violations', 'module_importers',
                       'importer_summary', 'external_packages')


_UNUSED = _flag('unused', 'Find unused imports in the codebase')
_CIRCULAR = _flag('circular', 'Detect circular dependencies (load-time edges unless --lazy says otherwise)')
_VIOLATIONS = _flag('violations', 'Check layer violations (requires .reveal.yaml layers)')
_ENTRYPOINTS = _flag('entrypoints', 'Files with fan-in 0, which nothing imports (entry points, scripts or dead '
                     'code), sorted by fan-out descending')
_COMPONENTS = _flag('components', 'Score each directory as a component: cohesion (internal/outgoing imports; null/n/a '
                    'for a component mostly in Go, Java, Kotlin, C#, Scala or Swift, with cohesion_rule saying why), '
                    'coupling (incoming), top bridge file')
_EXTERNAL = ParamSpec(
    'external', 'boolean',
    'Package table (the dependency dashboard\'s, as JSON): every import of the files under the path classified on '
    'resolution truth first -- resolved in the tree (internal), stdlib (a language rule or marker, never Python\'s '
    'list for another language) or unresolved (third-party or an unresolved local) -- with uses per package, the '
    'languages importing each unresolved package, and import statements per file. --tests exclude drops test files',
    False, boolean_value, ('reveal imports src --external', 'reveal imports src --external --scope path'),
    role='operation', cli=CliBinding(('--external',), action='store_true'))
_DETAIL = ParamSpec('detail', 'string', 'How much of the answer: normal (a summary) or full (every file in a cycle '
                    'group plus its cycle edges, all unused imports, all violations, every package; JSON adds '
                    '"verbose": true). The default, ranking, '
                    'component and entry-point views refuse it', 'normal', _detail_value,
                    ('reveal imports src --circular --detail full',), choices=_DETAIL_LEVELS, role='presentation',
                    legacy=(verbose_legacy('full', 'detail=full (--detail full)'),),
                    cli=CliBinding(('--detail',), metavar='LEVEL'), answers=_VERBOSE_VIEW_TYPES)
_SORT = ParamSpec('sort', 'string', 'Rank files by fan-in, most imported first: the count of files that import each '
                  'file (higher = more central; 0 = entry point or dead code). One value: -fan-in (legacy rank=fan-in)',
                  None, _sort_value, ('reveal imports src --sort=-fan-in', 'reveal imports src --sort=-fan-in --limit 20'),
                  choices=_SORT_FIELDS, role='operation', legacy=(LegacySpelling('rank', codec=_rank_value, flag='--rank'),),
                  cli=CliBinding(('--sort',), dest='sort', metavar='-fan-in'))
_LIMIT = ParamSpec('limit', 'integer', 'Rows to show in any view that lists rows (default: all; 0 = all); the total is kept. '
                   'The default summary lists none and refuses it. Legacy top is the same cap', None, _limit_value,
                   ('reveal imports src --sort=-fan-in --limit 20',), minimum=0, zero_policy='all', role='analysis',
                   legacy=(LegacySpelling('top', flag='--top'),), cli=CliBinding(('--limit',), dest='top', metavar='N'),
                   answers=('fan_in_ranking', 'module_importers', 'importer_summary', 'entrypoints', 'components',
                            'circular_dependencies', 'unused_imports', 'layer_violations', 'external_packages'))
_LIMIT_HINT = 'raise --limit N (0 = all)'
# The rows each view's text prints when the request names no cap; --detail full replaces the detail views'.
_TEXT_VIEW_ROWS = {
    'circular_dependencies': {'cycles': 5}, 'unused_imports': {'unused': 10}, 'layer_violations': {'violations': 10},
    'external_packages': {'external_packages': 20, 'stdlib_packages': 20},
    'fan_in_ranking': {'entries': TEXT_ROWS}, 'entrypoints': {'entries': TEXT_ROWS}, 'components': {'components': TEXT_ROWS},
    'module_importers': {'importers': TEXT_ROWS},
}

# The declaration the `reveal imports` subcommand and the declared URI route bind (BACK-1054, D6):
# every parameter imports:// reads. A view flag selects its view when its value is on (_selects):
# a bare ``?unused`` or ``--unused`` does, ``?unused=false`` does not.
# exclude: the shared walk control every walking noun declares (BACK-2730); the walk's scope applies it.
PARAM_SPECS: Tuple[ParamSpec, ...] = (
    _UNUSED, _CIRCULAR, _VIOLATIONS, _SORT, _LIMIT, _ENTRYPOINTS, _COMPONENTS, _EXTERNAL, _DETAIL,
    _LAZY, _SCOPE, _TESTS, _ROOT, _SCAN_LIMIT, _IMPORTERS, _FORMAT, exclude_param(),
)
# --head/--tail/--range sliced this noun's rows: flag-only legacy modifiers, now refused (exit 2) by their
# flag:<noun>.<flag> RETIREMENTS rows; each spec lists the answers it applied to (BACK-2673).
_SLICED_ANSWERS = ('sort', 'entrypoints', 'importer_summary')  # the answers whose rows are entries
PARAM_SPECS = (*PARAM_SPECS, *legacy_slices(head=_SLICED_ANSWERS, tail=_SLICED_ANSWERS, range=_SLICED_ANSWERS))
_FLAG_NAMES = frozenset(spec.name for spec in PARAM_SPECS if spec.type == 'boolean')


# BACK-2077: the counting rule every edge-derived answer carries (service.edge_rule).
_EDGE_RULE_SCHEMA = {
    'type': 'object',
    'properties': {
        'lazy': {'type': 'string', 'enum': list(LAZY_MODES)},
        'lazy_default': {'type': 'boolean'},
        'type_checking': {'type': 'string', 'const': 'excluded'},
        'tests': {'type': 'string', 'enum': ['included', 'importers_not_counted']},
        'scope': {'type': 'string', 'enum': ['scanned_path', 'scan_root']},
        'unclassified_edges': {'type': 'integer'},
        'unclassified_languages': {'type': 'array', 'items': {'type': 'string'}},
        # BACK-1054: where the answer was resolved and which rows it shows.
        'root': {'type': 'string', 'description': 'scan root, relative to the requested path'},
        'root_source': {'type': 'string', 'enum': list(resolution.ROOT_SOURCES)},
        'scope_param': {'type': 'string', 'enum': [SCOPE_ROOT, SCOPE_PATH]},
        'tests_param': {'type': 'string', 'enum': ['include', 'exclude']},
        'via': {'type': 'object', 'description': 'counted edges by the cascade stage that found them',
                'additionalProperties': {'type': 'integer'}},
        'ungated_languages': {'type': 'array', 'items': {'type': 'string'}},
        'ungated_edges': {'type': 'integer'},
        'outside_root_edges': {'type': 'integer', 'description': 'edges whose target lies outside the scan root, not counted'},
        # BACK-2506: present only when the scan has an in-tree package wildcard.
        'package_wildcards': {
            'type': 'object',
            'description': ('in-tree package wildcard imports (`import a.b.*`, Scala `import a.b._`), never '
                            'expanded into edges: importers and fan-in are lower bounds for files of these packages'),
            'properties': {
                'statements': {'type': 'integer'},
                'importers': {'type': 'integer', 'description': 'distinct files with such an import'},
                'packages': {'type': 'object', 'additionalProperties': {'type': 'integer'},
                             'description': 'package -> wildcard importer files'},
                'requested_file': {'type': 'object', 'additionalProperties': {'type': 'integer'},
                                   'description': "the requested file's own packages among them"},
                'rule': {'type': 'string'},
            },
        },
        'text': {'type': 'string'},
    },
}

_SCHEMA_OUTPUT_TYPES = [
    {
        'type': 'imports',
        'description': 'Full import listing for all files in the codebase (default output)',
        'schema': {
            'type': 'object',
            'properties': {
                'contract_version': {'type': 'string'},
                'type': {'type': 'string', 'const': 'imports'},
                'source': {'type': 'string'},
                'source_type': {'type': 'string'},
                'files': {'type': 'object'},
                'meta': {
                    'type': 'object',
                    'properties': {
                        'total_files': {'type': 'integer'},
                        'total_imports': {'type': 'integer'},
                        'has_cycles': {'type': ['boolean', 'null']},
                        'cycles_lazy': {'type': 'string', 'enum': list(LAZY_MODES)},
                    }
                },
                'edge_rule': _EDGE_RULE_SCHEMA,
            }
        }
    },
    {
        'type': 'unused_imports',
        'description': 'List of unused imports with file locations',
        'schema': {
            'type': 'object',
            'properties': {
                'contract_version': {'type': 'string'},
                'type': {'type': 'string', 'const': 'unused_imports'},
                'source': {'type': 'string'},
                'source_type': {'type': 'string'},
                'count': {'type': 'integer'},
                'unused': {
                    'type': 'array',
                    'items': {
                        'type': 'object',
                        'properties': {
                            'file': {'type': 'string'},
                            'line': {'type': 'integer'},
                            'module': {'type': 'string'}
                        }
                    }
                }
            }
        }
    },
    {
        'type': 'circular_dependencies',
        'description': 'Detected circular import cycles',
        'schema': {
            'type': 'object',
            'properties': {
                'contract_version': {'type': 'string'},
                'type': {'type': 'string', 'const': 'circular_dependencies'},
                'source': {'type': 'string'},
                'source_type': {'type': 'string'},
                'count': {'type': 'integer'},
                'edge_rule': _EDGE_RULE_SCHEMA,
                'cycles': {
                    'type': 'array',
                    'items': {
                        'type': 'array',
                        'items': {'type': 'string'}
                    }
                }
            }
        }
    },
    {
        'type': 'layer_violations',
        'description': 'Architectural layer violations',
        'schema': {
            'type': 'object',
            'properties': {
                'contract_version': {'type': 'string'},
                'type': {'type': 'string', 'const': 'layer_violations'},
                'source': {'type': 'string'},
                'source_type': {'type': 'string'},
                'count': {'type': 'integer'},
                'edge_rule': _EDGE_RULE_SCHEMA,
                'violations': {
                    'type': 'array',
                    'items': {
                        'type': 'object',
                        'properties': {
                            'from_file': {'type': 'string'},
                            'to_file': {'type': 'string'},
                            'layer': {'type': 'string'},
                            'reason': {'type': 'string'}
                        }
                    }
                }
            }
        }
    },
    {
        'type': 'fan_in_ranking',
        'description': 'Files ranked by fan-in (importer count) — high fan-in = core abstractions; zero fan-in = entry points or dead code',
        'schema': {
            'type': 'object',
            'properties': {
                'contract_version': {'type': 'string'},
                'type': {'type': 'string', 'const': 'fan_in_ranking'},
                'source': {'type': 'string'},
                'source_type': {'type': 'string'},
                'total': {'type': 'integer'},
                'edge_rule': _EDGE_RULE_SCHEMA,
                'entries': {
                    'type': 'array',
                    'items': {
                        'type': 'object',
                        'properties': {
                            'file': {'type': 'string'},
                            'fan_in': {'type': 'integer'},
                            'fan_out': {'type': 'integer'},
                        }
                    }
                }
            }
        }
    },
    {
        'type': 'components',
        'description': 'Per-directory cohesion and coupling scores — validates directory-as-component hypothesis',
        'schema': {
            'type': 'object',
            'properties': {
                'contract_version': {'type': 'string'},
                'type': {'type': 'string', 'const': 'components'},
                'source': {'type': 'string'},
                'source_type': {'type': 'string'},
                'total': {'type': 'integer'},
                'edge_rule': _EDGE_RULE_SCHEMA,
                'cohesion_rule': {'type': 'string', 'description': 'Present when any component declined its cohesion: why (BACK-1428)'},
                'components': {
                    'type': 'array',
                    'items': {
                        'type': 'object',
                        'properties': {
                            'component': {'type': 'string'},
                            'files': {'type': 'integer'},
                            'internal': {'type': 'integer'},
                            'outgoing': {'type': 'integer'},
                            'incoming': {'type': 'integer'},
                            'cohesion': {'type': ['number', 'null'], 'description': 'null = declined, see cohesion_reason (more than half the files are in a same-package-visibility language); declined components sort after measured ones'},
                            'cohesion_reason': {'type': 'string', 'description': 'Only on a declined component'},
                            'top_bridge': {'type': ['string', 'null']},
                        }
                    }
                }
            }
        }
    },
    {
        'type': 'entrypoints',
        'description': 'Files with fan-in=0 — nothing imports them (entry points, scripts, or dead code)',
        'schema': {
            'type': 'object',
            'properties': {
                'contract_version': {'type': 'string'},
                'type': {'type': 'string', 'const': 'entrypoints'},
                'source': {'type': 'string'},
                'source_type': {'type': 'string'},
                'total_scanned': {'type': 'integer'},
                'edge_rule': _EDGE_RULE_SCHEMA,
                'entries': {
                    'type': 'array',
                    'items': {
                        'type': 'object',
                        'properties': {
                            'file': {'type': 'string'},
                            'fan_out': {'type': 'integer'},
                        }
                    }
                }
            }
        }
    }
]

# What an importers view's rows are, for its rule text (BACK-2778): importers come from the whole scan root.
_IMPORTER_ROWS = 'rows are its importers, from anywhere under the scan root'
_SUMMARY_ROWS = 'rows are modules under the requested path, their importers from anywhere under the scan root'

_SCHEMA_OUTPUT_TYPES += [
    {
        'type': 'module_importers',
        'description': 'The files that import one file (--importers on a file, or --importers FILE)',
        'schema': {
            'type': 'object',
            'properties': {
                'contract_version': {'type': 'string'},
                'type': {'type': 'string', 'const': 'module_importers'},
                'source': {'type': 'string'},
                'source_type': {'type': 'string'},
                'target': {'type': 'string'},
                'count': {'type': 'integer'},
                'count_under_path': {'type': 'integer'},
                'count_outside_path': {'type': 'integer'},
                'edge_rule': _EDGE_RULE_SCHEMA,
                'importers': {
                    'type': 'array',
                    'items': {
                        'type': 'object',
                        'properties': {
                            'file': {'type': 'string'}, 'line': {'type': 'integer'}, 'module': {'type': 'string'},
                            'names': {'type': 'array', 'items': {'type': 'string'}}, 'type': {'type': 'string'},
                            'is_relative': {'type': 'boolean'}, 'alias': {'type': ['string', 'null']},
                            'scope': {'type': ['array', 'null'], 'items': {'type': 'string'}},
                            'via': {'type': ['array', 'null'], 'items': {'type': 'string'}},
                        },
                    },
                },
            },
        },
    },
    {
        'type': 'importer_summary',
        'description': 'Every module under the path with its sorted importers (--importers on a directory)',
        'schema': {
            'type': 'object',
            'properties': {
                'contract_version': {'type': 'string'},
                'type': {'type': 'string', 'const': 'importer_summary'},
                'source': {'type': 'string'},
                'source_type': {'type': 'string'},
                'total': {'type': 'integer'},
                'edge_rule': _EDGE_RULE_SCHEMA,
                'entries': {
                    'type': 'array',
                    'items': {
                        'type': 'object',
                        'properties': {
                            'file': {'type': 'string'}, 'fan_in': {'type': 'integer'},
                            'importers': {'type': 'array', 'items': {'type': 'string'}},
                        },
                    },
                },
            },
        },
    },
]

_SCHEMA_OUTPUT_TYPES += [
    {
        'type': 'external_packages',
        'description': 'Unresolved and stdlib packages by use (--external)',
        'schema': {
            'type': 'object',
            'properties': {
                'contract_version': {'type': 'string'},
                'type': {'type': 'string', 'const': 'external_packages'},
                'source': {'type': 'string'},
                'source_type': {'type': 'string'},
                'total_imports': {'type': 'integer', 'description': 'import statements counted'},
                'total_files': {'type': 'integer', 'description': 'files with at least one import'},
                'internal_imports': {'type': 'integer', 'description': 'relative, resolved in the tree, or a declared project namespace'},
                'external_packages': {
                    'type': 'array', 'description': 'most used first',
                    'items': {'type': 'object', 'properties': {
                        'package': {'type': 'string'}, 'uses': {'type': 'integer'},
                        'languages': {'type': 'array', 'items': {'type': 'string'}}}},
                },
                'stdlib_packages': {
                    'type': 'array',
                    'items': {'type': 'object', 'properties': {
                        'package': {'type': 'string'}, 'uses': {'type': 'integer'}}},
                },
                'top_importers': {
                    'type': 'array', 'description': 'import statements per file, most first',
                    'items': {'type': 'object', 'properties': {
                        'file': {'type': 'string'}, 'imports': {'type': 'integer'}}},
                },
            },
        },
    },
]

_SCHEMA_EXAMPLE_QUERIES = [
    {
        'uri': 'reveal imports src',
        'description': 'Analyze all imports in src directory',
        'output_type': 'imports'
    },
    {
        'uri': 'reveal imports src --unused',
        'description': 'Find unused imports',
        'cli_flag': '--unused',
        'output_type': 'unused_imports'
    },
    {
        'uri': 'reveal imports src --circular',
        'description': 'Detect circular dependencies',
        'cli_flag': '--circular',
        'output_type': 'circular_dependencies'
    },
    {
        'uri': 'reveal imports src --violations',
        'description': 'Check layer violations (requires .reveal.yaml layers config)',
        'cli_flag': '--violations',
        'output_type': 'layer_violations'
    },
    {
        'uri': 'reveal imports src/main.py',
        'description': 'Analyze imports for a single file (no cycle detection)',
        'output_type': 'imports'
    },
    {
        'uri': 'reveal imports src --sort=-fan-in',
        'description': 'Rank all files by fan-in — surface core abstractions and entry points',
        'output_type': 'fan_in_ranking'
    },
    {
        'uri': 'reveal imports src --sort=-fan-in --limit 20',
        'description': 'Top-20 files by fan-in',
        'output_type': 'fan_in_ranking'
    },
    {
        'uri': 'reveal imports src --sort=-fan-in --lazy exclude',
        'description': 'Fan-in over load-time (module-level) imports only: the architecture view',
        'output_type': 'fan_in_ranking'
    },
    {
        'uri': 'reveal imports src --circular --lazy include',
        'description': 'Cycles counting function-level (lazy) imports too',
        'output_type': 'circular_dependencies'
    },
    {
        'uri': 'reveal imports src/utils.py --importers',
        'description': 'Who imports utils.py, from anywhere under the project root',
        'output_type': 'module_importers'
    },
    {
        'uri': 'reveal imports src --importers --tests exclude',
        'description': 'Every module under src with its importers, test importers not counted',
        'output_type': 'importer_summary'
    },
    {
        'uri': 'reveal imports src --external',
        'description': 'Unresolved (third-party) and stdlib packages by use',
        'output_type': 'external_packages'
    },
]

_SCHEMA_NOTES = [
    'Supports multiple languages via plugin architecture',
    'Circular dependencies can indicate architectural issues',
    'Layer violations require .reveal.yaml configuration',
    'Unused import detection works with Python, JavaScript, Go, etc.',
    'False positives: imports that trigger side effects (e.g. decorator-based registration) will be flagged as unused — these are intentional and safe to ignore',
    'Fan-in ranking covers static imports only — decorator-based registration and importlib dynamic imports are not captured',
    'Function-level (lazy) imports are edges: --circular and metadata.has_cycles leave them out by default, every other view counts them; --lazy include|exclude|only overrides. Each answer states its rule in edge_rule (and a Rule: line in text). Python, PHP, JavaScript, TypeScript, TSX and Rust record import scope; Ruby has bounded literal-loader scope (see lazy parameter). Unclassified edges remain disclosed; Ruby has a bounded opt-in native relative-loader pilot, outside default recall coverage',
    '--importers FILE is the single-module reverse lookup and --external the whole-tree package table (they replace depends:// and deps://, which are retired and exit 2); use the raw graph for a query neither covers',
    'Scope: every answer resolves at the project root (--root, .reveal.yaml root: true, package marker, VCS root, else the requested directory) through the same cascade the retired depends:// used, and shows rows under the requested path (an --importers answer lists importers from anywhere under the root and counts those outside the path, count_outside_path); --scope path makes the requested path the scan root. edge_rule names the root, its source, --scope, --tests, the edges each cascade stage found (via) and the languages no recall oracle gates',
    'Swift module and Ruby Zeitwerk convention edges (via module, convention) are counted as importers but never close a cycle',
]


def _shown_path(path: str, source: Optional[str]) -> str:
    """A row's path as the text views print it. The adapter's answer is already spelled from the
    requested directory (``_path_display``) and is printed as it is: re-spelling it against a FILE
    target turned that file's directory ``.`` into the file's name (BACK-2183). Only an absolute path
    (a result built by hand, BACK-1194) is relativized here."""
    if source and os.path.isabs(path):
        return to_relative_display(path, Path(source))
    return path


class ImportsRenderer:
    """Renderer for import analysis results."""

    @staticmethod
    def _render_edge_rule(result: dict) -> None:
        """The counting rule of an edge-derived answer: one pointer to the JSON fields that state it (BACK-2077), the
        full sentences under --detail full where the view takes it, and its request-specific sentences (unknown scope,
        edges outside the root, uncounted wildcards, ungated languages) always (BACK-2599, BACK-2685)."""
        from ..utils.warning_render import rule_text_lines
        detail = bool(result.get('verbose'))
        lines = rule_text_lines(result, fields=import_analysis.edge_rule_fields(result), standing_types=frozenset(),
                                detail=detail, detail_supported=result.get('type') in _VERBOSE_VIEW_TYPES)
        if lines and not detail:
            lines += import_analysis.edge_rule_disclosures(result.get('edge_rule'))
        for line in lines:
            print(f"  {line}\n")

    @staticmethod
    def _render_unused_imports(result: dict, verbose: bool) -> None:
        """Render unused imports results."""
        count = result['count']
        not_checked = result.get('meta', {}).get('unused_not_checked_extensions') or {}
        none_judged = bool(not_checked) and result.get('meta', {}).get('scanned_files', 0) - sum(not_checked.values()) <= 0
        headline = ('not checked (no unused-import detector for ' + ', '.join(not_checked) + ')'
                    if none_judged and count == 0 else str(count))
        print(f"\n{'='*60}")
        print(f"Unused Imports: {headline}")
        print(f"{'='*60}\n")

        ImportsRenderer._render_outside_failures(result.get('meta', {}), 'these unused imports')

        # A language with no import extractor (e.g. Kotlin, Swift, Scala) was
        # never analyzed at all — count == 0 in that case means "not checked,"
        # not "clean." Without this, the text renderer prints the same "✅ No
        # unused imports found!" for both cases, a false-confidence result
        # (BACK-431 feature-breadth pass); the JSON renderer already exposes
        # this via metadata.unsupported_extensions.
        unsupported = result.get('meta', {}).get('unsupported_extensions') or {}
        if unsupported:
            exts = ', '.join(f'{ext} ({n} file{"s" if n != 1 else ""})' for ext, n in sorted(unsupported.items()))
            print(f"  ⚠ Not analyzed — no import extractor for: {exts}\n")

        not_checked = result.get('meta', {}).get('unused_not_checked_extensions') or {}
        # scanned_files (files with a working extractor), not total_files
        # (files with >=1 import statement) — a file can be fully, correctly
        # analyzed and still have zero imports (BACK-431: real WordPress
        # source with no `use`/`require` at all), and total_files would
        # wrongly read as "unchecked" in that case.
        judged_files = result.get('meta', {}).get('scanned_files', 0) - sum(not_checked.values())
        if count == 0 and judged_files > 0:
            scope = f" in the {judged_files} checked file(s)" if not_checked else ""
            ImportsRenderer._render_no_unused(result, scope)
        elif count == 0:
            pass
        else:
            for imp in result['unused']:
                print(f"  {imp['file']}:{imp['line']} - {describe_unused(imp)}")

    @staticmethod
    def _render_no_unused(result: dict, scope: str) -> None:
        """Qualify zero unused observations against required input loss."""
        if _incomplete(result):
            print(f"  No unused imports observed{scope} in the available inputs; analysis is incomplete.\n")
        else:
            print(f"  ✅ No unused imports found{scope}!\n")

    @staticmethod
    def _render_nothing(result: dict, what: str) -> None:
        """An empty list, never stated flat over an incomplete scan or an unresolved import (BACK-2944)."""
        if _qualified(result):
            print(f"  {what} observed; see the ⚠ above: this may be incomplete.")
        else:
            print(f"  {what} found.")

    @staticmethod
    def _render_no_cycles(result: dict) -> None:
        """Qualify zero observed cycles against the available resolution population."""
        regime = result.get('meta', {}).get('autoload_regime')
        total_imports = result.get('meta', {}).get('total_imports', 0)
        scanned_files = result.get('meta', {}).get('scanned_files', 0)
        if _discovery_incomplete(result) or _incomplete(result):
            print("  No circular dependencies observed in the available graph; analysis is incomplete.\n")
        elif regime:
            # BACK-1245: an unqualified green check reads as "verified
            # acyclic" when there's barely an explicit import graph to
            # have cycles in -- disclose the denominator instead.
            print(
                f"  ✅ No circular dependencies found among {total_imports} explicit "
                f"import(s) across {scanned_files} file(s).\n"
            )
        else:
            print(f"  {caveats.no_cycles_found(_languages(result))}\n")

    @staticmethod
    def _render_circular_dependencies(result: dict, verbose: bool) -> None:
        """Render circular dependency groups (one entry per SCC)."""
        count = result['count']
        print(f"\n{'='*60}")
        print(f"Circular Dependencies: {count} cycle group{'s' if count != 1 else ''}")
        print(f"{'='*60}\n")
        ImportsRenderer._render_edge_rule(result)

        if count == 0:
            ImportsRenderer._render_no_cycles(result)
            return

        groups = result['cycles']
        cycle_paths = result.get('cycle_paths', [])
        for i, group in enumerate(groups, 1):
            n = len(group)
            labels = [_module_label(p) for p in group]
            if verbose or n <= 4:
                label = ', '.join(labels)
            else:
                label = ', '.join(labels[:3]) + f'  [+{n - 3} more files]'
            print(f"  {i}. {n} file{'s' if n != 1 else ''}  {label}")
            if verbose and i - 1 < len(cycle_paths):
                path_labels = [_module_label(p) for p in cycle_paths[i - 1]]
                print(f"     cycle: {' → '.join(path_labels)}")
        if not verbose and cycle_paths:
            print("\n  Tip: --detail full shows cycle edge sequences (A→B→C→A)")

    @staticmethod
    def _render_layer_violations(result: dict, verbose: bool) -> None:
        """Render layer violation results."""
        count = result['count']
        note = result.get('note', '')
        not_configured = count == 0 and note and 'requires' in note.lower()

        print(f"\n{'='*60}")
        if not_configured:
            print(f"Layer Violations: NOT CONFIGURED")
        else:
            print(f"Layer Violations: {count}")
        print(f"{'='*60}\n")
        ImportsRenderer._render_edge_rule(result)

        if not_configured:
            print(f"  ℹ️  {note}\n")
            print("  Add layer rules to .reveal.yaml, pyproject.toml or another config file reveal reads to enable this check.\n")
        elif count == 0:
            if _discovery_incomplete(result) or _incomplete(result):
                print("  No layer violations observed in the available graph; analysis is incomplete.\n")
            else:
                print(f"  ⚠️  {note}\n" if note else '  ✅ No violations found\n')
        else:
            for v in result.get('violations', []):
                print(f"  {v['from_file']} -> {v['to_file']}  [{v['layer']}] {v['reason']}")

    @staticmethod
    def _render_cycle_summary(result: dict, display_path: str) -> None:
        """Render observed cycles without declaring completeness after discovery loss."""
        metadata = result.get('meta', {})
        # Files read, not total_files (files with an import): two files, one importing the other,
        # are enough to rule a cycle in or out (BACK-3125).
        total_files = metadata.get('scanned_files')
        if total_files is None:
            total_files = metadata.get('total_files', 0)
        total_imports = metadata.get('total_imports', 0)
        has_cycles = metadata.get('has_cycles', False)
        failed = metadata.get('files_failed_count') or metadata.get('files_failed_outside_target_count')
        if has_cycles is None and total_files > 1 and total_imports and failed:
            print("  Cycles Found:  Unknown (a file that failed to parse could hide a cycle)")
        elif _discovery_incomplete(result) and not has_cycles:
            print("  Cycles Found:  Unknown (directory discovery incomplete)")
        elif total_files <= 1 and Path(display_path).is_dir():
            print("  Cycles Found:  N/A (only one file scanned — a cycle needs at least two)")
        elif total_files <= 1:
            print("  Cycles Found:  N/A (single-file scan; name its directory to detect cycles)")
        elif not total_imports:
            print("  Cycles Found:  N/A (no imports found)")
        else:
            print(f"  Cycles Found:  {caveats.cycles_found(has_cycles, _languages(result))}")

    @staticmethod
    def _render_outside_failures(metadata: dict, subject: str) -> None:
        """The failures a path-scoped answer counts apart (BACK-2438): not a loss of this answer, so
        not a warning. The files it does count as lost are its meta warnings, which render_structure
        prints once for every view (BACK-2524)."""
        outside = metadata.get('files_failed_outside_target_count')
        if outside:
            print(f"  {outside} file(s) outside this path could not be fully analyzed; they cannot change "
                  f"{subject}, so they do not make it incomplete")
            print()

    @staticmethod
    def _render_import_summary(result: dict, resource: str) -> None:
        """Render import analysis summary."""
        metadata = result.get('meta', {})
        total_files = metadata.get('total_files', 0)
        total_imports = metadata.get('total_imports', 0)

        display_path = result.get('source', resource)

        print(f"\n{'='*60}")
        print(f"Import Analysis: {display_path}")
        print(f"{'='*60}\n")
        # Both counts, each with its rule: total_files is only the files with an import, so alone it
        # read as a contradiction of overview's scanned count (397 beside 443, BACK-2534).
        scanned = metadata.get('scanned_files')
        files = f'{total_files}' if scanned is None else f'{scanned} scanned, {total_files} with imports'
        print(f"  Files:         {files}")
        print(f"  Total Imports: {total_imports}")
        ImportsRenderer._render_cycle_summary(result, display_path)
        print()
        ImportsRenderer._render_edge_rule(result)

        # Honesty note: recognized code files whose language has no import
        # extractor were scanned but contribute nothing — say so instead of
        # letting a low/zero count read as "clean".
        unsupported = metadata.get('unsupported_extensions') or {}
        if unsupported:
            skipped_total = sum(unsupported.values())
            exts = ', '.join(f"{ext} ({n})" for ext, n in unsupported.items())
            print(f"  ⚠️  {skipped_total} code file(s) skipped — no import support for: {exts}")
            print("      (these are not counted above; import graph excludes them)")
            print()

        ImportsRenderer._render_outside_failures(metadata, 'these imports')
        # The scanned path, not the renderer's `resource` argument, which reaches
        # here as '.' and widened a copy-pasted query to the whole cwd (BACK-1508).
        command = f"reveal imports {shlex.quote(cwd_path('', str(display_path)))}"
        print("Next steps:")
        print(f"  {command} --unused        # Find unused imports")
        print(f"  {command} --circular      # Detect circular deps")
        print(f"  {command} --violations    # Check layer violations")
        print(f"  {command} --sort=-fan-in  # Rank files by fan-in (core abstractions)")
        print()

    @staticmethod
    def _render_fan_in(result: dict, resource: str) -> None:
        """Render sort=-fan-in output — files ranked by number of importers."""
        entries = result.get('entries', [])
        total = result.get('total', 0)
        source = result.get('source', resource)

        print(f"\nFan-in ranking: {source}")
        print(f"Files: {len(entries)} of {total}  (fan-in = number of files that import this file)")
        print()
        ImportsRenderer._render_edge_rule(result)

        if not entries:
            ImportsRenderer._render_nothing(result, 'No import data')
            return

        shown = [_shown_path(e['file'], source) for e in entries]
        col_w = max(min(60, max(len(fpath) for fpath in shown) + 2), 20)

        print(f"  {'FILE':<{col_w}}  {'FAN-IN':>7}  {'FAN-OUT':>8}")
        print(f"  {'-'*col_w}  {'-'*7}  {'-'*8}")
        for e, fpath in zip(entries, shown):
            print(f"  {fpath:<{col_w}}  {e['fan_in']:>7}  {e['fan_out']:>8}")
        print()
        if not result.get('meta', {}).get('autoload_regime'):
            print("  Note: static imports only — files loaded via dynamic dispatch")
            print("  (importlib, require(variable), Class.forName, autoload, etc.) show lower fan-in than actual.")
            print()

    @staticmethod
    def _render_file_importers(result: dict, resource: str) -> None:
        rows = result.get('importers', [])
        outside = result.get('count_outside_path') or 0
        split = (f" ({result.get('count_under_path', 0)} under {result.get('source', resource)}, {outside} outside it)"
                 if outside else '')
        # A directory the walk could not read may hold more importers: the count is a floor, as the warning above it says.
        floor = 'at least ' if any(isinstance(w, dict) and w.get('type') == 'analysis_incomplete'
                                   for w in (result.get('meta') or {}).get('warnings') or ()) else ''
        print(f"\nImporters of {result.get('target', resource)}: {floor}{result.get('count', len(rows))}{split}")
        print()
        ImportsRenderer._render_edge_rule(result)
        for row in rows:
            where = f":{row['line']}" if row.get('line') else ''
            tags = ', '.join(filter(None, [', '.join(row.get('via') or []), ', '.join(row.get('scope') or [])]))
            module = f"  {row['module']}" if row.get('module') else ''
            print(f"  {row['file']}{where}{module}" + (f"  [{tags}]" if tags else ''))
        if not rows:
            ImportsRenderer._render_nothing(result, 'No importers')
        print()

    @staticmethod
    def _render_importers(result: dict, resource: str, verbose: bool) -> None:
        """Render ?importers: one file's importers (module_importers) or every module's (importer_summary)."""
        if result.get('type') == 'module_importers':
            ImportsRenderer._render_file_importers(result, resource)
            return
        if _usage_rejection(result):
            # The router printed why ?importers=NAME matched nothing (exit 2); the directory summary's
            # 'No module under this path has an importer' under it contradicted the error (BACK-2538).
            return
        entries = result.get('entries', [])
        shown = entries if verbose or 'limit' in result else entries[:20]
        print(f"\nImporters: {result.get('source', resource)}")
        print(f"Modules with importers: {result.get('total', len(entries))}")
        print()
        ImportsRenderer._render_edge_rule(result)
        for entry in shown:
            print(f"  {entry['file']}  ({entry['fan_in']})")
            for importer in entry['importers'] if verbose else entry['importers'][:5]:
                print(f"      {importer}")
            if not verbose and len(entry['importers']) > 5:
                print(f"      ... and {len(entry['importers']) - 5} more")
        if len(entries) > len(shown):
            print(f"\n  ... and {len(entries) - len(shown)} more modules (--detail full or --format json lists all)")
        if not entries:
            if _qualified(result):
                ImportsRenderer._render_nothing(result, 'No importers')
            else:
                print('  No module under this path has an importer.')
        print()

    @staticmethod
    def _render_dot(result: dict) -> None:
        """?importers&format=dot: one importer -> module edge per listed importer; warnings go to
        stderr so stdout stays valid Graphviz (as every dot view does)."""
        for line in meta_warning_lines(result):
            print(line, file=sys.stderr)

        def quoted(path: str) -> str:
            return '"' + path.replace('\\', '\\\\').replace('"', '\\"') + '"'

        print('digraph modules {')
        print('  rankdir=LR;')
        print('  node [shape=box fontname="monospace"];')
        for entry in result.get('entries', []):
            for importer in entry['importers']:
                print(f'  {quoted(importer)} -> {quoted(entry["file"])};')
        print('}')

    @staticmethod
    def _render_test_scope_rule(result: dict, verbose: bool) -> None:
        """The test-path basis of an answer with no edge rule (--external): behind the one ``Rules:`` pointer, as the
        edge views state it, and in full under --detail full (rule budget, COMMAND_MODEL rule 7; BACK-2981)."""
        from ..utils.warning_render import rule_text_lines
        scope = result.get('meta', {}).get('test_scope') or {}
        lines = rule_text_lines(result, fields=('meta.test_scope.basis',), standing_types=frozenset(),
                                detail_supported=True)
        if lines and verbose:
            lines.append(import_analysis.test_scope_note(scope).strip())
        elif lines:  # a basis that departs from the project default is a fact of this request: it stays visible
            lines += import_analysis.edge_rule_disclosures({'test_scope': scope})
        for line in lines:
            print(f"  {line}")

    @staticmethod
    def _render_external(result: dict, resource: str, verbose: bool) -> None:
        """Render ?external: the package table, most used first (20 per list unless --detail full)."""
        external, stdlib = result.get('external_packages', []), result.get('stdlib_packages', [])
        print(f"\nPackages: {result.get('source', resource)}")
        print(f"  {result.get('total_imports', 0)} import(s) in {result.get('total_files', 0)} file(s): "
              f"{result.get('internal_imports', 0)} internal, {uncut_total(result, 'external_packages')} unresolved package(s), "
              f"{uncut_total(result, 'stdlib_packages')} stdlib package(s)")
        ImportsRenderer._render_test_scope_rule(result, verbose)
        ImportsRenderer._render_outside_failures(result.get('meta', {}), 'this table')
        multi_stack = len({lang for entry in external for lang in entry.get('languages', [])}) > 1
        for title, field, entries in (
                ('Unresolved packages (third-party or unresolved-local)', 'external_packages', external),
                ('Stdlib packages', 'stdlib_packages', stdlib)):
            if not entries:
                continue
            print(f"\n{title}: {uncut_total(result, field)}")
            for entry in entries:
                langs = f"  [{', '.join(entry.get('languages') or []) or '?'}]" if multi_stack and 'languages' in entry else ''
                print(f"  {entry['package']:<30} {entry['uses']:>4} use(s){langs}")
        if not external and not stdlib:
            print()
            ImportsRenderer._render_nothing(result, 'No unresolved or stdlib imports')
        print()

    @staticmethod
    def _render_entrypoints(result: dict, resource: str) -> None:
        """Render ?entrypoints output — files with fan-in=0 (nothing imports them)."""
        entries = result.get('entries', [])
        total_scanned = result.get('total_scanned', 0)
        source = result.get('source', resource)

        print(f"\nEntry points: {source}")
        print(f"Files: {uncut_total(result, 'entries')} of {total_scanned}  (fan-in=0: nothing imports these — entry points or dead code)")
        print()
        ImportsRenderer._render_edge_rule(result)

        if not entries:
            if _discovery_incomplete(result) or _incomplete(result):
                print("  No entry points observed in the available graph; analysis is incomplete.")
            else:
                print("  No entry points found (every file is imported by at least one other).")
            return

        shown = [_shown_path(e['file'], source) for e in entries]
        col_w = max(min(60, max(len(fpath) for fpath in shown) + 2), 20)

        print(f"  {'FILE':<{col_w}}  {'FAN-OUT':>8}")
        print(f"  {'-'*col_w}  {'-'*8}")
        for e, fpath in zip(entries, shown):
            print(f"  {fpath:<{col_w}}  {e['fan_out']:>8}")
        print()
        if not result.get('meta', {}).get('autoload_regime'):
            print("  Note: static imports only — files loaded via dynamic dispatch")
            print("  (importlib, require(variable), Class.forName, autoload, etc.) are false positives here.")
            print()

    @staticmethod
    def _render_components(result: dict, resource: str) -> None:
        """Render ?components output — per-directory cohesion and coupling scores."""
        components = result.get('components', [])
        source = result.get('source', resource)

        print(f"\nComponent analysis: {source}")
        print(f"Components: {result.get('total', len(components))}  (cohesion = internal imports ÷ outgoing imports from component)")
        print()
        ImportsRenderer._render_edge_rule(result)

        if not components:
            ImportsRenderer._render_nothing(result, 'No components')
            return

        col_w = max(max(len(_shown_path(c['component'], source)) for c in components) + 2, 20)
        col_w = min(col_w, 55)

        print(f"  {'COMPONENT':<{col_w}}  {'FILES':>5}  {'INTERNAL':>8}  {'OUT':>5}  {'IN':>5}  {'COHESION':>9}")
        print(f"  {'-'*col_w}  {'-'*5}  {'-'*8}  {'-'*5}  {'-'*5}  {'-'*9}")

        for c in components:
            name = _shown_path(c['component'], source)
            bridge = c.get('top_bridge')
            bridge_note = f"  ← {Path(bridge).name}" if bridge else ''
            cohesion_pct = 'n/a' if c['cohesion'] is None else f"{c['cohesion'] * 100:.0f}%"
            print(f"  {name:<{col_w}}  {c['files']:>5}  {c['internal']:>8}  {c['outgoing']:>5}  {c['incoming']:>5}  {cohesion_pct:>9}{bridge_note}")

        print()
        print("  Note: low cohesion = files import heavily outside this directory (may not be a real component)")
        if result.get('cohesion_rule'):
            print(f"  Note: {result['cohesion_rule']}")
        print("  Note: static imports only — dynamic dispatch not captured")
        print()

    @staticmethod
    def render_structure(result: dict, format: str = 'text', verbose: bool = False, resource: str = '.') -> None:
        """Render import analysis results.

        Args:
            result: Structure dict from ImportsAdapter.get_structure()
            format: Output format ('text', 'json')
            verbose: Show detailed results
            resource: Resource path for display
        """
        if result.get('_format') == 'dot':
            ImportsRenderer._render_dot(result)
            return
        if format == 'json':
            print_json_result(result)
            return

        for line in meta_warning_lines(result):
            print(line)

        # verbose from the query (detail=full) takes precedence over caller arg
        verbose = result.get('verbose', verbose)

        # Text format with progressive disclosure
        if 'type' in result:
            result_type = result['type']
            if result_type == 'unused_imports':
                ImportsRenderer._render_unused_imports(result, verbose)
            elif result_type == 'circular_dependencies':
                ImportsRenderer._render_circular_dependencies(result, verbose)
            elif result_type == 'layer_violations':
                ImportsRenderer._render_layer_violations(result, verbose)
            elif result_type == 'fan_in_ranking':
                ImportsRenderer._render_fan_in(result, resource)
            elif result_type == 'entrypoints':
                ImportsRenderer._render_entrypoints(result, resource)
            elif result_type == 'components':
                ImportsRenderer._render_components(result, resource)
            elif result_type in ('module_importers', 'importer_summary'):
                ImportsRenderer._render_importers(result, resource, verbose)
            elif result_type == 'external_packages':
                ImportsRenderer._render_external(result, resource, verbose)
            else:
                ImportsRenderer._render_import_summary(result, resource)
        else:
            print_json_result(result)

    @staticmethod
    def render_element(result: dict, format: str = 'text') -> None:
        """Render file-specific imports.

        Args:
            result: Element dict from ImportsAdapter.get_element()
            format: Output format ('text', 'json')
        """
        if format == 'json':
            print_json_result(result)
            return

        # Text format - file imports
        print(f"Imports for: {result.get('file', 'unknown')}")
        imports = result.get('imports', [])
        if imports:
            for imp in imports:
                print(f"  • {imp['module']} (line {imp['line']})")
        else:
            print("  No imports found")


from ..analyzers.imports.base import get_all_extensions, get_supported_languages  # noqa: E402


# ── BACK-489 P1: parallel per-file extraction ───────────────────────────────
def _path_display(base_path: Path) -> Callable[[Optional[str]], Optional[str]]:
    """Every path an imports answer prints, spelled from the requested directory (a file target's own
    directory): the requested file is named (BACK-1488), a file under the directory is relative to it,
    and any other file is spelled ``../`` from it. That covers a sibling of a file target (BACK-2183), a
    file outside the requested path under scope=root (``../tests/test_x.py``) and a target outside a
    pinned ``&root=`` or a ``&scope=path`` scan root (BACK-2184, BACK-2157), which fell back to the host
    path. Only a path on another Windows drive, which has no relative spelling, is printed as given."""
    base_dir = base_path if base_path.is_dir() else base_path.parent

    def rel(value: Optional[str]) -> Optional[str]:
        if not value:
            return value
        shown = to_relative_display(value, base_dir)
        if not os.path.isabs(shown):
            return to_posix(shown)  # the string: a PurePath's as_posix() keeps a backslash on POSIX
        try:
            return to_posix(os.path.relpath(value, base_dir))
        except ValueError:  # another drive on Windows
            return shown
    return rel


def _spell_metadata_paths(metadata: Dict[str, Any],
                          rel: Callable[[Optional[str]], Optional[str]]) -> Dict[str, Any]:
    """The answer's copy of ``get_metadata()`` with its file lists spelled as the rows are (BACK-2185).

    ``get_metadata()`` keeps absolute ``files_failed``/``files_lost`` for its library readers
    (overview://, the architecture diff), which spell them against their own base; the answer printed
    them as host paths. ``extraction_diagnostics`` keys arrive relative to the target where they can
    be (``rel`` reads such a key from the same directory) and absolute otherwise."""
    for key in ('files_failed', 'files_lost'):
        if isinstance(metadata.get(key), list):
            metadata[key] = [rel(path) or path for path in metadata[key]]
    if isinstance(metadata.get('extraction_diagnostics'), dict):
        metadata['extraction_diagnostics'] = {
            rel(path) or path: causes for path, causes in metadata['extraction_diagnostics'].items()}
    return metadata


def _relativize_importer_paths(result: Dict[str, Any], rel: Callable[[Optional[str]], Optional[str]]) -> None:
    """The importer views (BACK-1054) name every file relative to the requested directory (a file
    target's own directory), as depends:// names them relative to its root."""
    if result.get('target'):
        result['target'] = rel(result['target'])
    for row in result.get('importers', []):
        row['file'] = rel(row['file'])
    for entry in result.get('entries', []):
        entry['file'] = rel(entry['file'])
        entry['importers'] = sorted(cast(str, rel(f)) for f in entry['importers'])


def _relativize_import_dicts(imports: List[Dict[str, Any]], rel: Callable[[Optional[str]], Optional[str]],
                             roots: Tuple[Path, Optional[Path]]) -> None:
    """``file`` and ``resolved`` of formatted import statements, and an absolute ``module`` in the
    project (under the requested path's directory or the scan root, ``roots``): a folded PHP constant
    include keeps its host path as the module, spelled as the ?importers=FILE row does. A module the
    author wrote absolute outside the project is source text, not a host path of ours, and is
    reported as written."""
    base_path, scan_root = roots
    project = (base_path if base_path.is_dir() else base_path.parent, scan_root)
    for imp in imports:
        if imp.get('file'):
            imp['file'] = rel(imp['file'])
        if imp.get('resolved'):
            imp['resolved'] = rel(imp['resolved'])
        module = imp.get('module')
        if module and os.path.isabs(module) and any(
                resolution.path_is_under(Path(module), where) for where in project if where):
            imp['module'] = rel(module)


def _relativize_imports_paths(result: Dict[str, Any], base_path: Path, scan_root: Optional[Path] = None) -> None:
    """Spell the file-path fields of a view's data with ``_path_display`` (the envelope's metadata
    and warnings are spelled in ``_build_response``). The raw structures get_structure() serializes
    to JSON leaked absolute host paths (analyst's filesystem layout/username), same gap as
    overview.py's `_relativize_paths` / deps.py's `_relativize_deps_paths` (BACK-1194 follow-up).
    BACK-1212. Mutates in place; dispatches on result['type'] since get_structure() returns a
    different shape per query param; the text renderers print what this leaves.
    """
    rel = _path_display(base_path)

    def relativize_import_dicts(imports: List[Dict[str, Any]]) -> None:
        _relativize_import_dicts(imports, rel, (base_path, scan_root))

    result_type = result.get('type')
    if result_type == 'imports':
        files = result.get('files')
        if isinstance(files, dict):
            relativized_files = {}
            for file_path, entries in files.items():
                relativize_import_dicts(entries)
                relativized_files[rel(file_path)] = entries
            result['files'] = relativized_files
    elif result_type == 'unused_imports':
        relativize_import_dicts(result.get('unused', []))
    elif result_type in ('fan_in_ranking', 'entrypoints'):
        # Every entry and component carries these keys; rel() leaves an empty value as it is.
        for entry in result.get('entries', []):
            entry['file'] = rel(entry['file'])
    elif result_type == 'components':
        for component in result.get('components', []):
            component['component'] = rel(component['component'])
            component['top_bridge'] = rel(component['top_bridge'])
    elif result_type in ('module_importers', 'importer_summary'):
        _relativize_importer_paths(result, rel)
    elif result_type == 'circular_dependencies':
        for key in ('cycles', 'cycle_paths'):
            groups = result.get(key)
            if groups:
                result[key] = [[rel(fp) for fp in group] for group in groups]
    # 'layer_violations' already relativizes (to_posix + relative_to
    # project_root in _format_violations); 'imports_error' has no file fields.


def _typed_params(params: Any) -> QueryParams:
    """Typed (subcommand) parameters as the URI spells them: an unset flag or option (False or None,
    the declared default) is absent and a set flag is True. A bare ``--importers`` binds True
    (its CliBinding const), as a bare ``?importers`` does."""
    items = list(params.peek_items() if isinstance(params, QueryParams) else dict(params).items())
    if isinstance(params, QueryParams) and not any(v is None or v is False for _k, v in items):
        return params
    typed = QueryParams()
    for key, value in items:
        if value is None or value is False:
            continue
        typed[key] = True if key in _FLAG_NAMES else value
    return typed


def _scan_root_of(params: Any, target_path: Path) -> resolution.ScanRoot:
    """Where a request resolves: the requested path itself under ``&scope=path``, else the project
    root the shared climb finds (``resolution.choose_scan_root``: ``&root=``, markers, the inferred subtree)."""
    if _SCOPE.read(params) == SCOPE_PATH:  # root requires scope=root, refused before the build (BACK-2697)
        return resolution.ScanRoot(target_path, 'path')
    return resolution.choose_scan_root(target_path, params.get(_ROOT.name))  # a read: the build applies it


def _usage_rejection(result: Dict[str, Any]) -> bool:
    """A request the caller got wrong (a target that matches nothing): usage, exit 2."""
    return result.get('usage') is True and 'error' in result


# The views whose rows are findings: `--fail-on findings` exits 1 when the answer has one (BACK-1054
# slice S4: deps' gate over cycles and unused imports, on the imports views it composed).
_FINDINGS_VIEWS = frozenset({'circular_dependencies', 'unused_imports', 'layer_violations'})

# The view selectors, in the precedence get_structure applies; a request selects at most one (D18,
# Scott 2026-11-14, as Calls takes one mode). The answer type each selects.
_VIEW_SPECS = (_IMPORTERS, _UNUSED, _CIRCULAR, _VIOLATIONS, _SORT, _ENTRYPOINTS, _COMPONENTS, _EXTERNAL)
_VIEW_TYPES = {'importers': 'importer_summary', 'unused': 'unused_imports', 'circular': 'circular_dependencies',
               'violations': 'layer_violations', 'sort': 'fan_in_ranking', 'entrypoints': 'entrypoints',
               'components': 'components', 'external': 'external_packages'}


def _selected_views(params: Any) -> List[str]:
    """The views a request selects, bound or prepared, read without counting any key as applied: a flag
    selects when it is on (``_selects``), importers and sort when supplied."""
    supplied = dict(peek_query_items(params))
    return [spec.name for spec in _VIEW_SPECS
            if (_selects(supplied.get(spec.name)) if spec.type == 'boolean' else supplied.get(spec.name) is not None)]


# The views that answer from the statements of the path's own files: the build reads no others (BACK-2440).
_PATH_ONLY_VIEWS = frozenset({'external_packages', 'unused_imports'})


# The parameters the build reads (where it resolves, under which file cap): one build, one value.
_BUILD_KEYS = (_SCOPE.name, _ROOT.name, _SCAN_LIMIT.name)


def analyzed_import_files(result: Dict[str, Any]) -> int:
    """Files the scan read and analyzed (COMMAND_MODEL 'Total loss'): scanned, less those lost to a dead worker and
    those that failed outright (unreadable). A file parsed only through error recovery is also in ``files_failed`` but
    was read: partial input, counted as analyzed ('Degraded input')."""
    meta = result.get('meta') or {}
    scanned = meta.get('scanned_files')
    if not isinstance(scanned, int):
        return 0
    recovered = sum(int(w.get('count') or 0) for w in meta.get('warnings') or []
                    if isinstance(w, dict) and w.get('type') == PARSE_RECOVERED)
    unread = max(0, int(meta.get('files_failed_count') or 0) - recovered)
    return scanned - int(meta.get('files_lost_count') or 0) - unread


def _incomplete(result: Dict[str, Any]) -> bool:
    """Whether an imports answer is short of its input: a file parsed with errors or lost to a dead
    worker, a walk the file cap cut short, a directory it could not list (D6: exit 3)."""
    metadata = result.get('meta') or {}
    if metadata.get('files_failed_count') or metadata.get('files_lost_count'):
        return True
    if (metadata.get('scan_budget') or {}).get('capped'):
        return True
    return lost_evidence((result.get('meta') or {}).get('warnings'))


@register_adapter('imports')
@register_renderer(ImportsRenderer)
class ImportsAdapter(ResourceAdapter):
    """Analyze import relationships in codebases."""

    # Names a path and selects an analysis (COMMAND_MODEL rule 2): its request is `reveal NOUN TARGET --flags`; the
    # scheme and its query-string options are retired spellings of it (D20, BACK-2716).
    ANALYSIS_ONLY = True
    HELP_CLUSTER = 'Code Analysis'

    LEGACY_INIT = False  # canonical (resource, query) signature — BACK-907
    # --head/--tail/--range cut the module rows of ?importers (and the other ranked views) and say so;
    # a directory ?importers answer is one row per module with ALL its importers, so this is the
    # bound on a corpus with hundreds of thousands of edges (swift), not a per-edge cap (BACK-2192).
    BUDGET_LIST_FIELD = 'entries'
    RESOURCE_IS_PATH = True  # a nonexistent path is an error, not an empty result (BACK-1321)
    # --verbose is the legacy word verbose of detail (rule 4); --limit binds limit, 0 exactly (zero_policy='all').
    CLI_QUERY_FLAGS = {'limit': 'limit={value}',
                       **respect_gitignore_flag()}

    # D6 (BACK-1054): imports is a declared command, so a usage error exits 2 and an incomplete
    # analysis (a file parsed with errors or lost, a capped walk, a lost directory) exits 3.
    # --fail-on findings exits 1 when a findings view (_FINDINGS_VIEWS) has a row (slice S4).
    RESULT_TYPE = 'imports'
    FINDINGS_POLICIES = ('none', 'findings')
    DEFAULT_FAIL_ON = 'none'
    RESOURCE_SPEC = ResourceSpec(uri_codec='existing-path-first')
    PARAM_SPECS = PARAM_SPECS
    # api.query binds typed keywords through PARAM_SPECS like the URI query (BACK-2620): a declared
    # keyword answers as its URI spelling does, an undeclared one raises TypeError.
    BOUND_QUERY_CALL = True

    @staticmethod
    def validate_request(params, args):
        """--fail-on findings gates the findings views only (_FINDINGS_VIEWS): the default, ranking,
        component, entry-point, external and importers views have no findings verdict, so the gate
        could never fire and a CI run that forgot --circular passed (BACK-2528)."""
        if vars(args).get('fail_on') != 'findings':
            return
        keys = dict(peek_query_items(params))  # validating is not reading
        if _IMPORTERS.name not in keys and any(_selects(keys.get(spec.name))
                                               for spec in (_UNUSED, _CIRCULAR, _VIOLATIONS)):
            return
        raise RequestValidationError(
            '--fail-on findings has no verdict to gate in this view: imports gates --circular, --unused '
            'and --violations (exit 1 when the answer has a row); add one, or drop --fail-on')

    def __init__(self, resource: str = '.', query: Optional[str] = None, *,
                 params: Optional[Any] = None, parse_extensions: Optional[frozenset] = None):
        """Initialize imports adapter.

        Args:
            resource: Directory or file path to analyze (e.g., 'src', '/abs/path')
            query: Query string portion (e.g., 'unused', 'circular=true')
            params: the subcommand's typed parameters (a flag left off is not supplied)
            parse_extensions: the extensions the walk keeps and parses, for a caller with its own
                build (depends://, a file target's own family: BACK-525 layer 4, BACK-1054 S6); None
                keeps every extension with an extractor plus recognized code without one (counted
                for the coverage warning, and against the file cap)
        """
        path = resource
        self.analysis = ImportAnalysis()
        # Populated only when _build_graph is called with collect_structures=True
        # (reveal architecture) — per-file AST structures from the shared walk.
        self._structures: List[Dict[str, Any]] = []
        # Handle both absolute and relative paths:
        # - netloc component from URI parsing (imports://relative/path → 'relative/path')
        # - absolute path (imports:///absolute/path → '/absolute/path')
        self._target_path: Optional[Path] = Path(path).resolve() if path else None
        # Every transport binds through PARAM_SPECS: aliases normalize, values validate once (BACK-2620).
        params = bound_constructor_params(PARAM_SPECS, query, params)
        self._query_params = params
        self.query_params = self._query_params  # the name the declared route reads (D6)
        self._local_names_cache: Optional[frozenset] = None  # BACK-1190, lazy
        # A walk that hid every candidate says so (BACK-2065); set by _build_graph.
        self._scope_hidden: Optional[WarningEntry] = None
        self._unread_excluded: Optional[WarningEntry] = None  # --exclude left sources unread (BACK-2949)
        # Where _build_graph resolved and under which file cap (BACK-1054).
        self._scan: Optional[resolution.ScanRoot] = None
        self._test_layout: Optional[TestLayout] = None
        self._walked: Tuple[Path, ...] = ()
        self._built_path_only = False  # the build read the path's own files alone (BACK-2440)
        self._scan_budget = ScanBudget(_SCAN_LIMIT.default)
        self._parse_extensions = parse_extensions

    @staticmethod
    def result_type_for(params: Any) -> str:
        """The answer type the query selects, in get_structure's precedence (the path decides
        between the two ?importers types: ``result_type_at``)."""
        views = _selected_views(params) if not isinstance(params, str) else []
        # A rejected two-view request is typed by the first in precedence.
        return _VIEW_TYPES[views[0]] if views else 'imports'

    @classmethod
    def result_type_at(cls, params: Any, path: str) -> str:
        kind = cls.result_type_for(params)
        if kind != 'importer_summary':
            return kind
        named = dict(_typed_params(params).peek_items()).get('importers')
        target = Path(path).expanduser()
        if isinstance(named, str):
            base = target if target.is_dir() else target.parent
            found = _named_candidates(named, base, _scan_root_of(_typed_params(params), base.resolve()).root)
            target = found[0] if len(found) == 1 else base
        return 'module_importers' if target.is_file() else 'importer_summary'

    @staticmethod
    def public_diagnostic(result: Dict[str, Any]) -> Optional[str]:
        return str(result['error']) if _usage_rejection(result) else None

    @staticmethod
    def execution_facts(result: Any):
        from ..utils.results import (AnalysisCompleteness, FailureCause, failure_execution_facts, loss_completeness,
                                     result_execution_facts)
        if not isinstance(result, dict):
            return result_execution_facts(result, completeness=AnalysisCompleteness.FAILED)
        if _usage_rejection(result):
            return failure_execution_facts(FailureCause.INVALID_REQUEST)
        state = loss_completeness(_incomplete(result), analyzed_import_files(result))
        findings = result.get('type') in _FINDINGS_VIEWS and bool(result.get('count'))
        return result_execution_facts(result, completeness=state, findings=findings)

    def get_structure(self) -> Dict[str, Any]:
        """Analyze imports in directory or file: the view the constructor-bound parameters select.

        Returns:
            Dictionary with import analysis results
        """
        target_path = self._target_path or Path('.').resolve()
        query_params = self._query_params
        self._target_path = target_path

        if not target_path.exists():
            return self._build_response('imports_error', error=f"Path not found: {target_path}")

        # Extract imports and build graph
        self._build_graph(target_path)
        return self._present(query_params)

    def analyze(self) -> ImportAnalysis:
        """Build the graph this request resolves (its root, file cap and extension family) and return
        it unpresented, for a presenter with its own answer shape over the one engine (depends://,
        BACK-1054 S6). ``scan`` and ``scope_hidden`` describe this build; on a cache hit the
        analysis is shared, so a caller reads it and never changes it."""
        target_path = self._target_path or Path('.').resolve()
        self._target_path = target_path
        self._build_graph(target_path)
        return self.analysis

    @property
    def scan(self) -> Optional[resolution.ScanRoot]:
        """Where the last build resolved (None before one)."""
        return self._scan

    @property
    def scope_hidden(self) -> Optional[WarningEntry]:
        """What the last build's walk hid from the request's focus, judged by this request's walk
        (BACK-2065), never read from a cached build."""
        return self._scope_hidden

    def get_view(self, query: str) -> Dict[str, Any]:
        """Another view of the graph ``get_structure()`` built, without building it again: a
        composer that shows several views side by side reads them from one build (deps:// shows
        the default view, ?circular and ?unused, BACK-1054). ``query`` chooses the view and how it
        counts (``&lazy``, ``&tests``, ``&top``...); a parameter that would change the build
        (``&scope``, ``&root``, ``&scan-limit``) must equal the built one, else ValueError."""
        params = bind_declared_params(PARAM_SPECS, query or '', transport='uri')
        changed = [key for key in _BUILD_KEYS
                   if dict(params.peek_items()).get(key) != dict(self._query_params.peek_items()).get(key)]
        if changed:
            raise ValueError(f'get_view cannot change the build ({", ".join(changed)}): construct another adapter')
        target_path = self._target_path or Path('.').resolve()
        if not target_path.exists():
            return self._build_response('imports_error', error=f"Path not found: {target_path}")
        if self.analysis.graph is None:
            raise ValueError('get_view reads the graph get_structure() builds, and none was built')
        if self._built_path_only and self.result_type_for(params) not in _PATH_ONLY_VIEWS:
            raise ValueError('get_view needs the whole graph for this view, and --external and --unused build '
                             "the path's files only: construct another adapter")
        self._query_params = self.query_params = params
        return self._present(params)

    def _path_only(self) -> bool:
        """Whether the request's view is about the path's own files alone (``_PATH_ONLY_VIEWS``)."""
        return self.result_type_for(self._query_params) in _PATH_ONLY_VIEWS

    def _present(self, query_params: Any) -> Dict[str, Any]:
        """The answer the query asks for, from the built graph, with paths as the request spelled them."""
        target_path = self._target_path or Path('.').resolve()
        result = self._format_view(query_params)
        _relativize_imports_paths(result, target_path, self._scan.root if self._scan else None)
        # Read where the view draws: on any other view the key is unread, and says so.
        if result.get('type') == 'importer_summary' and _FORMAT.read(query_params) == 'dot':
            result['_format'] = 'dot'
        # Read where the view expands: on any other view the flag is unread, and says so.
        if result.get('type') in _VERBOSE_VIEW_TYPES and _DETAIL.read(query_params) == 'full':
            result['verbose'] = True
        return result

    def _format_view(self, query_params: Any) -> Dict[str, Any]:
        """The one view the query asks for, in precedence order (?importers first, BACK-1054)."""
        importers = _IMPORTERS.read(query_params)
        if importers is not None:
            result = self._format_importers(importers)
        elif _selects(query_params.get(_UNUSED.name)):
            result = self._format_unused()
        elif _selects(query_params.get(_CIRCULAR.name)):
            result = self._format_circular()
        elif _selects(query_params.get(_VIOLATIONS.name)):
            result = self._format_violations()
        elif query_params.get(_SORT.name) is not None:
            result = self._format_fan_in()
        elif _selects(query_params.get(_ENTRYPOINTS.name)):
            result = self._format_entrypoints()
        elif _selects(query_params.get(_COMPONENTS.name)):
            result = self._format_components()
        elif _selects(query_params.get(_EXTERNAL.name)):
            result = self._format_external()
        else:
            result = self._format_all()
        return result

    def get_element(self, element_name: str, **kwargs) -> Optional[Dict[str, Any]]:
        """Get imports for a specific file.

        Args:
            element_name: File name (e.g., 'main.py')
            **kwargs: Additional parameters

        Returns:
            Dictionary with imports for that file
        """
        if not self.analysis.graph:
            return None

        # Find matching file
        for file_path, imports in self.analysis.graph.files.items():
            if file_path.name == element_name:
                return {
                    'file': str(file_path),
                    'imports': [self._format_import(stmt) for stmt in imports],
                    'count': len(imports)
                }

        return None

    def integrity_warnings(self, base: Optional[Path] = None, *,
                           spell: Optional[Callable[[Optional[str]], Optional[str]]] = None) -> List[WarningEntry]:
        return import_diagnostics.integrity_warnings(self.analysis, base, spell=spell)

    def get_metadata(self, failures: str = 'scan') -> Dict[str, Any]:
        return self._analysis_view().get_metadata(failures=failures)

    def _scan_budget_dict(self) -> Dict[str, Any]:
        return self._analysis_view()._scan_budget_dict()

    def _row_files(self, graph: ImportGraph) -> set:
        return self._analysis_view()._row_files(graph)

    def _cycle_groups(self, graph: ImportGraph) -> List[List[Path]]:
        return self._analysis_view()._cycle_groups(graph)

    @staticmethod
    def get_schema() -> Dict[str, Any]:
        """Get machine-readable schema for imports:// adapter.

        Returns JSON schema for AI agent integration.
        """
        return {
            'adapter': 'imports',
            'description': 'Import graph analysis for detecting unused imports, circular dependencies, and layer violations',
            'uri_syntax': 'reveal imports <path> [--unused|--circular|--violations|--importers|--sort=-fan-in]',
            'query_params': param_schema(PARAM_SPECS),
            'elements': {},
            'cli_flags': ['--verbose'],
            'execution_policy': {'default_fail_on': ImportsAdapter.DEFAULT_FAIL_ON,
                                 'fail_on': list(ImportsAdapter.FINDINGS_POLICIES)},
            'supports_batch': False,
            'supports_advanced': False,
            'supported_languages': get_supported_languages(),
            'output_types': _SCHEMA_OUTPUT_TYPES,
            'example_queries': _SCHEMA_EXAMPLE_QUERIES,
            'notes': _SCHEMA_NOTES,
        }

    @staticmethod
    def get_help() -> Dict[str, Any]:
        """Get help documentation for imports:// adapter.

        Help data loaded from reveal/adapters/help_data/imports.yaml
        to improve consistency and maintainability.
        """
        help_data = load_help_data('imports') or {}
        # Add dynamic supported languages to help data
        if help_data:
            help_data['supported_languages'] = get_supported_languages()
        return help_data

    def _build_graph(self, target_path: Path, on_file_processed: Optional[Callable[[Path], None]] = None,
                     collect_structures: bool = False) -> None:
        """Build through the public analysis operation, then retain only this request's state."""
        self._scan = scan = _scan_root_of(self._query_params, target_path)
        self._test_layout = TestLayout.for_path(target_path, fallback_root=scan.root,
                                                root_override=scan.override_used)
        from ..config import RevealConfig
        self._test_layout = RevealConfig.get(self._test_layout.anchor).apply_test_layout(self._test_layout)
        self._scan_budget = ScanBudget(_SCAN_LIMIT.read(self._query_params))
        supported = self._parse_extensions if self._parse_extensions is not None else frozenset(get_all_extensions())
        code = frozenset() if self._parse_extensions is not None else get_code_extensions()
        if target_path.is_file():
            reroot_exclusions(scan.root, keep=target_path.resolve())
        reader = None
        if collect_structures:
            from .ast.analysis import analyze_file_outcome
            reader = analyze_file_outcome
        # Under &scope=path the path bounds what is read; module paths still resolve from its project.
        above = (import_analysis.subtree_scope(scan.root).resolve_root
                 if scan.source == 'path' else None)
        built = import_analysis.analyze(import_analysis.ScanScope(
            scan.root, supported, code, cap=self._scan_budget.limit, resolve_root=above,
            focus=None if scan.root == target_path else target_path,
            focus_only=self._path_only() and scan.root != target_path),
            on_file_processed=on_file_processed, structure_reader=reader)
        self.analysis = built.analysis
        self._structures = built.structures
        self._walked = built.files.candidates
        self._built_path_only = self._path_only()
        self._scope_hidden = hidden_entries_warning(built.files.hidden, built.files.analyzed)
        self._unread_excluded = unread_excluded_warning(scan.root, supported)

    @staticmethod
    def _discover_candidate_files(target_path: Path, supported_exts: frozenset, code_exts: frozenset, *,
                                  traversal_failures=None, hidden=None):
        """Compatibility discovery entry point; the service owns the walk."""
        files = import_analysis.discover(import_analysis.ScanScope(target_path, supported_exts, code_exts))
        if traversal_failures is not None:
            traversal_failures.extend(files.traversal_failures)
        if hidden is not None:
            hidden.update(files.hidden)
        return list(files.candidates), files.index

    def _analysis_view(self, *, include_top: bool = False) -> ImportView:
        target = self._target_path
        scan = self._scan
        lazy = self._query_params.get(_LAZY.name)
        top = _LIMIT.read(self._query_params) if include_top else None
        return ImportView(self.analysis, target, scan, self._scan_budget.limit,
                          lazy=None if lazy is None else _LAZY.validate(lazy),
                          tests=_TESTS.read(self._query_params), scope=_SCOPE.read(self._query_params),
                          top=int(top) if top else None, test_layout=self._test_layout,
                          path_only=self._path_only(), walked=self._walked)

    def _build_response(self, response_type: str, *, failures: str = 'scan', **data_fields) -> Dict[str, Any]:
        """Build standardized adapter response with common structure.

        Args:
            response_type: Type of response (e.g., 'imports', 'unused_imports')
            **data_fields: Data fields to include in response

        Returns:
            Standardized response dict with contract_version, type, source, etc.
        """
        display = self._display()
        # A lost directory, then the files this answer counts as failed (files_failed_count), each
        # under its cause: every view discloses the loss its exit 3 reports, once (BACK-2524).
        warnings = [warning for warning in self.integrity_warnings(spell=display)
                    if warning.get('type') == 'analysis_incomplete']
        view = self._analysis_view()
        within = view._in_scope if failures == 'target' else None
        warnings.extend(file_loss_warnings(self.analysis, spell=display, within=within))
        if self._scope_hidden:
            warnings.append(self._scope_hidden)
        warnings.extend(self._scan_warnings())
        if self._unread_excluded and response_type in _JUDGES_OTHER_FILES:
            warnings.append(self._unread_excluded)
        warnings.extend(self._coverage_caveats(response_type, data_fields))
        response: Dict[str, Any] = dict(ResultBuilder.create(
            result_type=response_type,
            source=str(self._target_path),
            source_type='directory' if self._target_path and self._target_path.is_dir() else 'file',
            contract_version=CONTRACT_VERSION,
            data=data_fields,
            warnings=warnings,
        ))
        raw_metadata = self.get_metadata() if failures == 'scan' else self.get_metadata(failures=failures)
        metadata = _spell_metadata_paths(raw_metadata, display)
        response['meta'].update(metadata)
        from ..capabilities import capability_tiers_for_files
        response['meta']['capability_tier'] = capability_tiers_for_files(
            'imports', view.counted_files())
        failed = metadata.get('files_failed')
        if isinstance(failed, list):
            # get_metadata keeps the first 50 paths; the count is exact (BACK-1551).
            note_truncation(response, 'meta.files_failed', len(failed),
                            metadata['files_failed_count'], 'auto_cap',
                            hint='the first 50 by path; files_failed_count is exact')
        return response

    def _display(self) -> Callable[[Optional[str]], Optional[str]]:
        """How this answer spells a path (``_path_display``): every view's rows and its envelope."""
        return _path_display(self._target_path or Path('.').resolve())

    def _lazy_mode(self, default: str) -> Tuple[str, bool]:
        """The &lazy value this view applies, and whether it is the view's ``default``."""
        raw = self._query_params.get(_LAZY.name)  # a read: the view applies it
        return (default, True) if raw is None else (_LAZY.validate(raw), False)

    def _graph(self) -> ImportGraph:
        return self._analysis_view()._graph()

    def _edges(self, default: str, keep: Optional[Path] = None) -> ImportGraph:
        return self._analysis_view()._edges(default, keep)

    def outside_root_edge_count(self) -> int:
        return self._analysis_view().outside_root_edge_count()

    def _tests_excluded(self) -> bool:
        return self._analysis_view()._tests_excluded()

    def _scope_is_root(self) -> bool:
        return self._analysis_view()._scope_is_root()

    def _base_dir(self) -> Path:
        return self._analysis_view()._base_dir()

    def _in_scope(self, path: Path) -> bool:
        return self._analysis_view()._in_scope(path)

    def _resolved_at(self, cycles: bool = False) -> import_analysis.ResolvedAt:
        return self._analysis_view()._resolved_at(cycles)

    def _edge_rule(self, default: str, subject: str, *, tests_counted: bool = True,
                   cycles: bool = False, rows: Optional[str] = None) -> Dict[str, Any]:
        return self._analysis_view()._edge_rule(default, subject, tests_counted=tests_counted, cycles=cycles,
                                                rows=rows)

    def _format_all(self) -> Dict[str, Any]:
        """Format all imports (default view)."""
        if not self.analysis.graph:
            return {'imports': []}

        view = self._analysis_view()
        imports_by_file = {
            str(file_path): [self._format_import(stmt) for stmt in imports]
            for file_path, imports in self.analysis.graph.files.items() if view._in_scope(file_path)
        }

        return self._build_response(
            'imports', failures='target', files=imports_by_file,
            edge_rule=view._edge_rule(LAZY_EXCLUDE, 'Cycles Found uses static imports between', cycles=True))

    def _format_fan_in(self) -> Dict[str, Any]:
        data = self._analysis_view(include_top=True).fan_in()
        response = self._build_response('fan_in_ranking', **data)
        note_truncation(response, 'entries', len(data['entries']), data['total'], 'limit', hint=_LIMIT_HINT)
        return response

    def _format_entrypoints(self) -> Dict[str, Any]:
        data = self._analysis_view().entrypoints()
        own = data.pop('metadata', {})
        response = self._build_response('entrypoints', **data)
        meta = response['meta']  # the view's own warnings join the scan's, which say what was lost (BACK-3296)
        meta.update({**own, 'warnings': [*meta.get('warnings', []), *own.get('warnings', [])]})
        return self._limited(response, 'entries')

    def _limited(self, response: Dict[str, Any], *fields: str) -> Dict[str, Any]:
        """--limit applied to each list of a view's rows; the counts beside them stay whole (BACK-2947)."""
        if _LIMIT.name not in dict(peek_query_items(self._query_params)):
            return response  # peeked, not read: a composing noun's own cap (deps --top) is not used up by a view without one
        limit = _LIMIT.read(self._query_params) or 0
        for field in fields if limit else ():
            cap_list(response, field, limit, _LIMIT_HINT, label='cycles' if field == 'cycle_paths' else None)
        return response

    def text_row_caps(self, result: Dict[str, Any]) -> Dict[str, int]:
        """The detail views print a few rows until --detail full; the rest list one row per file or directory."""
        return {} if result.get('verbose') else _TEXT_VIEW_ROWS.get(str(result.get('type')), {})

    def _format_components(self) -> Dict[str, Any]:
        return self._limited(self._build_response('components', **self._analysis_view().components()), 'components')

    def _format_external(self) -> Dict[str, Any]:
        """The package table of the imports under the path (``classify.package_table``; deps://
        computed it in its text renderer only, BACK-1054): uses per unresolved and stdlib package."""
        if not self.analysis.graph:
            return self._build_response('external_packages', external_packages=[], stdlib_packages=[],
                                        internal_imports=0, total_imports=0, total_files=0, top_importers=[])
        view = self._analysis_view()
        excluded = view._tests_excluded()
        files = {str(path): [self._format_import(stmt) for stmt in imports]
                 for path, imports in self.analysis.graph.files.items()
                 if view._in_scope(path) and not (excluded and view.is_test(path))}
        table = package_table(files, view._base_dir())
        languages = table['external_package_languages']
        response = self._build_response(
            'external_packages', failures='target',
            total_imports=table['total_imports'], total_files=table['total_files'],
            internal_imports=table['relative_count'],
            external_packages=[{'package': name, 'uses': uses, 'languages': languages.get(name, [])}
                               for name, uses in table['external_packages']],
            stdlib_packages=[{'package': name, 'uses': uses} for name, uses in table['stdlib_packages']],
            top_importers=[{'file': row['file'], 'imports': row['count']} for row in table['top_importers']],
        )
        assert view.test_layout is not None
        response['meta']['test_scope'] = view.test_scope()
        return self._limited(response, 'external_packages', 'stdlib_packages')

    def _format_unused(self) -> Dict[str, Any]:
        """Judge local names, from the path's own files (``_PATH_ONLY_VIEWS``)."""
        if not self.analysis.graph:
            return {'unused': []}

        view = self._analysis_view()
        unused = [(stmt, names) for stmt, names in
                  self.analysis.graph.find_unused_imports(self.analysis.symbols_by_file)
                  if view._in_scope(stmt.file_path)]

        # `unused_names` narrows a partly-used `from x import a, b` to the names
        # actually unused (BACK-1066); `count` is statements, like `unused`.
        return self._limited(self._build_response(
            'unused_imports', failures='target',
            unused=[{**self._format_import(stmt), 'unused_names': names} for stmt, names in unused],
            count=len(unused)
        ), 'unused')

    def _format_circular(self) -> Dict[str, Any]:
        if self.analysis.graph is None:
            return {'cycles': []}
        return self._limited(self._build_response('circular_dependencies', **self._analysis_view().circular()),
                             'cycles', 'cycle_paths')

    def _format_violations(self) -> Dict[str, Any]:
        """Format violations of the layers the config declares."""
        layer_config = load_layer_config(self._target_path)

        if layer_config is None:
            return self._limited(self._build_response(
                'layer_violations',
                violations=[],
                count=0,
                note='Layer violation detection requires architecture.layers in a config file'
            ), 'violations')

        view = self._analysis_view()
        boundary = layer_root(self._target_path)
        scanned = [file for file in self.analysis.scanned_files if view._in_scope(file)]
        project_root = layer_config.prefix_root(scanned, self._target_path, boundary)
        violations = []

        # Sorted: an importer's imported files are a set, whose order followed the hash seed (BACK-3007).
        for from_file, to_files in sorted(view._edges(LAZY_INCLUDE).dependencies.items()):
            if not view._in_scope(from_file):
                continue
            for to_file in sorted(to_files):
                result = layer_config.check_import(from_file, to_file, project_root, boundary)
                if result is not None:
                    layer_name, reason = result
                    violations.append({
                        'from_file': to_posix(os.path.relpath(from_file, project_root)),
                        'to_file': to_posix(os.path.relpath(to_file, project_root)),
                        'layer': layer_name,
                        'reason': reason or f'{layer_name} layer violation',
                    })

        response = self._build_response(
            'layer_violations',
            violations=violations,
            count=len(violations),
            edge_rule=view._edge_rule(LAZY_INCLUDE, 'violations check static imports between'),
        )
        if not layer_config.covers(scanned, project_root):
            response['note'] = 'No scanned file belongs to a layer, so nothing was judged: layer paths are prefixes relative to PATH'
            note_warning(response, {'type': 'no_layer_matched', 'code': 'no_layer_matched', 'message': response['note']})
        return self._limited(response, 'violations')

    def _scan_warnings(self) -> List[WarningEntry]:
        """A refused ?root= (the climb decided instead) and a walk the file cap cut short."""
        warnings: List[WarningEntry] = []
        if self._scan is not None and self._scan.override_rejected:
            warnings.append(cast(WarningEntry, {
                'type': 'root_rejected', 'field': 'root',
                'message': f"{self._scan.override_rejected}; resolved at the scan root the climb found instead"}))
        record = self.analysis.resolution
        if record is not None and record.capped:
            warnings.append(cast(WarningEntry, {
                'type': 'scan_capped', 'field': _SCAN_LIMIT.name, 'limit': self._scan_budget.limit,
                'message': (f"the walk kept {self._scan_budget.limit:,} source files (scan-limit) and stopped: "
                            "files past the cap are neither importers nor rows, so counts can under-report; "
                            "raise --scan-limit N or narrow --root")}))
        return warnings

    def _coverage_caveats(self, response_type: str, data: Dict[str, Any]) -> List[WarningEntry]:
        """What a completed scan still cannot see (``analyzers/imports/caveats``), stated beside the
        answer in every format. depends:// and deps:// printed these; imports replaces both (BACK-2944)."""
        found: List[Tuple[str, str]] = []
        regime = detect_autoload_regime(self._target_path) if self._target_path else None
        record = self.analysis.resolution
        if regime:
            found.append(('autoload_regime', _autoload_regime_message(regime)))
        elif record is not None and response_type not in ('unused_imports', 'external_packages'):
            note = caveats.autoload_density(record)
            if note:
                found.append(('convention_autoload',
                              f"{note} Importer and fan-in counts may be significantly undercounted."))
        if response_type == 'unused_imports':
            not_checked = _unused_not_checked(self._analysis_view().counted_files())
            if not_checked:
                found.append(('unused_not_checked', unused_not_checked_line(not_checked).lstrip('⚠ ')))
        if response_type in ('module_importers', 'importer_summary') and not data.get('usage') and record is not None:
            found.extend(self._importer_caveats(data))
        return [cast(WarningEntry, {'type': kind, 'message': message}) for kind, message in found]

    def _importer_caveats(self, data: Dict[str, Any]) -> List[Tuple[str, str]]:
        """The caveats of an importer list alone: they qualify who is, or is not, listed."""
        found: List[Tuple[str, str]] = []
        if self._scan is not None and self._scan.inferred:
            found.append(('root_inferred', caveats.inferred_root(self._display()(str(self._scan.root)))))
        if not (data.get('importers') or data.get('entries')):
            note = caveats.unresolved_imports(self.analysis.resolution)
            if note:
                found.append(('unresolved_imports', note))
        if 'target' in data:
            note = caveats.module_level_only(Path(data['target']))
            if note:
                found.append(('module_level_importers', note))
        return found

    def _format_importers(self, importers: Any) -> Dict[str, Any]:
        """``?importers``: who imports what, from the edges every other view counts.

        A file (the requested file, or ``=FILE`` relative to the requested directory) lists each
        importer with the statement behind the edge (``resolution.ProjectResolution.edge_statements``),
        its scope and the cascade stage (via) that found it; a package-granularity language (Go)
        also counts importers of the file's directory (BACK-553). Otherwise every module under the
        path with at least one importer, with the sorted importers: the depends:// directory answer.
        """
        target = self._target_path or Path('.').resolve()
        if isinstance(importers, str):
            named, problem = self._named_importers_target(importers)
            if named is None:
                return self._build_response('importer_summary', error=problem, usage=True)
            target = named
        if target.is_file():
            return self._format_file_importers(target)
        view = self._analysis_view()
        graph = view._edges(LAZY_INCLUDE)
        entries = [
            {'file': str(f), 'fan_in': len(sources), 'importers': sorted(str(src) for src in sources)}
            for f, sources in graph.reverse_deps.items() if sources and view._in_scope(f)
            and (target == self._target_path or resolution.path_is_under(f, target))
        ]
        entries.sort(key=lambda e: (-cast(int, e['fan_in']), str(e['file'])))
        return self._capped_importers(
            'importer_summary', 'entries', entries, total=len(entries),
            edge_rule=view._edge_rule(LAZY_INCLUDE, 'importers are files whose static imports resolve here, among',
                                      rows=_SUMMARY_ROWS))

    def _capped_importers(self, response_type: str, key: str, rows: List[Dict[str, Any]],
                          **data: Any) -> Dict[str, Any]:
        """An importers answer with --limit applied to its rows (COMMAND_MODEL "Caps", BACK-2944):
        the counts in ``data`` are of every row. ``limit`` is carried when the request gave one, so the
        text renderer's default display cap yields to it."""
        limit = _LIMIT.read(self._query_params)
        shown = rows[:int(limit)] if limit else rows
        if limit is not None:
            data['limit'] = int(limit)
        data[key] = shown
        response = self._build_response(response_type, **data)
        note_truncation(response, key, len(shown), len(rows), 'limit', hint=_LIMIT_HINT)
        return response

    def _named_importers_target(self, name: str) -> Tuple[Optional[Path], str]:
        """The file or directory ``?importers=NAME`` names, or ``(None, why)``: a name that matches
        nothing is a usage error, never the directory summary (surface plan rule 9, BACK-2161).

        NAME is tried relative to the requested path and relative to the scan root or cwd; a name that
        exists under both and differs is ambiguous, and absolute paths are taken as given."""
        root = self._scan.root if self._scan else self._base_dir()
        found = _named_candidates(name, self._base_dir(), root)
        if len(found) == 1:
            return found[0], ''
        show = _path_display(self._base_dir())  # BACK-2250: the root is a host path in an error text
        if found:
            return None, (f'importers={name} is ambiguous: it names {" and ".join(str(show(str(f))) for f in found)}; '
                          'spell an absolute path to choose one')
        known = {os.path.relpath(f, root): f for f in self._edges(LAZY_INCLUDE).dependencies}
        near = difflib.get_close_matches(name, [to_posix(k) for k in known], n=3, cutoff=0.5)
        hint = f'; did you mean {", ".join(near)}?' if near else ''
        return None, f'importers={name} matched no file under requested directory ({to_relative_display(self._base_dir(), Path.cwd())}){hint}'

    def _format_file_importers(self, target: Path) -> Dict[str, Any]:
        graph = self._edges(LAZY_INCLUDE, keep=target)
        record = self.analysis.resolution
        statements = record.edge_statements if record is not None else {}
        rows = []
        # Importers count across the scan root (BACK-1054 Q1); the answer says how many sit outside the requested
        # path, so a reader asking about that path need not spot the '../' rows (BACK-2778).
        base, under = self._base_dir(), 0
        for src, key, stmt in resolution.file_importers(graph, statements, target):
            under += resolution.path_is_under(src, base)
            row: Dict[str, Any] = {'file': str(src), 'line': 0, 'module': '', 'names': [], 'type': 'unknown',
                                   'is_relative': False, 'alias': None}
            if stmt is not None:
                row.update({'line': stmt.line_number, 'module': stmt.module_name, 'names': stmt.imported_names,
                            'type': stmt.import_type, 'is_relative': stmt.is_relative, 'alias': stmt.alias})
            if row['module'] and os.path.isabs(row['module']):
                row['module'] = to_posix(os.path.relpath(row['module'], base))
            row['scope'] = sorted(s for s in graph.edge_scopes.get(key, ()) if s) or None
            row['via'] = sorted(graph.edge_via.get(key, ())) or None
            rows.append(row)
        return self._capped_importers(
            'module_importers', 'importers', rows, target=str(target), count=len(rows),
            count_under_path=under, count_outside_path=len(rows) - under,
            edge_rule=self._edge_rule(LAZY_INCLUDE, 'importers are files whose static imports resolve here, among',
                                      rows=_IMPORTER_ROWS))

    def _get_local_names(self) -> frozenset:
        """Local package names for the scanned root, computed once (BACK-1190)."""
        if self._local_names_cache is None:
            self._local_names_cache = local_package_names(self._target_path or Path('.'))
        return self._local_names_cache

    def _format_import(self, stmt: ImportStatement) -> Dict[str, Any]:
        """Format single import statement for output."""
        resolved = str(stmt.resolved_path) if stmt.resolved_path else None
        return {
            'file': str(stmt.file_path),
            'line': stmt.line_number,
            'module': stmt.module_name,
            'names': stmt.imported_names,
            'type': stmt.import_type,
            'is_relative': stmt.is_relative,
            'alias': stmt.alias,
            # BACK-1193: real in-tree file resolve_import() resolved this import
            # to, or None if it did not resolve. None is NOT a claim the module
            # is external/stdlib — it may also be an unresolved local (missing
            # file_index coverage, monorepo/load-path boundary).
            'resolved': resolved,
            # BACK-1190: 'intra_project' | 'stdlib' | 'unresolved' | 'unknown'.
            # Classified on resolution truth (above) first; a 'stdlib' verdict
            # requires a language-appropriate list -- Python's list is never
            # used as a fallback classifier for another language (BACK-1193).
            # BACK-2550: the in-tree verdict for an import without an edge is the one
            # the resolution pass recorded from the importing file's own inputs, not
            # a second ask from the scan root.
            'classification': classify_import(
                stmt.module_name, stmt.is_relative, resolved,
                family_for_path(str(stmt.file_path)), self._get_local_names(),
                is_intra=stmt.intra_verdict,
            ),
            # BACK-2091: why an edge is lazy. lazy: the import sits in a function or lambda body (--lazy counts it
            # as function-level); loader: it is a loader call (import(), require(), PHP require). None: the
            # language does not record it.
            'lazy': None if stmt.scope is None else stmt.scope == 'local',
            'loader': stmt.dynamic,
        }


__all__ = ['ImportsAdapter']
