"""
Core reveal modules and utilities.

This package contains foundational components used across reveal:
- Base classes for analyzers and adapters
- Tree-sitter compatibility and utilities
- Registry system
- Type system

Modules:
    treesitter_compat: Tree-sitter compatibility layer and warning suppression
    treesitter_parse: The one place a parser or tree is obtained (BACK-1045)
"""

from .treesitter_compat import (
    suppress_treesitter_warnings,
    node_children,
    node_prev_sibling,
    node_next_sibling,
    drive_visits,
    iter_tree,
    tree_root,
    ts_parse,
)
from .treesitter_parse import GrammarUnavailable, get_tree

__all__ = [
    'suppress_treesitter_warnings',
    'node_children',
    'node_prev_sibling',
    'node_next_sibling',
    'drive_visits',
    'iter_tree',
    'tree_root',
    'ts_parse',
    'GrammarUnavailable',
    'get_tree',
]
