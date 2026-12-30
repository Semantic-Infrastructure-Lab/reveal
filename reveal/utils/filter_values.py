"""A filter value that can never match is an invalid request, not an empty answer (BACK-2531).

One check for every noun with ``--where`` field filters: ``complexity>abc``, ``name>a`` or ``age>25&status=active`` matches no
row, which reads as "there are none" (ruling S2, BACK-3252, BACK-3354).
"""

from string import hexdigits
from typing import Any, Callable, Dict, Iterable, List, Tuple

from .query_eval import BOOL_WORDS, read_number
from .query_parser import QueryFilter, is_range
from .time_window import is_time_bound

_ORDERING_OPS = frozenset({'>', '<', '>=', '<='})
_EQUALITY_OPS = frozenset({'=', '==', '!='})
_TEXT_OPS = frozenset({'~=', '!~', '*', 'glob'})
_PRESENCE_OPS = frozenset({'?', '!'})  # a bare field and !field, which compare no value


def _is_number(value: Any) -> bool:
    return not isinstance(value, bool) and read_number(value) is not None


def _is_bool_word(value: Any) -> bool:
    return str(value).lower() in BOOL_WORDS


# What a noun declares a field to hold: a kind whose every value has that form ('number', 'date', a true/false field),
# 'text', 'commit id', or 'any' where only the data tells (json, front matter).
NUMBER, DATE, TEXT, COMMIT_ID, ANY = 'number', 'date', 'text', 'commit id', 'any'
# worded as the message names it, with the words it takes
BOOL = f"true/false field ({', '.join(BOOL_WORDS)})"
_TYPED = frozenset({NUMBER, DATE, BOOL})  # the kinds that refuse a value of another kind
_NOT_ONE = {ANY: 'neither', BOOL: 'none of these'}
MIN_COMMIT_PREFIX = 4  # git's own minimum for an abbreviated id
COMMIT_ID_LENGTH = 40  # a SHA-1 id: pygit2 opens no SHA-256 repository
# kind -> (whether a value can be compared, what an ordering takes)
_COMPARABLE: Dict[str, Tuple[Callable[[Any], bool], str]] = {
    NUMBER: (_is_number, 'numbers'), TEXT: (_is_number, 'numbers'), COMMIT_ID: (_is_number, 'numbers'), DATE: (is_time_bound, 'dates'),
    BOOL: (_is_bool_word, 'numbers'),
    ANY: (lambda value: _is_number(value) or is_time_bound(value), 'numbers and dates')}


def _values(op: Any, value: Any, kind: str) -> List[Any]:
    """The values of one condition that are compared: a range's two ends, each alternative, or the value. ``F=null`` and
    ``F!=null`` compare none on a number, date or true/false field: they ask which rows have the field (BACK-3514). A
    true/false field has no order, so a range is one value there, and no word of it."""
    if kind != BOOL and (op == '..' or op in _EQUALITY_OPS and is_range(str(value))):
        return [end.strip() for end in str(value).split('..', 1) if end.strip()]
    values = list(value or ()) if op == 'in' else [value]
    if kind in _TYPED and op not in _ORDERING_OPS:
        return [part for part in values if str(part).lower() != 'null']
    return values


def _takes_any_value(op: Any, value: Any) -> bool:
    return op in _TEXT_OPS | _PRESENCE_OPS or op in _EQUALITY_OPS and '*' in str(value)


def _check_commit_prefix(field: str, value: str, help_topic: str) -> None:
    if is_range(value) or value.lower() == 'null':
        return
    wrong = ('shorter' if len(value) < MIN_COMMIT_PREFIX else 'longer' if len(value) > COMMIT_ID_LENGTH
             else '' if set(value.lower()) <= set(hexdigits) else 'not hexadecimal')
    if wrong:
        raise ValueError(f"filter on {field!r}: {field} takes a commit id or the first {MIN_COMMIT_PREFIX} or more characters "
                         f"of one, and {value!r} is {wrong}. See: reveal help://{help_topic}")


def check_filter_value(field: str, op: Any, value: Any, *, kind: str, help_topic: str) -> None:
    """Raise ValueError (the adapter reports it as exit 2) when ``field op value`` can never match: a value of another
    kind on a number, date or true/false field, or an ordering of any field by what has no order. ``~=``, ``!~`` and a
    wildcard read the field's text, so they take any value, and a presence term has none. ``null`` is a value of every
    field."""
    if kind == BOOL and op in _ORDERING_OPS:
        kind = TEXT  # a bool has no order, as text has none
    typed = kind in _TYPED
    if _takes_any_value(op, value):
        return
    if kind == COMMIT_ID and op in _EQUALITY_OPS:
        _check_commit_prefix(field, str(value), help_topic)
    if not (typed or op in _ORDERING_OPS):
        return
    comparable, ordered = _COMPARABLE[kind]
    bad = [str(part) for part in _values(op, value, kind) if not comparable(part)]
    if not bad:
        return
    what = f'{field} is a {kind}' if typed else f"'{op}' compares {ordered}"
    also = '; repeat --where for a second condition' if any('&' in part for part in bad) else ''
    raise ValueError(f"filter on {field!r}: {what}, and {', '.join(map(repr, bad))} is {_NOT_ONE.get(kind, 'not')}, "
                     f"so it would match nothing{also}. See: reveal help://{help_topic}")


def check_filters(filters: Iterable[QueryFilter], *, kind_of: Callable[[str], str], help_topic: str) -> None:
    """``check_filter_value`` of each parsed term, *kind_of* naming what the noun declares a field to hold."""
    for term in filters:
        check_filter_value(term.field, term.op, term.value, kind=kind_of(term.field), help_topic=help_topic)
