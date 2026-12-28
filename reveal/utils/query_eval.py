"""Filter evaluation: compare_values, apply_filter, apply_filters."""

import re
from datetime import date, datetime
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Set, Union

from .query_parser import REGEX_MAX_LEN as _REGEX_MAX_LEN, QueryFilter

# What a field reader answers for a field the record does not have, where the noun tells it from a null: ``F!=null``
# leaves a null out and still keeps a record without F, as every ``!=`` does (BACK-3251).
MISSING: Any = object()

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


def _handle_range_operator(field_value: Any, target_value: Any, opts: dict) -> bool:
    """Handle range operator (..) comparison."""
    if not isinstance(target_value, str) or '..' not in str(target_value):
        return False

    try:
        parts = str(target_value).split('..', 1)
        min_val, max_val = parts[0].strip(), parts[1].strip()

        min_num = read_number(min_val) if min_val else float('-inf')
        max_num = read_number(max_val) if max_val else float('inf')
        if min_num is not None and max_num is not None:
            field_num = read_number(field_value)
            if field_num is not None:
                return min_num <= field_num <= max_num

        return min_val <= str(field_value) <= max_val
    except (ValueError, TypeError, AttributeError):
        return False


def _handle_wildcard_operator(field_value: Any, target_value: Any, opts: dict) -> bool:
    """Handle wildcard operator (*) comparison."""
    pattern_str = str(target_value)
    pattern_str = re.escape(pattern_str).replace(r'\*', '.*')
    try:
        pattern = re.compile(pattern_str, re.IGNORECASE if not opts['case_sensitive'] else 0)
        return bool(pattern.search(str(field_value)))
    except re.error:
        return False


def _handle_regex_operator(field_value: Any, operator: str, target_value: Any, opts: dict) -> bool:
    """Handle regex operators (~=, !~)."""
    pattern_str = str(target_value)
    if len(pattern_str) > _REGEX_MAX_LEN:
        return False if operator == '~=' else True
    try:
        pattern = re.compile(pattern_str, 0 if opts['case_sensitive'] else re.IGNORECASE)
        matches = bool(pattern.search(str(field_value)))
        return matches if operator == '~=' else not matches
    except re.error:
        return False if operator == '~=' else True


def _handle_equality_operator(field_value: Any, operator: str, target_value: Any, opts: dict) -> bool:
    """Handle equality operators (=, !=): the typed text read by the kind of the field's value. A bool compares with the
    bool words; anything else is equal as text, or as a number when both read as one."""
    if operator == '=' and isinstance(target_value, str) and '..' in str(target_value):
        return _handle_range_operator(field_value, target_value, opts)

    field_str, target_str = str(field_value), str(target_value)
    if isinstance(field_value, bool) and target_str.lower() in _BOOL_WORDS:
        equal = field_value is _BOOL_WORDS[target_str.lower()]
    else:
        equal = (field_str == target_str or not opts['case_sensitive'] and field_str.lower() == target_str.lower()
                 or _same_number(field_value, target_value))
    return equal if operator == '=' else not equal


def _same_number(field_value: Any, target_value: Any) -> bool:
    target_num = read_number(target_value)
    field_num = None if target_num is None else read_number(field_value)
    return field_num is not None and field_num == target_num


ORDERED_OPS: Dict[str, Callable[[Any, Any], bool]] = {
    '>': lambda a, b: a > b,
    '<': lambda a, b: a < b,
    '>=': lambda a, b: a >= b,
    '<=': lambda a, b: a <= b,
}


def _apply_ordered_op(a, b, operator: str) -> bool:
    """Apply an ordered comparison operator to two comparable values."""
    fn = ORDERED_OPS.get(operator)
    return bool(fn(a, b)) if fn else False


