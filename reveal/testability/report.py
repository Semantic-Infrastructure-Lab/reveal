"""Join patch pressure and boundary profiles into a testability report."""

from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from .boundaries import BoundaryProfile, collect_boundary_profiles, module_name_from_file, profile_score
from ..reveal_types import CONTRACT_VERSION
from ..utils.results import note_truncation, split_standing_limits
from ..utils.path_utils import TestLayout
from .patches import (PatchGroup, PatchUse, PatchUses, group_patches, language_not_scanned_warning,
                      no_scannable_tests_reason, scan_patches)


def _count(value: Any) -> bool:
    return type(value) is int and value >= 0


def _finite(value: Any) -> bool:
    return type(value) is int or (type(value) is float and math.isfinite(value))


def _strings(value: Any) -> bool:
    return isinstance(value, (list, tuple, set, frozenset)) and all(isinstance(item, str) for item in value)


def _valid_failures(value: Any, *, directories: bool = False) -> bool:
    if not isinstance(value, (list, tuple)):
        return False
    return all(isinstance(item, (list, tuple)) and len(item) == 2
               and (isinstance(item[0], str) or (directories and item[0] is None))
               and isinstance(item[1], str) for item in value)


def _validate_carrier(value: Any) -> None:
    if (not isinstance(value, list)
            or not _valid_failures(getattr(value, 'skipped', None))
            or not _valid_failures(getattr(value, 'traversal_failures', None), directories=True)
            or not isinstance(getattr(value, 'recovered_files', None), list)
            or not _strings(getattr(value, 'recovered_files', None))):
        raise ValueError('Testability required collector diagnostics are malformed')


def _patch_identity_valid(use: PatchUse) -> bool:
    return (isinstance(use.test_file, str) and bool(use.test_file.strip())
            and isinstance(use.test_name, str) and _count(use.line) and use.line > 0
            and isinstance(use.patch_kind, str) and bool(use.patch_kind)
            and isinstance(use.target_raw, str))


def _patch_valid(use: Any) -> bool:
    return (isinstance(use, PatchUse) and _patch_identity_valid(use)
            and all(getattr(use, field) is None or isinstance(getattr(use, field), str)
                    for field in ('target_module', 'target_symbol', 'target_qualname'))
            and type(use.is_private_target) is bool and _count(use.context_depth)
            and _finite(use.confidence))


def _profile_valid(profile: Any) -> bool:
    if not isinstance(profile, BoundaryProfile):
        return False
    identity = (isinstance(profile.file, str) and bool(profile.file.strip())
                and isinstance(profile.function, str) and bool(profile.function.strip())
                and _count(profile.line) and profile.line > 0)
    return identity and _profile_values_valid(profile)


def _profile_values_valid(profile: BoundaryProfile) -> bool:
    return (all(_count(value) for value in (profile.lines, profile.complexity))
            and _strings(profile.categories)
            and isinstance(profile.calls, list) and _strings(profile.calls)
            and isinstance(profile.imports, list) and _strings(profile.imports)
            and isinstance(profile.mutation_sites, list)
            and all(_count(line) for line in profile.mutation_sites)
            and _finite(profile.confidence))


def _validate_observations(patches: Any, profiles: Any) -> None:
    _validate_carrier(patches)
    _validate_carrier(profiles)
    if not all(_patch_valid(use) for use in patches):
        raise ValueError('Testability required patch-use evidence is malformed')
    if not all(_profile_valid(profile) for profile in profiles):
        raise ValueError('Testability required boundary-profile evidence is malformed')


