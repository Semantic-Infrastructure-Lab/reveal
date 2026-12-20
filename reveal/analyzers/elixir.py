"""Elixir file analyzer.

Elixir has no dedicated ``function_definition``/``class_definition`` grammar
nodes the way Python or Java do — *everything* is a macro call. ``defmodule``,
``def``, ``defp``, ``defmacro``, ``defguard``, ``defdelegate`` all parse as a
``call`` node whose first child is an ``identifier`` naming the macro. The base
:class:`TreeSitterAnalyzer` dispatch keys off distinct node kinds, so out of the
box it extracted zero functions/modules on real Elixir — byte/line count only
(BACK-480). This analyzer teaches it Elixir's call-shaped definitions.
"""

from typing import Any, Dict, List, Optional
from reveal.reveal_types import CONTRACT_VERSION

from ..reveal_types import StructureItem
from ..core import node_children as _children
from ..core.callees.elixir import DEF_KEYWORDS, calls_nothing
from ..registry import register
from ..treesitter import TreeSitterAnalyzer, _one_line_signature
from ..utils.results import ResultBuilder

# Macro calls that define a callable. Module-shaped macros are handled
# separately (they map to a "class", not a function).
_ELIXIR_DEF_KEYWORDS = DEF_KEYWORDS

# Module-shaped macros whose name is an ``alias`` (e.g. ``Foo.Bar``). ``defimpl``
# is intentionally excluded — its target is a ``for:``-qualified pair, not a
# single alias, so it needs a different name shape than defmodule/defprotocol.
_ELIXIR_MODULE_KEYWORDS = frozenset({'defmodule', 'defprotocol'})


