"""A filter value that can never match is an invalid request, not an empty answer (BACK-2531).

One check for the nouns with number fields (``ast``, ``metrics``): ``complexity>abc`` or ``name>a``
matches no row, which reads as "there are none".
"""

from typing import Any, Dict, List

_ORDERING_OPS = frozenset({'>', '<', '>=', '<='})
_TEXT_OPS = frozenset({'~=', '!~', '*', 'glob'})
_EQUALITY_OPS = frozenset({'=', '==', '!='})


def _is_number(value: Any) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return True
    try:
        float(value)
    except (TypeError, ValueError):
        return False
    return True


def _non_numbers(op: Any, value: Any) -> List[str]:
    """The parts of one condition's value that are not numbers."""
    if op == '..' or op in _EQUALITY_OPS and '..' in str(value):
        return [end for end in str(value).split('..') if end and not _is_number(end)]
    if op == 'in':
        return [str(part) for part in value or () if not _is_number(part)]
    return [] if _is_number(value) else [str(value)]


def check_filter_value(field: str, condition: Dict[str, Any], *, numeric: bool, help_topic: str) -> None:
    """Raise ValueError (the adapter reports it as exit 2) when *condition* on *field* can never
    match: a number field (*numeric*), or an ordering comparison of any field, given a non-number."""
    op = condition.get('op')
    if op in _EQUALITY_OPS and '*' in str(condition.get('value')):
        return  # a wildcard reads the number's text
    if op in _TEXT_OPS or not (numeric or op in _ORDERING_OPS):
        return
    bad = _non_numbers(op, condition.get('value'))
    if bad:
        what = f'{field} is a number' if numeric else f"'{op}' compares numbers"
        raise ValueError(
            f"filter on {field!r}: {what}, and {', '.join(repr(b) for b in bad)} is not, "
            f"so it would match nothing. See: reveal help://{help_topic}")
