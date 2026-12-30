"""C++ call shapes: `new T(args)`, direct-initialization, and the mfp-declaration misparse."""

from __future__ import annotations

from typing import AbstractSet, Any, Callable, List, Optional

from .. import node_children as _children
from .generic import CHAIN_FULL

_NEW_TYPE_KINDS = ('type_identifier', 'qualified_identifier', 'template_type')
# What stands around the `*mfp` of a declarator that is read as an argument; the declarator is the last part.
_DECLARATOR_WRAPPERS = ('qualified_identifier', 'pointer_expression', 'parenthesized_expression')


def _constructor_name(type_node: Any, get_text: Callable[[Any], str]) -> Optional[str]:
    """Trailing `::` segment of a (possibly qualified, possibly templated) type, generics dropped."""
    text = get_text(type_node).strip().split('<')[0].strip()
    return text.split('::')[-1].strip() or None if text else None


def new_expression(
    node: Any,
    get_text: Callable[[Any], str],
    *,
    call_node_types: Optional[AbstractSet[str]] = None,
    chain_receiver: str = CHAIN_FULL,
) -> Optional[str]:
    """C++ `new ClassName(args)` / `new NS::ClassName<T>(args)` -> "new <name>".

    Qualified types collapse to their trailing segment and generics are dropped,
    like the other `new <name>` shapes. Non-class types (`new int[8]`) are not calls.
    """
    type_node = node.child_by_field_name('type')
    if type_node is None or type_node.type not in _NEW_TYPE_KINDS:
        return None
    name = _constructor_name(type_node, get_text)
    return f"new {name}" if name else None


def direct_init(
    node: Any,
    get_text: Callable[[Any], str],
    *,
    call_node_types: Optional[AbstractSet[str]] = None,
    chain_receiver: str = CHAIN_FULL,
) -> Optional[str]:
    """C++ direct-initialization `ClassName obj(args);` / `std::vector<int> v(10);` (BACK-744).

    An `init_declarator` whose 'value' field is a bare `argument_list`. Copy-init
    (`Foo o = Foo(3, 4)`, a call_expression value) and plain declarations
    (`int x = 5`, also plain C/ObjC) are not this shape. The callee is the TYPE on
    the parent `declaration`'s 'type' field; no "new " prefix (no `new` in source).
    """
    value_node = node.child_by_field_name('value')
    if value_node is None or value_node.type != 'argument_list':
        return None
    decl_node = node.parent
    if decl_node is None:
        return None
    type_node = decl_node.child_by_field_name('type')
    if type_node is None:
        return None
    kind = type_node.type
    if kind not in ('type_identifier', 'qualified_identifier'):
        return None
    text = get_text(type_node).strip()
    if not text:
        return None
    return text.split('::')[-1] if kind == 'qualified_identifier' else text


def _arguments(call_node: Any) -> List[Any]:
    args = call_node.child_by_field_name('arguments')
    return [] if args is None else list(_children(args))


def _is_declarator(argument: Any) -> bool:
    """True for ``Base::*mfp``, ``ns::Base::*mfp``, ``*Base::*mfp`` or ``(Base::*mfp)``: the argument is itself a declarator.

    What holds one further down (a cast, a template argument, a lambda, a nested call) is an expression."""
    node = argument
    while node.type in _DECLARATOR_WRAPPERS:
        parts = [child for child in _children(node) if child.is_named]
        if not parts or (node.type == 'parenthesized_expression' and len(parts) > 1):
            return False  # `(int B::*)p`: a cast the grammar cannot read, with its type as an error node
        node = parts[-1]
    return bool(node.type == 'pointer_type_declarator')


def _is_parameter(argument: Any) -> bool:
    """True for ``void (Base::*mfp)()``, with or without a default: a parameter, so what takes it is a declaration too.

    It is a misparsed declaration of its own, called with nothing: `T(Base::*mfp)` and then `()`."""
    node = argument.child_by_field_name('left') if argument.type == 'assignment_expression' else argument
    if node is None or node.type != 'call_expression':
        return False
    function = node.child_by_field_name('function')
    return (function is not None and function.type == 'call_expression'
            and any(_is_declarator(inner) for inner in _arguments(function)))


def is_member_function_pointer_misparse(call_node: Any, get_text: Optional[Callable[[Any], str]] = None) -> bool:
    """True if `call_node` is a member-function-pointer declaration misparsed as a call (BACK-745).

    `void (Base::*mfp)() = &Base::plain;` parses as nested call_expression nodes
    with `Base::*mfp` (a `pointer_type_declarator`, never a valid call argument)
    as an argument of the inner call. A constructor that takes one,
    `W(void (Base::*mfp)());`, is read as a call too where its class is not read as a
    class (`class EXPORT W {`). Only an argument that is a declarator or a parameter makes
    the call a declaration: a declarator anywhere below one is also what a real call holds
    in a cast or a lambda, and looking for it there cost each of N nested calls a walk
    over all the calls in it (BACK-3532). `pointer_type_declarator` is a C/C++-only kind,
    so no call of another language is one.
    """
    return any(_is_declarator(argument) or _is_parameter(argument) for argument in _arguments(call_node))
