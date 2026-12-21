"""Does a C#, Kotlin, PHP, Swift or C++ handler hand the caught exception on? (B006, BACK-1698)

The policy is ``_exception_flow``'s: a callee's role (``callee_role``) and whether the exception's content flows into
the call decide, never a list of project names. This module supplies what differs between the grammars, one
``Grammar`` row each, and reads them with one walker, so a sixth language is a row and not a sixth copy.

A handler forwards the exception when a statement, a returned value or (Kotlin) a block's last expression is a call
that receives it: ``ExceptionUtils.LogException(e);``, ``return wrap(e)``, ``Result.failure(e)``. So does returning it:
``return $e;``, ``return new Failure(ex);``. Storing it (``errors.Add(ex)``), debug-logging it and computing a scalar
from it stay silent, as in the other languages.
"""

import re
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, FrozenSet, Iterable, List, Optional, Tuple

from ...core import node_children
from ._exception_flow import callee_role, forwards_operands

Text = Callable[[Any], str]

# Nodes whose children are the value, in any of the five grammars (a type or a token never carries).
_CONTAINERS = frozenset({
    'parenthesized_expression', 'await_expression', 'co_await_expression', 'try_expression', 'argument',
    'argument_list', 'arguments', 'tuple_expression', 'cast_expression', 'as_expression', 'checked_expression',
    'error_suppression_expression', 'initializer_list', 'initializer_expression', 'array_creation_expression',
    'array_element_initializer', 'implicit_array_creation_expression', 'anonymous_object_creation_expression',
    'array_literal', 'dictionary_literal', 'collection_literal', 'collection_expression',
    # interpolated strings
    'interpolated_string_expression', 'interpolation', 'string_literal', 'interpolated_expression',
    'line_string_literal', 'multi_line_string_literal', 'interpolated_identifier', 'encapsed_string',
})
_MEMBERS = frozenset({
    'member_access_expression', 'conditional_access_expression', 'navigation_expression', 'field_expression',
    'nullsafe_member_access_expression', 'subscript_expression', 'element_access_expression', 'indexing_expression',
    'postfix_expression', 'postfix_unary_expression',
})
# Binary nodes, and the operators whose result still says what failed (not a comparison).
_BINARY = frozenset({'binary_expression', 'additive_expression', 'elvis_expression', 'nil_coalescing_expression'})
_CARRYING_OPERATORS = frozenset({'+', '.', '??', '?:', '<<'})
_TERNARY = frozenset({'conditional_expression', 'ternary_expression'})
# Code that runs later or elsewhere: a call in it is not the handler's.
_DEFERRED = frozenset({
    'lambda_expression', 'anonymous_method_expression', 'local_function_statement', 'lambda_literal',
    'anonymous_function', 'anonymous_function_creation_expression', 'arrow_function', 'function_declaration',
    'function_definition', 'method_declaration', 'class_declaration', 'object_literal', 'class_body', 'class_specifier',
})


@dataclass(frozen=True)
class Grammar:
    """What one grammar calls the parts of a call and of a handler."""
    lang: str
    identifier: str                       # the kind of a variable read
    calls: FrozenSet[str]
    body: str                             # the handler's child that holds its statements
    statements: FrozenSet[str]            # kinds whose direct child is a statement's expression
    returns: FrozenSet[str]               # of those, the ones that hand the value to the caller
    creations: FrozenSet[str] = field(default_factory=frozenset)  # ``new X(e)``; a call elsewhere


GRAMMARS: Dict[str, Grammar] = {row.lang: row for row in (
    Grammar('csharp', 'identifier', frozenset({'invocation_expression'}), 'block',
            frozenset({'expression_statement', 'return_statement'}), frozenset({'return_statement'}),
            frozenset({'object_creation_expression', 'implicit_object_creation_expression'})),
    Grammar('kotlin', 'simple_identifier', frozenset({'call_expression'}), 'statements',
            frozenset({'statements', 'jump_expression', 'control_structure_body'}),
            frozenset({'statements', 'jump_expression', 'control_structure_body'})),
    Grammar('swift', 'simple_identifier', frozenset({'call_expression'}), 'statements',
            frozenset({'statements', 'control_transfer_statement'}), frozenset({'control_transfer_statement'})),
    Grammar('php', 'variable_name', frozenset({
        'function_call_expression', 'member_call_expression', 'nullsafe_member_call_expression',
        'scoped_call_expression'}), 'compound_statement',
            frozenset({'expression_statement', 'return_statement'}), frozenset({'return_statement'}),
            frozenset({'object_creation_expression'})),
    Grammar('cpp', 'identifier', frozenset({'call_expression'}), 'compound_statement',
            frozenset({'expression_statement', 'return_statement', 'co_return_statement'}),
            frozenset({'return_statement', 'co_return_statement'}), frozenset({'new_expression'})),
)}


