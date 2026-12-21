"""
Tree-sitter compatibility layer.

Centralizes tree-sitter warning suppression, tree traversal helpers, and
error-recovery inspection for the core ``tree_sitter`` binding
(``tree-sitter-language-pack>=1.25.0``, BACK-2917).
"""

import re
import threading
import warnings
from typing import List, Optional, Tuple


def suppress_treesitter_warnings():
    """Suppress FutureWarning messages from the tree-sitter library."""
    warnings.filterwarnings(
        'ignore',
        category=FutureWarning,
        module='tree_sitter'
    )


def node_children(node):
    """Return all children of a tree-sitter node as a list."""
    return list(node.children)


def iter_tree(node):
    """Yield `node` and every descendant in pre-order (document order).

    Uses a `TreeCursor` (`node.walk()`), which traverses the subtree in the
    native layer without materializing a Python child-list per node.
    """
    cursor = node.walk()
    reached_root = False
    while not reached_root:
        yield cursor.node
        if cursor.goto_first_child():
            continue
        if cursor.goto_next_sibling():
            continue
        retracing = True
        while retracing:
            if not cursor.goto_parent():
                retracing = False
                reached_root = True
            elif cursor.goto_next_sibling():
                retracing = False


def drive_visits(visit, *first) -> None:
    """Run a recursive tree walk with its own stack, so nesting has no depth limit (BACK-2536).

    ``visit(*args)`` handles one node and answers the argument tuples of the visits under it, in order: a list,
    or a generator when it acts between two of them (it resumes once the previous visit's subtree is done)."""
    stack = [iter((first,))]
    while stack:
        args = next(stack[-1], None)
        if args is None:
            stack.pop()
            continue
        following = visit(*args)
        if following:
            stack.append(iter(following))


def node_prev_sibling(node):
    """Return the previous sibling of a tree-sitter node, or None."""
    return node.prev_sibling


def node_next_sibling(node):
    """Return the next sibling of a tree-sitter node, or None."""
    return node.next_sibling


# Per thread, like every cache of trees or nodes (BACK-2050, BACK-2115).
_ROOT_MEMO = threading.local()
_ROOT_MEMO_MAX = 8


def _root_memo() -> dict:
    """This thread's id(tree) -> (tree, root) memo, oldest first."""
    memo = getattr(_ROOT_MEMO, 'entries', None)
    if memo is None:
        memo = _ROOT_MEMO.entries = {}
    return memo


def tree_root(tree):
    """Return a parsed Tree's root node, memoizing one wrapper object per tree
    so callers keying on identity or object equality share the same root."""
    memo = _root_memo()
    entry = memo.get(id(tree))
    if entry is not None and entry[0] is tree:
        return entry[1]
    root = tree.root_node
    if len(memo) >= _ROOT_MEMO_MAX:
        memo.pop(next(iter(memo)), None)
    memo[id(tree)] = (tree, root)
    return root


def ts_parse(parser, source):
    """Parse `source` (str or bytes) with a tree-sitter parser."""
    data = source.encode('utf-8') if isinstance(source, str) else source
    return parser.parse(data)


def node_sexp(node) -> str:
    """S-expression of `node`."""
    return str(node)


def error_node_spans(root) -> List[Tuple[int, int]]:
    """1-based (first_line, last_line) of every outermost ERROR node under `root`.

    Only subtrees whose `has_error` flag is set are entered, so a clean tree costs
    one flag read. A nested ERROR is covered by its outermost one. BACK-1480.
    """
    spans: List[Tuple[int, int]] = []
    stack = [root]
    while stack:
        node = stack.pop()
        if not node.has_error:
            continue
        if node.type == 'ERROR':
            spans.append((node.start_point.row + 1, node.end_point.row + 1))
            continue
        stack.extend(node.children)
    return spans


def first_error_position(tree) -> Optional[Tuple[int, int]]:
    """1-based (line, column) where the first ERROR node in the file starts, or None."""
    first = None
    stack = [tree_root(tree)]
    while stack:
        node = stack.pop()
        if not node.has_error:
            continue
        if node.type == 'ERROR':
            start = node.start_point
            at = (start.row + 1, start.column + 1)
            if first is None or at < first:
                first = at
            continue
        stack.extend(node.children)
    return first


# tree-sitter-language-pack 1.25's Zig grammar parses every empty container body
# (`struct {}`, `enum {}`, `union {}`, `opaque {}`, with or without `packed`/`extern`
# or a backing type) as one phantom field named by a MISSING `_identifier`, closing
# the container. It is valid Zig, so it is no recovery (BACK-2540). A real
# malformed field (`struct { : i32 }`) is an ERROR node and stays flagged.
_ZIG_EMPTY_CONTAINER_FIELD = re.compile(r' \(container_field name: \(identifier \(MISSING _identifier\)\)\)\)')


def tree_has_recovery_artifacts(tree) -> bool:
    """True if the parse was not fully clean: an ERROR node OR a MISSING token
    inserted during error recovery (BACK-1084). A lone trailing end-of-file
    MISSING quirk is not flagged."""
    root = tree_root(tree)
    if not root.has_error:
        return False
    if error_node_spans(root):
        return True
    sexp = _ZIG_EMPTY_CONTAINER_FIELD.sub(')', node_sexp(root).strip())
    missing = re.findall(r'\(MISSING\b', sexp)
    if not missing:
        return False
    return not (len(missing) == 1 and re.search(r'\(MISSING (?:"?\w*_token\d+"?|"\n")\)\)+$', sexp))
