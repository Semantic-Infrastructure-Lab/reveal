"""Rendering functions for diff:// adapter output."""

import difflib
import shlex
from typing import Dict, Any, List, Optional

from reveal.analyzers.imports.service import edge_rule_disclosures, edge_rule_fields
from reveal.utils import print_json_result
from reveal.utils.warning_render import meta_warning_lines, rule_text_lines
from reveal.utils.formatting import lines_label
from reveal.utils.lines import split_lines
from reveal.utils.shown_names import name_of, quoted_name


def render_diff(diff_result: Dict[str, Any], format: str = 'text',
                is_element: bool = False) -> None:
    """Render diff result in specified format.

    Args:
        diff_result: Output from DiffAdapter.get_structure() or get_element()
        format: 'text' or 'json'
        is_element: True if this is an element-specific diff
    """
    if format == 'json':
        render_diff_json(diff_result)
    else:
        if is_element:
            render_element_diff_text(diff_result)
        else:
            render_diff_text(diff_result)


def render_diff_text(diff_result: Dict[str, Any]) -> None:
    """Render diff in human-readable text format.

    Args:
        diff_result: Diff result from DiffAdapter
    """
    left = diff_result.get('left', {})
    right = diff_result.get('right', {})
    summary = diff_result.get('summary', {})
    details = diff_result.get('diff', {})

    _render_diff_header(left, right)

    has_changes = _render_diff_summary(summary)
    if not has_changes:
        return

    print()

    # Detailed changes
    _render_functions_section(details.get('functions', []))
    _render_classes_section(details.get('classes', []))
    _render_imports_section(details.get('imports', []))
    for category in _categories_in_order(details):
        if category not in _OWN_SECTIONS:
            _render_named_section(category, details[category])

    # Breadcrumbs - suggest next steps
    _render_diff_breadcrumbs(left, right, details)


def _render_diff_header(left: Dict[str, Any], right: Dict[str, Any]) -> None:
    """Render diff header."""
    print()
    print("=" * 70)
    print(f"Structure Diff: {left.get('uri', '?')} → {right.get('uri', '?')}")
    print("=" * 70)
    print()


def _has_changes(data: Dict[str, int]) -> bool:
    """Check if category has any changes."""
    return any(data.get(key, 0) > 0 for key in ['added', 'removed', 'modified'])


def _render_category_summary(category_name: str, data: Dict[str, int], show_modified: bool = True) -> bool:
    """Render summary for a single category.

    Args:
        category_name: Name of category (e.g., 'Functions', 'Classes')
        data: Dict with 'added', 'removed', and optionally 'modified' counts
        show_modified: Whether to include modified count in output

    Returns:
        True if category has changes, False otherwise
    """
    if not _has_changes(data):
        return False

    if show_modified and data.get('modified', 0) > 0:
        print(f"  {category_name}:  +{data['added']} -{data['removed']} ~{data['modified']}")
    else:
        print(f"  {category_name}:  +{data['added']} -{data['removed']}")

    return True


_OWN_SECTIONS = ('functions', 'classes', 'imports')


def _categories_in_order(categories: Dict[str, Any]) -> List[str]:
    """Functions, classes and imports first, then the other categories as the diff lists them."""
    return ([c for c in _OWN_SECTIONS if c in categories]
            + [c for c in categories if c not in _OWN_SECTIONS])


def _render_diff_summary(summary: Dict[str, Any]) -> bool:
    """Render summary section.

    Returns:
        True if changes detected, False otherwise
    """
    print("📊 Summary:")
    print()

    has_changes = False

    # functions, classes, imports, then every other category the analyzers emit (BACK-1732)
    for category in _categories_in_order(summary):
        if summary[category]:
            has_changes |= _render_category_summary(category.capitalize(), summary[category],
                                                    show_modified=category != 'imports')

    if not has_changes:
        print("  No structural changes detected")
        print()

    return has_changes


def _render_functions_section(functions: list) -> None:
    """Render functions detail section."""
    if not functions:
        return

    print("🔧 Functions:")
    print()
    for func in functions:
        _render_function_change(func)


