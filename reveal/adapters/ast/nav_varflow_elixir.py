"""What an Elixir node leaves the variable-flow walk to visit (BACK-2305).

Elixir spells its keywords, definitions and calls with one ``call`` node, and binds by matching a pattern against a
value: ``=``, a generator's ``<-``, a clause's head. The generic walk read every one of those names as a variable.
"""

from typing import Any, Callable, List, Optional, Tuple

from ...core import node_children as _children
from ...core.callees.elixir import is_definition_head

_Visits = List[Tuple[Any, str]]
ELIXIR_KINDS = frozenset({'call', 'binary_operator', 'unary_operator'})
_SPECS = frozenset({'spec', 'type', 'typep', 'opaque', 'callback', 'macrocallback'})


def elixir_visits(n: Any, ntype: str, c: str, get_text: Callable) -> Optional[_Visits]:
    """The (node, context) pairs under a node only Elixir's grammar builds; None for any other node."""
    if ntype == 'call':
        target = n.child_by_field_name('target')
        return None if target is None else _call_visits(n, target, c)
    if ntype == 'binary_operator':
        return _operator_visits(n, c, get_text)
    if ntype == 'unary_operator':
        return _prefix_visits(n, get_text)
    return None


def _call_visits(n: Any, target: Any, c: str) -> _Visits:
    """A call's own name is no variable (a function value is called ``fun.(x)``, whose ``fun`` is one). The
    arguments of a call in a pattern, a definition's head, keep the pattern's context."""
    receiver = [(target.child_by_field_name('left'), 'READ')] if target.type == 'dot' else []
    return receiver + [(child, c) for child in _children(n) if child.start_byte != target.start_byte]


def _operator_visits(n: Any, c: str, get_text: Callable) -> Optional[_Visits]:
    operator, left, right = (n.child_by_field_name(name) for name in ('operator', 'left', 'right'))
    if operator is None or left is None or right is None:
        return None
    kind = operator.type
    if kind in ('=', '<-'):
        if c == 'WRITE' or _is_parameter(n, get_text):  # `%{k: v} = opts` in a pattern: both sides are patterns
            return [(left, c), (right, c)]
        return [(left, 'WRITE'), (right, 'READ')]
    if kind == '=>':  # a pattern binds a map's values, never its keys
        return [(left, 'READ'), (right, c)]
    if kind == 'when':
        return [(left, c), (right, 'READ')]
    if kind == '::':  # a bitstring segment's type; only `size(n)` holds a value
        return [(left, c)] + ([(right, 'READ')] if right.type == 'call' else [])
    if kind == '|>':
        return [(left, 'READ')] + ([(right, 'READ')] if right.type != 'identifier' else [])
    return None


def _is_parameter(n: Any, get_text: Callable) -> bool:
    """Whether *n* is a parameter of the definition being read, which is an input like any other."""
    head = n.parent.parent if n.parent is not None and n.parent.type == 'arguments' else None
    return head is not None and head.type == 'call' and is_definition_head(head, get_text)


def _prefix_visits(n: Any, get_text: Callable) -> Optional[_Visits]:
    operator, operand = n.child_by_field_name('operator'), n.child_by_field_name('operand')
    if operator is None or operand is None:
        return None
    if operator.type == '^':  # a pin matches a variable's value
        return [(operand, 'READ')]
    if operator.type == '&' and operand.type == 'binary_operator' and operand.child_by_field_name('left').type == 'identifier' \
            and operand.child_by_field_name('operator').type == '/':  # `&helper/1` names a function
        return []
    if operator.type == '@':  # a module attribute, not a variable
        name = operand.child_by_field_name('target') if operand.type == 'call' else None
        spec = name is None or get_text(name) in _SPECS
        return [] if spec else [(operand, 'READ')]
    return None
