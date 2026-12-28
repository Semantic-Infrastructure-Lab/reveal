"""Git query filtering and comparison logic."""

import re
from typing import Any, Dict, Optional

from ...utils import query_eval
from ...utils.query_eval import compare_values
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


def compare_commit_date(commit_date: str, operator: str, target: str) -> bool:
    """A commit's ``date`` against a where term. The date is formatted text (``2026-01-01 15:30:00 -0800``), so a bound,
    an equality or a range compares by period (``_compare_date``; read as numbers, every ordered comparison was False,
    BACK-1192), and a year bound the parser read as a number is a period all the same."""
    by_period = _compare_date(commit_clock(commit_date), operator, str(target))
    if by_period is not None:
        return by_period
    return compare_values(commit_date, operator, target, options={'coerce_numeric': False})


def matches_all_filters(commit_dict: Dict[str, Any], query_filters: list) -> bool:
    """Whether a commit record (``format_commit``) matches every filter, by the shared record loop; ``date`` compares by
    its own rule."""
    return query_eval.matches_all_filters(commit_dict, query_filters, comparers={'date': compare_commit_date})
