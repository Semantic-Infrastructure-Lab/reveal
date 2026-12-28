"""What a schema's ``check:`` expression may be made of (BACK-3159).

A schema file can come with the project it checks, and the guide promises that a check does no file, network or
command work. Python's ``eval`` with its builtins removed does not give that: any value leads to every class through
its attributes. So an expression is read first, and one that holds anything outside these lists is refused.
"""
import ast
import re
from typing import Any, Dict, FrozenSet, List

MAX_LENGTH = 200

# What a check can name beside ``value``. The guide lists them.
FUNCTIONS: Dict[str, Any] = {
    'len': len, 're': re, 'str': str, 'int': int, 'bool': bool, 'list': list, 'dict': dict, 'isinstance': isinstance,
    'all': all, 'any': any,
}

_NODES = (
    ast.Expression, ast.Constant, ast.Name, ast.Load, ast.Store, ast.List, ast.Tuple, ast.Set, ast.Dict,
    ast.BoolOp, ast.boolop, ast.UnaryOp, ast.unaryop, ast.BinOp, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod,
    ast.Compare, ast.cmpop, ast.IfExp, ast.Call, ast.keyword, ast.Attribute, ast.Subscript, ast.Slice,
    ast.GeneratorExp, ast.ListComp, ast.SetComp, ast.DictComp, ast.comprehension,
)
_ATTRIBUTES = frozenset(
    # of a string
    'startswith endswith lower upper casefold title capitalize strip lstrip rstrip split rsplit splitlines partition join '
    'replace count find index isdigit isdecimal isnumeric isalpha isalnum isspace isupper islower istitle isidentifier '
    # of a mapping, a date, the re module and its match
    'get keys values items year month day weekday isoweekday isoformat '
    'match fullmatch search findall sub group groups IGNORECASE MULTILINE DOTALL VERBOSE ASCII'.split())


def expression_problem(check: object) -> str:
    """Why *check* is not run, or ''."""
    if not isinstance(check, str):
        return f'it is {type(check).__name__}, not an expression'
    if len(check) > MAX_LENGTH:
        return f'it is {len(check)} characters long (limit {MAX_LENGTH})'
    try:
        tree = ast.parse(check.strip(), mode='eval')
    except (SyntaxError, ValueError, RecursionError, MemoryError) as error:
        return f'it is not a Python expression ({getattr(error, "msg", None) or type(error).__name__})'
    for node in ast.walk(tree):
        if not isinstance(node, _NODES):
            return f'it uses {type(node).__name__}, which a check cannot'
        if isinstance(node, ast.Attribute) and node.attr not in _ATTRIBUTES:
            return f'it uses .{node.attr}, which a check cannot'
        if isinstance(node, (ast.Attribute, ast.Subscript)) and isinstance(node.ctx, ast.Store):
            return 'it assigns to part of a value, which a check cannot'
    unknown = _unknown_name(tree, frozenset(FUNCTIONS) | {'value'})
    return f"it uses the name {unknown}, which a check does not have (it has value, {', '.join(FUNCTIONS)})" if unknown else ''


def _unknown_name(node: ast.AST, known: FrozenSet[str]) -> str:
    """The first name in *node* that is neither *known* nor bound by a comprehension around it, or ''."""
    if isinstance(node, ast.Name):
        return '' if node.id in known else node.id
    if isinstance(node, (ast.GeneratorExp, ast.ListComp, ast.SetComp, ast.DictComp)):
        for part in node.generators:
            unknown = _unknown_name(part.iter, known)  # read before the part's own names exist
            if unknown:
                return unknown
            known |= {target.id for target in ast.walk(part.target) if isinstance(target, ast.Name)}
        parts: List[ast.AST] = [condition for part in node.generators for condition in part.ifs]
        parts += [node.key, node.value] if isinstance(node, ast.DictComp) else [node.elt]
    else:
        parts = list(ast.iter_child_nodes(node))
    return next((unknown for unknown in (_unknown_name(part, known) for part in parts) if unknown), '')
