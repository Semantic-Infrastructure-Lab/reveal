"""Decorator and attribute nodes, by where a grammar puts them (BACK-1844, BACK-1087)."""
from typing import Any, List

from . import node_children as _children


def c_attribute_nodes(node: Any) -> List[Any]:
    """The attributes of a C or C++ definition: standard ``[[nodiscard]]`` and GNU ``__attribute__((noinline))``."""
    return [c for c in _children(node) if c.type in ('attribute_declaration', 'attribute_specifier')]


def function_decorator_nodes(func_node: Any) -> List[Any]:
    """The `decorator` nodes that decorate `func_node` but sit outside its subtree: Python's
    `decorated_definition` siblings, and a TS/JS method's `decorator` siblings just before it in the
    class body (BACK-1844). One seam for the calls:// and nav paths."""
    parent = func_node.parent
    if parent is None:
        return []
    if parent.type == 'decorated_definition':
        return [c for c in _children(parent) if c.type == 'decorator']
    if parent.type == 'class_body' and func_node.type == 'method_definition':
        siblings = _children(parent)
        found: List[Any] = []
        for sib in reversed(siblings[:siblings.index(func_node)]):
            if sib.type != 'decorator':
                break
            found.insert(0, sib)
        return found
    return []
