"""Filter evaluation: compare_values, apply_filter, apply_filters."""

import re
from datetime import date
from functools import lru_cache
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Set, Union

from .query_parser import REGEX_MAX_LEN as _REGEX_MAX_LEN, QueryFilter, is_range
from .time_window import compare_date

# The words a bool field is compared with; on any other field they are text (BACK-3250).
_BOOL_WORDS = {'true': True, 'yes': True, '1': True, 'false': False, 'no': False, '0': False}


def read_number(value: Any) -> Union[int, float, None]:
    """*value* as a number, or None. A whole number stays an int, which Python compares exactly with an int or a float
    of any size; read as a float, an integer above 2**53 equalled its neighbours (BACK-3507)."""
    if isinstance(value, (int, float)):
        return value
    for convert in (int, float):
        try:
            number: Union[int, float] = convert(value)
        except (TypeError, ValueError):
            continue
        return number
    return None


def _in_range(field_value: Any, target: str, case_sensitive: bool) -> bool:
    """``a..b``: between the two ends, both included, either one left open. A number is compared as a number and a date by
    period; text as a number when it and both ends read as one, else in text order. A bool has no order."""
    if isinstance(field_value, bool) or not is_range(target):
        return False
    low, high = (end.strip() for end in target.split('..', 1))
    by_period = None if isinstance(field_value, (int, float)) else compare_date(field_value, '..', target)
    if by_period is not None:
        return by_period
    number = read_number(field_value)
    ends = (read_number(low) if low else float('-inf'), read_number(high) if high else float('inf'))
    if number is not None and ends[0] is not None and ends[1] is not None:
        return ends[0] <= number <= ends[1]
    if isinstance(field_value, (int, float)):
        return False
    text = str(field_value)
    if not case_sensitive:
        text, low, high = text.lower(), low.lower(), high.lower()
    return low <= text and (not high or text <= high)


@lru_cache(maxsize=256)
def _wildcard_pattern(target: str, case_sensitive: bool) -> 're.Pattern[str]':
    runs = [re.escape(part) for part in re.split(r'\*+', target)]
    return re.compile('.*'.join(runs), re.DOTALL if case_sensitive else re.DOTALL | re.IGNORECASE)


def matches_wildcard(text: str, pattern: str, case_sensitive: bool) -> bool:
    """Whether the whole of *text* is *pattern*, in which ``*`` is any run of characters, line ends included, and every
    other character is itself (``?`` and ``[`` too). The one wildcard of ``--where`` (BACK-3253)."""
    return _wildcard_pattern(pattern, case_sensitive).fullmatch(text) is not None


def _field_text(field_value: Any) -> str:
    """The text a wildcard or a regex reads: a bool as ``true`` or ``false``, a YAML date as ISO text."""
    return str(field_value).lower() if isinstance(field_value, bool) else str(field_value)


def _matches_wildcard(field_value: Any, target: str, case_sensitive: bool) -> bool:
    return matches_wildcard(_field_text(field_value), target, case_sensitive)


def _matches_regex(field_value: Any, target: str, case_sensitive: bool) -> bool:
    """``~=``: a search. A pattern that is no regex, or too long, is refused where the term is parsed."""
    if len(target) > _REGEX_MAX_LEN:
        return False
    try:
        return bool(re.search(target, _field_text(field_value), 0 if case_sensitive else re.IGNORECASE))
    except re.error:
        return False


def _is_equal(field_value: Any, target: str, case_sensitive: bool) -> bool:
    """``=``: the typed text read by the kind of the field's value: a bool by the bool words, a number as a number, a
    date by the period the term names (``2026-02`` is any day of it), and text as text, so the text ``00123`` is not 123
    (BACK-3250)."""
    if '*' in target:
        return _matches_wildcard(field_value, target, case_sensitive)
    if is_range(target):
        return _in_range(field_value, target, case_sensitive)
    if isinstance(field_value, bool):
        return _BOOL_WORDS.get(target.lower()) is field_value
    if isinstance(field_value, (int, float)) and read_number(target) == field_value:
        return True
    field_str = str(field_value)
    return (field_str == target or not case_sensitive and field_str.lower() == target.lower()
            or isinstance(field_value, (str, date)) and bool(compare_date(field_value, '=', target)))


ORDERED_OPS: Dict[str, Callable[[Any, Any], bool]] = {
    '>': lambda a, b: a > b,
    '<': lambda a, b: a < b,
    '>=': lambda a, b: a >= b,
    '<=': lambda a, b: a <= b,
}


def _is_ordered(field_value: Any, operator: str, target: str) -> bool:
    """``>``, ``<``, ``>=``, ``<=``: two numbers (text that is one included), or a date against the period or time the bound
    names. Nothing else has an order; a bound that is neither is refused before (``filter_values``)."""
    if isinstance(field_value, bool):
        return False
    by_period = None if isinstance(field_value, (int, float)) else compare_date(field_value, operator, target)
    if by_period is not None:
        return by_period
    target_num = read_number(target)
    field_num = None if target_num is None else read_number(field_value)
    return field_num is not None and ORDERED_OPS[operator](field_num, target_num)


_COMPARISONS: Dict[str, Callable[[Any, str, bool], bool]] = {
    '=': _is_equal, '==': _is_equal, '..': _in_range, '*': _matches_wildcard, '~=': _matches_regex}
