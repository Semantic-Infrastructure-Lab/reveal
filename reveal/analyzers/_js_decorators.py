"""Decorators of JavaScript and TypeScript classes and methods (BACK-1087)."""

from typing import List

from ..core import node_children as _children
from ..core import node_prev_sibling as _prev_sibling


class JSDecoratorMixin:
    """Where each grammar puts ``@dec``: a class's are its children; a method's are its children in
    tree-sitter-javascript and the siblings just before it in tree-sitter-typescript; ``@dec export class`` hangs
    them on the export statement, the class's parent (BACK-2535)."""

    def _decorator_children(self, node) -> List[str]:
        return [self._get_node_text(c) for c in _children(node) if c.type == 'decorator']  # type: ignore[attr-defined]

    def _extract_decorators(self, node) -> List[str]:
        own = self._decorator_children(node)
        if node.type == 'method_definition':
            before: List[str] = []
            sibling = _prev_sibling(node)
            while sibling is not None and sibling.type == 'decorator':
                before.insert(0, self._get_node_text(sibling))  # type: ignore[attr-defined]
                sibling = _prev_sibling(sibling)
            return before + own
        parent = node.parent
        if parent is None or parent.type != 'export_statement':
            return own
        return self._decorator_children(parent) + own
