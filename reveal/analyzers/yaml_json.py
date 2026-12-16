"""YAML and JSON file analyzers - migrated to tree-sitter.

Previous implementation: 114 lines with regex patterns and json.loads()
Current implementation: 167 lines using tree-sitter AST extraction

Benefits:
- Handles complex YAML/JSON syntax automatically (nested structures, arrays, etc.)
- More robust parsing (no regex, AST-based extraction)
- Consistent tree-sitter approach for both formats
"""

from typing import Dict, List, Any, Optional
from ..registry import register
from ..treesitter import TreeSitterAnalyzer
from ..core import node_children as _children
from ..core import tree_root
from ..utils.results import ResultBuilder
from reveal.reveal_types import CONTRACT_VERSION


def _pair_named(analyzer, name: str, pairs: List[Any]) -> Optional[Any]:
    """The first of *pairs* whose key is *name*."""
    for pair in pairs:
        key_name, _ = analyzer._extract_key_info(pair)
        if key_name == name:
            return pair
    return None


def _pair_at_path(analyzer, path: str, pairs: List[Any]) -> Optional[Any]:
    """The pair *path* names: a key as written (``a.b`` when that is one key), else a dotted path into nested mappings
    (``service.mode``: ``mode`` within ``service``; the path read's ``key.path`` element, COMMAND_MODEL section 1).

    A key holding a dot is tried whole before it is split, at every level, so ``a.b.c`` finds ``c`` under a key ``a.b``.
    """
    exact = _pair_named(analyzer, path, pairs)
    if exact is not None:
        return exact
    for dot in (index for index, char in enumerate(path) if char == '.'):
        parent = _pair_named(analyzer, path[:dot], pairs)
        if parent is not None:
            found = _pair_at_path(analyzer, path[dot + 1:], analyzer._child_pairs(parent))
            if found is not None:
                return found
    return None


def _extract_key_pair_element(analyzer, name: str, pairs: List[Any]) -> Optional[Dict[str, Any]]:
    """Find `name` (a key, or a dotted key path) among key-value pairs and return its source range.

    Shared by YamlAnalyzer/JsonAnalyzer's extract_element -- identical
    logic once each has produced its own list of key-value pair nodes.
    """
    pair = _pair_at_path(analyzer, name, pairs)
    if pair is None:
        return None
    start_line = pair.start_point.row + 1
    end_line = pair.end_point.row + 1
    return {
        'name': name,
        'line_start': start_line,
        'line_end': end_line,
        'source': '\n'.join(analyzer.lines[start_line-1:end_line]),
    }


@register('.yaml', '.yml', name='YAML', icon='', category='data')
class YamlAnalyzer(TreeSitterAnalyzer):
    """YAML file analyzer using tree-sitter for robust parsing.

    Extracts top-level keys from YAML documents.
    """

    language = 'yaml'

    def _get_mapping_pairs(self, block_node) -> List[Any]:
        """Extract block_mapping_pair nodes from a block_node child."""
        pairs: List[Any] = []
        for mapping_child in _children(block_node):
            if mapping_child.type == 'block_mapping':
                pairs.extend(
                    p for p in _children(mapping_child)
                    if p.type == 'block_mapping_pair'
                )
        return pairs

    def _get_document_mapping_pairs(self, doc_node) -> List[Any]:
        """Return mapping pairs from a YAML document node."""
        pairs: List[Any] = []
        for child in _children(doc_node):
            if child.type == 'block_node':
                pairs.extend(self._get_mapping_pairs(child))
        return pairs

    def _find_yaml_pairs(self) -> List[Any]:
        """Find top-level block_mapping_pair nodes in the document.

        Returns:
            List of top-level block_mapping_pair nodes
        """
        if not self.tree:
            return []
        pairs: List[Any] = []
        root = tree_root(self.tree)
        for node in _children(root):
            if node.type == 'document':
                pairs.extend(self._get_document_mapping_pairs(node))
        if root.type == 'ERROR':
            # A syntax error after the keys makes the whole stream an ERROR
            # node whose children are the recovered pairs (BACK-1096).
            pairs.extend(p for p in _children(root)
                         if p.type == 'block_mapping_pair')
        return pairs

    def _child_pairs(self, pair_node) -> List[Any]:
        """The key-value pairs of a pair's mapping value (block or flow ``{a: 1}``); [] for a scalar or a list."""
        value = pair_node.child_by_field_name('value')
        if value is None:
            return []
        if value.type == 'block_node':
            return self._get_mapping_pairs(value)
        return [pair for mapping in _children(value) if mapping.type == 'flow_mapping'
                for pair in _children(mapping) if pair.type == 'flow_pair']

    def _extract_key_info(self, pair_node):
        """Extract key name from a block_mapping_pair node.

        Args:
            pair_node: A block_mapping_pair tree-sitter node

        Returns:
            Tuple of (key_name, key_node) or (None, None) if no key found
        """
        key_node = pair_node.child_by_field_name('key')
        if key_node:
            key_name = self._get_node_text(key_node)
            return key_name, key_node
        return None, None

    def get_structure(self, **kwargs) -> Dict[str, Any]:
        """Extract YAML top-level keys using tree-sitter."""
        if not self.tree:
            return {}

        keys = []
        pairs = self._find_yaml_pairs()

        for pair in pairs:
            key_name, _ = self._extract_key_info(pair)
            if key_name:
                keys.append({
                    'line_start': pair.start_point.row + 1,
                    'name': key_name,
                })

        if not keys:
            return {}
        return ResultBuilder.create(
            result_type='yaml_structure',
            source=self.path,
            data={'keys': keys},
            contract_version=CONTRACT_VERSION,
            parse_mode='tree_sitter_full',
            confidence=1.0,
        )

    def extract_element(self, element_type: str, name: str) -> Optional[Dict[str, Any]]:
        """Extract a YAML key and its value using tree-sitter.

        Args:
            element_type: 'key'
            name: Key name to find

        Returns:
            Dict with key content and line range
        """
        if not self.tree:
            return super().extract_element(element_type, name)

        found = _extract_key_pair_element(self, name, self._find_yaml_pairs())
        if found is not None:
            return found

        # Fall back to grep-based search
        return super().extract_element(element_type, name)


