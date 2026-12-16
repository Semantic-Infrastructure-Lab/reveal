"""TOML file analyzer - migrated to tree-sitter.

Previous implementation: 114 lines with regex patterns for sections and key-value pairs
Current implementation: 144 lines using tree-sitter AST extraction

Benefits:
- Handles complex TOML syntax automatically (dotted keys, inline tables, etc.)
- More robust parsing (no manual line-by-line processing, no regex)
- Cleaner core logic (AST-based instead of regex matching)
"""

from typing import Dict, Any, Optional
from ..registry import register
from ..treesitter import TreeSitterAnalyzer
from ..core import node_children as _children
from ..core import tree_root
from ..utils.results import ResultBuilder
from reveal.reveal_types import CONTRACT_VERSION


_KEY_KINDS = ('bare_key', 'dotted_key', 'quoted_key')


def _is_filler(line: str) -> bool:
    """A blank or comment-only line."""
    return not line.strip() or line.lstrip().startswith('#')


@register('.toml', name='TOML', icon='', category='config')
class TomlAnalyzer(TreeSitterAnalyzer):
    """TOML file analyzer using tree-sitter for robust parsing.

    Extracts sections ([section], [[array]]) and top-level key-value pairs.
    """

    language = 'toml'

    def _process_toml_pair_node(self, node, keys: list) -> None:
        """Extract a top-level key-value pair node into the keys list."""
        key_node = node.child(0) if _children(node) else None
        key_kind = key_node.type if key_node is not None else None
        if key_kind in _KEY_KINDS:
            keys.append({
                'line_start': node.start_point.row + 1,
                'name': self._get_node_text(key_node),
            })

    def _process_toml_table_node(self, node, outline: bool, sections: list) -> None:
        """Extract a table/table_array node into the sections list."""
        section_name = self._extract_table_name(node)
        section_info: Dict[str, Any] = {
            'line_start': node.start_point.row + 1,
            'line_end': self._find_section_end_line(node),
            'name': section_name,
        }
        if outline:
            section_info['level'] = section_name.count('.') + 1
        sections.append(section_info)

    def get_structure(self, outline: bool = False, **kwargs) -> Dict[str, Any]:
        """Extract TOML sections and top-level keys using tree-sitter."""
        if not self.tree:
            return {}

        sections: list = []
        keys: list = []

        for node in _children(tree_root(self.tree)):
            if node.type == 'pair':
                self._process_toml_pair_node(node, keys)
            elif node.type in ('table', 'table_array_element'):
                self._process_toml_table_node(node, outline, sections)

        result = {}
        if sections:
            result['sections'] = sections
        if keys:
            result['keys'] = keys

        if not result:
            return {}
        return ResultBuilder.create(
            result_type='toml_structure',
            source=self.path,
            data=result,
            contract_version=CONTRACT_VERSION,
            parse_mode='tree_sitter_full',
            confidence=1.0,
        )

    def _extract_table_name(self, node) -> str:
        """Extract section name from table node."""
        # Find the key node between [ and ]
        for child in _children(node):
            if child.type in _KEY_KINDS:
                return self._get_node_text(child)
        return ''

    def _find_section_end_line(self, node) -> int:
        """Last line of a table: its final key, without the blank and comment lines that
        precede the next table (tree-sitter ends a table at column 0 of the next one)."""
        end = node.end_point
        last = end.row if end.column == 0 else end.row + 1
        first = node.start_point.row + 1
        while last > first and _is_filler(self.lines[last - 1]):
            last -= 1
        return last

    def _key_path(self, key_node) -> str:
        """A key as one dotted path, spaces around its dots dropped (``a . b`` is ``a.b``)."""
        return '.'.join(part.strip() for part in self._get_node_text(key_node).split('.'))

    def _pair_at_key_path(self, pairs, prefix: str, name: str):
        """The pair whose full key path (*prefix* plus its own key) is *name*, inline tables walked."""
        for pair in pairs:
            kids = _children(pair)
            if not kids or kids[0].type not in _KEY_KINDS:
                continue
            key_node, value = kids[0], kids[-1]
            path = f'{prefix}.{self._key_path(key_node)}' if prefix else self._key_path(key_node)
            if path == name:
                return pair
            if value.type == 'inline_table' and name.startswith(path + '.'):
                found = self._pair_at_key_path([c for c in _children(value) if c.type == 'pair'], path, name)
                if found is not None:
                    return found
        return None

    def _key_path_element(self, name: str) -> Optional[Dict[str, Any]]:
        """``project.version``: the key *name* names, under the top level or its table (the path read's ``key.path``
        element, COMMAND_MODEL section 1; BACK-3011). The first match wins, so a ``[[array]]`` path reads its first entry."""
        root = tree_root(self.tree)
        top = [node for node in _children(root) if node.type == 'pair']
        pair = self._pair_at_key_path(top, '', name)
        for node in _children(root):
            if pair is not None:
                break
            if node.type in ('table', 'table_array_element'):
                table = '.'.join(part.strip() for part in self._extract_table_name(node).split('.'))
                if name.startswith(table + '.'):
                    pair = self._pair_at_key_path([c for c in _children(node) if c.type == 'pair'], table, name)
        if pair is None:
            return None
        start_line, end_line = pair.start_point.row + 1, pair.end_point.row + 1
        return {'name': name, 'line_start': start_line, 'line_end': end_line,
                'source': '\n'.join(self.lines[start_line - 1:end_line])}

    def extract_element(self, element_type: str, name: str) -> Optional[Dict[str, Any]]:
        """Extract a TOML section by name, else the key a dotted key path names."""
        if not self.tree:
            return super().extract_element(element_type, name)
        for node in _children(tree_root(self.tree)):
            if node.type not in ['table', 'table_array_element']:
                continue
            if self._extract_table_name(node) != name:
                continue
            start_line = node.start_point.row + 1
            end_line = self._find_section_end_line(node)
            source = '\n'.join(self.lines[start_line - 1:end_line])
            return {'name': name, 'line_start': start_line, 'line_end': end_line, 'source': source}
        found = self._key_path_element(name)
        if found is not None:
            return found
        return super().extract_element(element_type, name)
