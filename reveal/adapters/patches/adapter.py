"""patches:// adapter - scan tests for patch pressure."""

from __future__ import annotations

import os
import re
from dataclasses import replace
from pathlib import Path
from typing import Any, Dict, List, Optional

from reveal.adapters.base import ResourceAdapter, register_adapter, register_renderer
from reveal.reveal_types import CONTRACT_VERSION
from reveal.testability.patches import (group_patches, language_not_scanned_warning, no_scannable_tests_reason,
                                        scan_patches)
from reveal.utils.path_utils import TestLayout, to_posix
from reveal.utils.query_binding import bound_constructor_params, boolean_value, legacy_switch, switch_value
from reveal.utils.query_parser import (CliBinding, LegacySpelling, ParamSpec, ParamValueError, QueryParams, ResourceSpec,
                                       exclude_param, expression_list, legacy_slices, param_schema, peek_query_items,
                                       whole_number, where_param, param_cli_flags, respect_gitignore_flag,
                                       required_value)
from reveal.utils.results import lost_evidence, loss_completeness, note_known_limits, split_standing_limits, ResultBuilder, note_truncation, result_execution_facts
from reveal.utils.validation import require_path_exists

from ...rendering.adapters.patches import PatchesRenderer
from ...errors import NotApplicableError
from . import pressure
from .pressure import PRESSURE_SPECS, pressure_report, report_error


# The declaration `reveal patches` and patches:// are both generated from (BACK-2160). The default view is the raw
# scan of a test root; ?view=pressure is the pressure report (was testability://), whose path is the production
# root and whose test files are chosen by the shared is_test_path rule or the explicit --test-paths roots.
GROUPS = ('target', 'test', 'file')
VIEWS = (*GROUPS, 'pressure')  # the raw scan's grouping is a view (D20, BACK-2625); omitted is the target grouping


def _text(value: Any) -> str:
    return str(value)


# Digits with an optional all-zero fraction; '.0' is zero (BACK-2003).
_WHOLE_TEXT = re.compile(r'\s*([+-]?)(?=\d|\.0)(\d*)(?:\.0*)?\s*')


def _whole(value: Any) -> int:
    """whole_number for a URI value: '2' and '2.0' are accepted, '1.5' is not. Read as digits, not through
    float, which rounds '1.0000000000000000001' to 1 and a large integer to its neighbour (BACK-2942)."""
    if isinstance(value, str):
        match = _WHOLE_TEXT.fullmatch(value)
        if match is None:
            raise ValueError(f'{value!r} is not a whole number')
        value = int(match[1] + (match[2] or '0'))
    return whole_number(value)


# The answers each control is read by (COMMAND_MODEL "Applicability", BACK-2656): the raw scan's grouping controls, and
# the pressure report's own (declared in pressure.py).
_SCAN, _PRESSURE = ('patches_scan',), (pressure.RESULT_TYPE,)
_VIEW = ParamSpec('view', 'string', 'target, test or file: the raw patch scan of a test root grouped that way (default target; '
                  'was group); pressure: the pressure report (was testability://), patch hotspots joined with production '
                  'boundary fan-out; the path is then the production root',
                  None, _text, ('--view test', '--view pressure'), choices=VIEWS, role='operation',
                  cli=CliBinding(('--view',), metavar='VIEW'), cap='limit',  # --all lifts the report's group cap
                  legacy=(LegacySpelling('group', flag='--group'),))
_LIMIT = ParamSpec('limit', 'integer', 'Maximum groups to return (the scan\'s groups, or each pressure hotspot list); 0 is '
                   'all', 20, _whole, ('--limit 20',), minimum=0, zero_policy='all', role='presentation',
                   cli=CliBinding(('--limit',), metavar='N'), answers=_SCAN + _PRESSURE,
                   legacy=(LegacySpelling('top', flag='--top'),), cli_flags=(('all', '1000000'),))
_MIN = ParamSpec('min', 'integer', 'Minimum patch count for a group', 1, _whole,
                 ('--min 3',), minimum=0, zero_policy='no minimum', role='analysis',
                 cli=CliBinding(('--min',), metavar='N'), answers=_SCAN)
_TARGET = ParamSpec('target', 'string', 'Filter by target substring or glob', '',
                    required_value('target', '--target PATTERN', _text), ('--target ssl',),
                    role='analysis', cli=CliBinding(('--target',), metavar='PATTERN'), answers=_SCAN)
