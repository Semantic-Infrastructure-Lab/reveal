"""Renderer for metrics adapter results (and the provenance view classify:// shares)."""

from typing import Any, Dict, List

from ...utils import print_json_result
from ...utils.warning_render import render_meta_warnings, rule_text_lines
from .aggregation import CHURN_THRESHOLD, HOTSPOT_COMPLEXITY_ABOVE, HOTSPOT_QUALITY_BELOW
from .provenance import PROVENANCE_RESULT_TYPE


def _average(value: Any, shape: str, missing: str) -> str:
    """A summary average in *shape*, or ``n/a (missing)`` when there was nothing to average (BACK-2850)."""
    return f'n/a ({missing})' if value is None else shape.format(value)


def _print_issue_count_line(result: dict) -> None:
    """The footer that points at the counting rule behind the quality score (BACK-1884) and, on the hotspots view, the
    findings verdict's rule: one pointer to the JSON fields that state them (BACK-2599, BACK-2685)."""
    for line in rule_text_lines(result, fields=('meta.issue_count.rule', 'summary.findings_rule'),
                                standing_types=frozenset()):
        print(f"\n{line}")


def _hotspot_reasons(row: Dict[str, Any]) -> List[str]:
    """Why the file is ranked, a phrase for each number of its row that raised the score (``_base_hotspot_score``)."""
    details = row['details']
    reasons = (
        (row['quality_score'] < HOTSPOT_QUALITY_BELOW, f"Quality: {row['quality_score']:.1f}/100"),
        (details['complexity'] > HOTSPOT_COMPLEXITY_ABOVE, f"Avg complexity: {details['complexity']:.1f}"),
        (row['long_functions_count'], f"{row['long_functions_count']} function(s) >100 lines"),
        (row['deep_nesting_count'], f"{row['deep_nesting_count']} function(s) depth >4"),
        (details.get('commit_count', 0) > CHURN_THRESHOLD, f"Touched {details.get('commit_count')} times in scope"),
    )
    return [phrase for met, phrase in reasons if met]


def _print_hotspots(result: Dict[str, Any]) -> None:
    """The hotspots=true ranking, each file with its provenance tag, and the findings verdict (BACK-2149)."""
    if result.get('hotspots'):
        print(f"\nTop Hotspots ({len(result['hotspots'])}):")
        for i, h in enumerate(result['hotspots'], 1):
            tag = f"  [{h['provenance']}]" if h.get('provenance') not in (None, 'first_party') else ''
            print(f"\n{i}. {h['file']}{tag}")
            print(f"   Quality: {h['quality_score']:.1f}/100 | Score: {h['hotspot_score']:.1f}")
            print(f"   Issues: {', '.join(_hotspot_reasons(h))}")
    summary = result.get('summary', {})
    if 'has_findings' in summary:
        print(f"\nFindings:   {'yes' if summary['has_findings'] else 'none'}")


def _print_test_scope(result: dict) -> None:
    """Describe the ranking policy without relabelling aggregate totals."""
    scope = result.get('test_scope')
    if not scope:
        return
    print(f"\nTest/support scope (ranking only): {scope['tests']}; "
          f"{scope['files_excluded']} files excluded; {scope['basis']}; "
          f"anchor={scope['anchor']} ({scope['source']})")
    declaration = scope.get('declaration')
    if declaration:
        print(f"Policy source: {declaration['layer']} {declaration['path']}")


def _print_file_rows(result: dict) -> None:
    """Render the already selected file page without applying another cap."""
    if not result.get('files'):
        return
    print("\nPer-file metrics (complexity: average/max):")
    for row in result['files']:
        lines = row.get('lines', {})
        complexity = row.get('complexity', {})
        print(f"  {row['file']} | lines={lines.get('total', 0)} "
              f"| complexity={complexity.get('average', 0):.2f}/{complexity.get('max', 0)}")


def render_provenance(result: Dict[str, Any]) -> None:
    """Text rendering of a provenance report."""
    rows = result.get('files', [])
    summary = result.get('summary', {})
    print(f"Provenance classification: {result.get('source', '')}")
    print(f"{summary.get('total', len(rows))} files")
    for label, count in summary.get('by_provenance', {}).items():
        print(f"  {label}: {count}")
    excluded = summary.get('excluded', 0)
    if excluded:
        # BACK-1241: the count above is not the full population -- make
        # that visible in text mode too, not just JSON.
        by_ext = summary.get('excluded_by_extension', {})
        top = ', '.join(f"{ext} ({n})" for ext, n in list(by_ext.items())[:5])
        more = f", +{len(by_ext) - 5} more extensions" if len(by_ext) > 5 else ''
        print(f"\n⚠ {excluded} more file(s) not classified — no analyzer for: {top}{more}")
    render_meta_warnings(result)
    print()
    for row in rows:
        print(f"  {row['provenance']:>11}  {row['file']}")


