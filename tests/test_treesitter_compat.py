"""Tests for reveal.core.treesitter_compat helpers (BACK-2917: >=1.25.0 core binding)."""

import unittest

import pytest

from reveal.core import (
    node_children,
    node_prev_sibling,
    node_next_sibling,
    tree_root,
    ts_parse,
)
from reveal.core.treesitter_compat import node_sexp
from reveal.core.treesitter_parse import get_parser

# BACK-1149: guards cross-version/cross-platform compatibility behavior
pytestmark = pytest.mark.compat


def _parse(code: str, lang: str = 'python'):
    parser = get_parser(lang)
    tree = ts_parse(parser, code)
    return tree_root(tree)


class TestNodeChildren(unittest.TestCase):
    def test_returns_list(self):
        root = _parse('x = 1')
        self.assertIsInstance(node_children(root), list)

    def test_count_matches_child_count(self):
        root = _parse('x = 1\ny = 2\nz = 3')
        children = node_children(root)
        self.assertEqual(len(children), root.child_count)

    def test_order_matches_indexed_access(self):
        root = _parse('x = 1\ny = 2\nz = 3')
        children = node_children(root)
        for i, c in enumerate(children):
            self.assertEqual(c.type, root.child(i).type)
            self.assertEqual(c.start_byte, root.child(i).start_byte)

    def test_empty_for_leaf(self):
        root = _parse('x = 1')
        node = root
        while node.child_count > 0:
            node = node.child(0)
        self.assertEqual(node_children(node), [])

    def test_iteration_safe(self):
        root = _parse('x = 1\ny = 2')
        children = node_children(root)
        kinds_first = [c.type for c in children]
        kinds_second = [c.type for c in children]
        self.assertEqual(kinds_first, kinds_second)


class TestPrevSibling(unittest.TestCase):
    def test_first_child_returns_none(self):
        root = _parse('x = 1\ny = 2')
        first = root.child(0)
        self.assertIsNone(node_prev_sibling(first))

    def test_middle_child_returns_previous(self):
        root = _parse('x = 1\ny = 2\nz = 3')
        self.assertGreaterEqual(root.child_count, 3)
        second = root.child(1)
        prev = node_prev_sibling(second)
        self.assertIsNotNone(prev)
        self.assertEqual(prev.start_byte, root.child(0).start_byte)

    def test_root_node_returns_none(self):
        root = _parse('x = 1')
        self.assertIsNone(node_prev_sibling(root))

    def test_works_for_inner_nodes(self):
        root = _parse('def f(a, b):\n    pass\n')

        def find_kind(node, target):
            if node.type == target:
                return node
            for i in range(node.child_count):
                found = find_kind(node.child(i), target)
                if found is not None:
                    return found
            return None

        params = find_kind(root, 'parameters')
        self.assertIsNotNone(params)
        named_kids = [params.child(i) for i in range(params.child_count)]
        b_node = next(
            (
                c
                for c in named_kids
                if c.type == 'identifier'
                and c.start_byte > named_kids[0].start_byte + 1
            ),
            None,
        )
        if b_node is not None:
            prev = node_prev_sibling(b_node)
            self.assertIsNotNone(prev)


class TestNextSibling(unittest.TestCase):
    def test_last_child_returns_none(self):
        root = _parse('x = 1')
        last = root.child(root.child_count - 1)
        self.assertIsNone(node_next_sibling(last))

    def test_middle_child_returns_following(self):
        root = _parse('x = 1\ny = 2\nz = 3')
        self.assertGreaterEqual(root.child_count, 3)
        first = root.child(0)
        nxt = node_next_sibling(first)
        self.assertIsNotNone(nxt)
        self.assertEqual(nxt.start_byte, root.child(1).start_byte)

    def test_root_node_returns_none(self):
        root = _parse('x = 1')
        self.assertIsNone(node_next_sibling(root))


class TestRoundTripWithCheckpoints(unittest.TestCase):
    def test_next_then_prev(self):
        root = _parse('x = 1\ny = 2\nz = 3')
        mid = root.child(1)
        nxt = node_next_sibling(mid)
        if nxt is not None:
            back = node_prev_sibling(nxt)
            self.assertIsNotNone(back)
            self.assertEqual(back.start_byte, mid.start_byte)

    def test_prev_then_next(self):
        root = _parse('x = 1\ny = 2\nz = 3')
        mid = root.child(1)
        prv = node_prev_sibling(mid)
        if prv is not None:
            forward = node_next_sibling(prv)
            self.assertIsNotNone(forward)
            self.assertEqual(forward.start_byte, mid.start_byte)


class TestTreeRoot(unittest.TestCase):
    class _PropertyStyleTree:
        def __init__(self, node):
            self.root_node = node

    def test_real_installed_tree(self):
        tree = ts_parse(get_parser('python'), 'x = 1')
        root = tree_root(tree)
        self.assertEqual(root.type, 'module')

    def test_property_style_root_node(self):
        sentinel = object()
        tree = self._PropertyStyleTree(sentinel)
        self.assertIs(tree_root(tree), sentinel)


class TestTsParse(unittest.TestCase):
    class _BytesOnlyParser:
        def parse(self, source):
            if not isinstance(source, bytes):
                raise TypeError('source must be a bytestring or a callable, not str')
            return ('parsed-bytes', source)

    def test_real_installed_parser(self):
        parser = get_parser('python')
        tree = ts_parse(parser, 'x = 1')
        self.assertEqual(tree_root(tree).type, 'module')

    def test_encodes_str_to_utf8_bytes(self):
        result = ts_parse(self._BytesOnlyParser(), 'hello')
        self.assertEqual(result, ('parsed-bytes', b'hello'))

    def test_passes_bytes_through(self):
        result = ts_parse(self._BytesOnlyParser(), b'hello')
        self.assertEqual(result, ('parsed-bytes', b'hello'))


class TestNodeSexp:
    def test_uses_str_representation(self):
        class Core:
            def __str__(self):
                return '(b (MISSING ")"))'

        assert node_sexp(Core()) == '(b (MISSING ")"))'