# An operator that is the negation of another, for every value, a missing one included (BACK-3251).
_NEGATIONS = {'!=': '=', '!~': '~='}


def compare_values(field_value: Any, operator: str, target_value: Any, *, case_sensitive: bool = False) -> bool:
    """Whether *field_value* meets ``operator target_value``: the one operator table of every noun's ``--where``.

    ``!=`` and ``!~`` are exactly not ``=`` and not ``~=``. A null, or a field the record does not have (None for both),
    equals only ``null``, so it differs from anything else. A list meets a term when any of its items does.

    Args:
        field_value: The value to compare (from data)
        operator: =, ==, !=, >, <, >=, <=, ~=, !~, .. or * (the two the parser reads out of ``=``)
        target_value: The text the user typed after the operator; the field's value decides how it is read
        case_sensitive: Whether the noun compares text with its case (ast; the others fold it)
    """
    if operator in _NEGATIONS:
        return not compare_values(field_value, _NEGATIONS[operator], target_value, case_sensitive=case_sensitive)
    if isinstance(field_value, list):
        return any(compare_values(item, operator, target_value, case_sensitive=case_sensitive) for item in field_value)
    target = str(target_value)
    if field_value is None:
        return operator in ('=', '==') and target.lower() == 'null'
    if operator in ORDERED_OPS:
        return _is_ordered(field_value, operator, target)
    comparison = _COMPARISONS.get(operator)
    return comparison is not None and comparison(field_value, target, case_sensitive)


def presence_matches(op: str, field_value: Any) -> Optional[bool]:
    """The answer for a presence filter: ``!field`` (absent or empty) or ``?field`` (present).

    None when ``op`` is not a presence operator, so the caller compares values instead. One
    definition for every adapter that resolves field values its own way (json dotted paths).
    """
    if op not in ('!', '?'):
        return None
    empty = field_value is None or field_value == ''
    return empty if op == '!' else not empty


ABSENT = object()  # what ``value_at`` answers for a record without the field, where null has to be told apart


def value_at(record: Any, path: str, default: Any = None) -> Any:
    """The value at a dotted *path* of nested mappings (``user.name``), or *default* where a part is missing."""
    for part in path.split('.'):
        if not isinstance(record, dict) or part not in record:
            return default
        record = record[part]
    return record


def _item_field(item: Mapping[str, Any], field: str) -> Any:
    return item.get(field)


def matches_all_filters(record: Any, filters: Iterable[QueryFilter],
                        field_value: Callable[[Any, str], Any] = _item_field,
                        compare: Callable[[Any, str, Any], bool] = compare_values,
                        comparers: Optional[Mapping[str, Callable[[Any, str, Any], bool]]] = None) -> bool:
    """Whether *record* meets every where term (AND): the one record loop of the nouns that filter with QueryFilter terms.

    Args:
        record: One row, front matter, commit or file record
        filters: The parsed terms
        field_value: Reads a field of the record the way the noun spells it (a dotted path, an alias); None for none
        compare: The noun's value comparison
        comparers: The fields that compare by a rule of their own, by name (a commit's ``date``)
    """
    for term in filters:
        value = field_value(record, term.field)
        matched = presence_matches(term.op, value)
        if matched is None:
            matched = (comparers or {}).get(term.field, compare)(value, term.op, term.value)
        if not matched:
            return False
    return True


def apply_filter(item: Dict[str, Any], filter: QueryFilter) -> bool:
    """Apply a single filter to an item."""
    return matches_all_filters(item, (filter,))


def apply_filters(item: Dict[str, Any], filters: List[QueryFilter]) -> bool:
    """Apply multiple filters to an item (AND logic)."""
    return matches_all_filters(item, filters)


def fields_to_find(filters: Iterable[QueryFilter]) -> Set[str]:
    """The fields ``find_unknown_filter_fields`` is asked about. A missing-field term (``!F``) is left out: for it, zero
    matches means the field was present everywhere."""
    return {term.field for term in filters if term.op != '!'}


def find_unknown_filter_fields(records: Iterable[Any], fields: Iterable[str],
                               has_field: Callable[[Any, str], bool]) -> List[str]:
    """The filter *fields* that none of the scanned *records* has, sorted: the typo-vs-genuine-zero question of every
    noun whose fields come from the data (BACK-1111 ast and markdown, BACK-1165 json, BACK-2299 metrics).

    Only meaningful to ask when a query filtered out every record: a field no record has is why nothing matched.

    Args:
        records: Everything this query scanned, before filtering
        fields: The fields the query filters on
        has_field: Whether one record has a field, read the way the noun's filters read it
    """
    remaining = set(fields)
    for record in records:
        if not remaining:
            break
        remaining = {field for field in remaining if not has_field(record, field)}
    return sorted(remaining)


def unknown_filter_field_warning(unknown: Iterable[str], population: str, topic: str) -> Optional[Dict[str, Any]]:
    """The one typo-vs-genuine-zero disclosure of the nouns whose fields come from the data (Markdown front matter,
    JSON rows, AST elements; BACK-2654 notes #14, #15): the filter fields no scanned *population* has, or None."""
    fields = sorted(set(unknown))
    if not fields:
        return None
    named = ', '.join(f"'{field}'" for field in fields)
    return {'type': 'unknown_filter_field',
            'message': (f"Filter field(s) {named} never appear on any scanned {population} — this may be a typo "
                        f"rather than a genuine zero-match. See: reveal help://{topic}")}