def _handle_numeric_operator(field_value: Any, operator: str, target_value: Any, opts: dict) -> bool:
    """Handle numeric comparison operators (>, <, >=, <=)."""
    # YAML dates are datetime.date objects: ISO text orders correctly, so
    # a date field compares against an ISO date string.
    if isinstance(field_value, (date, datetime)):
        return _apply_ordered_op(str(field_value), str(target_value), operator)
    target_num = read_number(target_value)
    field_num = None if target_num is None else read_number(field_value)
    return field_num is not None and _apply_ordered_op(field_num, target_num, operator)


def _handle_none_comparison(field_value: Any, operator: str, target_value: Any, opts: Dict[str, bool]) -> bool:
    """Handle comparison when field_value is None or MISSING."""
    names_null = isinstance(target_value, str) and target_value.lower() == 'null'
    if operator in ('!=', '!~'):
        excluded = operator == '!=' and names_null and field_value is None
        return opts['none_matches_not_equal'] and not excluded
    return operator == '=' and names_null


def _dispatch_comparison(field_value: Any, operator: str, target_value: Any,
                         opts: Dict[str, bool]) -> bool:
    """Dispatch comparison to appropriate operator handler."""
    if operator == '..':
        return _handle_range_operator(field_value, target_value, opts)
    elif operator == '*':
        return _handle_wildcard_operator(field_value, target_value, opts)
    elif operator in ('~=', '!~'):
        return _handle_regex_operator(field_value, operator, target_value, opts)
    elif operator in ('=', '!='):
        return _handle_equality_operator(field_value, operator, target_value, opts)
    elif operator in ('>', '<', '>=', '<='):
        return _handle_numeric_operator(field_value, operator, target_value, opts)
    return False


def compare_values(
    field_value: Any,
    operator: str,
    target_value: Any,
    options: Optional[Dict[str, bool]] = None
) -> bool:
    """Universal comparison function for all adapters.

    Single source of truth for comparison logic across all adapters.

    Args:
        field_value: The value to compare (from data)
        operator: Comparison operator (=, !=, >, <, >=, <=, ~=, .., ==, !~)
        target_value: The text the user typed after the operator; the field's value decides how it is read
        options: Optional behavior flags:
            - allow_list_any: A list matches when any item does, and != or !~ when no item is equal or matches
              (default: True)
            - case_sensitive: Case-sensitive string comparison (default: False)
            - none_matches_not_equal: None matches != operator (default: True)
    """
    opts = {
        'allow_list_any': True,
        'case_sensitive': False,
        'none_matches_not_equal': True
    }
    if options:
        opts.update(options)

    if operator == '==':
        operator = '='

    if field_value is None or field_value is MISSING:
        return _handle_none_comparison(field_value, operator, target_value, opts)

    if opts['allow_list_any'] and isinstance(field_value, list):
        over_items = all if operator in ('!=', '!~') else any
        return over_items(compare_values(item, operator, target_value, options) for item in field_value)

    return _dispatch_comparison(field_value, operator, target_value, opts)


def presence_matches(op: str, field_value: Any) -> Optional[bool]:
    """The answer for a presence filter: ``!field`` (absent or empty) or ``?field`` (present).

    None when ``op`` is not a presence operator, so the caller compares values instead. One
    definition for every adapter that resolves field values its own way (json dotted paths).
    """
    if op not in ('!', '?'):
        return None
    empty = field_value is None or field_value is MISSING or field_value == ''
    return empty if op == '!' else not empty


def _item_field(item: Mapping[str, Any], field: str) -> Any:
    return item.get(field, MISSING)


def matches_all_filters(record: Any, filters: Iterable[QueryFilter],
                        field_value: Callable[[Any, str], Any] = _item_field,
                        compare: Callable[[Any, str, Any], bool] = compare_values,
                        comparers: Optional[Mapping[str, Callable[[Any, str, Any], bool]]] = None) -> bool:
    """Whether *record* meets every where term (AND): the one record loop of the nouns that filter with QueryFilter terms.

    Args:
        record: One row, front matter, commit or file record
        filters: The parsed terms
        field_value: Reads a field of the record the way the noun spells it (a dotted path, an alias); MISSING for none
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