def _in_file(entry: Dict[str, Any]) -> str:
    """`  (path)` after an entry's name in a directory diff, where names repeat across files."""
    return f"  ({entry['file']})" if entry.get('file') else ''


def _render_function_change(func: Dict[str, Any]) -> None:
    """Render a single function change."""
    change_type = func['change']
    name = func['name']

    if change_type == 'added':
        print(f"  + {name}{_in_file(func)}")
        _render_function_metadata(func)
        print(f"      [NEW - {lines_label(_shown(func.get('line_count')))}, complexity {_shown(func.get('complexity'))}]")
        print()

    elif change_type == 'removed':
        print(f"  - {name}{_in_file(func)}")
        _render_function_metadata(func)
        print("      [REMOVED]")
        print()

    elif change_type == 'modified':
        print(f"  ~ {name}{_in_file(func)}")
        _render_function_modifications(func.get('changes', {}))
        print()


def _render_function_metadata(func: Dict[str, Any]) -> None:
    """Render function metadata (line, signature)."""
    line = func.get('line')
    sig = func.get('signature', '')
    if line:
        print(f"      Line {line}")
    if sig:
        print(f"      {sig}")


def _shown(measure: Optional[int]) -> Any:
    """A measure as text has it: ``?`` for one nobody took."""
    return '?' if measure is None else measure


def _render_measure(label: str, change: Dict[str, Any]) -> None:
    """Render one measure that changed; with no delta when a side was not measured."""
    delta = '' if change['delta'] is None else f" ({change['delta']:+})"
    print(f"      {label}: {_shown(change['old'])} → {_shown(change['new'])}{delta}")


def _render_function_modifications(changes: Dict[str, Any]) -> None:
    """Render function modifications."""
    if 'signature' in changes:
        print("      Signature:")
        print(f"        - {changes['signature']['old']}")
        print(f"        + {changes['signature']['new']}")

    if 'complexity' in changes:
        _render_measure('Complexity', changes['complexity'])

    if 'line_count' in changes:
        _render_measure('Lines', changes['line_count'])

    if 'line' in changes:
        print(f"      Line: {changes['line']['old']} → {changes['line']['new']}")


def _render_classes_section(classes: list) -> None:
    """Render classes detail section."""
    if not classes:
        return

    print("📦 Classes:")
    print()
    for cls in classes:
        _render_class_change(cls)


def _render_class_change(cls: Dict[str, Any]) -> None:
    """Render a single class change."""
    change_type = cls['change']
    name = cls['name']

    if change_type == 'added':
        print(f"  + {name}{_in_file(cls)}")
        _render_class_metadata(cls, show_method_count=True)
        print()

    elif change_type == 'removed':
        print(f"  - {name}{_in_file(cls)}")
        line = cls.get('line')
        if line:
            print(f"      Line {line}")
        print("      [REMOVED]")
        print()

    elif change_type == 'modified':
        print(f"  ~ {name}{_in_file(cls)}")
        _render_class_modifications(cls.get('changes', {}))
        print()


def _render_class_metadata(cls: Dict[str, Any], show_method_count: bool = False) -> None:
    """Render class metadata."""
    line = cls.get('line')
    bases = cls.get('bases', [])

    if line:
        print(f"      Line {line}")
    if bases:
        print(f"      Bases: {', '.join(bases)}")

    if show_method_count:
        method_count = cls.get('method_count', 0)
        print(f"      [NEW - {method_count} methods]")


def _render_class_modifications(changes: Dict[str, Any]) -> None:
    """Render class modifications."""
    if 'bases' in changes:
        old_bases = changes['bases']['old']
        new_bases = changes['bases']['new']
        print("      Bases:")
        print(f"        - {', '.join(old_bases) if old_bases else '(none)'}")
        print(f"        + {', '.join(new_bases) if new_bases else '(none)'}")

    if 'methods' in changes:
        added = changes['methods']['added']
        removed = changes['methods']['removed']
        old_count = changes['methods']['count_old']
        new_count = changes['methods']['count_new']

        if added:
            print(f"      Methods added: {', '.join(added)}")
        if removed:
            print(f"      Methods removed: {', '.join(removed)}")
        print(f"      Method count: {old_count} → {new_count}")