def build_testability_report(
    src_path: str,
    test_paths: Sequence[str],
    top: int = 20,
    min_patches: int = 3,
    min_categories: int = 3,
    include_unresolved: bool = False,
    by_test_path: bool = False,
    *,
    test_layout: Optional[TestLayout] = None,
) -> Dict[str, Any]:
    """Build the composed testability pressure report (*by_test_path*: the test files are discovered
    under *test_paths* by the supplied project policy instead of trusting them as the suite)."""
    from ..adapters.ast.analysis import analysis_skipped_warning, recovered_files_warning, traversal_failed_warning

    patches = scan_patches(test_paths, by_test_path=by_test_path, test_layout=test_layout)
    _decline_unscannable(patches, src_path, by_test_path)
    profiles = collect_boundary_profiles(src_path)
    _validate_observations(patches, profiles)
    patch_groups = group_patches(patches, group_by='target', min_count=min_patches)

    warnings: List[Any] = [
        {'type': 'analysis_limit', 'code': 'W-TESTABILITY-1', 'message': 'Static target resolution is best-effort.'},
        {'type': 'advisory', 'code': 'W-TESTABILITY-2', 'message': 'Patch pressure is advisory; mocking external boundaries can be correct.'},
    ]
    traversal = traversal_failed_warning([*profiles.traversal_failures, *patches.traversal_failures])
    if traversal:
        warnings.append(traversal)
    if profiles.scope_hidden:  # no boundary hotspot because the source walk kept nothing (BACK-2848)
        warnings.append(dict(profiles.scope_hidden))
    failed = analysis_skipped_warning(
        profiles.skipped, None, "analysis is incomplete; some boundary hotspots may be missing from the report")  # BACK-1860
    if failed:
        warnings.append(failed)
    failed_patches = analysis_skipped_warning(
        patches.skipped, None, 'their patch uses are missing from the report')
    if failed_patches:
        warnings.append(failed_patches)
    unscanned = language_not_scanned_warning(patches.unscanned_to_report())
    if unscanned:
        warnings.append(unscanned)
    for files, consequence in (
        (patches.recovered_files, 'Patch uses may be incomplete.'),
        (profiles.recovered_files, 'Boundary profiles may be incomplete.'),
    ):
        recovered = recovered_files_warning(files)
        if recovered:
            recovered['message'] += f' {consequence}'
            warnings.append(recovered)

    profile_rows = _rank_profiles(src_path, profiles, patch_groups, min_categories)
    target_rows = _rank_targets(src_path, patch_groups, profiles, include_unresolved)

    all_targets, all_profiles = target_rows, profile_rows
    target_rows = target_rows[:top] if top > 0 else target_rows
    profile_rows = profile_rows[:top] if top > 0 else profile_rows

    warnings, known_limits = split_standing_limits(warnings)
    report = {
        'contract_version': CONTRACT_VERSION,
        'type': 'patches_pressure',
        'source': str(Path(src_path)),
        'source_type': 'directory' if Path(src_path).is_dir() else 'file',
        'test_paths': [str(Path(p)) for p in test_paths],
        # The rule that chose the test files, and how many it found: two answers about one suite
        # 1000x apart were once indistinguishable (BACK-1888).
        'test_scope': patches.test_scope('is_test_path' if by_test_path else 'test-paths',
                                        test_layout=test_layout,
                                        base=Path(src_path),
                                        roots=test_paths),
        'summary': {
            'total_patch_uses': len(patches),
            'total_boundary_profiles': len(profiles),
            'total_patch_targets': len({p.target_qualname or p.target_raw for p in patches}),
            'patch_groups_reported': len(target_rows),
            'boundary_profiles_reported': len(profile_rows),
        },
        'patch_hotspots': target_rows,
        'boundary_hotspots': profile_rows,
        'meta': {
            'parse_mode': 'python_ast',
            'confidence': 0.75,
            'warnings': warnings,
            'known_limits': known_limits,  # what the report never resolves (BACK-3023)
            'errors': [],
        },
    }
    # BACK-1543: 'testability://src?top=3' showed 3 of 75 patch hotspots as all of them.
    note_truncation(report, 'patch_hotspots', len(target_rows), len(all_targets), 'limit',
                    hint='raise --limit N')
    note_truncation(report, 'boundary_hotspots', len(profile_rows), len(all_profiles), 'limit',
                    hint='raise --limit N')
    return report


def _decline_unscannable(patches: PatchUses, src_path: str, by_test_path: bool) -> None:
    """No-suite answers require successful discovery; explicit suites may be empty."""
    if by_test_path and not patches.files_scanned and not patches.traversal_failures:
        from ..errors import NotApplicableError
        raise NotApplicableError(no_scannable_tests_reason(src_path, patches.unscanned_languages))


