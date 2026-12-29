"""Query parsing and formatting for AST adapter."""

import re
from typing import Any, Dict, Iterator, List, Optional, Tuple, get_type_hints
from ...reveal_types import ASTElement
from ...utils.filter_values import BOOL, NUMBER, TEXT, check_filter_value
from ...utils.query_parser import coerce_value, is_range, parse_where_filters


# A key given more than once (``type=function&type!=method``, ``lines>3&lines<8``) holds
# ``{'op': ALL_OP, 'value': [condition, ...]}``; every condition must match (BACK-2307).
ALL_OP = 'all'


# Filter keys whose element value is a count (``lines`` reads ``line_count``, ``callers`` counts
# ``called_by``); a comparison of one with a non-number can never match.
NUMERIC_FILTER_KEYS = frozenset({'lines', 'line_count', 'complexity', 'depth', 'callers', 'line'})
# Filter keys whose element value is a bool: the ones the element's type declares, and has_annotations, read from the signature.
BOOLEAN_FILTER_KEYS = frozenset({'has_annotations', *(key for key, held in get_type_hints(ASTElement).items() if held is bool)})
# The spelling the where field takes, where the engine's key differs (BACK-2943).
_FIELD_SPELLINGS = {'depth': 'nesting_depth'}
# Filter keys whose element value is a type as the source writes it, in which `` | `` is a union (ruling W1, BACK-3515).
TYPE_FILTER_KEYS = frozenset({'param_type', 'return_type'})


# The key of a condition with alternatives that holds the term as it was typed; the answer's echo leaves it out.
WHOLE_TERM = 'whole'


def validate_filter_values(query: Dict[str, Any]) -> None:
    """Reject a filter value that can never match (``utils.filter_values``, BACK-2531)."""
    for key, condition in condition_pairs(query):
        condition = positive_condition(key, condition)  # lines!=2|3 takes what lines=2|3 takes
        check_filter_value(_FIELD_SPELLINGS.get(key, key), condition['op'], condition['value'],
                           kind=_kind_of(key), help_topic='ast')


def _kind_of(key: str) -> str:
    return NUMBER if key in NUMERIC_FILTER_KEYS else BOOL if key in BOOLEAN_FILTER_KEYS else TEXT


def condition_pairs(query: Dict[str, Any]) -> Iterator[Tuple[str, Dict[str, Any]]]:
    """Each ``(key, condition)`` of *query*, one pair per condition of a repeated key."""
    for key, condition in query.items():
        if condition.get('op') == ALL_OP:
            for part in condition['value']:
                yield key, part
        else:
            yield key, condition


def echoed_query(query: Dict[str, Any]) -> Dict[str, Any]:
    """*query* with each value as the answer echoes it: a number or a bool on a field that holds one (``lines>50`` is
    50), the typed text on any other (``name=yes`` is ``yes``). The filter itself compares the typed text (BACK-3250)."""
    return {key: _echoed_condition(condition, key in NUMERIC_FILTER_KEYS | BOOLEAN_FILTER_KEYS)
            for key, condition in query.items()}


def _echoed_condition(condition: Dict[str, Any], read: bool) -> Dict[str, Any]:
    """*condition* as it is echoed, its value *read* as the number or bool its text spells or left as the text."""
    op, value = condition['op'], condition['value']
    if op == ALL_OP:
        return {'op': op, 'value': [_echoed_condition(part, read) for part in value]}
    if op in ('~=', '!~') or not isinstance(value, str) or not read:
        return {'op': op, 'value': value}
    # 0 and 1 are numbers here, not the bools coerce_value makes of them (BACK-2273)
    return {'op': op, 'value': int(value) if value in ('0', '1') else coerce_value(value)}


# A bracket or a separator. ``<`` opens only before what a type can start with (not in ``operator<`` or ``<<``), and the
# ``>`` of ``->`` and ``=>`` closes nothing.
_BRACKET_OR_SEPARATOR = re.compile(r"""[(\[{|,)\]}]|<(?=[\w\s'"&*(\[?:])|(?<![-=])>""")
_UNION_BAR = re.compile(r'(?<=\s)\|(?=\s)')


def _separators(value: str, is_type: bool) -> List[Tuple[int, str]]:
    """Where *value* has a ``|`` or ``,`` outside brackets: the ones in ``Dict[str, int]`` are part of the type, and where
    the value *is_type*, so is a bar with a space on each side (``str | None``; BACK-3515). A value whose brackets are not
    closed is no such type, and each of its other separators counts."""
    outside, every, depth = [], [], 0
    for found in _BRACKET_OR_SEPARATOR.finditer(value):
        mark = found.group()
        if is_type and _UNION_BAR.match(value, found.start()):
            continue
        if mark in '|,':
            every.append((found.start(), mark))
            if not depth:
                outside.append(every[-1])
        elif mark in '([{<':
            depth += 1
        elif depth:
            depth -= 1
    return every if depth else outside