def _render_imports_section(imports: list) -> None:
    """Render imports detail section."""
    if not imports:
        return

    print("📥 Imports:")
    print()
    for imp in imports:
        if imp['change'] == 'added':
            print(f"  + {imp['content']}{_in_file(imp)}")
        elif imp['change'] == 'removed':
            print(f"  - {imp['content']}{_in_file(imp)}")
    print()


def _render_named_section(category: str, elements: list) -> None:
    """Render a category compared by element name: interfaces, structs, enums, types... (BACK-1732)."""
    if not elements:
        return

    print(f"🧩 {category.capitalize()}:")
    print()
    for element in elements:
        marker = {'added': '+', 'removed': '-', 'modified': '~'}.get(element['change'], '?')
        print(f"  {marker} {element['name']}{_in_file(element)}")
        if element.get('line'):
            print(f"      Line {element['line']}")
        if element['change'] == 'removed':
            print("      [REMOVED]")
        for field, change in element.get('changes', {}).items():
            print(f"      {field}: {change['old']} → {change['new']}")
        print()


def _print_body_diff(old: str, new: str) -> None:
    """Print a unified diff of two element bodies."""
    for line in difflib.unified_diff(split_lines(str(old)), split_lines(str(new)),
                                     'old', 'new', lineterm='', n=2):
        print(f"    {line}")
    print()


def render_element_diff_text(diff_result: Dict[str, Any]) -> None:
    """Render element-specific diff in text format.

    Args:
        diff_result: Element diff result
    """
    diff_type = diff_result.get('change')
    name = diff_result.get('name')

    print()
    print("=" * 70)
    print(f"Element Diff: {name}")
    print("=" * 70)
    print()

    if diff_type == 'added':
        print(f"✅ Element '{name}' was ADDED")
        print()
        element = diff_result.get('element', {})
        _render_element_details(element)
        return

    if diff_type == 'removed':
        print(f"❌ Element '{name}' was REMOVED")
        print()
        element = diff_result.get('element', {})
        _render_element_details(element)
        return

    if diff_type == 'unchanged':
        print(f"✓ Element '{name}' is UNCHANGED")
        print()
        print(diff_result.get('message', ''))
        print()
        return

    if diff_type == 'modified':
        print(f"~ Element '{name}' was MODIFIED")
        print()
        changes = diff_result.get('changes', {})
        if not changes:
            print("No changes detected")
        else:
            for key, change in changes.items():
                old = change.get('old')
                new = change.get('new')
                print(f"  {key}:")
                if key == 'body':
                    _print_body_diff(old, new)
                    continue
                print(f"    - {old}")
                print(f"    + {new}")
                print()


def _render_element_details(element: Dict[str, Any]) -> None:
    """Render element details.

    Args:
        element: Element dict
    """
    for key, value in element.items():
        if key in ['name', 'type']:
            continue
        print(f"  {key}: {value}")
    print()


def _local_path(uri: str) -> str:
    """The working-tree path a diff side names: `git://path@REF` and the legacy
    `git://REF/path` give `path` (the forms diff/git.py accepts), `file://x`
    gives `x`, a plain path is itself. A bare ref or overview gives '.'."""
    if uri.startswith('git://'):
        rest = uri[len('git://'):]
        if '@' in rest:
            path = rest.rsplit('@', 1)[0]
        elif '/' in rest:
            path = rest.split('/', 1)[1]
        else:
            path = ''
        return path.rstrip('/') or '.'
    if uri.startswith('file://'):
        return uri[len('file://'):] or '.'
    return uri or '.'