def _rank_targets(
    src_path: str,
    patch_groups: List[PatchGroup],
    profiles: List[BoundaryProfile],
    include_unresolved: bool,
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for group in patch_groups:
        matches = _matching_profiles(src_path, group.key, profiles)
        if not matches and not include_unresolved:
            # Keep highly repeated unresolved targets; they are still useful.
            if group.patch_count < 10:
                continue
        categories = sorted({cat for prof in matches for cat in prof.categories})
        rows.append({
            **group.to_dict(),
            'related_profiles': [
                {
                    'file': p.file,
                    'function': p.function,
                    'line': p.line,
                    'complexity': p.complexity,
                    'lines': p.lines,
                    'categories': sorted(p.categories),
                }
                for p in matches
            ],
            'boundary_categories': categories,
            'suggestion': _suggestion(group.key, categories, group.patch_count),
        })
    rows.sort(key=lambda r: (len(r['boundary_categories']), r['score'], r['patch_count']), reverse=True)
    return rows


def _rank_profiles(
    src_path: str,
    profiles: List[BoundaryProfile],
    patch_groups: List[PatchGroup],
    min_categories: int,
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for profile in profiles:
        related_patch_count = _related_patch_count(src_path, profile, patch_groups)
        category_count = len(profile.categories)
        if category_count < min_categories and not (related_patch_count and category_count >= 2):
            continue
        score = profile_score(profile, related_patch_count)
        rows.append({
            **profile.to_dict(),
            'patch_count': related_patch_count,
            'score': score,
            'suggestion': _profile_suggestion(profile, related_patch_count),
        })
    rows.sort(key=lambda r: (r['score'], len(r['categories']), r['complexity']), reverse=True)
    return rows


def _matching_profiles(src_path: str, target: str, profiles: List[BoundaryProfile]) -> List[BoundaryProfile]:
    matches = []
    for profile in profiles:
        if _target_matches_profile(src_path, target, profile):
            matches.append(profile)
    symbol = _target_symbol(target)
    matches.sort(key=lambda p: (p.function != symbol, -len(p.categories), -p.complexity))
    return matches


def _related_patch_count(src_path: str, profile: BoundaryProfile, patch_groups: List[PatchGroup]) -> int:
    total = 0
    for group in patch_groups:
        if _target_matches_profile(src_path, group.key, profile):
            total += group.patch_count
    return total


def _target_matches_profile(src_path: str, target: str, profile: BoundaryProfile) -> bool:
    symbol = _target_symbol(target)
    module = _target_module(target)
    module_name = module_name_from_file(profile.file, src_path)

    if profile.function != symbol:
        return False
    if not module:
        return True
    if _is_generic_patch_object_module(module):
        return True
    return _module_matches(module, module_name)


@lru_cache(maxsize=None)
def _target_symbol(target: str) -> str:
    parts = target.split('.')
    return parts[-1] if parts else target


@lru_cache(maxsize=None)
def _target_module(target: str) -> str:
    parts = target.split('.')
    return '.'.join(parts[:-1])


def _is_generic_patch_object_module(module: str) -> bool:
    return module in {'adapter', 'obj', 'target', 'module', 'mock'}


@lru_cache(maxsize=None)
def _module_matches(target_module: str, source_module: str) -> bool:
    if not target_module or not source_module:
        return False
    target_parts = target_module.split('.')
    source_parts = source_module.split('.')
    n = len(source_parts)
    # Anchor the comparison at the tail of target_module (offset 0), or one
    # component earlier (offset 1) to allow for an embedded class name between
    # the module qualifier and the patched symbol (e.g. target_module
    # "pkg.bridge.HueBridge" vs source_module "bridge"). Matching at
    # arbitrary earlier offsets (the prior unbounded scan) let an unrelated
    # ancestor package segment that merely shares a name with a same-rooted
    # submodule (e.g. source_module "backup" vs target_module
    # "homeassistant.components.backup.manager.BackupManager", an unrelated
    # component) produce a false join.
    for offset in (0, 1):
        i = len(target_parts) - n - offset
        if i >= 0 and target_parts[i:i + n] == source_parts:
            return True
    if len(target_parts) <= len(source_parts):
        return source_parts[-len(target_parts):] == target_parts
    return False


def _suggestion(target: str, categories: List[str], patch_count: int) -> str:
    if 'network_client' in categories or 'filesystem' in categories:
        return 'Boundary mocking may be normal; consider a fake collaborator if setup repeats.'
    if patch_count >= 10:
        return 'Repeated patching may indicate a useful seam for extracting runtime wiring from decision logic.'
    if target.split('.')[-1].startswith('_'):
        return 'Private target patching can indicate tests are reaching past a stable boundary.'
    return 'Review whether the patched dependency has a clearer boundary.'


def _profile_suggestion(profile: BoundaryProfile, patch_count: int) -> str:
    if patch_count:
        return 'Patch pressure overlaps with boundary fan-out; consider separating pure decisions from runtime effects.'
    if len(profile.categories) >= 4:
        return 'Function crosses several runtime boundaries; review before risky changes.'
    return 'Boundary fan-out is advisory; inspect if tests or changes cluster here.'
