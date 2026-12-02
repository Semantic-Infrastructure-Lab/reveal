"""Elixir syntax that parses as a ``call`` node and calls nothing."""

from typing import Any, Callable

from .. import node_children as _children
from ..treesitter_compat import _zero_arg

DEF_KEYWORDS = frozenset({
    'def', 'defp', 'defmacro', 'defmacrop',
    'defguard', 'defguardp', 'defdelegate', 'defn',
})


def _is_guarded_head(node: Any, operator: Any, get_text: Callable) -> bool:
    """`node` is the left side of `head when guard`."""
    parts = _children(operator)
    return (len(parts) >= 3 and get_text(parts[1]).strip() == 'when'
            and _zero_arg(parts[0], 'start_byte') == _zero_arg(node, 'start_byte'))


def _is_definition_head(node: Any, get_text: Callable) -> bool:
    """``rename(a)`` in ``def rename(a) do``, with or without a ``when`` guard."""
    parent = _zero_arg(node, 'parent')
    if parent is not None and _zero_arg(parent, 'kind') == 'binary_operator':
        if not _is_guarded_head(node, parent, get_text):    # `is_binary(v)` in the guard is a call
            return False
        parent = _zero_arg(parent, 'parent')
    if parent is None or _zero_arg(parent, 'kind') != 'arguments':
        return False
    definition = _zero_arg(parent, 'parent')
    kids = _children(definition) if definition is not None else []
    return bool(kids) and _zero_arg(kids[0], 'kind') == 'identifier' and get_text(kids[0]) in DEF_KEYWORDS


def _is_field_read(node: Any, get_text: Callable) -> bool:
    """``order.id``: a dot on a variable (or on another such read) with no argument list."""
    kids = _children(node)
    if len(kids) != 1 or _zero_arg(kids[0], 'kind') != 'dot':
        return False
    if get_text(node).endswith(')'):
        return False
    receiver = _children(kids[0])[0]
    kind = _zero_arg(receiver, 'kind')
    return kind == 'identifier' or (kind == 'call' and _is_field_read(receiver, get_text))


def calls_nothing(node: Any, get_text: Callable) -> bool:
    """A definition's own head, or a field read: neither runs anything by that name."""
    return _is_definition_head(node, get_text) or _is_field_read(node, get_text)
