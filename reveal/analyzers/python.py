"""Python file analyzer - tree-sitter based."""

from typing import Any, Dict, List, Optional, cast

from ..core import node_children as _children
from ..registry import register
from ..reveal_types import CONTRACT_VERSION
from ..treesitter import TreeSitterAnalyzer
from ..utils.path_utils import to_posix
from ..utils.results import ResultBuilder


@register('.py', '.pyi', name='Python', icon='')
class PythonAnalyzer(TreeSitterAnalyzer):
    """Python file analyzer.

    Gets structure + extraction for FREE from TreeSitterAnalyzer!
    """
    language = 'python'

    def _repeated_bom_error(self) -> Optional[str]:
        """A second leading BOM is source, after FileAnalyzer consumed the encoding mark.

        This checks the reader's normalization facts, not general Python syntax.
        Tree-sitter accepts the extra mark, so native recovery cannot disclose it.
        """
        if self._detected_encoding == 'utf-8-sig' and self.content.startswith('\ufeff'):
            return 'invalid Python source: unexpected U+FEFF after UTF-8 BOM (line 1:1)'
        return None

    def get_structure(self, **kwargs) -> Dict[str, Any]:
        error = self._repeated_bom_error()
        if error:
            # Before the inherited cache/tree lookup: cached TS structure cannot
            # establish Python source validity. get_outline also calls this owner.
            return cast(Dict[str, Any], ResultBuilder.create_error(
                result_type='python_structure', source=to_posix(self.path), error=error,
                contract_version=CONTRACT_VERSION, _has_errors=True,
            ))
        return super().get_structure(**kwargs)

    def first_parse_error_position(self):
        if self._repeated_bom_error():
            return (1, 1)
        return super().first_parse_error_position()

    def _leading_docstring_node(self, body_node):
        """The function's first statement, if it's a bare string literal
        used as a docstring.

        `body_node` may be the outer `function_definition` (its 'block'
        child holds the actual statements) or already the block itself
        (callers may pass it) -- look one level in either shape.
        """
        if body_node is None:
            return None
        block = body_node
        if block.type != 'block':
            block = next(
                (c for c in _children(body_node) if c.type == 'block'),
                None,
            )
        if block is None:
            return None
        for child in _children(block):
            kind = child.type
            return child if kind in ('string', 'docstring') else None
        return None

    def _extract_class_bases(self, node) -> List[str]:
        if node.type != 'class_definition':
            return super()._extract_class_bases(node)
        # class Foo(ABC, abc.Meta, metaclass=ABCMeta): ...
        for child in _children(node):
            if child.type != 'argument_list':
                continue
            bases = []
            for item in _children(child):
                if item.type in ('identifier', 'attribute'):
                    text = self._get_node_text(item).strip()
                    if text:
                        bases.append(text)
                elif item.type == 'subscript':
                    # BACK-781: class Foo(Protocol[T]) — take the base name
                    # before the subscript, dropping the type parameter.
                    base = self._extract_subscript_base(item)
                    if base:
                        bases.append(base)
                elif item.type == 'keyword_argument':
                    # BACK-782: class Foo(metaclass=ABCMeta) — surface the
                    # metaclass value as a base so _is_abc's tail-match on
                    # bases sees it, same as an explicit ABC/ABCMeta base.
                    base = self._extract_metaclass_base(item)
                    if base:
                        bases.append(base)
            return bases
        return []

    def _extract_metaclass_base(self, keyword_arg_node) -> Optional[str]:
        kids = _children(keyword_arg_node)
        if len(kids) < 3:
            return None
        name_node, value_node = kids[0], kids[-1]
        if self._get_node_text(name_node).strip() != 'metaclass':
            return None
        if value_node.type in ('identifier', 'attribute'):
            return self._get_node_text(value_node).strip() or None
        return None

    def _extract_subscript_base(self, subscript_node) -> Optional[str]:
        for gchild in _children(subscript_node):
            if gchild.type in ('identifier', 'attribute'):
                text = self._get_node_text(gchild).strip()
                if text:
                    return text
        return None