class StatsRenderer:
    """Renderer for statistics adapter results."""

    @staticmethod
    def render_structure(result: dict, format: str = 'text') -> None:
        """Render codebase statistics.

        Args:
            result: Structure dict from MetricsAdapter.get_structure()
            format: Output format ('text', 'json')
        """
        if format == 'json':
            print_json_result(result)
            return
        if result.get('type') == PROVENANCE_RESULT_TYPE:  # ?view=provenance
            render_provenance(result)
            return

        # Text format - single file stats
        if 'file' in result and 'summary' not in result:
            file_name = result.get('file', 'file')
            lines = result.get('lines', {})
            elements = result.get('elements', {})
            complexity = result.get('complexity', {})
            quality = result.get('quality', {})

            print(f"File Statistics: {file_name}\n")
            print(f"Lines:      {lines.get('total', 0)} ({lines.get('code', 0)} code, {lines.get('comments', 0)} comments)")
            print(f"Functions:  {elements.get('functions', 0)}")
            print(f"Classes:    {elements.get('classes', 0)}")
            print(f"Complexity: {complexity.get('average', 0):.2f} (avg), {complexity.get('max', 0)} (max)")
            print(f"Quality:    {quality.get('score', 0):.1f}/100")

            # Show issues if present
            issues = result.get('issues', {})
            long_funcs = issues.get('long_functions', [])
            deep_nesting = issues.get('deep_nesting', [])
            if long_funcs or deep_nesting:
                print("\nIssues:")
                if long_funcs:
                    print(f"  Long functions: {len(long_funcs)}")
                if deep_nesting:
                    print(f"  Deep nesting: {len(deep_nesting)}")
            _print_test_scope(result)
            _print_issue_count_line(result)
            render_meta_warnings(result)
            return

        # Text format - directory stats
        if 'summary' in result:
            path = result.get('source', result.get('path', '.'))
            s = result['summary']
            print(f"Codebase Statistics: {path}\n")
            print(f"Files:      {s['total_files']}")
            print(f"Lines:      {s['total_lines']:,} ({s['total_code_lines']:,} code)")
            print(f"Functions:  {s['total_functions']}")
            print(f"Classes:    {s['total_classes']}")
            print(f"Complexity: {_average(s['avg_complexity'], '{:.2f} (avg)', 'no functions')}")
            print(f"Quality:    {_average(s['avg_quality_score'], '{:.1f}/100', 'no files')}")

            if result.get('population'):
                p = result['population']
                print(f"Summary:    {p['filtered_files']} filtered files of {p['analyzed_files']} analyzed; "
                      f"{len(result.get('files', []))} file rows displayed")
            _print_file_rows(result)
            _print_hotspots(result)
            _print_test_scope(result)
            _print_issue_count_line(result)
            render_meta_warnings(result)

    @staticmethod
    def render_element(result: dict, format: str = 'text') -> None:
        """Render file-specific statistics.

        Args:
            result: Element dict from MetricsAdapter.get_element()
            format: Output format ('text', 'json')
        """
        if format == 'json':
            print_json_result(result)
            return

        # Text format - file stats
        print(f"File: {result.get('file', 'unknown')}")
        print("\nLines:")
        print(f"  Total:    {result['lines']['total']}")
        print(f"  Code:     {result['lines']['code']}")
        print(f"  Comments: {result['lines']['comments']}")
        print(f"  Empty:    {result['lines']['empty']}")
        print("\nElements:")
        print(f"  Functions: {result['elements']['functions']}")
        print(f"  Classes:   {result['elements']['classes']}")
        print(f"  Imports:   {result['elements']['imports']}")
        print("\nComplexity:")
        print(f"  Average:   {result['complexity']['average']:.2f}")
        print(f"  Max:       {result['complexity']['max']}")
        print("\nQuality:")
        print(f"  Score:     {result['quality']['score']:.1f}/100")
        print(f"  Long funcs: {result['quality']['long_functions_count']}")
        print(f"  Deep nest:  {result['quality']['deep_nesting_count']}")
        _print_issue_count_line(result)
        render_meta_warnings(result)
