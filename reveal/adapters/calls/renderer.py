"""Renderer for calls:// adapter output."""

import os
import sys
from typing import Any, Dict, List, Set, Tuple

from reveal.utils import print_json_result
from reveal.utils.results import LOST_EVIDENCE, uncut_total
from reveal.utils.warning_render import meta_warning_lines, rule_text_lines

from .caps import row_cuts
from .confidence import MODULE_SCOPE_LANGUAGES

# Standing limits (analysis_limit, scope_limit) are meta.known_limits, a rule field (BACK-3023); the caveats left in
# meta.warnings that this pointer still covers are the measurement declines.
_STANDING_RULE_TYPES = frozenset({'derived_signal', 'implicit_exclusion', 'not_measured'})
_RULE_FIELDS = ('walk_rule.text', 'rule', 'edge_rule.text', 'meta.known_limits')
# The languages actually encountered are request-specific uncertainty, not boilerplate.
_REQUEST_WARNING_CODES = frozenset({'W-CALLS-10', 'W-CALLS-12'})

# Printed above every view: what the answer lost, what no measurement covers (W-CALLS-9/10) and what the
# function-value rule left out (BACK-2229).
_ALWAYS_SHOWN = LOST_EVIDENCE | {'not_measured', 'function_values_dropped', 'analysis_capped', 'excluded_unread', 'not_indexed'}



_LABEL_WIDTH = 80


def short_callee(callee: str) -> str:
    """A callee label for the text view: past 80 characters, each outermost argument list prints as ``(...)``, so a call
    on an anonymous-class or lambda receiver reads ``new Thread(...).start``, not its whole body (BACK-3003). JSON keeps
    the exact text, which the call index matches on."""
    if len(callee) <= _LABEL_WIDTH:
        return callee
    out, depth = [], 0
    for char in callee:
        if char == '(':
            if depth == 0:
                out.append('(...')
            depth += 1
        elif char == ')' and depth:
            depth -= 1
            if depth == 0:
                out.append(')')
        elif depth == 0:
            out.append(char)
    return ''.join(out)

def _no_callers_line(data: Dict[str, Any], target: str) -> str:
    """The empty callers verdict, qualified when ``--exclude`` left files unread (BACK-2949)."""
    if any(w.get('type') == 'excluded_unread' for w in data.get('meta', {}).get('warnings', [])):
        return f"  No callers observed for '{target}'; see the ⚠ above: this may be incomplete."
    unread = sorted(set(data.get('meta', {}).get('capability_tier', {}).get('by_language', {})) - MODULE_SCOPE_LANGUAGES)
    # W-CALLS-7 for this request's languages: zero may only mean the call sits there (BACK-3107).
    limit = (f" Calls outside named functions (class bodies, top-level code, anonymous functions) are not indexed "
             f"for {', '.join(unread)}." if unread else '')
    return f"  No callers found for '{target}'.{limit}"


def _print_rule_budget(data: Dict[str, Any], detail: bool) -> None:
    for line in rule_text_lines(data, fields=_RULE_FIELDS, standing_types=_STANDING_RULE_TYPES,
                                detail=detail, detail_supported=data.get('type') == 'calls_callees',
                                preserve_codes=_REQUEST_WARNING_CODES):
        print(line)


def render_calls_structure(data: Dict[str, Any], output_format: str, *, detail: bool = False) -> None:
    """Render calls:// adapter results.

    Args:
        data: Result dict from CallsAdapter.get_structure()
        output_format: 'text', 'json', or 'dot'
    """
    if output_format == 'json':
        print_json_result(data)
        return

    if output_format == 'text':
        _print_rule_budget(data, detail)

    if data.get('type') == 'calls_callees' and 'levels' in data:
        _render_callee_walk(data, output_format)
        return
    for line in meta_warning_lines({'meta': {'warnings': _leading_warnings(data, compact_rules=output_format == 'text')}}):
        print(line, file=sys.stderr if output_format == 'dot' else sys.stdout)

    if data.get('type') == 'calls_callees_recursive':
        if output_format == 'dot':
            _render_callees_recursive_dot(data)
        else:
            _render_callees_recursive_text(data)
        return

    if data.get('type') == 'calls_module_graph':
        if output_format == 'dot':
            _render_module_graph_dot(data)
        else:
            _render_module_graph_text(data)
        return

    if data.get('type') == 'calls_callees':
        _render_callees_text(data)
        return

    if data.get('type') == 'calls_ranking':
        _render_ranking_text(data)
        return

    if output_format == 'dot':
        _render_dot(data)
        return

    _render_text(data)