@register('.ex', name='Elixir', icon='')
@register('.exs', name='Elixir Script', icon='')
class ElixirAnalyzer(TreeSitterAnalyzer):
    """Elixir file analyzer (BACK-480).

    Elixir definitions are ``call`` nodes (``def add(a, b) do … end`` parses as
    a call to the ``def`` macro), so function/module extraction is overridden to
    match on the leading macro keyword and read the defined name out of the
    call's ``arguments`` subtree. Modules (``defmodule``) surface as classes;
    ``def``/``defp``/``defmacro``/``defguard``/``defdelegate`` as functions.

    The elixir tree-sitter grammar is bundled via tree-sitter-language-pack; no
    separate ``pip install tree-sitter-elixir`` is needed or correct.
    """
    language = 'elixir'

    def get_structure(self, **kwargs) -> Dict[str, Any]:
        """Extract Elixir code structure with output contract fields."""
        structure = super().get_structure(**kwargs)
        return ResultBuilder.create(
            result_type='elixir_structure',
            source=self.path,
            data=structure,
            contract_version=CONTRACT_VERSION,
            parse_mode='tree_sitter_full',
            confidence=1.0,
        )

    # --- Elixir-specific call-shaped definition extraction ---------------

    def _extract_functions(self) -> List[StructureItem]:
        """Extract def/defp/defmacro/defguard/defdelegate definitions.

        Each is a ``call`` whose first child is an ``identifier`` naming the
        defining macro; the function name lives in the call's ``arguments``.
        The whole ``call`` node is used as the function node so line span,
        complexity, and calls cover the full ``def … end`` (or ``def …, do:``)
        body.
        """
        functions: List[StructureItem] = []
        seen = set()  # (line, name) — a def can appear once per clause; dedup identical head+line
        for node in self._find_nodes_by_type('call'):
            keyword = self._elixir_call_keyword(node)
            if keyword not in _ELIXIR_DEF_KEYWORDS:
                continue
            name = self._elixir_definition_name(node)
            if not name:
                continue
            key = (node.start_point.row + 1, name)
            if key in seen:
                continue
            seen.add(key)
            functions.append(self._build_function_dict(node=node, name=name, decorators=[]))
        return functions

    def _extract_classes(self) -> List[StructureItem]:
        """Extract ``defmodule`` definitions as classes (Elixir's module unit)."""
        classes: List[StructureItem] = []
        seen = set()
        for node in self._find_nodes_by_type('call'):
            if self._elixir_call_keyword(node) not in _ELIXIR_MODULE_KEYWORDS:
                continue
            name = self._elixir_definition_name(node)
            if not name:
                continue
            key = (node.start_point.row + 1, name)
            if key in seen:
                continue
            seen.add(key)
            classes.append(self._build_class_dict(node=node, name=name, decorators=[]))
        return classes

    def _get_callee_name(self, call_node) -> Optional[str]:
        """A definition's head (``run(x)`` in ``def run(x)``) and a field read (``x.name``) are
        ``call`` nodes that call nothing (BACK-2107)."""
        if calls_nothing(call_node, self._get_node_text):
            return None
        return super()._get_callee_name(call_node)

    def _find_keyword_definitions(self, name: str) -> List[Any]:
        """The ``def``/``defmodule`` calls defining ``name``, in tree order: the one lookup the element read and
        the element views (``element_resolve``, BACK-2747) share, since no node kind tier can see them."""
        if not self.tree:
            return []
        keywords = _ELIXIR_DEF_KEYWORDS | _ELIXIR_MODULE_KEYWORDS
        return [node for node in self._find_nodes_by_type('call')
                if self._elixir_call_keyword(node) in keywords and self._elixir_definition_name(node) == name]

    def _find_keyword_members(self, parent_name: str, child_name: str) -> List[Any]:
        """The definitions ``Parent.child`` addresses (BACK-2862): a function of the module whose name
        is or ends with ``Parent``, or a module whose own full name is or ends with the pair."""
        if not self.tree:
            return []
        address = f'{parent_name}.{child_name}'
        found = []
        for node in self._find_nodes_by_type('call'):
            qualified = self._keyword_qualified_name(node)
            if qualified and (qualified == address or qualified.endswith('.' + address)):
                found.append(node)
        return found

    def _function_value_owner(self, node) -> Optional[str]:
        """The enclosing ``defmodule`` path of a definition, so the default view prints ``M.f`` as Python's prints
        ``A.m`` (BACK-2914); ``owner_path`` consults this hook. None outside a module, or inside ``quote``/``defimpl``."""
        if node.type != 'call' \
                or self._elixir_call_keyword(node) not in _ELIXIR_DEF_KEYWORDS | _ELIXIR_MODULE_KEYWORDS:
            return None
        modules: List[str] = []
        parent = node.parent
        while parent is not None:
            keyword = self._elixir_call_keyword(parent) if parent.type == 'call' else None
            if keyword in ('quote', 'defimpl'):
                return None
            if keyword in _ELIXIR_MODULE_KEYWORDS:
                modules.insert(0, self._elixir_definition_name(parent) or '?')
            parent = parent.parent
        return '.'.join(modules) or None

    def _keyword_qualified_name(self, node) -> Optional[str]:
        """``App.Shop.total`` for a definition inside its ``defmodule``s, None for any other node.
        A definition inside ``quote`` or ``defimpl`` is not the enclosing module's: its bare name."""
        if node.type != 'call' \
                or self._elixir_call_keyword(node) not in _ELIXIR_DEF_KEYWORDS | _ELIXIR_MODULE_KEYWORDS:
            return None
        name = self._elixir_definition_name(node)
        if not name:
            return None
        owner = self._function_value_owner(node)
        return f'{owner}.{name}' if owner else name

    def extract_element(self, element_type: str, name: str) -> Optional[Dict[str, Any]]:
        """Resolve ``reveal file.ex <name>`` to a def/defmodule call.

        The base lookup keys off ``ELEMENT_TYPE_MAP`` node kinds, which never
        match Elixir's call-shaped definitions — so without this override
        ``reveal file.ex handle_call`` failed for a function ``--outline`` had
        just listed. Returns the first clause matching ``name`` (Elixir
        multi-clause defs share a name, like overloads in other languages).
        """
        for node in self._find_keyword_definitions(name):
            end_node = self._function_end_node(node)
            source = (
                self._get_node_text(node) if end_node is node
                else self._get_text_span(
                    node.start_byte, end_node.end_byte
                )
            )
            return {
                'name': name,
                'line_start': node.start_point.row + 1,
                'line_end': end_node.end_point.row + 1,
                'source': source,
            }
        return super().extract_element(element_type, name)

    def _get_signature(self, node) -> str:
        """``(params)`` or ``(params) when guard`` of a def: the head in the call's
        ``arguments``, never the body that follows it (``, do: expr`` / ``do ... end``)."""
        if self._elixir_call_keyword(node) not in _ELIXIR_DEF_KEYWORDS:
            return super()._get_signature(node)
        args = next((c for c in _children(node) if c.type == 'arguments'), None)
        target = next(iter(_children(args)), None) if args is not None else None
        if target is None:
            return ''
        guard = ''
        if target.type == 'binary_operator':
            parts = _children(target)
            if len(parts) >= 3 and self._get_node_text(parts[1]).strip() == 'when':
                guard = ' when ' + self._get_node_text(parts[-1])
                target = parts[0]
        params = ''
        if target.type == 'call':
            call_args = next((c for c in _children(target) if c.type == 'arguments'), None)
            params = self._get_node_text(call_args) if call_args is not None else ''
        return _one_line_signature(params + guard)

    def _elixir_call_keyword(self, call_node) -> Optional[str]:
        """The leading macro name of a ``call`` node (``def``, ``defmodule``, …),
        or None if the call doesn't start with a bare identifier."""
        kids = _children(call_node)
        if kids and kids[0].type == 'identifier':
            return self._get_node_text(kids[0])
        return None

    def _elixir_definition_name(self, call_node) -> Optional[str]:
        """Read the defined name out of a def/defmodule call's ``arguments``.

        Handles the shapes Elixir produces:
          * ``defmodule Foo.Bar do``      → ``arguments`` holds an ``alias``.
          * ``def zero_arg do``           → an ``identifier`` (no parens).
          * ``def f(a, b)`` / ``defdelegate other(x)`` → a ``call`` whose first
            ``identifier`` child is the name.
          * ``def f(x) when guard`` / ``defguard g(n) when …`` → a ``when``
            ``binary_operator`` whose left operand is one of the above.
        """
        args = next((c for c in _children(call_node) if c.type == 'arguments'), None)
        if args is None:
            return None
        target = next(iter(_children(args)), None)
        if target is None:
            return None
        # Unwrap a `head when guard` clause to its left (the head).
        if target.type == 'binary_operator':
            left = next(iter(_children(target)), None)
            if left is not None:
                target = left
        if target.type == 'alias':          # module name (Foo.Bar)
            return self._get_node_text(target)
        if target.type == 'identifier':     # zero-arg def
            return self._get_node_text(target)
        if target.type == 'call':           # name(args...)
            head = next(
                (c for c in _children(target) if c.type == 'identifier'), None
            )
            if head is not None:
                return self._get_node_text(head)
        return None
