"""B004: @property without return statement detector.

Detects @property methods that don't have a return statement.
Properties that don't return anything will return None, which is almost always a bug.

BACK-1011: deliberately stays Python-only, unlike its sibling B001/B003/B006.
The bug this rule catches — a getter silently falling off the end and
returning nothing — is specific to Python's dynamic typing, where a missing
`return` is a runtime surprise (implicit `None`) rather than a build failure.
C#, Kotlin, and Swift all statically type-check every path through a
non-void property getter: a `get` accessor / computed-property body that
doesn't return a value of the declared type on every path is a compile
error (C# CS0161, Kotlin's "a 'return' expression required", Swift's
"missing return in a function expected to return ..."). There is no
non-Python analog to port — same "doesn't generalize" shape of finding as
B002 (BACK-1011 note #1), for a different underlying reason (B002's
@staticmethod+self mistake has no cross-language concept match at all;
B004's bug is real in concept but compile-time-impossible elsewhere).
"""

import ast
import re
from typing import List, Dict, Any, Optional

from ..base import BaseRule, Detection, RulePrefix, Severity, RuleScope
from ..base_mixins import ASTParsingMixin
from ...utils.pyparse import statement_index

class B004(BaseRule, ASTParsingMixin):
    """Detect @property methods without return statement."""

    code = "B004"
    scope = RuleScope.FILE
    message = "@property has no return statement"
    category = RulePrefix.B
    severity = Severity.HIGH
    file_patterns = ['.py']
    version = "1.0.0"

    @staticmethod
    def _decorator_name(node: ast.expr) -> str:
        """``property`` for ``@property``, ``x.getter`` for ``@x.getter``, ``abstractmethod`` for ``@abc.abstractmethod``."""
        if isinstance(node, ast.Call):
            node = node.func
        if isinstance(node, ast.Attribute):
            return node.attr
        return node.id if isinstance(node, ast.Name) else ''

    @staticmethod
    def _gives_a_value(func: ast.AST) -> bool:
        """Whether the getter's own code (not a function nested in it) returns a value, yields or raises."""
        stack = list(ast.iter_child_nodes(func))
        while stack:
            node = stack.pop()
            if isinstance(node, (ast.Raise, ast.Yield, ast.YieldFrom)):
                return True
            if isinstance(node, ast.Return) and node.value is not None:
                return True
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
                stack.extend(ast.iter_child_nodes(node))
        return False

    @staticmethod
    def _is_stub(func: ast.FunctionDef) -> bool:
        """A body of ``...``, or a docstring alone under an annotation that allows None."""
        body = [n for n in func.body if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)
                                             and isinstance(n.value.value, str))]
        if not body:
            allowed = ast.unparse(func.returns) if func.returns is not None else ''
            return bool(re.search(r'\bNone\b|\bOptional\b', allowed))
        return all(isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant) and n.value.value is ... for n in body)

    def check(self,
             file_path: str,
             structure: Optional[Dict[str, Any]],
             content: str) -> List[Detection]:
        """Report each property getter that never gives a value: it answers None, which is almost
        always unintended. A getter that raises, an abstract one and a stub are left alone."""
        tree, detections = self._parse_python_or_skip(content, file_path)
        if tree is None:
            return detections
        for node in statement_index(tree)[0]:
            if not isinstance(node, ast.FunctionDef):
                continue
            decorators = {self._decorator_name(d) for d in node.decorator_list}
            if not decorators & {'property', 'cached_property', 'getter'} or 'abstractmethod' in decorators:
                continue
            if self._gives_a_value(node) or self._is_stub(node):
                continue
            detections.append(self.create_detection(
                file_path=file_path,
                line=min(d.lineno for d in node.decorator_list),
                message=f"@property '{node.name}' has no return (will return None)",
                suggestion="Add return statement or convert to a method",
                context=f"@property\ndef {node.name}(self): ..."
            ))
        return detections