def _render_diff_breadcrumbs(left: Dict[str, Any], right: Dict[str, Any],
                             details: Dict[str, Any]) -> None:
    """Render breadcrumbs after diff output.

    Every suggested command must run as printed (BACK-1503: after a git-ref
    diff all four failed -- a git:// URI used as a filesystem path, an
    `--circular` flag that does not exist, a `/element` suffix on a git://
    right side, which is not split, BACK-1494).

    Args:
        left: Left side metadata
        right: Right side metadata
        details: Diff details with changed elements
    """
    print()
    print("---")
    print()

    left_uri = left.get('uri', '')
    right_uri = right.get('uri', '')
    path = right.get('file') or quoted_name(_local_path(name_of(right_uri)))
    is_dir = 'directory' in str(right.get('type', '')) or 'directory' in str(left.get('type', ''))

    # Detect code review workflow (using git refs)
    is_code_review = 'git://' in left_uri or 'git://' in right_uri

    if is_code_review:
        print("Code Review Workflow:")
        print()

    # Get changed functions to suggest deep dive
    functions = details.get('functions', [])
    modified_funcs = [f for f in functions if f.get('change') == 'modified']

    step = 1
    if modified_funcs and not is_dir:
        func_name = modified_funcs[0].get('name', '')
        if func_name:
            # The subcommand with the element after the right side, git:// sides included (BACK-2768, BACK-2214).
            cmd = f"reveal diff {shlex.quote(left_uri)} {shlex.quote(f'{right_uri}/{func_name}')}"
            print(f"  {step}. {cmd}")
            print(f"     └─ Deep dive into {func_name} changes")
            print()
            step += 1

    if is_code_review:
        print(f"  {step}. reveal metrics {path}            # Check complexity trends")
        step += 1
        print(f"  {step}. reveal imports . --circular    # Check for new cycles")
        step += 1
        print(f"  {step}. reveal check {path}            # Quality check")
    else:
        print(f"Next: reveal metrics {path}      # Analyze complexity trends")
        print(f"      reveal check {path}      # Check quality after changes")
        print("      reveal help://diff         # Learn more about diff adapter")


def render_diff_json(diff_result: Dict[str, Any]) -> None:
    """Render diff in JSON format, through the one JSON funnel: the invocation's retirement notes, config warnings
    and unused-input warnings reach ``meta.warnings`` instead of stderr (BACK-2768).

    Args:
        diff_result: Diff result
    """
    print_json_result(diff_result)


# A caveat true of every compared snapshot: behind the Rules pointer with the counting rules (BACK-2599).
_STANDING_RULE_TYPES = frozenset({'complexity_is_unweighted'})


def _render_edge_rule(report: Dict[str, Any]) -> List[str]:
    """The counting rules of the report's numbers and its standing caveat as the one Rules pointer, then what this
    comparison left uncertain or uncounted (the rule's request-specific sentences, BACK-2685): one block."""
    rule = [*rule_text_lines(report, fields=edge_rule_fields(report), standing_types=_STANDING_RULE_TYPES),
            *edge_rule_disclosures(report.get('edge_rule'))]
    return ['\n'.join(rule) + '\n'] if rule else []


def _diff_warning_lines(report: Dict[str, Any]) -> List[str]:
    """The report's warnings, each both snapshots raised once; the standing caveat goes behind the Rules pointer only on
    an answer that prints the pointer (not a failure or an identical tree, which return before it)."""
    compared = not report.get('error') and report['analysis'].get('basis') != 'identical_tree'
    return _merge_side_warnings(meta_warning_lines(report, skip_types=_STANDING_RULE_TYPES if compared else None))