def _render_callee_walk(data: Dict[str, Any], output_format: str) -> None:
    """?callees=X&depth=N (or &detail=full): the tree prints every warning under its rule; dot puts them
    on stderr, as every dot view does."""
    if output_format != 'dot':
        _render_callee_walk_text(data)
        return
    for line in meta_warning_lines({'meta': {'warnings': data.get('meta', {}).get('warnings', [])}}):
        print(line, file=sys.stderr)
    _render_callees_recursive_dot(data)


def _text_warnings(data: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [w for w in data.get('meta', {}).get('warnings', [])
            if w.get('type') not in _STANDING_RULE_TYPES or w.get('code') in _REQUEST_WARNING_CODES]


def _leading_warnings(data: Dict[str, Any], *, compact_rules: bool = False) -> List[Dict[str, Any]]:
    """The warnings printed above a view: every one for the per-definition callees view and the module
    graph, which print no caveat of their own (lane D finding e: scope_hidden was dropped; the module
    graph's are the imports engine's, a partial parse among them); else what the answer lost and what no
    measurement covers."""
    warnings: List[Dict[str, Any]] = data.get('meta', {}).get('warnings', [])
    if compact_rules:
        warnings = _text_warnings(data)
    if data.get('type') in ('calls_callees', 'calls_module_graph'):
        return warnings
    return [w for w in warnings if w.get('type') in _ALWAYS_SHOWN]


def _print_caveats(data: Dict[str, Any]) -> None:
    """The warnings ``_leading_warnings`` did not print above the view: the dispatch caveats and, for a
    scope with nothing to rank, the tree gitignore hid (BACK-2247). One rule for every view that prints
    them, so a new view cannot pick its own."""
    for w in _text_warnings(data):
        if w.get('type') not in _ALWAYS_SHOWN:
            print(f"⚠ {w['message']}")


def _print_absent_detail(data: Dict[str, Any]) -> None:
    hint = data.get('hint')
    if hint:
        print(f"Hint: {hint}\n")
    _print_caveats(data)


_PLACES_SHOWN = 5


def _print_definitions(data: Dict[str, Any]) -> None:
    """``Defined in: 2 places (a.py:1, b.py:2); ...``: present only when the queried name has several (BACK-2479)."""
    definitions = data.get('definitions') or []
    if definitions:
        places = ', '.join(f"{d['file']}:{d['line']}" for d in definitions[:_PLACES_SHOWN])
        if len(definitions) > _PLACES_SHOWN:  # a common method name has hundreds (BACK-2988)
            places += f', and {len(definitions) - _PLACES_SHOWN} more in --format json'
        print(f"Defined in: {len(definitions)} places ({places}); callers are matched by name, "
              f"so these merge the callers of every one of them")


def _render_text(data: Dict[str, Any]) -> None:
    if 'error' in data and 'target' not in data:  # the router reports the error (BACK-1059)
        if 'example' in data:
            print(f"Example: {data['example']}", file=__import__('sys').stderr)
        return
    if 'error' in data:
        # An absent name exits 2 with the router's error line; a 'Callers of: X / Total: 0' answer
        # under it reads as a second, contradictory answer. Keep the hint and the caveats (a tree
        # hidden by .gitignore is why a name can be absent, BACK-2247) (BACK-2538).
        _print_absent_detail(data)
        return
    target = data.get('target', '?')
    depth = data.get('depth', 1)
    total = data.get('total_callers', 0)
    levels = data.get('levels', [])
    path = data.get('path', '.')

    print(f"Callers of: {target}")
    print(f"Project:    {path}")
    if depth > 1:
        print(f"Depth:      {depth}")
    print(f"Total:      {total}")
    _print_definitions(data)
    print()

    if not levels:
        print(_no_callers_line(data, target))
        hint = data.get('hint')
        if hint:
            print(f"\n  Hint: {hint}")
        print()
        # BACK-1198: language-aware dispatch caveat, computed per-request.
        _print_caveats(data)
        return

    for lvl in levels:
        level_num = lvl['level']
        callers = lvl['callers']
        if depth > 1:
            label = "Direct callers" if level_num == 1 else f"Level {level_num} callers"
            print(f"{label}:")
        for rec in callers:
            file_path = rec['file']  # relative path from project root
            caller = rec.get('caller_qualified_name') or rec['caller']
            line = _row_line(rec)
            call_expr = rec.get('call_expr', rec.get('callee', target))
            verb = {'jsx_reference': 'JSX reference to',
                    'call_and_jsx_reference': 'calls and JSX reference to'}.get(rec.get('relationship'), 'calls')
            print(f"  {file_path}:{line}  {caller}  ({verb} {call_expr}){_site_locations(rec)}{_target_evidence_label(rec)}")
        if depth > 1:
            print()


def _target_evidence_label(record: Dict[str, Any]) -> str:
    if record.get('target_resolution') == 'different_definition':
        return f" [name candidate; imported target is {record['target_file']}:{record['target_line']}, a different definition]"
    return ''


def _row_line(rec: Dict[str, Any]) -> int:
    """A callers row's leading line: the caller's first call to the name, else its first JSX use
    (a name only rendered has no call). The definition line is ``caller_def_line`` in JSON (BACK-2714)."""
    sites: List[int] = rec.get('call_lines') or rec.get('reference_lines') or [rec.get('caller_def_line', 0)]
    return min(sites)


def _line_list(label: str, lines: List[int]) -> str:
    return f"{label}{'line' if len(lines) == 1 else 'lines'} {', '.join(map(str, lines))}"


def _site_locations(rec: Dict[str, Any]) -> str:
    """` [call line 3, JSX line 4]`: each kind of site named; a lone call site needs none."""
    calls = sorted(set(rec.get('call_lines', [])))
    references = sorted(set(rec.get('reference_lines', [])))
    if references:
        parts = ([_line_list('call ', calls)] if calls else []) + [_line_list('JSX ', references)]
        return f" [{', '.join(parts)}]"
    return f" [{_line_list('', calls)}]" if len(calls) > 1 else ''


def _callee_sites(call_lines: List[int], reference_lines: List[int]) -> str:
    """` [lines 7, 9]` beside a callee: where the definition calls it (and renders it). Unlike a callers row, a
    callees row leads with no line, so a lone call is named too (BACK-2781)."""
    if reference_lines:
        return _site_locations({'call_lines': call_lines, 'reference_lines': reference_lines})
    return f" [{_line_list('', call_lines)}]" if call_lines else ''


def _render_callees_text(data: Dict[str, Any]) -> None:
    target = data.get('target', '?')
    total = data.get('total_calls', 0)
    matches = data.get('matches', [])
    path = data.get('path', '.')
    builtins_hidden = data.get('builtins_hidden', 0)

    print(f"Callees of: {target}")
    print(f"Project:    {path}")
    print(f"Total:      {total} call(s) across {uncut_total(data, 'matches')} definition(s)")
    if builtins_hidden:
        print(f"            ({builtins_hidden} builtin(s) hidden — use --builtins to include)")
    print()

    if not matches:
        print(f"  No definition of '{target}' found.")
        return

    for match in matches:
        file_path = match['file']
        line = match['line']
        calls = match.get('calls', [])
        print(f"  {file_path}:{line}  {target}")
        if calls:
            references = {r['callee'] for r in match.get('references', [])}
            reference_only = set(match.get('reference_only_calls', []))
            for callee in calls:
                suffix = (' (JSX reference)' if callee in reference_only
                          else ' (includes JSX reference)' if callee in references else '')
                sites = _callee_sites(match.get('call_lines_by_callee', {}).get(callee, []),
                                      sorted({r['line'] for r in match.get('references', []) if r['callee'] == callee}))
                print(f"    → {short_callee(callee)}{suffix}{sites}")
        else:
            print(f"    (no calls detected)")
        print()


def _render_callee_walk_text(data: Dict[str, Any]) -> None:
    """?callees=X&depth=N (or &detail=full): a depth-indented tree from each definition of X, its rule, and
    every warning the answer carries."""
    target = data.get('target', '?')
    definitions = data.get('definitions', [])
    roots = [d for d in definitions if d['level'] == 0]
    print(f"Callees of: {target}  (depth {data.get('depth', 1)})")
    print(f"Project:    {data.get('path', '.')}")
    print(f"Total:      {data.get('total_edges', 0)} call edges: {data.get('total_resolved', 0)} resolved "
          f"({data.get('total_ambiguous', 0)} ambiguous), {data.get('total_unresolved', 0)} external, "
          f"from {len(roots)} definition(s)")
    if data.get('builtins_hidden'):
        print(f"            ({data['builtins_hidden']} builtin(s) hidden at level 1 — use --builtins to include)")
    for line in meta_warning_lines({'meta': {'warnings': _text_warnings(data)}}):
        print(line)
    print()
    if not roots:
        print(f"  No definition of '{target}' found.")
        return
    edges: Dict[Any, List[Dict[str, Any]]] = {}
    for level in data.get('levels', []):
        for edge in level['callees']:
            edges.setdefault((edge['caller_file'], edge['caller_def_line'], edge['caller']), []).append(edge)
    tree = _WalkTree(edges, {(d['file'], d['line'], d['name']): d for d in definitions}, capped=bool(row_cuts(data)))
    for root in roots:
        for line in tree.lines(root, '  ', ''):
            print(line)
        print()


class _WalkTree:
    """Pre-order lines of the callee walk: an edge whose target is expanded elsewhere says where. A
    definition is keyed by (file, line, name): two definitions can share a line (one-line JS, ``<module>``
    and a function on line 1), and a (file, line) key gave both one edge list, so the text recursed
    without end (BACK-2781)."""

    def __init__(self, edges: Dict[Any, List[Dict[str, Any]]], definitions: Dict[Any, Dict[str, Any]], *,
                 capped: bool = False):
        self.edges, self.definitions = edges, definitions
        self.capped = capped  # a row cap may have left out a definition's calls: having none listed is not having none
        self.printed: Set[Tuple[Any, Any, Any]] = set()

    def lines(self, node: Dict[str, Any], pad: str, label: str) -> List[str]:
        key = (node['file'], node['line'], node['name'])
        self.printed.add(key)
        out = [f"{pad}{label or node['name']}  {node['file']}:{node['line']}"]
        if 'params' in node:
            out.append(f"{pad}    params: {'unavailable' if node['params'] is None else ', '.join(node['params']) or '(none)'}")
            out.append(f"{pad}    effects: {', '.join(node['effects']) or '(none)'}")
        children = self.edges.get(key, [])
        if node['expanded'] and not children:
            out.append(f"{pad}  ({'no calls shown' if self.capped else 'no calls detected'})")
        for edge in children:
            out.extend(self._edge_lines(edge, pad + '  '))
        return out

    def _edge_lines(self, edge: Dict[str, Any], pad: str) -> List[str]:
        label = '→ ' + short_callee(edge['callee']) + {'jsx_reference': ' (JSX reference)', 'call_and_jsx_reference':
                                          ' (includes JSX reference)'}.get(edge.get('relationship', ''), '')
        label += _callee_sites(edge.get('call_lines', []), edge.get('reference_lines', []))
        if edge.get('ambiguous'):
            where = ', '.join(f"{os.path.basename(c['file'])}:{c['line']}" for c in edge['candidates'][:5])
            return [f"{pad}{label}  [ambiguous: {len(edge['candidates'])} definitions -- {where}]"]
        if not edge['resolved']:
            return [f"{pad}{label}  [external]"]
        key = (edge['callee_file'], edge['callee_def_line'], edge['callee'])
        target = self.definitions.get(key)
        if edge.get('expanded') and target is not None:
            return self.lines(target, pad, label)
        mark = ''
        if target is not None and target['expanded']:
            mark = '  (expanded above)' if key in self.printed else '  (expanded below)'
        return [f"{pad}{label}  {edge['callee_file']}:{edge['callee_def_line']}{mark}"]


def _render_ranking_text(data: Dict[str, Any]) -> None:
    """Render rank=callers output — most-called functions sorted by in-degree."""
    path = data.get('path', '.')
    total = data.get('total_unique_callees', 0)
    entries = data.get('entries', [])

    print(f"Most-called functions: {path}")
    # Counted, not the requested top=: --head/--tail/--range may slice entries after
    # ranking (--tail is not a "top"), and top=10 of 3 callees shows 3 (BACK-1497).
    print(f"Showing:               {len(entries)} of {total} called definitions")
    undefined = data.get('undefined_callees', 0)
    if undefined:
        print(f"Not ranked:            {undefined} called names defined elsewhere (library methods, builtins)")
    print()

    if not entries:
        print("  No call data found. Does the path contain Python files with function calls?")
        print()
        _print_caveats(data)  # why it is empty: a tree gitignore hid, no source counted (BACK-2247)
        return

    for entry in entries:
        name = entry.get('qualified_name') or entry['name']
        count = entry['caller_count']
        callers = entry.get('callers', [])
        plural = 'caller' if count == 1 else 'callers'
        print(f"  {name}  ({count} {plural})")
        for rec in callers[:5]:  # show up to 5 callers per entry
            # the callers row's rule: the first call line leads, further lines follow (BACK-2714)
            caller_label = rec.get('caller_qualified_name') or rec['caller']
            print(f"    {rec['file']}:{_row_line(rec)}  {caller_label}{_site_locations(rec)}")
        if len(callers) > 5:
            print(f"    … and {len(callers) - 5} more")
        print()


def _render_callees_recursive_text(data: Dict[str, Any]) -> None:
    root = data.get('root', '?')
    depth = data.get('depth', 2)
    path = data.get('path', '.')
    levels = data.get('levels', [])
    total_resolved = data.get('total_resolved', 0)
    total_unresolved = data.get('total_unresolved', 0)

    print(f"Callees of: {root}  (recursive, depth {depth})")
    print(f"Project:    {path}")
    total_edges = data.get('total_edges', total_resolved + total_unresolved)
    print(f"Total:      {total_edges} call edges: {total_resolved} resolved, {total_unresolved} external")
    print()

    if not levels:
        print(f"  No callees found for '{root}'.")
        return

    for lvl in levels:
        level_num = lvl['level']
        label = "Direct callees" if level_num == 1 else f"Level {level_num} callees"
        print(f"{label}:")
        for entry in lvl['callees']:
            caller = entry['caller']
            callee = entry['callee']
            resolved = entry['resolved']
            file_path = entry.get('caller_file', '')
            line = entry.get('caller_def_line', '')
            status = '✓' if resolved else '✗ [external]'
            if resolved and not entry.get('ambiguous') and level_num < depth and entry.get('expanded') is False:
                # BACK-2096: the target was reached by an earlier edge; its callees are listed there.
                status = '✓ (already expanded)'
            if entry.get('ambiguous'):
                # BACK-1442: several definitions match and none is the
                # caller's own or imported one -- listed, not expanded.
                where = ', '.join(f"{os.path.basename(c['file'])}:{c['line']}" for c in entry['candidates'][:5])
                status = f"? [ambiguous: {len(entry['candidates'])} definitions -- {where}]"
            loc = f"  {file_path}:{line}" if file_path else ''
            print(f"  {caller} → {short_callee(callee)}  {status}{loc}")
        print()


def _render_callees_recursive_dot(data: Dict[str, Any]) -> None:
    root = data.get('root', data.get('target', '?'))  # ?root, or the ?callees walk
    levels = data.get('levels', [])

    print("digraph calls {")
    print('  rankdir=LR;')
    print(f'  node [shape=box fontname="monospace"];')
    print(f'  "{root}" [style=filled fillcolor=lightblue];')

    edges: set = set()
    for lvl in levels:
        for entry in lvl['callees']:
            caller = entry['caller']
            callee = entry['callee']
            edge = (caller, callee)
            if edge not in edges:
                edges.add(edge)
                style = '' if entry['resolved'] else ' [style=dashed color=gray]'
                print(f'  "{caller}" -> "{callee}"{style};')

    print("}")


def _render_module_graph_text(data: Dict[str, Any]) -> None:
    path = data.get('path', '.')
    edges = data.get('edges', [])

    print(f"Module dependency graph: {path}")
    print(f"Nodes (modules):         {data.get('total_nodes', 0)}")
    print(f"Edges (dependencies):    {data.get('total_edges', 0)}")
    print()

    if not edges:
        print("  No cross-module dependencies found.")
        print("  Tip: an edge is an import that resolves under this directory; reveal imports <path> --importers also counts "
              "importers from the rest of the project root")
        return

    print("Dependencies (importer → imported):")
    for edge in edges:
        print(f"  {edge['from']} → {edge['to']}")


def _render_module_graph_dot(data: Dict[str, Any]) -> None:
    prefix = data.get('path', '.').rstrip('/') + '/'

    def _short(p: str) -> str:
        """The node relative to the path (both '/'-spelled), else as written."""
        return p[len(prefix):] if p.startswith(prefix) else p

    print("digraph modules {")
    print('  rankdir=LR;')
    print(f'  node [shape=box fontname="monospace"];')

    seen_edges: set = set()
    for edge in data.get('edges', []):
        key = (_short(edge['from']), _short(edge['to']))
        if key not in seen_edges:
            seen_edges.add(key)
            print(f'  "{key[0]}" -> "{key[1]}";')

    print("}")


def _render_dot(data: Dict[str, Any]) -> None:
    """Render call graph in Graphviz dot format."""
    target = data.get('target', '?')
    levels = data.get('levels', [])

    print("digraph calls {")
    print('  rankdir=LR;')
    print(f'  node [shape=box fontname="monospace"];')

    edges = set()
    for lvl in levels:
        for rec in lvl['callers']:
            caller = rec['caller']
            callee = rec.get('callee', target)
            edge = (caller, callee)
            if edge not in edges:
                edges.add(edge)
                evidence = ' [style=dashed,label="different definition; name candidate"]' if rec.get('target_resolution') == 'different_definition' else ''
                print(f'  "{caller}" -> "{callee}"{evidence};')

    print("}")
