"""Language-neutral callee naming: the tail shared by every call path.

Given the node in a call's callee position, produce the callee string. Language
specific call shapes (PHP `new`, Java `method_invocation`, Dart selectors, ...)
are handled before this point; this covers what remains: identifiers, member
access, splats, turbofish, parenthesized callees, Swift prefix expressions,
chained/IIFE calls.

`chain_receiver` is the one intentional difference between the two consumers
(BACK-415): for `a.b().c()` the analyzer index keeps the full receiver text
(`a.b().c`), while ast:// nav collapses it to `.c` because the inner call is
already its own edge and a whole multi-line chain would pollute the effect
taxonomy.
"""

from __future__ import annotations

import re
from typing import AbstractSet, Any, Callable, Optional, Tuple

from .. import node_children as _children
from ..node_taxonomy import MEMBER_ACCESS_NODES as _MEMBER_ACCESS_KINDS
from . import go, zig
from reveal.utils.lines import split_lines

CHAIN_FULL = 'full'
CHAIN_COLLAPSE = 'collapse'

# Closure literals invoked where they are written name nothing, bare or parenthesized: Swift/Kotlin
# `{ ... }()` (BACK-2074); Go `defer func() { ... }()`, Rust `(|| f())()`, C++ `[](){ f(); }()`,
# Kotlin `(fun() { f() })()` and PHP `(function() { f(); })()` (BACK-2097).
_CLOSURE_LITERAL_KINDS = frozenset({
    'lambda_literal', 'func_literal', 'closure_expression', 'lambda_expression', 'anonymous_function',
})
# Callee expressions that have no name of their own: `(a = b)(x)`, an inline
# function/IIFE, a ternary. Emitting their raw text produced junk callees like
# `_malloc = wasmExports["O"]` (BACK-1305); any calls inside an IIFE body are
# captured by the tree walk separately.
_UNNAMEABLE_CALLEE_KINDS = frozenset({
    'assignment_expression', 'augmented_assignment_expression', 'named_expression',
    'function_expression', 'function', 'generator_function', 'arrow_function', 'lambda',
    'class', 'conditional_expression', 'ternary_expression', 'await_expression',
    'binary_expression',
}) | _CLOSURE_LITERAL_KINDS

# What a wrapper callee does when its operand names nothing: fall through to the raw
# text, decline only when there is no operand at all, or always decline.
_FALL_THROUGH, _DECLINE_IF_MISSING, _DECLINE = 'fall_through', 'decline_if_missing', 'decline'

# Callee kinds whose LAST child is the callee: a prefix operator's operand, and the right
# operand of the arithmetic tree-sitter-swift binds tighter than the call (see below).
_LAST_OPERAND_KINDS = frozenset({'prefix_expression', 'additive_expression', 'multiplicative_expression'})

_OPERAND_WRAPPER_KINDS = frozenset({
    'generic_function', 'parenthesized_expression', 'try_expression', 'await_expression', 'index_expression',
}) | _LAST_OPERAND_KINDS | zig.WRAPPER_KINDS


# A string literal (kept), or a comment (dropped): `//`, `/* */`, and a `#` line or spaced trailing `#`.
_LITERAL_OR_COMMENT = re.compile(
    r'''("(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`)|/\*.*?\*/|//[^\n]*|^[ \t]*#(?!\[)[^\n]*|[ \t]#[ \t][^\n"']*$''',
    re.MULTILINE)
_BLOCK_COMMENT_BREAK = re.compile(r'/\*.*?\*/', re.DOTALL)


def one_line_callee(name: Optional[str]) -> Optional[str]:
    """A callee name written over several lines, as one line without its comments (BACK-1489). The receiver text of a
    chain is kept (BACK-415); a name already on one line is returned unchanged."""
    if name is None or '\n' not in name:
        return name
    text = _LITERAL_OR_COMMENT.sub(lambda m: m.group(1) or '', _BLOCK_COMMENT_BREAK.sub('', name))
    text = re.sub(r'\s*\n\s*(?=\?\.|\.|::|->)', '', text)  # leading-dot chains
    text = re.sub(r'(?<=\.)\s*\n\s*', '', text)  # trailing-dot chains
    return re.sub(r'\s*\n\s*', ' ', text).strip()


