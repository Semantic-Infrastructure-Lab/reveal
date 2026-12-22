"""Which ``require(...)`` calls of a JavaScript file are Node's (BACK-3108)."""
import re
from pathlib import Path
from typing import Set

from .base import LanguageExtractor
from ...core import iter_tree, tree_root

_LOADER_TEST = re.compile(r'typeof\s*\(?\s*(?:exports|module|require|define)\b')


def foreign_require_lines(extractor: LanguageExtractor, file_path: Path) -> Set[int]:
    """Lines whose ``require(...)`` is not Node's, so says nothing about the disk (BACK-3108):
    ``require`` is a parameter of an enclosing function (an AMD or browserify bundle's own lookup),
    or the call sits under a ``typeof exports``-style test (a UMD wrapper's branch for another loader)."""
    analyzer = extractor._get_tree_analyzer(file_path)
    lines: Set[int] = set()
    if analyzer is None or not analyzer.tree:
        return lines
    for node in iter_tree(tree_root(analyzer.tree)):
        if node.type != 'call_expression':
            continue
        callee = node.child_by_field_name('function')
        if callee is None or analyzer._get_node_text(callee) != 'require':
            continue
        parent = node.parent
        while parent is not None:
            params = parent.child_by_field_name('parameters')
            test = parent.child_by_field_name('condition')
            if ((params is not None and re.search(r'\brequire\b', analyzer._get_node_text(params)))
                    or (test is not None and _LOADER_TEST.search(analyzer._get_node_text(test)))):
                lines.add(node.start_point.row + 1)
                break
            parent = parent.parent
    return lines