_PRIVATE = ParamSpec('private', 'boolean', 'Only include private/internal patch targets', False, boolean_value,
                     ('--private',), role='analysis', cli=CliBinding(('--private',), action='store_true'),
                     answers=_SCAN)
_SUPPRESS = ParamSpec('suppress', 'boolean', 'Stdlib I/O noise (sys.stdout/stderr, builtins) in grouped output: on '
                      '(default) hides it, off shows it. Raw totals always include it.', True, switch_value,
                      ('--suppress off',), role='analysis', cli=CliBinding(('--suppress',), metavar='on|off'),
                      legacy=(LegacySpelling('no_suppress', codec=legacy_switch('no_suppress', 'off', 'on'),
                                             flag='--no-suppress', flag_value=True),), answers=_SCAN)
# The pressure view's own parameters are declared once in pressure.py; here only the pressure report reads them.
# The cap is limit (declared above), and the two thresholds are where terms: min_patches is patches>=N, min_categories
# categories>=N (COMMAND_MODEL "Filters"; D20, BACK-2625).
_PRESSURE_FIELDS = ('patches', 'categories')
_PRESSURE_TERM = re.compile(r'\s*(patches|categories)\s*>=\s*([0-9]+)\s*')


def _pressure_terms(value: Any) -> List[str]:
    """The pressure view's where terms: a minimum on one of its two counts, nothing else."""
    terms = expression_list(value)
    for term in terms:
        if not _PRESSURE_TERM.fullmatch(term):
            raise ParamValueError(f"where on the pressure view takes 'patches>=N' and 'categories>=N', got {term!r}")
    return terms


def _threshold_word(name: str, field: str) -> LegacySpelling:
    def codec(value: Any) -> str:
        try:
            return f'{field}>={_whole(value)}'
        except (TypeError, ValueError):
            raise ParamValueError(f'{name} must be a whole number, got {value!r}') from None
    return LegacySpelling(name, codec=codec, flag='--' + name.replace('_', '-'))


_WHERE = replace(where_param(
    "A minimum on a pressure count: patches>=N keeps the target groups with N or more patches (default 3), "
    "categories>=N the boundary profiles with N or more categories (default 3); repeat to AND",
    ("--view pressure --where 'patches>=5'", "--view pressure --where 'categories>=2'"), convert=_pressure_terms, fields=_PRESSURE_FIELDS,
    legacy=(_threshold_word('min_patches', 'patches'), _threshold_word('min_categories', 'categories'))),
    answers=_PRESSURE)


def pressure_thresholds(params: Any) -> tuple:
    """(min_patches, min_categories) of the where terms; the strictest of repeated terms, 3 where none is given."""
    found = {'patches': 3, 'categories': 3}
    given: Dict[str, int] = {}
    for term in _WHERE.read(params):
        matched = _PRESSURE_TERM.fullmatch(term)
        if matched is None:  # the bound value passed _pressure_terms: unreachable, but never a silent default
            raise ParamValueError(f'where term {term!r} is not a pressure minimum')
        field, count = matched.groups()
        given[field] = max(int(count), given.get(field, 0))
    found.update(given)
    if isinstance(params, QueryParams):
        params.mark(*given)  # a bare ?patches>=N is that where term: its field key is read with it
    return max(1, found['patches']), max(1, found['categories'])


# Its examples name the view that reads them (the scan refuses the pressure report's controls).
_PRESSURE_EXAMPLES = {
    'test-paths': ('--view pressure --test-paths tests',),
    'include_unresolved': ('--view pressure --include-unresolved',),
}
_PRESSURE_SPECS = tuple(replace(spec, answers=_PRESSURE, examples=_PRESSURE_EXAMPLES.get(spec.name, spec.examples))
                        for spec in PRESSURE_SPECS if spec.name in ('test-paths', 'include_unresolved'))
# --head/--tail/--range sliced this noun's rows: flag-only legacy modifiers, now refused (exit 2) by their
# flag:<noun>.<flag> RETIREMENTS rows (BACK-2673).
# exclude: the shared walk control every walking noun declares (BACK-2730); the walk's scope applies it.
PARAM_SPECS = (_VIEW, _LIMIT, _MIN, _TARGET, _PRIVATE, _SUPPRESS, _WHERE, *_PRESSURE_SPECS, exclude_param(),
               *legacy_slices(head=(), tail=(), range=()))


