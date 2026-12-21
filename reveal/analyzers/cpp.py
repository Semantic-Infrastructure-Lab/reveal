"""C++ file analyzer - tree-sitter based."""

from typing import List

from ..core import node_children as _children
from ..core.decorator_nodes import c_attribute_nodes
from ..registry import register
from ..treesitter import TreeSitterAnalyzer


@register('.cpp', '.cc', '.cxx', '.hpp', '.hxx', '.hh', '.h++', name='C++', icon='⚙️')
class CppAnalyzer(TreeSitterAnalyzer):
    """C++ file analyzer.

    Full C++ support with automatic extraction:
    - Functions
    - Classes
    - Structs
    - Namespaces
    - Templates
    - Includes
    - Element extraction
    """
    language = 'cpp'

    # Enums (`enum E`, `enum class F`), unions and namespaces were in no category:
    # invisible to the outline and to extraction by name (BACK-1648).
    DECLARATION_CATEGORIES = {
        'enums': ('enum_specifier',),
        'unions': ('union_specifier',),
        'namespaces': ('namespace_definition',),
    }

    # ── Class bases (BACK-645) ──────────────────────────────────────────────
    # `class Foo final : public Bar, private ns::Baz { ... }` previously fell
    # through to the base class's Python/TS-shaped _extract_class_bases
    # dispatch (neither 'argument_list' nor 'class_heritage' exist in C++'s
    # grammar), silently returning []. Real shape (verified via
    # `reveal file.cpp --show-ast`): a 'base_class_clause' child wrapping
    # 'type_identifier' (unqualified), 'qualified_identifier' (namespaced,
    # e.g. 'ns::Bar'), or 'template_type' entries, interleaved with access tokens
    # (public/private/protected) that are skipped here — bases are recorded
    # regardless of access level, matching every other language's behavior.

    def _extract_class_bases(self, node) -> List[str]:
        if node.type not in ('class_specifier', 'struct_specifier'):
            return super()._extract_class_bases(node)
        for child in _children(node):
            if child.type == 'base_class_clause':
                bases = []
                for item in _children(child):
                    if item.type in ('type_identifier', 'qualified_identifier', 'template_type'):
                        text = self._get_node_text(item).strip()
                        if text:
                            bases.append(text)
                return bases
        return []

    # ── Callee naming (BACK-915 slice 4) ──────────────────────────────────────

    def _extract_decorators(self, node) -> List[str]:
        return [self._get_node_text(attribute) for attribute in c_attribute_nodes(node)]