def _callee_operand(callee_node: Any, kind: str) -> Tuple[Optional[Any], str]:
    """(operand, policy) for a callee kind in `_OPERAND_WRAPPER_KINDS`.

    - Rust turbofish `size_of::<u32>()` is generic_function(path, '::', type_arguments):
      the path is the callee (BACK-733).
    - `(f)(args)`: raw text would be the unmatchable "(f)" (BACK-733); an unnameable
      parenthesized callee names nothing (BACK-1305).
    - Swift `!isRunning(x)` / implicit-member `.foo(x)` is prefix_expression: the operand
      is last, after the operator token (BACK-730).
    - Swift `1000 * max(0, d)` / `ts + UInt64(x)` parse as a call whose callee is
      `1000 * max` / `ts + UInt64`: the right operand is the callee (BACK-2074).
    - Swift `try await svc.fetch(id: 1) { done() }` parses the trailing closure as a second
      call whose callee is the whole `try await svc.fetch(id: 1)`. The wrapped call is
      already its own edge, so this one names nothing; `try f { }` names `f` (BACK-2074).
    - Go `f[T]()` is a call of index_expression(f, T): `f` is the callee; `fns[0]()` keeps its
      text, as every other language's indexed callee does (BACK-3211).
    """
    if kind == 'generic_function':
        return callee_node.child(0), _FALL_THROUGH
    if kind == 'index_expression':
        return go.instantiated_operand(callee_node), _FALL_THROUGH
    if kind in zig.WRAPPER_KINDS:
        # Zig on pack 1.25: `f.?(x)` names its operand (core/callees/zig.py, BACK-2540); one
        # that names nothing (`g().?()`, a call that is its own edge) names nothing, like `try`.
        operand = zig.unwrap_operand(callee_node)
        return (None if operand is callee_node else operand), _DECLINE
    if kind == 'parenthesized_expression':
        return unwrap_parenthesized_callee(callee_node), _DECLINE_IF_MISSING
    if kind in _LAST_OPERAND_KINDS:
        kids = _children(callee_node)
        return (kids[-1] if kids else None), _FALL_THROUGH
    named = [c for c in _children(callee_node)
             if c.is_named and c.type != 'try_operator']
    return (named[-1] if named else None), _DECLINE


def unwrap_parenthesized_callee(node: Any) -> Optional[Any]:
    """Resolve a parenthesized callee to the node that names the call, or None.

    `(f)(x)` -> f; `(0, obj.fn)(x)` (the transpiler idiom that drops `this`) ->
    the LAST comma operand; `(a = b)(x)`, an inline function or a ternary have
    no nameable callee -> None (BACK-1305).
    """
    while node.type in ('parenthesized_expression', 'sequence_expression'):
        operands = [c for c in _children(node) if c.type not in ('(', ')', ',')]
        if not operands:
            return None
        node = operands[-1] if node.type == 'sequence_expression' else operands[0]
    return None if node.type in _UNNAMEABLE_CALLEE_KINDS else node


def _receiver_contains_call(member_node: Any, call_node_types: AbstractSet[str]) -> bool:
    """True if a member-access node's receiver subtree contains a nested call.

    The trailing property child (e.g. `.catch`) is skipped — we only care whether
    the *object* being accessed is itself a call result (chained/fluent call).
    """
    named = [c for c in _children(member_node) if c.is_named]
    # The last named child is the property/field being accessed; the receiver is
    # everything before it. Only scan the receiver for nested calls.
    for child in named[:-1] if len(named) > 1 else named:
        stack = [child]
        while stack:
            node = stack.pop()
            if node.type in call_node_types:
                return True
            stack.extend(_children(node))
    return False


def subtree_contains_call(node: Any, call_node_types: AbstractSet[str]) -> bool:
    """True if any node in the subtree rooted at *node* is a call."""
    stack = [node]
    while stack:
        cur = stack.pop()
        if cur.type in call_node_types:
            return True
        stack.extend(_children(cur))
    return False


