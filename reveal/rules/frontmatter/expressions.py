"""What a schema's ``check:`` expression may be made of (BACK-3159).

A schema file can come with the project it checks, and the guide promises that a check does no file, network or
command work. Python's ``eval`` with its builtins removed does not give that: any value leads to every class through
its attributes. So an expression is read first, and one that holds anything outside these lists is refused.
"""
import ast

MAX_LENGTH = 200

_NODES = (
    ast.Expression, ast.Constant, ast.Name, ast.Load, ast.Store, ast.List, ast.Tuple, ast.Set, ast.Dict,
    ast.BoolOp, ast.boolop, ast.UnaryOp, ast.unaryop, ast.BinOp, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod,
    ast.Compare, ast.cmpop, ast.IfExp, ast.Call, ast.keyword, ast.Attribute, ast.Subscript, ast.Slice,
    ast.GeneratorExp, ast.ListComp, ast.SetComp, ast.comprehension,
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
        if isinstance(node, ast.Name) and node.id.startswith('_'):
            return f'it uses the name {node.id}, which a check cannot'
    return ''
