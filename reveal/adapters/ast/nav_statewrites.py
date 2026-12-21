"""Persistent/shared-state mutation surface: collect_statewrites (--statewrites).

BACK-439c: --mutations is local-variable/refactor oriented (read-after-write
hazards); --sideeffects is call-oriented. Neither answers "what shared state
does this code mutate" — dogfood-confirmed blind spot on
GitRefResource._parse_and_initialize_attributes (reveal/adapters/git/adapter.py),
which writes self.path/self.ref/self.subpath/self.query six times while both
existing flags report clean.

Assignment write shapes:
  field   -- assignment target is a member-access node (self.x=, $obj->x=,
             this.x=) — any receiver, not just self/this.
  global/nonlocal -- a root resolves to a module binding or explicit global/nonlocal
             declaration in Python/JS/PHP; local container writes stay local.
  env/session -- assignment target is a subscript on a known superglobal
             base ($_SESSION[...], os.environ[...], process.env[...]).

Call-based writes (cache/db/file/env/session) are not reclassified here —
they're collect_effects()'s existing taxonomy, merged in by kind. DB
column/table extraction, implicit closure captures, PHP reference captures and
alias/import resolution remain outside this slice; 'db' inherits collect_effects()'s existing
imprecision (query calls are included alongside true writes) rather than
inventing a separate CRUD-verb classifier.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Tuple

from ...core import drive_visits, node_children as _children
from ...core.callees.dart import MEMBER_SELECTORS as _DART_MEMBER_SELECTORS
from .nav_bindings import BindingScope
from .nav_effects import collect_effects
from .nav_varflow import resolve_assignment_sides, zig_assignment_target
from .node_taxonomy import MEMBER_ACCESS_NODES as _MEMBER_ACCESS_NODES

_ASSIGNMENT_NODES: frozenset = frozenset({
    'assignment', 'augmented_assignment', 'assignment_expression',
    'augmented_assignment_expression', 'assignment_statement', 'compound_assignment_expr',
    # Ruby's compound assignment (`@count += 1`, `@x ||= y`) is `operator_assignment`,
    # not `augmented_assignment` — so ivar compound-writes were invisible to
    # --statewrites while simple `@count = 1` (assignment) worked. Found via
    # discourse deep-conformance dogfooding.
    'operator_assignment',
    'AssignExpr',  # Zig: assignment and non-assignment expressions share this wrapper.
})

# _MEMBER_ACCESS_NODES: promoted to node_taxonomy.MEMBER_ACCESS_NODES
# (BACK-478 move 1 step 2) — this used to be an independent copy, missing
# 'scoped_identifier'/'dot_index_expression'/'method_index_expression'
# relative to nav_varflow.py's fuller version. On an assignment *target*,
# Kotlin/Swift wrap the real member-access shape (and the bare-identifier
# case) in 'directly_assignable_expression' instead of exposing it
# directly — see the unwrap in _target_kind below.

_SUBSCRIPT_NODES: frozenset = frozenset({
    'subscript', 'subscript_expression', 'index_expression', 'element_access_expression',
    # Lua's `t["k"]` (BACK-458 item 1). Python-shaped: base is child 0, the
    # key literal the first named child after '['. Swift/Dart subscript
    # shapes are NOT this shape (call_expression collision / nested selectors)
    # and need bespoke base extraction, not a set entry.
    'bracket_index_expression',
    # Kotlin's *read* shape (`m["port"]`, BACK-458 item 1 cont'd) — base is
    # child 0, key is wrapped one level deeper in a sibling `indexing_suffix`
    # (unwrapped in nav_keys._subscript_parts). The *write* shape
    # (`m["host"] = 1`) wraps the same [base, indexing_suffix] pair inside
    # `directly_assignable_expression` instead of exposing 'indexing_expression'
    # directly — that overloaded wrapper also carries bare-identifier and
    # member-access targets, so it can't be added here without misclassifying
    # those; see nav_keys.walk()'s dedicated directly_assignable_expression
    # handling instead.
    'indexing_expression',
})

_SESSION_BASES = ('_session', '_cookie', 'session')

# Kinds collect_effects() already classifies that also count as shared-state
# writes when they occur as calls rather than assignments (cache set/delete,
# db insert/update/query, file write, env put, session start/write).
_CALL_KINDS: frozenset = frozenset({'db', 'cache', 'file', 'env', 'session'})


def _member_kind(full_text: str) -> Optional[str]:
    """'env', 'field', or None for a member access with no receiver: Zig 1.25's `.{ .a = 1 }`
    initializer field (BACK-2540), the only grammar with a receiverless assignment target."""
    lower = full_text.lower()
    if lower.startswith('process.env.') or lower.startswith('os.environ.'):
        return 'env'
    return None if lower.startswith('.') else 'field'


def _subscript_kind(base_text: str) -> Optional[str]:
    lower = base_text.lower().lstrip('$')
    if lower in _SESSION_BASES:
        return 'session'
    if lower.endswith('.environ') or lower.endswith('.env'):
        return 'env'
    return None


def _dart_member_target(left: Any) -> bool:
    children = _children(left)
    if not children or children[-1].type not in _DART_MEMBER_SELECTORS:
        return False
    # The same selector wrapper also contains index_selector for a[0].
    return any(child.type == 'identifier' for child in _children(children[-1]))


def _zig_member_target(left: Any) -> bool:
    children = _children(left)
    if left.type == 'ErrorUnionExpr':
        return len(children) == 1 and _zig_member_target(children[0])
    if left.type != 'SuffixExpr':
        return False
    if not children or children[-1].type != 'FieldOrFnCall':
        return False
    # SuffixExpr also holds bare locals, indexing and calls. Only a final
    # field segment is a member store; a call segment owns FnCallArguments.
    kinds = {child.type for child in _children(children[-1])}
    return 'IDENTIFIER' in kinds and 'FnCallArguments' not in kinds


def _target_kind(left: Any, get_text: Callable) -> Optional[str]:
    """Classify an assignment's left-hand target, or None if not state-relevant."""
    ltype = left.type
    if ltype in ('ErrorUnionExpr', 'SuffixExpr'):
        return _member_kind(get_text(left)) if _zig_member_target(left) else None
    if ltype == 'assignable_expression':
        return _member_kind(get_text(left)) if _dart_member_target(left) else None
    if ltype == 'directly_assignable_expression':
        # BACK-478 Finding 2: Kotlin/Swift wrap every assignment target in
        # this node — a bare reassignment (`total = ...`) and a member
        # write (`this.total = ...` for Kotlin; `self.total = ...` for
        # Swift, one level deeper via a nested navigation_expression) are
        # otherwise indistinguishable from the outside. Kotlin's member
        # shape is flat (a navigation_suffix child directly); Swift's
        # nests a navigation_expression child. A bare-identifier target
        # has neither and correctly falls through un-classified, same as
        # every other language's bare-identifier write.
        children = _children(left)
        if any(c.type == 'navigation_suffix' for c in children):
            return _member_kind(get_text(left))
        for child in children:
            if child.type == 'navigation_expression':
                return _target_kind(child, get_text)
        return None
    if ltype == 'instance_variable':
        # Ruby `@total = ...` — a single sigil-prefixed token, not an
        # "obj.attr" member-access shape at all (unlike Python's `self.x`),
        # so it's invisible to _MEMBER_ACCESS_NODES/_member_kind's text-prefix
        # check. Always a field write regardless of receiver, same as every
        # other language's self/this-style member write (BACK-477).
        return 'field'
    if ltype in _MEMBER_ACCESS_NODES:
        return _member_kind(get_text(left))
    if ltype in _SUBSCRIPT_NODES:
        base = left.child(0)
        if base is not None:
            return _subscript_kind(get_text(base))
    return None


