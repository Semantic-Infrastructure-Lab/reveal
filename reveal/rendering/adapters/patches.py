"""Text body for patches:// results; format and diagnostics use the shared boundary."""

from typing import Any, Dict, List

from ..base import BaseRenderer, RenderOptions, capped_section
from ...utils.results import lost_evidence, outcome_of
from ...utils.warning_render import meta_warning_lines, rule_text_lines

# Caveats true of every patches and pressure answer (W-PATCHES-1, W-TESTABILITY-1/2) and a selected project's test-path
# basis print as the one Rules pointer; their full text stays in JSON (BACK-2599). Request-specific warnings (failed,
# skipped or unscanned files) stay in the warning block.
STANDING_RULE_TYPES: frozenset = frozenset()  # standing limits are meta.known_limits, a rule field (BACK-3023)
RULE_FIELDS = ('test_scope.basis', 'meta.known_limits')


def patch_hotspot_lines(rows: List[Dict[str, Any]], note: str = '') -> List[str]:
    lines = ["Production Patch Hotspots"]
    if not rows:
        lines.append(f"  {note}" if note else "  none above threshold")
        lines.append("")
        return lines
    for row in rows:
        lines.append("")
        lines.append(f"  {row.get('key')}")
        lines.append(
            f"    patched {row.get('patch_count', 0)} times across "
            f"{row.get('test_count', 0)} test(s)"
        )
        categories = row.get('boundary_categories') or []
        if categories:
            lines.append(f"    boundary categories: {', '.join(categories)}")
        profiles = row.get('related_profiles') or []
        if profiles:
            # JSON lists every profile; the header says when text shows only 3 (BACK-1551).
            shown = f" (3 of {len(profiles)}; --format json lists all)" if len(profiles) > 3 else ""
            lines.append(f"    related production functions{shown}:")
            for profile in profiles[:3]:
                lines.append(
                    f"      {profile.get('file')}::{profile.get('function')} "
                    f"(cx {profile.get('complexity')}, line {profile.get('line')})"
                )
        lines.append(f"    suggestion: {row.get('suggestion')}")
    lines.append("")
    return lines


def boundary_hotspot_lines(rows: List[Dict[str, Any]]) -> List[str]:
    lines = ["Boundary Fan-Out Hotspots"]
    if not rows:
        lines.append("  none above threshold")
        lines.append("")
        return lines
    for row in rows:
        lines.append("")
        lines.append(f"  {row.get('file')}::{row.get('function')}")
        lines.append(f"    complexity: {row.get('complexity')}  lines: {row.get('lines')}")
        lines.append(f"    categories: {', '.join(row.get('categories', []))}")
        if row.get('patch_count'):
            lines.append(f"    related patch pressure: {row.get('patch_count')} patches")
        lines.append(f"    suggestion: {row.get('suggestion')}")
    lines.append("")
    return lines


def _scope_line(scope: Any) -> str:
    if not isinstance(scope, dict):
        return 'Test scope: unknown'
    line = f"Test scope: {scope.get('rule')} ({scope.get('files_scanned', 0)} test files scanned)"
    if scope.get('basis') and (scope.get('include_anchor_name') or 'additional_paths' in scope):
        # A basis that departs from the default changes what counted, so it stays beside the pointer: no project
        # boundary (the scan root's own name counts as a test path, as imports keeps it, BACK-2685) or a declared
        # test_layout (additional paths, or the whole scope by '.'). A selected project's default basis is behind it.
        line += f"; {scope['basis']} (anchor: {scope.get('anchor', '.')})"
    if scope.get('outside_anchor_roots'):
        line += f"; outside-anchor suites: {len(scope['outside_anchor_roots'])} (conventions only)"
    return line


def rules_and_warning_lines(result: Dict[str, Any]) -> List[str]:
    """The one Rules pointer, then the request-specific warnings and errors the shared seam would have printed."""
    return [*rule_text_lines(result, fields=RULE_FIELDS, standing_types=STANDING_RULE_TYPES),
            *meta_warning_lines(result, skip_types=STANDING_RULE_TYPES)]


def pressure_text(report: Dict[str, Any]) -> str:
    summary = report.get('summary', {})
    lines = [
        f"Patch Pressure: {report.get('source')}",
        f"Tests: {', '.join(report.get('test_paths', []))}",
        _scope_line(report.get('test_scope')),
        "-" * 50,
        f"Patch uses: {summary.get('total_patch_uses', 0)}  "
        f"Patch targets: {summary.get('total_patch_targets', 0)}",
        "",
    ]
    lines += patch_hotspot_lines(report.get('patch_hotspots', []), note=report.get('patch_note', ''))
    lines += boundary_hotspot_lines(report.get('boundary_hotspots', []))
    lines += [
        "Summary",
        f"  {summary.get('patch_groups_reported', 0)} patch hotspot(s) reported",
        f"  {summary.get('boundary_profiles_reported', 0)} boundary hotspot(s) reported",
        *rules_and_warning_lines(report),
    ]
    return "\n".join(lines)


class PatchesRenderer(BaseRenderer):
    RENDERS_META_WARNINGS = True  # both bodies print them after their Rules pointer

    @classmethod
    def render_structure(cls, result: Dict[str, Any], format: str = 'text', top=None):
        """?view=pressure answers the pressure report: its text body, or the shared JSON and failure boundary."""
        if result.get('type') == 'patches_pressure' and format != 'json' and outcome_of(result) != 'failed':
            return pressure_text(result)  # the report owner already ranked and capped both hotspot lists
        return super().render_structure(result, format)

    """Render patch pressure without writing domain text to stdout."""

    @classmethod
    def _render_text(cls, result: Dict[str, Any], options: RenderOptions = RenderOptions()) -> str:
        if outcome_of(result) == 'failed':
            return ''
        query = result.get('query', {})
        lines = [f"Patch Pressure: {result.get('source', '')}",
                 f"Grouped by: {query.get('view', 'target')}",
                 f"Patch uses: {result.get('total_uses', 0)}  Targets: {result.get('total_targets', 0)}",
                 _scope_line(result.get('test_scope'))]
        if query.get('suppress', True):
            lines.append('(sys.stdout/stderr and builtins suppressed — use --suppress off to include)')
        lines.append('')
        groups = result.get('groups', [])
        if not groups:
            incomplete = lost_evidence(result.get('meta', {}).get('warnings'))
            empty = ('No patch pressure groups in the available observations.' if incomplete
                     else 'No patch pressure groups found.')
            lines.extend([empty,
                '  ⚠ Patch detection covers Python (unittest.mock) and '
                "JS/TS (jest/vitest) test suites only — on any other language "
                "this is 'not measured', not 'no patch pressure'."])
        for item in groups:
            lines.extend([str(item.get('key', '<unknown>')),
                f"  patched {item.get('patch_count', 0)} times across {item.get('test_count', 0)} test(s)"])
            if item.get('private_patch_count', 0):
                lines.append(f"  private/internal patches: {item['private_patch_count']}")
            if item.get('max_patches_in_test', 0) > 1:
                lines.append(f"  max patches in one test: {item['max_patches_in_test']}")
            examples = item.get('examples', [])
            if examples:
                lines.append('  examples:')
                lines.extend(capped_section(examples, options.max_examples,
                    lambda ex: f"    {ex.get('test_file')}::{ex.get('test_name')} L{ex.get('line')}"))
            lines.append('')
        lines.extend(rules_and_warning_lines(result))
        return '\n'.join(lines) + '\n'