def _split_alternatives(value: str, is_type: bool) -> List[str]:
    """The alternatives of ``class|function`` or ``main,init`` (at the bars where it has both), or *value* alone."""
    if '|' not in value and ',' not in value:  # a negated term is split for each element
        return [value]
    separators = _separators(value, is_type)
    separator = '|' if any(mark == '|' for _, mark in separators) else ','
    cuts = [at for at, mark in separators if mark == separator]
    return [value[start:end].strip() for start, end in zip([0, *(at + 1 for at in cuts)], [*cuts, len(value)])]


def field_condition(key: str, op: str, value: Any) -> Dict[str, Any]:
    """The filter condition of one parsed ``key op value``."""
    if op == '=' and isinstance(value, str) and value.startswith('='):
        # ``complexity==5``: the shared parser reads '=' and leaves '=5' as the value, which
        # matched nothing; '==' is equality, as it reads (BACK-2531).
        value = value[1:]
    alternatives = _split_alternatives(str(value), key in TYPE_FILTER_KEYS) if op in ('=', '*') else []
    if len(alternatives) > 1:
        # OR logic for any field: type=class|function, name=*run*|*process*. The whole term is one more alternative, since
        # a type may be written with a bar and no spaces: return_type=int|str (BACK-3515).
        return {'op': 'in' if op == '=' else 'glob', 'value': alternatives, WHOLE_TERM: value}
    if op == '*':
        return {'op': 'glob', 'value': value}
    if op == '=':
        # The unified parser leaves "lines=10..100" as op '=' with value '10..100'
        if isinstance(value, str) and is_range(value):
            return {'op': '..', 'value': value}
        # AST adapter historically used '==' for all equality checks
        return {'op': '==', 'value': value}
    # Standard operators (>, <, >=, <=, !=, ~=, ..)
    return {'op': op, 'value': value}


def positive_condition(key: str, condition: Dict[str, Any]) -> Dict[str, Any]:
    """The condition on *key* that ``!=`` or ``!~`` negates (``=`` with its alternatives, wildcard or range, or ``~=``); any other
    condition is returned as it is."""
    op, value = condition['op'], condition['value']
    if op == '!~':
        return {'op': '~=', 'value': value}
    return field_condition(key, '*' if '*' in str(value) else '=', value) if op == '!=' else condition


def parse_query(terms) -> Dict[str, Any]:
    """Parse where terms, one predicate each (BACK-2945), into filter conditions.

    Uses the unified query parser from utils.query and keys its conditions by field.
    A field given once maps to its condition; a field given more than once maps to an
    ``ALL_OP`` condition that holds each of them, so they AND instead of the last one
    replacing the rest (BACK-2307).

    Args:
        terms: Filter expressions (e.g., ["lines>50", "type=function"])

    Returns:
        Dict of filter conditions
    """
    by_key: Dict[str, List[Dict[str, Any]]] = {}
    for qf in parse_where_filters(terms):
        by_key.setdefault(qf.field, []).append(field_condition(qf.field, qf.op, qf.value))
    return {
        key: conditions[0] if len(conditions) == 1 else {'op': ALL_OP, 'value': conditions}
        for key, conditions in by_key.items()
    }


def format_query(query: Dict[str, Any], names: Optional[Dict[str, str]] = None) -> str:
    """Format query dict back to readable string.

    Args:
        query: Query dict with filter conditions
        names: Engine field -> the name to print it as (the canonical field of a retired word)

    Returns:
        Formatted query string
    """
    if not query:
        return "none"

    parts = []
    for engine_key, condition in condition_pairs(query):
        key = (names or {}).get(engine_key, engine_key)
        op = condition['op']
        val = condition['value']
        if op == 'in':
            # Format OR logic nicely: type=class|function
            parts.append(f"{key}=={'|'.join(val)}")
        elif op in ('?', '!'):  # a bare field, and !field
            parts.append(f"{'!' if op == '!' else ''}{key}")
        elif op.isalpha():
            # A word operator (glob) glued on printed 'nameglob*x*', which the
            # hint code then read as an unknown key 'nameglob' (BACK-1510).
            parts.append(f"{key}={val} ({op})")
        else:
            parts.append(f"{key}{op}{val}")
    return " AND ".join(parts)