def _assignment_targets(left: Any) -> List[Any]:
    """Unwrap Go/Lua assignment-target lists without losing multiassign targets.

    Go's assignment_statement always wraps its 'left' field in an
    expression_list (to support multi-assign `a, b = 1, 2`) even for a
    single target — found via the BACK-439b/c conformance-matrix
    cross-language pass: `b.Total = ...` was silently invisible to
    --statewrites because `left.kind()` was 'expression_list', never
    matching _MEMBER_ACCESS_NODES/_SUBSCRIPT_NODES directly.
    Lua uses variable_list for the same single/multiple-target role.
    """
    if left.type in ('expression_list', 'variable_list'):
        return [c for c in _children(left) if c.is_named]
    return [left]


def _walk_assignments(
    node: Any,
    from_line: int,
    to_line: int,
    get_text: Callable,
    results: List[Dict[str, Any]],
    bindings: BindingScope,
) -> None:
    drive_visits(lambda child: _visit_assignment(child, from_line, to_line, get_text, results, bindings), node)


def _visit_assignment(
    node: Any,
    from_line: int,
    to_line: int,
    get_text: Callable,
    results: List[Dict[str, Any]],
    bindings: BindingScope,
) -> List[Tuple[Any]]:
    """Record *node*'s state write, if it is one; its children are the visits left."""
    start = node.start_point.row + 1
    end = node.end_point.row + 1
    if start > to_line or end < from_line:
        return []
    zig_target = zig_assignment_target(node)
    if zig_target is not None or (node.is_named and node.type in _ASSIGNMENT_NODES):
        # BACK-478 Finding 2: was `node.child_by_field_name('left')` directly —
        # blind to Kotlin/Swift's fieldless `assignment` node (positional
        # children only, the same shape BACK-476 fixed for --varflow/--keys).
        # resolve_assignment_sides is the shared fallback (BACK-456/476). A Zig 1.25
        # assignment is a keyword-less variable_declaration (BACK-2540).
        left = zig_target if zig_target is not None else resolve_assignment_sides(node, node.type)[0]
        line = start
        if left is not None and from_line <= line <= to_line:
            for target in _assignment_targets(left):
                kind = _target_kind(target, get_text)
                if kind not in ('env', 'session'):
                    kind = bindings.shared_write_kind(target) or kind
                if kind:
                    results.append({
                        'kind': kind, 'line': line, 'target': get_text(target), 'via': 'assignment',
                    })
    return [(child,) for child in _children(node)]


