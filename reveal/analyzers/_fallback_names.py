"""Definition names for the tree-sitter fallback languages whose grammar the shared name rules misread (BACK-1447).

A fallback language has no analyzer of its own: ``registry`` builds its class from the grammar's name and adds the
class below for that grammar, if there is one.
"""

from typing import Dict, Optional

from ..core import node_children as _children


class HaskellNames:
    """``add a b = a + b``: the name is a ``variable``. A type (``Int -> Int``) is a ``function`` node as well, and
    no definition: it listed every signature as a function named ``Int``."""

    def _get_node_name(self, node) -> Optional[str]:
        if node.type in ('function', 'signature'):
            name = node.child_by_field_name('name')
            return self._get_node_text(name) if name is not None else None  # type: ignore[attr-defined]
        inherited: Optional[str] = super()._get_node_name(node)  # type: ignore[misc]
        return inherited

    def _get_signature(self, node) -> str:
        return ''  # parameters are patterns, `area (Circle r) = r`; a `(` opens no parameter list


class ObjectiveCNames:
    """A method is named by its selector, ``baz:with:``; its types and parameter names are not part of it."""

    _METHODS = ('method_declaration', 'method_definition')

    def _get_node_name(self, node) -> Optional[str]:
        if node.type in self._METHODS:
            parts = (':' if child.type == 'method_parameter' else self._get_node_text(child)  # type: ignore[attr-defined]
                     for child in _children(node) if child.type in ('identifier', 'method_parameter'))
            return ''.join(parts) or None
        inherited: Optional[str] = super()._get_node_name(node)  # type: ignore[misc]
        return inherited

    def _get_signature(self, node) -> str:
        if node.type in self._METHODS:  # the first `(` opens the return type, not a parameter list
            return ''
        inherited: str = super()._get_signature(node)  # type: ignore[misc]
        return inherited


FALLBACK_NAMES: Dict[str, type] = {'haskell': HaskellNames, 'objc': ObjectiveCNames}
