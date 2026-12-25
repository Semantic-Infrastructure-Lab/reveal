"""What an import declaration names, without what is only spelling (BACK-3143).

A comment, a space around a dot or a line break inside a declaration is not part of the name, and read as text it was:
``import p.B // why`` asked for a module called ``p.B // why`` and the edge went missing.
"""

import re
from typing import Any, Callable, Optional

from ...core import node_children


def declaration_text(node: Any, text: Callable[[Any], str]) -> str:
    """The declaration on one line, its comments cut out and no space around a dot: ``import p.B as Q``.

    Comments are found in the tree and the rest is the source: a grammar may keep no node for a dot (Kotlin)."""
    source = text(node).encode('utf-8')
    kept, at, stack = b'', 0, [node]
    while stack:
        current = stack.pop()
        if 'comment' in current.type:
            start, end = (max(offset - node.start_byte, 0) for offset in (current.start_byte, current.end_byte))
            kept, at = kept + source[at:start] + b' ', end
        else:
            stack.extend(reversed(node_children(current)))
    words = (kept + source[at:]).decode('utf-8', errors='replace').replace('\\\n', ' ').replace('\\\r\n', ' ')
    return re.sub(r'(?<=\w|`) ?\. ?(?=[\w`*{])', '.', ' '.join(words.split()))


def jvm_declaration(node: Any, text: Callable[[Any], str]) -> str:
    """A Java, Kotlin or Scala import as its compiler reads it: backticks only quote a name, and Scala's ``_root_.``
    says where the path starts."""
    return re.sub(r'(?<![\w.])_root_\.', '', declaration_text(node, text).replace('`', ''))


def is_plain_string(node: Any) -> bool:
    """A string literal whose text is its value: quoted, or PHP's double-quoted form with nothing to expand."""
    return node.type == 'string' or (node.type == 'encapsed_string' and [
        child.type for child in node_children(node) if child.is_named] == ['string_content'])


def guarded_callee(arguments: Any, text: Callable[[Any], str]) -> Optional[str]:
    """The function Lua's ``pcall(require, 'x')`` calls for its caller, given the argument list."""
    first = next((child for child in node_children(arguments) if child.is_named), None) if arguments is not None else None
    return text(first) if first is not None and first.type == 'identifier' else None