def _patch_capability_tier(patches: Any) -> Dict[str, Any]:
    from ...capabilities import capability_tiers_for_files
    return capability_tiers_for_files('patches', (getattr(p, 'test_file', None) for p in patches))


def _unmatched_target(patches: Any, pattern: str, targets: int) -> List[Any]:
    """A ``--target`` no patched target matches lists nothing, as a suite with nothing to list does: say which it is."""
    if not pattern or not patches or group_patches(patches, target_filter=pattern, suppress=False):
        return []
    return [{'type': 'no_match', 'message': f"--target '{pattern}' matches none of the {targets} patched target(s), "
                                            'so nothing is listed.'}]


@register_adapter('patches')
@register_renderer(PatchesRenderer)
class PatchesAdapter(ResourceAdapter):
    """Patch pressure in Python and TypeScript tests; ?view=pressure joins it with production boundary fan-out
    (was testability://)."""

    # Names a path and selects an analysis (COMMAND_MODEL rule 2): its request is `reveal NOUN TARGET --flags`; the
    # scheme and its query-string options are retired spellings of it (D20, BACK-2716).
    ANALYSIS_ONLY = True
    HELP_CLUSTER = 'Code Analysis'

    # ?view=pressure answers the pressure report, so its lists and counts are the report's (BACK-2667)
    BUDGET_LIST_FIELD = ('groups', *pressure.BUDGET_LIST_FIELD)
    BUDGET_COUNT_FIELDS = {'groups': ('displayed_groups',), **pressure.BUDGET_COUNT_FIELDS}  # BACK-2653
    LEGACY_INIT = False  # canonical (resource, query) signature — BACK-907
    RESULT_TYPE = 'patches_scan'
    FINDINGS_POLICIES = ('none',)  # patch pressure is advisory; there is no findings gate
    DEFAULT_FAIL_ON = 'none'
    RESOURCE_SPEC = ResourceSpec(uri_codec='existing-path-first')
    PARAM_SPECS = PARAM_SPECS
    CLI_QUERY_FLAGS = {**param_cli_flags(PARAM_SPECS), **respect_gitignore_flag()}  # lifts the limit=20 group default (BACK-1379)

    def __init__(self, resource: str, query: Optional[str] = None, *, params: Optional[Dict[str, Any]] = None):
        self.path = to_posix(Path(resource).expanduser())  # '/' on every OS (BACK-1586)
        self.query_params = bound_constructor_params(self.PARAM_SPECS, query, params)

    @staticmethod
    def result_type_for(params) -> str:
        """The answer type the selected view produces, from key presence before conversion."""
        return pressure.RESULT_TYPE if dict(peek_query_items(params)).get('view') == 'pressure' else 'patches_scan'

    @staticmethod
    def validate_request(params, args):
        if dict(peek_query_items(params)).get('view') == 'pressure':
            pressure.validate_request(params, args)

    def answer_requirement_error(self, result, expected_type, prior_facts=None):
        if expected_type == pressure.RESULT_TYPE:
            return report_error(result, initial=prior_facts is None)
        return None

    @staticmethod
    def execution_facts(result):
        """The report view is the pressure report's. A scan that lost test files (unparsable, unreadable, an unwalkable
        directory) is incomplete: its totals leave out uses it could not read; one that read no test file at all is
        failed (COMMAND_MODEL 'Total loss')."""
        if isinstance(result, dict) and result.get('type') == pressure.RESULT_TYPE:
            return pressure.execution_facts(result)
        meta = result.get('meta') or {} if isinstance(result, dict) else {}
        return result_execution_facts(
            result, completeness=loss_completeness(lost_evidence(meta.get('warnings')), pressure.test_files_scanned(result)))

    @staticmethod
    def get_help() -> Dict[str, Any]:
        return {
            'name': 'patches',
            'description': 'Scan Python and TypeScript/JavaScript tests for mock/patch pressure grouped by target.',
            'syntax': 'reveal patches <tests-path> [--view target|test|file] [--limit N] [--min N]',
            'examples': [
                {'uri': 'reveal patches tests', 'description': 'Summarize patch pressure in tests/'},
                {'uri': 'reveal patches tests --view target', 'description': 'Group patches by production target'},
                {'uri': 'reveal patches tests --view test --min 3', 'description': 'Find tests with at least 3 patches'},
                {'uri': 'reveal patches tests --target ssl --limit 10', 'description': 'Show patch groups matching ssl'},
                {'uri': 'reveal patches tests --private', 'description': 'Show patches of private/internal targets'},
            ],
            'features': [
                'Detects unittest.mock.patch decorators and context managers (Python)',
                'Detects patch.object and pytest monkeypatch.setattr (Python)',
                'Detects jest.mock, vi.mock, jest.spyOn, vi.spyOn, jest.fn, vi.fn, jest.replaceProperty (TypeScript/JS)',
                'Groups by target, test function, or test file',
                'Preserves unresolved dynamic targets instead of dropping them',
                'JSON output for agents and dashboards',
            ],
            'notes': [
                'Supports Python (unittest.mock/pytest) and TypeScript/JavaScript (Jest/Vitest).',
                'A tree whose test files are all in another language (Go, Java, Rust, ...) is declined as not applicable (exit 0), naming the language: 0 uses there would mean not scanned, not none. A scanned JS/TS suite with no mock calls is a real 0.',
                'Patch pressure is advisory. Mocking external boundaries can be normal and correct.',
                'Use reveal patches <src> --view pressure --test-paths <tests> to join patch pressure with production boundary fan-out.',
            ],
            'see_also': [
                'reveal patches src --view pressure --test-paths tests - Combined patch-pressure and boundary fan-out report',
            ],
            'output_formats': ['text', 'json'],
        }

    @staticmethod
    def get_schema() -> Dict[str, Any]:
        return {
            'adapter': 'patches',
            'description': 'Patch pressure scanner for Python and TypeScript/JavaScript tests',
            'uri_syntax': 'reveal patches <path> [--view VIEW] [--limit N]',
            'resource': PatchesAdapter.RESOURCE_SPEC.schema(),
            'query_params': param_schema(PatchesAdapter.PARAM_SPECS),
            'elements': {},
            'supports_batch': False,
            'supports_advanced': False,
            'output_types': [
                {
                    'type': 'patches_scan',
                    'description': 'Patch uses and grouped patch pressure summaries',
                    'schema': {
                        'type': 'object',
                        'properties': {
                            'total_uses': {'type': 'integer'},
                            'total_targets': {'type': 'integer'},
                            'groups': {'type': 'array'},
                            'uses': {'type': 'array'},
                            'test_scope': {'type': 'object', 'description': 'Selected file-role policy, anchor, candidate suite roots and scanned-file count'},
                        },
                    },
                },
                {
                    'type': 'patches_pressure',
                    'description': 'view=pressure: patch hotspots and boundary fan-out hotspots for a source tree (was testability://)',
                    'schema': {
                        'type': 'object',
                        'properties': {
                            'summary': {'type': 'object'},
                            'patch_hotspots': {'type': 'array'},
                            'boundary_hotspots': {'type': 'array'},
                            'test_scope': {'type': 'object', 'description': 'Default project policy or explicit --test-paths selection; source boundary population is separate'},
                        },
                    },
                },
            ],
            'example_queries': [
                {'uri': 'reveal patches tests', 'description': 'Summarize patch pressure', 'output_type': 'patches_scan'},
                {'uri': 'reveal patches tests --view test --min 3', 'description': 'Find patch-heavy tests', 'output_type': 'patches_scan'},
            ],
            'notes': [
                'Default selection uses the selected project test/support policy, including configured additional paths. Raw scans stay within the target, including direct files; narrowing within a project retains its file roles. Markerless roots use a disclosed fallback.',
                '`test_scope` names the policy basis, anchor, candidate suite roots and scanned file count; an outside-anchor pressure suite uses conventional names only.',
                'Mixed trees: the Python and JS/TS tests are scanned; when the test files in other languages outnumber them, `test_scope.unscanned` (language -> files) and a `language_not_scanned` warning say so.',
                'Uses Python AST parsing for .py files, tree-sitter for .ts/.tsx/.js/.jsx files.',
                'TypeScript: recognises jest.mock, vi.mock, jest.spyOn, vi.spyOn, jest.fn, vi.fn, jest.replaceProperty.',
                'Dynamic patch targets are retained with lower confidence.',
            ],
        }

    def get_structure(self) -> Dict[str, Any]:
        if _VIEW.read(self.query_params) == 'pressure':
            return pressure_report(self.path, self.query_params, _LIMIT, pressure_thresholds(self.query_params))
        # BACK-1250: scan_patches() silently accepted a nonexistent path and
        # returned a clean, successful-looking empty result (total_uses: 0,
        # errors: [], source_type mislabeled 'file') -- indistinguishable
        # from "this suite genuinely does no patching." Same convention as
        # classify.py's own get_structure().
        require_path_exists(Path(self.path))
        from ...config import RevealConfig
        target = Path(os.path.abspath(self.path))
        layout = TestLayout.for_path(target, fallback_root=target)
        layout = RevealConfig.get(layout.anchor).apply_test_layout(layout)
        # The target bounds discovery; narrowing it retains the selected project's file-role policy.
        patches = scan_patches([self.path], by_test_path=True, test_layout=layout)
        # A tree with no test file the scan reads has no answer: 0 uses would mean 'not scanned', not 'none'
        # (BACK-2224). The same decision the pressure report makes. A walk that lost directories is reported below instead.
        if not patches.files_scanned and not patches.traversal_failures:
            raise NotApplicableError(no_scannable_tests_reason(self.path, patches.unscanned_languages))
        # BACK-1211: query_parser.coerce_value() turns a literal '0'/'1'
        # value into bool regardless of field type -- str(True/False) would
        # silently corrupt group_by/target_filter if either were ever
        # literally '0' or '1'. Not a live bug (group is a fixed enum,
        # target is a mock-target name), but if that ever changes, follow
        # PackAdapter.get_structure()'s isinstance(value, bool) recovery
        # pattern for ?budget= (BACK-1180).
        view = _VIEW.read(self.query_params)
        group_by = view if view in GROUPS else 'target'
        limit = _LIMIT.read(self.query_params)
        min_count = _MIN.read(self.query_params)
        target_filter = _TARGET.read(self.query_params)
        private_only = _PRIVATE.read(self.query_params)
        suppress = _SUPPRESS.read(self.query_params)

        ranked = group_patches(
            patches,
            group_by=group_by,
            min_count=min_count,
            target_filter=target_filter,
            private_only=private_only,
            suppress=suppress,
        )
        groups = ranked[:limit] if limit > 0 else ranked
        targets = {p.target_qualname or p.target_raw for p in patches}

        warnings: List[Any] = [{
            'type': 'advisory',
            'code': 'W-PATCHES-1',
            'message': 'Patch pressure is advisory; mocking external boundaries can be correct.',
        }]
        from ..ast.analysis import analysis_skipped_warning, recovered_files_warning, traversal_failed_warning

        warnings.extend(_unmatched_target(patches, target_filter, len(targets)))
        unscanned = language_not_scanned_warning(patches.unscanned_to_report())
        if unscanned:
            warnings.append(unscanned)
        traversal = traversal_failed_warning(patches.traversal_failures)
        if traversal:
            warnings.append(traversal)
        failed = analysis_skipped_warning(
            patches.skipped, None, 'their patch uses are missing from the result')
        if failed:
            warnings.append(failed)
        recovered = recovered_files_warning(patches.recovered_files)
        if recovered:
            recovered['message'] += ' Patch uses may be incomplete.'
            warnings.append(recovered)

        warnings, known_limits = split_standing_limits(warnings)
        result = ResultBuilder.create(
            result_type='patches_scan',
            source=self.path,
            contract_version=CONTRACT_VERSION,
            parse_mode='python_ast+tree_sitter',
            confidence=0.9,
            warnings=warnings,
            errors=[],
            data={
                'query': {
                    'view': group_by,  # the control's current name, not the retired group (BACK-2991)
                    'limit': limit,
                    'min': min_count,
                    'target': target_filter,
                    'private': private_only,
                    'suppress': suppress,
                },
                'test_scope': patches.test_scope('is_test_path', test_layout=layout,
                                                base=target if target.is_dir() else target.parent,
                                                roots=[target]),
                'total_uses': len(patches),
                'total_targets': len(targets),
                'displayed_groups': len(groups),
                'groups': [g.to_dict() for g in groups],
                'uses': [p.to_dict() for p in patches],
            },
        )
        # BACK-1543: '?limit=3&group=file' showed 3 of 124 groups as all of them.
        note_truncation(result, 'groups', len(groups), len(ranked), 'limit', hint='raise --limit N')
        result['meta']['capability_tier'] = _patch_capability_tier(patches)
        note_known_limits(result, known_limits)
        return result
