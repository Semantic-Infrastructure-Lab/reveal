"""The pressure report ``patches --view pressure`` answers: test patch usage joined with production boundary fan-out.

Scan logic lives in ``reveal.testability.report`` (``build_testability_report``, self-enveloped with contract_version,
type and source, BACK-906); this module declares the pressure view's own controls, validates the finished report and
resolves the test roots. It was the ``testability://`` adapter until the cut (BACK-2160, BACK-2939); the patches adapter
is its only reader.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ...errors import NotApplicableError
from ...utils.path_utils import TestLayout, is_test_dir
from ...utils.query_binding import boolean_value
from ...utils.query_parser import CliBinding, LegacySpelling, ParamSpec, peek_query_items, required_value
from ...utils.results import (FailureCause, failure_execution_facts, lost_evidence,
                              loss_completeness, result_execution_facts)

RESULT_TYPE = 'patches_pressure'
BUDGET_LIST_FIELD = ('patch_hotspots', 'boundary_hotspots')
BUDGET_COUNT_FIELDS = {'patch_hotspots': ('summary.patch_groups_reported',),  # BACK-2653
                       'boundary_hotspots': ('summary.boundary_profiles_reported',)}


def _test_roots(value: Any) -> tuple:
    if not isinstance(value, (list, tuple)) or not value:
        raise ValueError('test-paths must contain at least one path')
    if any(not isinstance(path, str) or not path or '\x00' in path for path in value):
        raise ValueError('test-paths must contain nonempty paths')
    return tuple(value)


def _string_list(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def _required_loss(result: Dict[str, Any]) -> bool:
    meta = result.get('meta', {})
    return bool(meta.get('errors')) or lost_evidence(meta.get('warnings'))


def _ranked_patch_valid(row: Any) -> bool:
    from reveal.testability.report import _count, _finite
    if not isinstance(row, dict):
        return False
    return (all(isinstance(row.get(key), str) for key in ('key', 'group_by', 'suggestion'))
            and all(_count(row.get(key)) for key in ('patch_count', 'test_count', 'private_patch_count', 'max_patches_in_test'))
            and _finite(row.get('score')) and _string_list(row.get('test_files'))
            and _string_list(row.get('boundary_categories'))
            and isinstance(row.get('related_profiles'), list)
            and all(_related_profile_valid(profile) for profile in row['related_profiles']))


def _related_profile_valid(row: Any) -> bool:
    from reveal.testability.report import _count
    if not isinstance(row, dict):
        return False
    return (all(isinstance(row.get(key), str) for key in ('file', 'function'))
            and all(_count(row.get(key)) for key in ('line', 'complexity', 'lines'))
            and row['line'] > 0 and _string_list(row.get('categories')))


def _ranked_profile_valid(row: Any) -> bool:
    from reveal.testability.report import _count, _finite
    return (isinstance(row, dict) and _related_profile_valid(row)
            and _count(row.get('patch_count')) and _finite(row.get('score'))
            and isinstance(row.get('suggestion'), str))


def report_error(result: Dict[str, Any], *, initial: bool = False) -> Optional[str]:
    from reveal.testability.report import _count
    if result.get('error') or result.get('applicable') is False:
        return None
    summary = result.get('summary')
    counts = ('total_patch_uses', 'total_boundary_profiles', 'total_patch_targets',
              'patch_groups_reported', 'boundary_profiles_reported')
    if not isinstance(summary, dict) or not all(_count(summary.get(key)) for key in counts):
        return 'Testability answer is missing required uncapped observation counts'
    if not _string_list(result.get('test_paths')):
        return 'Testability answer has malformed test paths'
    for field, validator, count in (
        ('patch_hotspots', _ranked_patch_valid, 'patch_groups_reported'),
        ('boundary_hotspots', _ranked_profile_valid, 'boundary_profiles_reported'),
    ):
        rows = result.get(field)
        if not isinstance(rows, list) or not all(validator(row) for row in rows):
            return f'Testability answer has malformed required {field}'
        if initial and len(rows) != summary[count]:
            return f'Testability answer has inconsistent {count}'
    return None


def _resolve_test_paths(src_path: Path, tests: Optional[List[str]],
                        test_layout: Optional[TestLayout] = None) -> List[Path]:
    """The roots the patch scan walks: the given ``--test-paths`` (trusted as the suite), else the target
    itself (its parent for a file), where the selected policy picks the test files, plus the test
    directories beside the target (``pkg/`` with a sibling ``tests/`` or ``t/``, the usual layout;
    BACK-1888). Declared project paths add literal file or directory roots without resolving aliases."""
    if tests:
        return [Path(t).expanduser().resolve() for t in tests if Path(t).expanduser().exists()]
    root = Path(os.path.abspath(src_path if src_path.is_dir() else src_path.parent))
    beside = [d for d in sorted(root.parent.iterdir()) if d != root and is_test_dir(d.name)] \
        if src_path.is_dir() and root.parent != root else []
    declared = [test_layout.anchor / selector for selector in test_layout.additional_paths] if test_layout else []
    return list(dict.fromkeys([root, *beside, *declared]))


# The pressure view's own controls (BACK-2160). test-paths names the roots trusted as the suite; --tests is the shared
# include|exclude test policy on every other noun (one value domain per shared control, D21), so the roots' old spelling
# --tests PATHS / ?tests= is its legacy word, refused (param:patches.tests, BACK-2774). The group cap and the
# two minimums are the patches view's own limit and where terms.
PRESSURE_SPECS = (
    ParamSpec('test-paths', 'array', 'Test paths, trusted as the suite (omitted: default project test/support policy and '
              'candidate suite roots)', None, required_value('test-paths', '--test-paths PATH', _test_roots), ('--test-paths tests',), uri_codec='comma-percent',
              role='analysis',
              aliases=('test_paths',), legacy=(LegacySpelling('tests', flag='--tests'),),
              cli=CliBinding(('--test-paths',), dest='test_paths', nargs='+', metavar='PATH')),
    ParamSpec('include_unresolved', 'boolean', 'Include low-count unresolved targets', False,
              boolean_value, role='analysis', cli=CliBinding(('--include-unresolved',), action='store_true')),
)
_TEST_PATHS, _INCLUDE_UNRESOLVED = PRESSURE_SPECS


def validate_request(params, args):
    tests = dict(peek_query_items(params)).get('test-paths')
    for root in tests or ():
        try:
            Path(root).expanduser().stat()
        except (FileNotFoundError, NotADirectoryError):
            raise ValueError(f'Test path not found: {root}') from None


def execution_facts(result):
    if report_error(result):
        return failure_execution_facts(FailureCause.ANALYSIS)
    # Analyzed input (COMMAND_MODEL 'Total loss'): the test files scanned, plus the production functions profiled.
    profiled = (result.get('summary') or {}).get('total_boundary_profiles', 0)
    analyzed = test_files_scanned(result) + (profiled if isinstance(profiled, int) else 0)
    return result_execution_facts(result, completeness=loss_completeness(_required_loss(result), analyzed))


def test_files_scanned(result: Dict[str, Any]) -> int:
    """The test files a patches answer read and analyzed: ``test_scope.files_scanned`` less those whose analysis
    failed outright (the ``analysis_failed`` warning's count; unparsable or unreadable)."""
    scanned = (result.get('test_scope') or {}).get('files_scanned')
    failed = sum(int(w.get('count') or 0) for w in (result.get('meta') or {}).get('warnings') or []
                 if isinstance(w, dict) and w.get('type') == 'analysis_failed')
    return max(0, scanned - failed) if isinstance(scanned, int) else 0


def pressure_report(resource: str, query_params: Any, cap: ParamSpec, thresholds: Tuple[int, int]) -> Dict[str, Any]:
    """The report ``patches --view pressure`` answers (BACK-2160): *cap* is the group cap the caller declares (its
    ``limit``), *thresholds* the (min_patches, min_categories) minimums it reads from its where terms."""
    from reveal.testability.report import build_testability_report
    from reveal.utils.path_utils import as_spelled, detect_non_python_language

    path = Path(resource)
    tests = _TEST_PATHS.read(query_params)
    top = cap.read(query_params)
    min_patches, min_categories = thresholds
    include_unresolved = _INCLUDE_UNRESOLVED.read(query_params)

    by_test_path = not tests
    layout = None
    if by_test_path:
        from ...config import RevealConfig
        target = Path(os.path.abspath(path))
        layout = TestLayout.for_path(target, fallback_root=target)
        layout = RevealConfig.get(layout.anchor).apply_test_layout(layout)
    test_paths = _resolve_test_paths(path, tests, layout)
    if tests and not test_paths:
        raise NotApplicableError(f"none of the --test-paths roots exist for {path}: {', '.join(tests)}")
    report = build_testability_report(
        str(path),
        [str(p) for p in test_paths],
        top=max(0, top),
        min_patches=max(1, min_patches),
        min_categories=max(1, min_categories),
        include_unresolved=include_unresolved,
        by_test_path=by_test_path,
        test_layout=layout,
    )
    # The tests dirs found were resolved; name them as the user named the target (BACK-1366).
    report['test_paths'] = [as_spelled(p, resource) for p in test_paths]  # --test-paths' word, not --tests' (BACK-2991)

    # A supported JS/TS suite can genuinely contain no recognized mock calls.
    if report.get('summary', {}).get('total_patch_uses', 0) == 0:
        lang = detect_non_python_language(test_paths[0])
        if lang and lang not in ('TypeScript', 'JavaScript'):
            report['patch_note'] = (  # a payload key, never _-prefixed (D27)
                f'patch pressure not computed for {lang} test suites — '
                'the patch scan supports Python and JavaScript/TypeScript tests '
                '(boundary hotspots below still apply).'
            )

    return report