def collect_statewrites(
    func_node: Any,
    from_line: int,
    to_line: int,
    get_text: Callable,
    language: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Return persistent/shared-state mutations in a line range, in line order."""
    results: List[Dict[str, Any]] = []
    _walk_assignments(func_node, from_line, to_line, get_text, results,
                      BindingScope(func_node, get_text, language))
    for e in collect_effects(func_node, from_line, to_line, get_text, language):
        # Call sites only. collect_effects() grew a second, property-access
        # channel in BACK-644 (`os.environ['X']`, `process.env.FOO`), but an
        # env *assignment target* like `os.environ['X'] = '1'` is already
        # reported by _walk_assignments above — merging the property channel
        # too would double-count it. _walk_assignments owns every
        # assignment-shaped write; this merge owns the call-shaped ones.
        if e['kind'] in _CALL_KINDS and e.get('via') == 'call':
            results.append({
                'kind': e['kind'], 'line': e['line'], 'target': e['callee'], 'via': 'call',
            })
    results.sort(key=lambda r: r['line'])
    return results


def render_statewrites(writes: List[Dict[str, Any]], from_line: int, to_line: int) -> str:
    """Render collect_statewrites output as text (flat, in line order)."""
    if not writes:
        return f'No state writes found in lines {from_line}–{to_line}'
    kind_width = max(len(w['kind']) for w in writes)
    lines = []
    for w in writes:
        lines.append(f'L{w["line"]:<6}  {w["kind"]:<{kind_width}}  {w["target"]}')
    return '\n'.join(lines)