def _trailing_property_name(member_node: Any, get_text: Callable[[Any], str]) -> Optional[str]:
    """Return the trailing property/field identifier text of a member-access node."""
    named = [c for c in _children(member_node) if c.is_named]
    if not named:
        return None
    trailing = named[-1]
    # Kotlin/Swift's navigation_expression wraps the name in its own
    # 'navigation_suffix' node (['.', simple_identifier]) rather than exposing
    # the identifier as a direct child — using its text as-is doubles the
    # leading dot the caller already prepends (BACK-478 move 1 step 2).
    if trailing.type == 'navigation_suffix':
        suffix_named = [c for c in _children(trailing) if c.is_named]
        if not suffix_named:
            return None
        trailing = suffix_named[-1]
    prop = get_text(trailing).strip()
    # Guard against a multi-line / call-bearing trailing node (shouldn't happen
    # for a plain property, but keep the output a clean single token).
    if not prop or '\n' in prop or '(' in prop:
        return None
    return prop


def callee_name_from_node(
    callee_node: Any,
    get_text: Callable[[Any], str],
    *,
    call_node_types: Optional[AbstractSet[str]] = None,
    chain_receiver: str = CHAIN_FULL,
) -> Optional[str]:
    """Name the callee held in `callee_node` (a call's callee-position child).

    `call_node_types` enables the two checks that need to recognise a call node:
    a callee that is itself a call (`f(...)()`, IIFE) has no name of its own
    (BACK-732), and the `chain_receiver='collapse'` policy. Pass None to skip both.
    """
    kind = callee_node.type

    # `f(...)()`: the inner call is already its own edge from the tree walk, so
    # emitting its raw text would add a second, un-normalized entry (BACK-732).
    if call_node_types and kind in call_node_types:
        return None

    # A closure literal invoked in place (Swift/Kotlin `{ ... }()`, Go `defer func() { ... }()`,
    # C++ `[](){ ... }()`): no name of its own, and raw text would emit the closure's whole source
    # as a callee. Its body's calls are their own nodes (BACK-2074, BACK-2097; same policy as a
    # parenthesized JS IIFE, BACK-1305).
    if kind in _CLOSURE_LITERAL_KINDS:
        return None

    # A callee wrapping the node that names it: name the operand (see _callee_operand).
    if kind in _OPERAND_WRAPPER_KINDS:
        operand, policy = _callee_operand(callee_node, kind)
        name = None if operand is None else callee_name_from_node(
            operand, get_text, call_node_types=call_node_types, chain_receiver=chain_receiver)
        if name or policy == _DECLINE or (operand is None and policy == _DECLINE_IF_MISSING):
            return name

    # Fluent chain `fetch(x).then(...).catch(...)`: the callee is a member
    # access whose *receiver* is itself a call, so its raw text folds the whole
    # chain into one bogus name (BACK-415). Nav collapses to the trailing
    # `.<property>`; non-chained member calls stay receiver-qualified because
    # the effect taxonomy needs `obj.method`.
    if (
        chain_receiver == CHAIN_COLLAPSE
        and call_node_types
        and kind in _MEMBER_ACCESS_KINDS
        and _receiver_contains_call(callee_node, call_node_types)
    ):
        prop = _trailing_property_name(callee_node, get_text)
        if prop:
            return f".{prop}"
        # No clean property: fall back to a sanitized single-line form.
        first_line = split_lines(get_text(callee_node).lstrip('*').strip())[0].strip()
        return first_line or None

    # tree-sitter parses `*foo(args)` as call(list_splat(*foo), args).
    if kind == 'list_splat':
        for child in _children(callee_node):
            text = get_text(child).lstrip('*').strip()
            if text:
                return text

    return _plain_name(callee_node, get_text)


def _plain_name(callee_node: Any, get_text: Callable[[Any], str]) -> Optional[str]:
    """The callee's own text; a Zig pack 1.25 member chain is read from its object/member
    fields, with any type-operator wrapper at its base dropped (`!a.b()` -> `a.b`,
    core/callees/zig.py, BACK-2540)."""
    text = zig.field_callee(callee_node, get_text) or get_text(callee_node).strip().lstrip('*').strip()
    return text or None