# --- the caught exception's name ---------------------------------------------------------------

def _first(node, *kinds: str):
    return next((c for c in node_children(node) if c.type in kinds), None) if node is not None else None


def _walk(node) -> Iterable[Any]:
    stack = [node]
    while stack:
        current = stack.pop()
        yield current
        stack.extend(reversed(node_children(current)))


def _csharp_caught(clause):
    """``catch (Exception e)``: the identifier after the type, which can be an identifier too."""
    named = [c for c in node_children(_first(clause, 'catch_declaration') or clause) if c.type not in ('(', ')')]
    return named[1] if len(named) > 1 and named[1].type == 'identifier' else None


def _cpp_caught(clause):
    """``catch (const std::exception& e)``: the declarator's identifier; ``catch (...)`` names nothing."""
    declaration = _first(_first(clause, 'parameter_list'), 'parameter_declaration')
    declarator = _first(declaration, 'reference_declarator', 'pointer_declarator', 'identifier')
    return next((n for n in _walk(declarator) if n.type == 'identifier'), None) if declarator is not None else None


def _swift_caught(clause):
    pattern = _first(clause, 'pattern')
    return next((n for n in _walk(pattern) if n.type == 'simple_identifier'), None) if pattern is not None else None


def caught_name(lang: str, clause, text: Text) -> Optional[str]:
    """The variable *clause* binds; Swift's untyped ``catch { }`` binds ``error``."""
    if lang == 'csharp':
        node = _csharp_caught(clause)
    elif lang == 'cpp':
        node = _cpp_caught(clause)
    elif lang == 'swift':
        node = _swift_caught(clause)
        return text(node) if node is not None else 'error'
    else:  # Kotlin's `simple_identifier`, PHP's `variable_name`: a direct child of the clause
        node = _first(clause, GRAMMARS[lang].identifier)
    return text(node) if node is not None else None


# --- one call ----------------------------------------------------------------------------------

def _value_of(argument):
    """An argument's value: after a label or name (``x: e``, ``x = e``, ``'k' => e``) and before a comma."""
    values = [c for c in node_children(argument) if c.type not in (',', '(', ')', '...', '&')]
    return values[-1] if values else argument


def _operands(call) -> List[Any]:
    holder = _first(call, 'argument_list', 'arguments', 'call_suffix')
    if holder is not None and holder.type == 'call_suffix':
        holder = _first(holder, 'value_arguments')
    return [_value_of(c) if c.type in ('argument', 'value_argument') else c
            for c in (node_children(holder) if holder is not None else ()) if c.type not in ('(', ')', ',')]


def _callee(call, grammar: Grammar):
    """The call's callee parts: its leading children up to the arguments, with a member access opened."""
    lead = []
    for child in node_children(call):
        if child.type in ('argument_list', 'arguments', 'call_suffix'):
            break
        lead.append(child)
    if len(lead) == 1 and lead[0].type in _MEMBERS:
        lead = list(node_children(lead[0]))
    return [c for c in lead if c.type not in ('new', 'type_argument_list', 'template_argument_list')]


_LAST_NAME = re.compile(r'(\w+)\W*$')


def _call_parts(call, grammar: Grammar, text: Text) -> Tuple[Optional[str], Optional[str]]:
    """(name, receiver) as ``callee_role`` takes them: receiver None for a bare call, '' for a compound one."""
    parts = _callee(call, grammar)
    if not parts:
        return None, None
    spelled = text(parts[-1])
    match = _LAST_NAME.search(re.sub(r'<[^<>]*>$', '', spelled))
    name = match.group(1) if match else None
    if len(parts) > 1:
        receiver = text(parts[0])
        return name, receiver.lstrip('$') if re.fullmatch(r'\$?\w+', receiver) else ''
    scope = re.split(r'::|\\', spelled)[:-1]  # C++ ``spdlog::debug``, PHP ``\\App\\report``
    return name, scope[-1] if scope else None