def architecture_diff_text(report: Dict[str, Any], *, title: str = 'Architecture Diff') -> str:
    """Compact human-readable rendering of an architecture_diff report.

    JSON is the primary contract (design doc: "JSON-first, no verdict") —
    this is a convenience summary for terminal use, not a demand.
    """
    lines = _diff_warning_lines(report)
    if report.get('error'):
        lines.append(str(report['error']))
        for side, components in report['analysis']['snapshots'].items():
            lines.extend(f'  {side} {component}: {state}' for component, state in components.items()
                         if state != 'complete')
        return '\n'.join(lines) + '\n'
    deltas = report['deltas']
    lines.append(f"{title}: {report['path']}")
    lines.append(f"  {report['base_ref']} -> {report['head_ref']}\n")
    if report['analysis'].get('basis') == 'identical_tree':
        # Proved equal by tree id, so neither side was analyzed: no measured-looking zeros (BACK-2282).
        lines.append(f"No architectural change: the working tree under {report['path']} "
                     f"is identical to {report['base_ref']}, so neither snapshot was analyzed.")
        return '\n'.join(lines) + '\n'
    lines += _render_edge_rule(report)

    fan_in = deltas['fan_in']
    if fan_in:
        lines.append(f"Fan-in changes ({len(fan_in)})")
        for e in fan_in:
            lines.append(f"  {e['file']:<54}  {_count_cell(e['base'], 'new')} -> "
                         f"{_count_cell(e['head'], 'removed')}  ({_signed(e['change'])})")
        lines.append('')

    fan_out = deltas['fan_out']
    if fan_out:
        lines.append(f"Fan-out changes ({len(fan_out)})")
        for e in fan_out:
            lines.append(f"  {e['file']:<54}  {_count_cell(e['base'], 'new')} -> "
                         f"{_count_cell(e['head'], 'removed')}  ({_signed(e['change'])})")
        lines.append('')

    cg = deltas['circular_groups']
    if cg['introduced'] or cg['resolved']:
        lines.append("Circular groups")
        for group in cg['introduced']:
            lines.append(f"  + introduced: {', '.join(group)}")
        for group in cg['resolved']:
            lines.append(f"  - resolved:   {', '.join(group)}")
        lines.append('')

    lines += _coupling_lines(deltas['component_coupling'])

    centroid = deltas['complexity_centroid']
    population = f"top {centroid['top_n']}" if centroid['top_n'] else 'all functions'
    lines.append(f"Complexity centroid ({population}): {centroid['base']} -> {centroid['head']}  ({_signed(centroid['change'])})")

    lines.extend(_diff_entry_point_lines(deltas['entry_points']))
    return '\n'.join(lines) + '\n'


def _coupling_lines(coupling: List[Dict[str, Any]]) -> List[str]:
    """Component cohesion changes; a side whose cohesion is declined reads n/a (BACK-1428)."""
    if not coupling:
        return []
    lines = [f"Component coupling changes ({len(coupling)})"]
    for c in coupling:
        base = 'n/a' if c.get('declined_on') == 'base' else c['base_cohesion']
        head = 'n/a' if c.get('declined_on') == 'head' else c['head_cohesion']
        lines.append(f"  {c['component']:<44}  {base} -> {head}  ({_signed(c['change'])})")
    return [*lines, '']


def _diff_entry_point_lines(eps: Dict[str, List[str]]) -> List[str]:
    if not (eps['added'] or eps['removed']):
        return []
    return ['\nEntry points', *(f'  + {file}' for file in eps['added']),
            *(f'  - {file}' for file in eps['removed'])]


def _count_cell(value: Optional[int], absent: str) -> str:
    """A fan count, or 'new'/'removed' for a file only one side has (BACK-2554)."""
    return absent if value is None else str(value)


_SIDE_PREFIXES = ('base: ', 'head: ')


def _merge_side_warnings(lines: List[str]) -> List[str]:
    """Print a diagnostic both snapshots raised once, as 'base and head: ...' (BACK-2554).

    The JSON keeps one entry per side (each names its snapshot); only the text
    collapses an identical message, so a caveat is not printed twice.
    """
    marker = '  ⚠ '
    bodies: Dict[str, set] = {}
    for line in lines:
        if line.startswith(marker):
            text = line[len(marker):]
            for prefix in _SIDE_PREFIXES:
                if text.startswith(prefix):
                    bodies.setdefault(text[len(prefix):], set()).add(prefix)
    both = {body for body, sides in bodies.items() if len(sides) == len(_SIDE_PREFIXES)}
    merged: List[str] = []
    emitted: set = set()
    for line in lines:
        shown: Optional[str] = line[len(marker):] if line.startswith(marker) else None
        body = next((shown[len(p):] for p in _SIDE_PREFIXES if shown and shown.startswith(p)), None)
        if body is not None and body in both:
            if body not in emitted:
                emitted.add(body)
                merged.append(f"{marker}base and head: {body}")
            continue
        merged.append(line)
    return merged


def _signed(value: Optional[float]) -> str:
    if value is None:
        return 'n/a'
    return f'+{value}' if value > 0 else str(value)
