"""Go call shapes: a call with explicit type arguments (shared by analyzer and nav, BACK-3211).

tree-sitter-go cannot know that ``f`` is a function in ``f[T](x)``, and gives such a call five shapes:

    f[T](x)          type_conversion_expression(type: generic_type, operand)   one value argument
    f[T](), f[T](x, y)   call_expression(function: index_expression(operand, index))   T also reads as a value
    f[[]int]()       call_expression(function: f, type_arguments)   the grammar's own generic call
    (f[T])(x)        type_conversion_expression(type: parenthesized_type(generic_type), operand)
    *f[T](x)         type_conversion_expression(type: pointer_type(generic_type), operand)   Go reads *(f[T](x))

Each names ``f``; the type arguments are dropped, as the third shape always did. A conversion to a generic type
(``Num[int](x)``) reads the same way and names the type, as ``Celsius(x)`` does, and so does a call of a table's
element by a variable (``handlers[i](x)``): only a definition of the name could tell them apart. An index that is no
type (``fns[0](x)``, ``m["k"](x)``) leaves the callee's text whole.
"""

from __future__ import annotations

from typing import Any, Callable, Optional

from .. import node_children as _children


def _only_named_child(node: Any) -> Optional[Any]:
    named = [child for child in _children(node) if child.is_named]
    return named[0] if len(named) == 1 else None


def _reads_as_type(index: Any) -> bool:
    """Whether an index written as a value is also a type: ``T``, ``*T``, ``(T)``, ``pkg.T``."""
    node = index
    while node is not None and node.type in ('parenthesized_expression', 'unary_expression'):
        if node.type == 'unary_expression' and node.child(0).type != '*':
            return False
        node = _only_named_child(node)
    if node is not None and node.type == 'selector_expression':
        node = node.child_by_field_name('operand')
    return node is not None and node.type == 'identifier'


def instantiated_operand(callee_node: Any) -> Optional[Any]:
    """The ``f`` of a callee ``f[T]`` (Go ``index_expression``), or None when the index is no type (or no Go)."""
    index = callee_node.child_by_field_name('index')
    operand = callee_node.child_by_field_name('operand')
    return operand if operand is not None and index is not None and _reads_as_type(index) else None


def generic_conversion(node: Any, get_text: Callable[[Any], str], **_kw: Any) -> Optional[str]:
    """``type_conversion_expression``: the name before the type arguments, or None for a conversion to a type that has
    none (``[]byte(s)``), which calls nothing."""
    target = node.child_by_field_name('type')
    while target is not None and target.type == 'pointer_type':
        target = _only_named_child(target)
    while target is not None and target.type == 'parenthesized_type':
        target = _only_named_child(target)
    if target is None or target.type != 'generic_type':
        return None
    name = target.child_by_field_name('type')
    return get_text(name).strip() or None if name is not None else None


def conversion_argument(node: Any) -> Optional[Any]:
    """The one argument of a call read as a conversion: it has no argument list."""
    return node.child_by_field_name('operand') if node.type == 'type_conversion_expression' else None
