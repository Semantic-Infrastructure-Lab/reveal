"""Git query filtering and comparison logic."""

import re
from typing import Any, Optional, Union, Dict

from ...utils.query import compare_values
from ...utils.query_eval import presence_matches
from ...utils.time_window import PERIOD as _PERIOD, T_SEPARATED as _T_SEPARATED, ZONED as _ZONED, local_time, resolve_today


def _at_bound_precision(commit_date: str, bound: str) -> str:
    """The commit date at the bound's precision: its year, month or day when the bound is one
    (BACK-2277, months BACK-2300, years BACK-2309).

    A period bound names the whole period, so `date>P` is after the end of P, `date<P` before
    its start, `date>=P`/`date<=P` include all of it, and `date=P` is any time in it.
    Compared as the full 'YYYY-MM-DD HH:MM:SS' string, a commit in P sorts after 'P', so
    `date<=P` lost P, `date>P` kept it and `date=P` matched nothing. A timestamp bound
    compares the timestamp.
    """
    return commit_date[:len(bound)] if _PERIOD.fullmatch(bound) else commit_date


_UTC_OFFSET = re.compile(r' [+-]\d{4}$')


def commit_clock(commit_date: str) -> str:
    """A commit's ``date`` without the UTC offset ``commit_time_text`` appends (BACK-2643): the local
    wall-clock time the bounds are compared with."""
    return _UTC_OFFSET.sub('', commit_date)


def _date_bound(text: str) -> str:
    """A bound as the commit dates are written: a zoned timestamp in local time (BACK-2309), and
    a 'T' between day and time as the space (BACK-2300), since ' ' sorts before 'T' and
    `date>DTHH:MM:SS` lost the commits of day D. Not cached: a zoned bound's answer depends on
    the process's local zone, and the conversion costs microseconds beside the commit walk.
    ``today`` is the local date in a where term as in ``--since`` (BACK-2758)."""
    text = resolve_today(text.strip())
    zoned = _ZONED.fullmatch(text)
    if zoned:
        return local_time(zoned)
    return _T_SEPARATED.sub(r'\1 \2', text, count=1)


def _compare_date(commit_date: str, operator: str, target: str) -> Optional[bool]:
    """A date bound, equality or range compared at the bound's precision; None for any other
    operator (`~=`, `!~`)."""
    if operator == '..' and '..' in target:
        low, high = (_date_bound(part) for part in target.split('..', 1))
        return ((not low or _at_bound_precision(commit_date, low) >= low)
                and (not high or _at_bound_precision(commit_date, high) <= high))
    target = _date_bound(target)
    if operator in ('>', '<', '>=', '<='):
        return compare_values(_at_bound_precision(commit_date, target), operator, target,
                              options={'coerce_numeric': False})
    if operator in ('=', '!='):
        same = _at_bound_precision(commit_date, target) == target
        return same if operator == '=' else not same
    return None


def compare(
    field_value: Any, operator: str, target_value: Union[bool, int, float, str],
    field_name: Optional[str] = None,
) -> bool:
    """Compare field value against target using operator.

    Uses unified compare_values() from query.py to eliminate duplication.

    Args:
        field_value: Value from commit dict
        operator: Comparison operator (=, >, <, >=, <=, !=, ~=, ..)
        target_value: Target value to compare against
        field_name: Name of the field being compared (BACK-1192) -- see
            coerce_numeric note below.

    Returns:
        True if comparison passes, False otherwise
    """
    # BACK-1192: commit_dict['date'] is a FORMATTED STRING ('2026-01-01
    # 15:30:00', see _format_commit()), not the numeric 'timestamp' field.
    # coerce_numeric=True made every ordered comparison (>, <, >=, <=)
    # against 'date' silently return False for every commit: float(field_
    # value) raises on a date string, and _handle_numeric_operator's string
    # fallback only triggers when coerce_numeric is False -- so date>=/
    # date<=/?since=/?until= filters matched nothing, ever, regardless of
    # the actual dates (confirmed live: date>=2026-01-01 against a commit
    # dated 2026-08-26 returned no match). ISO-formatted date strings
    # ('YYYY-MM-DD[ HH:MM:SS]') sort correctly under plain lexical string
    # comparison, so disabling numeric coercion specifically for 'date'
    # restores correct behavior without touching the shared compare_values()
    # utility other adapters rely on for genuinely numeric fields.
    coerce_numeric = field_name != 'date'
    # A year bound parses as a number (`date>2026` is 2026): it is a period all the same.
    if field_name == 'date' and isinstance(field_value, str) and isinstance(target_value, (str, int)):
        day_aware = _compare_date(commit_clock(field_value), operator, str(target_value))
        if day_aware is not None:
            return day_aware
    return compare_values(
        field_value,
        operator,
        target_value,
        options={
            'allow_list_any': False,  # Git commits don't have list fields
            'case_sensitive': False,  # Author/email/message searches case-insensitive
            'coerce_numeric': coerce_numeric,
            'none_matches_not_equal': True
        }
    )


def matches_all_filters(commit_dict: Dict[str, Any], query_filters: list) -> bool:
    """Check if commit matches all query filters.

    Args:
        commit_dict: Formatted commit dict from _format_commit()
        query_filters: List of query filter objects

    Returns:
        True if matches all filters, False otherwise
    """
    if not query_filters:
        return True

    for qf in query_filters:
        # Get field value from commit dict
        field_value = commit_dict.get(qf.field)
        # A bare key (`?author`) is the presence filter, as on json:// and ast:// (BACK-2300).
        matched = presence_matches(qf.op, field_value)
        if matched is None:
            matched = compare(field_value, qf.op, qf.value, field_name=qf.field)
        if not matched:
            return False

    return True
