"""Aggregation and hotspot identification for stats adapter."""

import math
from pathlib import Path
from typing import Dict, Any, Iterable, List, Optional, Tuple
from reveal.reveal_types import CONTRACT_VERSION

from ...registry import file_extension, get_code_extensions
from ...utils.results import ResultBuilder

# Calibrated against this repo + samples/python + samples/typescript (BACK-483, BACK-2593):
# files touched more than 20 times in scope amplify an existing code-quality hotspot score
# multiplicatively, capped at 2.5x (at 160+ commits). Churn alone never turns a clean file
# or a documentation file into a hotspot.
CHURN_THRESHOLD = 20
CHURN_WEIGHT = 0.2  # kept for backwards compatibility with callers/tests importing the constant
CHURN_MAX_LOG = 3.0
CHURN_MULTIPLIER_WEIGHT = 0.5

# The serious-hotspot predicate `--fail-on findings` gates on: a file quality below 70 or a function
# complexity above 20. Fixed thresholds, not read from C901's config (BACK-2149, Scott 2026-11-06).
FINDINGS_QUALITY_BELOW = 70
FINDINGS_COMPLEXITY_ABOVE = 20
# The verdict's rule, as ``summary.findings_rule`` states it beside ``has_findings``; the text names the field (BACK-2599).
FINDINGS_RULE = (f'a file below quality {FINDINGS_QUALITY_BELOW} or a function above complexity '
                 f'{FINDINGS_COMPLEXITY_ABOVE}, over every analysed file before filters and cuts')


def has_findings(qualities: Iterable[Any], complexities: Iterable[Any]) -> bool:
    """The serious-hotspot predicate over file quality scores and function complexities."""
    return (any(quality < FINDINGS_QUALITY_BELOW for quality in qualities)
            or any(cx > FINDINGS_COMPLEXITY_ABOVE for cx in complexities))


def aggregate_stats(file_stats: List[Dict[str, Any]], source_path: Path) -> Dict[str, Any]:
    """Aggregate statistics from multiple files.

    Args:
        file_stats: List of file statistics
        source_path: Source path for the aggregation

    Returns:
        Dict with aggregated statistics. An average over an empty population is None, not 0: no file
        means no quality score, no function no complexity average (BACK-2850).
    """
    if not file_stats:
        return ResultBuilder.create(
            result_type='metrics_summary',
            source=source_path,
            contract_version=CONTRACT_VERSION,
            data={
                'summary': {
                    'total_files': 0,
                    'total_lines': 0,
                    'total_code_lines': 0,
                    'total_functions': 0,
                    'total_classes': 0,
                    'avg_complexity': None,
                    'avg_quality_score': None,
                },
                'files': []
            }
        )

    total_lines = sum(s['lines']['total'] for s in file_stats)
    total_code = sum(s['lines']['code'] for s in file_stats)
    total_functions = sum(s['elements']['functions'] for s in file_stats)
    total_classes = sum(s['elements']['classes'] for s in file_stats)

    # Weighted average complexity (by number of functions)
    complexity_sum = sum(s['complexity']['average'] * s['elements']['functions'] for s in file_stats)
    avg_complexity = round(complexity_sum / total_functions, 2) if total_functions > 0 else None

    avg_quality = sum(s['quality']['score'] for s in file_stats) / len(file_stats)

    return ResultBuilder.create(
        result_type='metrics_summary',
        source=source_path,
        contract_version=CONTRACT_VERSION,
        data={
            'summary': {
                'total_files': len(file_stats),
                'total_lines': total_lines,
                'total_code_lines': total_code,
                'total_functions': total_functions,
                'total_classes': total_classes,
                'avg_complexity': avg_complexity,
                'avg_quality_score': round(avg_quality, 1),
            },
            'files': file_stats
        }
    )


def _is_hotspot_code_file(stats: Dict[str, Any], code_exts: frozenset) -> bool:
    """Only code files (or files containing extracted functions) are ranked as code hotspots (BACK-2593)."""
    if stats.get('elements', {}).get('functions', 0) > 0:
        return True
    return file_extension(Path(stats['file'])).lower() in code_exts


def _base_hotspot_score(stats: Dict[str, Any]) -> Tuple[float, List[str]]:
    """Quality/complexity risk score before churn amplification."""
    score = 0.0
    issues: List[str] = []

    quality = stats['quality']['score']
    if quality < 70:
        score += (70 - quality) / 10
        issues.append(f"Quality: {quality:.1f}/100")

    complexity = stats['complexity']['average']
    if complexity > 10:
        score += complexity - 10
        issues.append(f"Avg complexity: {complexity:.1f}")

    long_funcs = stats['quality']['long_functions_count']
    if long_funcs > 0:
        score += long_funcs * 5
        issues.append(f"{long_funcs} function(s) >100 lines")

    deep_nest = stats['quality']['deep_nesting_count']
    if deep_nest > 0:
        score += deep_nest * 3
        issues.append(f"{deep_nest} function(s) depth >4")

    return score, issues


def _churn_multiplier(commit_count: Optional[int]) -> float:
    """Bounded logarithmic churn multiplier (1.0x at <=20 commits, capped at 2.5x at 160+ commits)."""
    if commit_count is None or commit_count <= CHURN_THRESHOLD:
        return 1.0
    return 1.0 + min(math.log2(commit_count / CHURN_THRESHOLD), CHURN_MAX_LOG) * CHURN_MULTIPLIER_WEIGHT


def identify_hotspots(
    file_stats: List[Dict[str, Any]],
    churn_counts: Optional[Dict[str, int]] = None,
) -> List[Dict[str, Any]]:
    """Rank every code hotspot file, most severe first (BACK-2593).

    Hotspots are code files with quality issues: long functions, high complexity,
    deep nesting, or low quality scores — optionally amplified by bounded
    multiplicative git churn. Non-code docs/configs and clean files with churn
    alone are not ranked as code hotspots.
    """
    code_exts = frozenset(get_code_extensions())
    scored_files = []
    for stats in file_stats:
        if not _is_hotspot_code_file(stats, code_exts):
            continue
        base_score, issues = _base_hotspot_score(stats)
        if base_score <= 0:
            continue

        commit_count = churn_counts.get(stats['file']) if churn_counts is not None else None
        hotspot_score = base_score * _churn_multiplier(commit_count)
        if commit_count is not None and commit_count > CHURN_THRESHOLD:
            issues.append(f"Touched {commit_count} times in scope")

        details: Dict[str, Any] = {
            'lines': stats['lines']['total'],
            'functions': stats['elements']['functions'],
            'complexity': stats['complexity']['average'],
        }
        if churn_counts is not None:
            details['commit_count'] = commit_count if commit_count is not None else 0

        scored_files.append({
            'file': stats['file'],
            'hotspot_score': round(hotspot_score, 1),
            'quality_score': stats['quality']['score'],
            'issues': issues,
            'details': details,
        })

    scored_files.sort(key=lambda x: x['hotspot_score'], reverse=True)
    return scored_files
