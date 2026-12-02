"""Mixins for reveal's rule system.

Provides reusable functionality that can be mixed into rule classes
to reduce boilerplate and ensure consistent behavior.
"""

import ast
import functools
import heapq
import logging
from typing import Any, Dict, List, Optional, Tuple

from ..core import _zero_arg, get_tree, iter_tree, tree_root
from ..core.treesitter_compat import zero_arg_getter
from ..core.treesitter_parse import _ThreadLocalMemo
from ..utils.invocation_log import json_answer_running
from ..utils.pyparse import parse_python

logger = logging.getLogger(__name__)


def toml_table(data: Any, *keys: str) -> Dict[str, Any]:
    """The nested TOML table at *keys*; {} when a level is absent or not a table.

    pyproject.toml is foreign data: ``project = 3`` is valid TOML, and chained
    ``.get()`` calls on it raise AttributeError. Rules reading a manifest go through here.
    """
    node = data
    for key in keys:
        node = node.get(key) if isinstance(node, dict) else None
    return node if isinstance(node, dict) else {}


class _SpelledPath:
    """*file_path* relative to the working directory, as the answer spells it, rendered only when the log line is
    (rules receive the absolute path; the host path stays out of stderr, BACK-2846). Outside it: as given."""
    __slots__ = ('path',)

    def __init__(self, path: str):
        self.path = path

    def __str__(self) -> str:
        from ..utils.path_utils import to_relative_display
        return to_relative_display(self.path, '.')


@functools.lru_cache(maxsize=4)
def _cached_ast_outcome(content: str, file_path: str) -> Tuple[Optional[ast.AST], Optional[str]]:
    """``(tree, None)``, or ``(None, why)`` when Python's parser rejects the content, with LRU cache.

    Keyed by (content, file_path) so the same file processed by multiple
    rules in one check_file() call hits the cache instead of re-parsing.
    maxsize=4 keeps memory bounded while covering all rules on one file.
    ``why`` is the parser's message with its line (``invalid syntax (line 4)``).
    """
    # The answer records the file as not parsed (metrics' parse_recovered and the row's parse_error, check's
    # rule outcomes), so beside a JSON answer the log line would only repeat it (BACK-2659).
    level = logging.DEBUG if json_answer_running() else logging.WARNING
    try:
        return parse_python(content, file_path), None
    except SyntaxError as e:
        logger.log(level, "AST parse failed (syntax error) for %s: %s", _SpelledPath(file_path), e)
        return None, f"{e.msg} (line {e.lineno})" if e.lineno else str(e.msg)
    except (ValueError, RecursionError, MemoryError) as e:
        # ast.parse: null bytes / over-long literals (ValueError, UnicodeEncodeError),
        # nesting deeper than the parser's stack (RecursionError), memory exhaustion.
        # Anything else is a bug in parse_python and escapes to RuleRegistry.check_file,
        # which records the rule as failed instead of clean.
        logger.log(level, "AST parse failed for %s: %s", _SpelledPath(file_path), e)
        return None, f"{type(e).__name__}: {e}"


def _cached_ast_parse(content: str, file_path: str) -> Optional[ast.AST]:
    """Parse Python content into an AST through the shared cache; None when Python rejects it."""
    return _cached_ast_outcome(content, file_path)[0]


def python_parse_failure(content: str, file_path: str) -> Optional[str]:
    """Why Python's parser rejected *content* as the rules read it (message and line), or None.

    Shares the rules' cache: after ``RuleRegistry.check_file`` on the same content and path it parses
    nothing (BACK-2659)."""
    return _cached_ast_outcome(content, file_path)[1]


def _build_kind_buckets(root: Any) -> Dict[str, Tuple[List[Any], List[int]]]:
    """Every node of a tree-sitter tree grouped by kind, in one pre-order pass.

    Maps kind -> (nodes, pre-order ordinals). Keyed by the root node (nodes compare and
    hash by identity of the underlying node; `tree_root` gives one root per tree), so every
    rule that got the same file's tree from `get_tree` shares one pass instead of each
    walking the whole tree to find its own few kinds (BACK-1880). Callers must not mutate
    the lists.
    """
    kind_of = zero_arg_getter(type(root), 'kind')
    buckets: Dict[str, Tuple[List[Any], List[int]]] = {}
    for ordinal, node in enumerate(iter_tree(root)):
        kind = kind_of(node)
        entry = buckets.get(kind)
        if entry is None:
            buckets[kind] = entry = ([], [])
        entry[0].append(node)
        entry[1].append(ordinal)
    return buckets


# Per thread: the buckets hold the tree's nodes, which must not cross threads (BACK-2115).
_kind_buckets = _ThreadLocalMemo(_build_kind_buckets, maxsize=4)


def kind_nodes(root: Any, *kinds: str) -> List[Any]:
    """The nodes of `root` whose kind is one of `kinds`, in document (pre-order) order.

    The same nodes, in the same order, as filtering `iter_tree(root)` by kind. Read-only:
    a single kind returns the shared bucket itself.
    """
    if root is None:
        return []
    buckets: Dict[str, Tuple[List[Any], List[int]]] = _kind_buckets(root)
    if len(kinds) == 1:
        entry = buckets.get(kinds[0])
        return entry[0] if entry is not None else []
    found = [buckets[k] for k in dict.fromkeys(kinds) if k in buckets]
    if len(found) <= 1:
        return found[0][0] if found else []
    merged = heapq.merge(*(zip(nodes_ordinals[1], nodes_ordinals[0]) for nodes_ordinals in found),
                         key=lambda pair: pair[0])
    return [node for _, node in merged]