# C# spells every method in PascalCase and prefixes its levels (``LogDebug``); XCTest prefixes its assertions.
_SILENT_NAMES = {'csharp': frozenset({'logDebug', 'logTrace', 'logInformation'}),
                 'cpp': frozenset({'log_debug', 'log_trace', 'log_info'})}


def _role(call, grammar: Grammar, text: Text) -> str:
    name, receiver = _call_parts(call, grammar, text)
    if name and grammar.lang == 'csharp':
        name = name[0].lower() + name[1:]
    if name and grammar.lang == 'swift' and name.startswith('XCTAssert'):
        return 'assertion'
    if name in _SILENT_NAMES.get(grammar.lang, ()):
        return 'silent'
    return callee_role(name, receiver, grammar.lang)


# --- flow --------------------------------------------------------------------------------------

def _mentions(node, caught: str, grammar: Grammar, text: Text) -> bool:
    stack = [node]
    while stack:
        current = stack.pop()
        if current.type in _DEFERRED:
            continue
        if current.type == grammar.identifier and text(current) == caught:
            return True
        stack.extend(node_children(current))
    return False


def carries(node, caught: str, grammar: Grammar, text: Text) -> bool:
    """True if the value of ``node`` can carry what the caught exception says."""
    kind = node.type
    if kind == grammar.identifier or kind == 'interpolated_identifier':
        return text(node).lstrip('$') == caught.lstrip('$')
    if kind in grammar.calls or kind in grammar.creations:
        return _call_carries(node, caught, grammar, text)
    return any(carries(c, caught, grammar, text) for c in _carrying_children(node, kind))


def _call_carries(node, caught: str, grammar: Grammar, text: Text) -> bool:
    if _role(node, grammar, text) == 'silent':
        return False
    parts = _callee(node, grammar)
    receiver = parts[:1] if len(parts) > 1 else []  # ``e.what()``
    return any(carries(part, caught, grammar, text) for part in [*_operands(node), *receiver])


def _carrying_children(node, kind: str) -> List[Any]:
    """The children whose value is part of the value of ``node``: a member's receiver, a conditional's two
    branches, both sides of an operator that keeps its operands, everything in a container."""
    children = list(node_children(node))
    if kind in _MEMBERS:
        return children[:1]
    if kind in _TERNARY:
        return children[2:]
    if kind in _BINARY:
        return children if any(c.type in _CARRYING_OPERATORS for c in children) else []
    return children if kind in _CONTAINERS else []


def _statement_values(body, grammar: Grammar) -> Iterable[Tuple[Any, bool]]:
    """(expression, whether its value goes to the caller) of each statement the handler itself runs."""
    stack = [body]
    while stack:
        node = stack.pop()
        if node.type in _DEFERRED:
            continue
        children = node_children(node)
        if node.type in grammar.statements:
            for child in children:
                while child.type in ('await_expression', 'try_expression', 'parenthesized_expression',
                                     'co_await_expression', 'error_suppression_expression'):
                    inner = [c for c in node_children(child) if c.is_named and 'operator' not in c.type]
                    if not inner:
                        break
                    child = inner[-1]
                yield child, node.type in grammar.returns
        stack.extend(children)


def _hands_back(value, caught: str, grammar: Grammar, text: Text) -> bool:
    """``return e``, ``return [null, $e]``, ``return new Failure(ex)``: the exception itself, bare, listed or
    wrapped in an object, not a text made from it (``return e.Message``)."""
    kind = value.type
    if kind == grammar.identifier:
        return text(value) == caught
    if kind in grammar.creations:
        return carries(value, caught, grammar, text)
    return kind in _CONTAINERS and 'string' not in kind and any(
        _hands_back(c, caught, grammar, text) for c in node_children(value))


def forwards_caught(lang: str, clause, text: Text) -> bool:
    """True if the handler *clause* hands its caught exception to a call or to its caller."""
    grammar = GRAMMARS[lang]
    caught = caught_name(lang, clause, text)
    body = _first(clause, grammar.body)
    if not caught or body is None:
        return False
    for value, returned in _statement_values(body, grammar):
        if value.type in grammar.calls and forwards_operands(
                _role(value, grammar, text), _operands(value),
                lambda op: carries(op, caught, grammar, text),
                lambda op: _mentions(op, caught, grammar, text)):
            return True
        if returned and _hands_back(value, caught, grammar, text):
            return True
    return False
