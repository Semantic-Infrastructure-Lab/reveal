"""Aggregation and hotspot identification for stats adapter."""

from pathlib import Path
from typing import Dict, Any, Iterable, List, Optional
from reveal.reveal_types import CONTRACT_VERSION

from ...utils.results import ResultBuilder

# Calibrated against this repo + samples/python + samples/typescript (BACK-483
# threshold calibration):
# files touched more than 20 times in scope start contributing to the score,
# weighted low relative to complexity/quality so churn alone on a small,
# simple file doesn't outrank genuinely complex files.
CHURN_THRESHOLD = 20
CHURN_WEIGHT = 0.2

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
            result_type='stats_summary',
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
        result_type='stats_summary',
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


def identify_hotspots(
    file_stats: List[Dict[str, Any]],
    churn_counts: Optional[Dict[str, int]] = None,
) -> List[Dict[str, Any]]:
    """Rank every hotspot file, most severe first.

    Hotspots are files with quality issues: long functions, high complexity,
    deep nesting, or low quality scores — optionally weighted by churn.

    Args:
        file_stats: List of file statistics
        churn_counts: Optional map of stats['file'] display path -> commit
            touch count in scope (BACK-483). None when git is unavailable or
            churn scoring was opted out of (?churn=false) — in that case
            scoring falls back to today's complexity-only behavior.

    Returns:
        Every file with a positive hotspot score, sorted by severity. The caller cuts
        it to its ``?top=N`` and records the cut (BACK-1543): a cap applied here lost
        the total, so ``stats://?hotspots=true`` showed 10 of 387 as the whole list.
    """
    # Score each file by number and severity of issues
    scored_files = []
    for stats in file_stats:
        hotspot_score = 0
        issues = []

        # Low quality score
        quality = stats['quality']['score']
        if quality < 70:
            hotspot_score += (70 - quality) / 10
            issues.append(f"Quality: {quality:.1f}/100")

        # High complexity
        complexity = stats['complexity']['average']
        if complexity > 10:
            hotspot_score += complexity - 10
            issues.append(f"Avg complexity: {complexity:.1f}")

        # Long functions
        long_funcs = stats['quality']['long_functions']
        if long_funcs > 0:
            hotspot_score += long_funcs * 5
            issues.append(f"{long_funcs} function(s) >100 lines")

        # Deep nesting
        deep_nest = stats['quality']['deep_nesting']
        if deep_nest > 0:
            hotspot_score += deep_nest * 3
            issues.append(f"{deep_nest} function(s) depth >4")

        # Churn (commit count in scope) — optional, None when git-unavailable
        commit_count = churn_counts.get(stats['file']) if churn_counts is not None else None
        if commit_count is not None and commit_count > CHURN_THRESHOLD:
            hotspot_score += (commit_count - CHURN_THRESHOLD) * CHURN_WEIGHT
            issues.append(f"Touched {commit_count} times in scope")

        if hotspot_score > 0:
            details = {
                'lines': stats['lines']['total'],
                'functions': stats['elements']['functions'],
                'complexity': stats['complexity']['average'],
            }
            if churn_counts is not None:
                details['commit_count'] = commit_count if commit_count is not None else 0

            scored_files.append({
                'file': stats['file'],
                'hotspot_score': round(hotspot_score, 1),
                'quality_score': quality,
                'issues': issues,
                'details': details,
            })

    scored_files.sort(key=lambda x: x['hotspot_score'], reverse=True)
    return scored_files
