"""GDScript structure and navigation using tree-sitter and language-specific hooks."""

from typing import Any, Dict, List, Optional

from ..core import node_children as _children
from ..core import node_prev_sibling as _prev_sibling
from ..core import tree_root
from ..core.callees.gdscript import site_for as gdscript_site_for
from ..registry import register
from ..reveal_types import StructureItem
from ..treesitter import TreeSitterAnalyzer, last_row


@register('.gd', name='GDScript', icon='')
class GDScriptAnalyzer(TreeSitterAnalyzer):
    """Extract functions, the file's declared class, inner classes, bases and supported annotations."""
    language = 'gdscript'
    IMPORTS_VIA_EXTRACTOR = True  # BACK-1089
    # Godot 4.5 modules/gdscript/gdscript_parser.cpp registers these targets;
    # warning_ignore includes FUNCTION through CLASS_LEVEL. parse_program
    # flushes preceding annotations to the script at pure SCRIPT directives.
    # Decline @abstract ownership: it can target script, class or function,
    # so earlier metadata must not cross it either.
    _FUNCTION_ANNOTATIONS = frozenset({'rpc', 'warning_ignore'})
    _ANNOTATION_BARRIERS = frozenset({'tool', 'icon', 'static_unload', 'abstract'})

    def _annotation_name(self, node) -> Optional[str]:
        return next((self._get_node_text(child) for child in _children(node)
                     if child.type == 'identifier'), None)

    def _extract_decorators(self, node) -> List[str]:
        """Function annotations precede the declaration as sibling nodes."""
        if node.type != 'function_definition':
            return []
        decorators: List[str] = []
        sibling = _prev_sibling(node)
        while sibling is not None:
            kind = sibling.type
            if kind == 'annotation':
                name = self._annotation_name(sibling)
                if name in self._ANNOTATION_BARRIERS:
                    break
                if name in self._FUNCTION_ANNOTATIONS:
                    decorators.insert(0, self._get_node_text(sibling))
            elif kind != 'comment':
                break
            sibling = _prev_sibling(sibling)
        return decorators

    # ── The file's own class (BACK-1947) ─────────────────────────────────────
    # `class_name Service` makes the script itself the class: its body is the whole file, so the root node stands for
    # it in the class tier, and top-level functions and inner classes are its members. A script with no class_name
    # has no name to answer to, and none is guessed from the file name.

    def _file_class_statement(self) -> Optional[Any]:
        root = tree_root(self.tree) if self.tree is not None else None
        return next((c for c in _children(root) if c.type == 'class_name_statement'), None) if root is not None else None

    def _is_file_class(self, node) -> bool:
        return node.parent is None and self._file_class_statement() is not None

    def _file_class_owner(self) -> Optional[str]:
        """The name every top-level definition is a member of (``element_resolve.owner_path``)."""
        statement = self._file_class_statement()
        name = next((c for c in _children(statement) if c.type == 'name'), None) if statement is not None else None
        return self._get_node_text(name) if name is not None else None

    def _find_definitions(self, node_type: str) -> List[Any]:
        found = super()._find_definitions(node_type)
        if node_type == 'class_definition' and self._file_class_owner():
            return [tree_root(self.tree), *found]
        return found

    def _get_node_name(self, node) -> Optional[str]:
        return self._file_class_owner() if self._is_file_class(node) else super()._get_node_name(node)

    def _build_class_dict(self, node, name: str, decorators: List[str], decorated_node=None) -> StructureItem:
        item = super()._build_class_dict(node, name, decorators, decorated_node)
        if self._is_file_class(node):
            item['line_end'] = last_row(node, self._source_bytes()) + 1
        return item

    def element_span(self, node) -> Dict[str, Any]:
        span = super().element_span(node)
        if self._is_file_class(node):
            span['line_end'] = last_row(node, self._source_bytes()) + 1
        return span

    def _extract_class_bases(self, node) -> List[str]:
        """Read this class's declared type or resource path without resolving it."""
        if self._is_file_class(node):  # `extends` is its own statement, or the tail of `class_name X extends Y`
            holders = [node, self._file_class_statement()]
        elif node.type == 'class_definition':
            holders = [node]
        else:
            return super()._extract_class_bases(node)
        return [self._get_node_text(base).strip()
                for holder in holders
                for child in _children(holder)
                if child.type == 'extends_statement'
                for base in _children(child)
                if base.type in ('type', 'string')]

    # ── Callee naming (BACK-915 slice 4) ──────────────────────────────────────

    CALLEE_KIND_HOOKS = {'attribute_call': '_callee_name_attribute_call'}

    def _callee_name_attribute_call(self, call_node) -> Optional[str]:
        """GDScript `self.foo()` / `obj.method()` / `Class.new()` / chained
        `a.b().c()` -- 'attribute_call'. Unlike Java/Ruby's method_invocation/
        call (an explicit 'object'/'receiver' field on the SAME node), the
        receiver here is a preceding SIBLING inside the enclosing 'attribute'
        node's flat (receiver, '.', segment, '.', segment, ...) child list --
        this node itself only ever holds its own name + arguments. Reconstructs
        the qualified callee name (`self.setup`, `obj.method`, `Foo.new`,
        chained `a.b().c`) by slicing raw source text from the enclosing
        attribute's start up to (excluding) the '.' immediately preceding this
        node -- there's no receiver *node* to read text from directly, so this
        mirrors Java/Ruby's receiver-qualified convention using a text span
        instead of a field lookup.
        """
        site = gdscript_site_for(call_node, self._get_node_text)
        if site is not None:
            return site.qualified if site.member else None
        # An `attribute_call` outside an `attribute` node has no receiver: just its name.
        name_node = next(
            (c for c in _children(call_node) if c.type == 'identifier'), None
        )
        return self._get_node_text(name_node) if name_node is not None else None