class ASTParsingMixin:
    """Mixin for rules that need to parse Python AST.

    Provides safe AST parsing with consistent error handling.
    Rules can inherit from both BaseRule and this mixin.

    Example:
        class B001(BaseRule, ASTParsingMixin):
            def check(self, file_path, structure, content):
                tree = self._parse_python(content, file_path)
                if tree is None:
                    return []  # Syntax error, skip
                # ... use tree
    """

    def _parse_python(self, content: str, file_path: str = "<unknown>") -> Optional[ast.AST]:
        """Parse Python content into AST.

        Uses module-level LRU cache so multiple rules processing the same
        file share one parsed AST instead of each re-parsing independently.

        Args:
            content: Python source code
            file_path: Path for error messages (default: "<unknown>")

        Returns:
            AST tree if parsing succeeds, None on SyntaxError
        """
        return _cached_ast_parse(content, file_path)

    def _ast_walk(self, tree: ast.AST) -> list:
        """Return all AST nodes as a flat list, caching on the tree object.

        The first call for a given tree builds the list once; subsequent calls
        (from other rules processing the same file) return the cached list.
        Since all rules on one file receive the same cached tree object from
        _cached_ast_parse, this eliminates 5 of 6 redundant ast.walk traversals.

        Use instead of ``ast.walk(tree)`` in rule check() methods.
        """
        try:
            return list(tree._cached_walk)  # type: ignore[attr-defined]
        except AttributeError:
            nodes = list(ast.walk(tree))
            tree._cached_walk = nodes  # type: ignore[attr-defined]
            return nodes

    def _parse_python_or_skip(self, content: str, file_path: str = "<unknown>") -> tuple[Optional[ast.AST], list]:
        """Parse Python or return empty detections list.

        Convenience method for common pattern in check() methods.

        Args:
            content: Python source code
            file_path: Path for error messages

        Returns:
            Tuple of (tree, detections) where:
            - tree is AST or None
            - detections is empty list (for early return on parse failure)

        Example:
            def check(self, file_path, structure, content):
                tree, detections = self._parse_python_or_skip(content, file_path)
                if tree is None:
                    return detections
                # ... analyze tree
        """
        tree = self._parse_python(content, file_path)
        return tree, []


class TreeSitterParsingMixin:
    """Mixin for rules that need to parse non-Python content via tree-sitter.

    Companion to ASTParsingMixin (which is Python/`ast`-only). A rule using
    this mixin owns its own extension→language mapping (it already needs
    one to set ``file_patterns``), and passes the language explicitly —
    this mixin only owns the parse-and-cache mechanics, not language
    detection, matching how the rest of reveal's rule layer stays
    unopinionated about any one language.

    Example:
        class B006(BaseRule, ASTParsingMixin, TreeSitterParsingMixin):
            _CS_LANGUAGE = 'csharp'

            def check(self, file_path, structure, content):
                if file_path.endswith('.cs'):
                    root, detections = self._parse_treesitter_or_skip(
                        content, file_path, self._CS_LANGUAGE)
                    if root is None:
                        return detections
                    for node in self._ts_walk(root):
                        ...
    """

    def _parse_treesitter(self, content: str, file_path: str, language: str):
        """Parse content with tree-sitter, returning the root node or None.

        The tree comes from `get_tree`, whose per-thread recent-parse memo lets every rule on
        the same file share one parse, and `tree_root` gives that tree one root, so the kind
        index is built once. Returns None on any parse failure (unknown language, grammar
        not installed, etc.) rather than raising, so callers can use the same "skip" pattern
        as the Python AST mixin.
        """
        try:
            return tree_root(get_tree(language, content, filename=file_path))
        except Exception as e:  # boundary-ok: broad-except -- Parser.parse is a native binding whose error types are not enumerable from Python; the caller skips the file and the warning names it and the language
            logger.log(logging.DEBUG if json_answer_running() else logging.WARNING,
                       "tree-sitter parse failed for %s (%s): %s", file_path, language, e)
            return None

    def _parse_treesitter_or_skip(self, content: str, file_path: str, language: str) -> tuple:
        """Parse or return empty detections list, mirroring _parse_python_or_skip.

        Returns:
            Tuple of (root_node, detections) where root_node is None on
            parse failure and detections is an empty list (for early
            return on parse failure).
        """
        return self._parse_treesitter(content, file_path, language), []

    def _ts_nodes_of_kind(self, root, *kinds: str) -> list:
        """The nodes of `root` of the given kind(s), document order, from the shared
        per-tree kind index. Use instead of `_ts_walk` plus a kind test. Read-only."""
        return kind_nodes(root, *kinds)

    def _ts_walk(self, root) -> list:
        """Return every node in the tree rooted at `root`, pre-order.

        No node-object caching (unlike `_ast_walk`) — tree-sitter 1.x Node
        objects don't support arbitrary attribute assignment. Fine as long
        as only one rule per language consumes a given tree; revisit with a
        (content, file_path, language)-keyed cache if a second consumer
        shows up.
        """
        if root is None:
            return []
        from ..core import iter_tree
        return list(iter_tree(root))

    def _ts_node_text(self, node, content_bytes: bytes) -> str:
        """Return the source text spanned by a tree-sitter node."""
        start = _zero_arg(node, 'start_byte')
        end = _zero_arg(node, 'end_byte')
        return content_bytes[start:end].decode('utf-8', errors='replace')