@register('.json', name='JSON', icon='', category='data')
class JsonAnalyzer(TreeSitterAnalyzer):
    """JSON file analyzer using tree-sitter for robust parsing.

    Extracts top-level keys from JSON objects.
    """

    language = 'json'

    def _find_json_pairs(self):
        """Find top-level pair nodes in the root JSON object.

        Returns:
            List of top-level pair nodes (JSON key-value pairs)
        """
        pairs: List[Any] = []
        # Only look for pairs that are direct children of the root object
        if not self.tree:
            return pairs
        for node in _children(tree_root(self.tree)):
            if node.type == 'object':
                pairs.extend(c for c in _children(node) if c.type == 'pair')
        return pairs

    def _child_pairs(self, pair_node) -> List[Any]:
        """The key-value pairs of a pair's object value; [] for any other value."""
        value = pair_node.child_by_field_name('value')
        if value is None or value.type != 'object':
            return []
        return [child for child in _children(value) if child.type == 'pair']

    def _extract_key_info(self, pair_node):
        """Extract key name from a pair node.

        Args:
            pair_node: A pair tree-sitter node (JSON key-value pair)

        Returns:
            Tuple of (key_name, key_node) or (None, None) if no key found
        """
        key_node = pair_node.child_by_field_name('key')
        if key_node:
            key_name = self._get_node_text(key_node).strip('"')
            return key_name, key_node
        return None, None

    def get_structure(self, **kwargs) -> Dict[str, Any]:
        """Extract JSON top-level keys using tree-sitter."""
        if not self.tree:
            return {}

        keys = []
        pairs = self._find_json_pairs()

        for pair in pairs:
            key_name, _ = self._extract_key_info(pair)
            if key_name:
                keys.append({
                    'line_start': pair.start_point.row + 1,
                    'name': key_name,
                })

        if not keys:
            return {}
        return ResultBuilder.create(
            result_type='json_structure',
            source=self.path,
            data={'keys': keys},
            contract_version=CONTRACT_VERSION,
            parse_mode='tree_sitter_full',
            confidence=1.0,
        )

    def extract_element(self, element_type: str, name: str) -> Optional[Dict[str, Any]]:
        """Extract a JSON key and its value using tree-sitter.

        Args:
            element_type: 'key'
            name: Key name to find

        Returns:
            Dict with key content and line range
        """
        if not self.tree:
            return super().extract_element(element_type, name)

        found = _extract_key_pair_element(self, name, self._find_json_pairs())
        if found is not None:
            return found

        # Fall back to grep-based search
        return super().extract_element(element_type, name)
