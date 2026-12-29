"""Git query filtering and comparison logic."""

import re
from typing import Any, Dict

from .commits import SHOWN_HASH
from ...utils import query_eval
from ...utils.query_eval import NEGATIONS, compare_values
from ...utils.query_parser import is_range
from ...utils.time_window import PERIOD, ZONED, clock_text, local_time, meets_period, period_order, resolve_today


_UTC_OFFSET = re.compile(r' [+-]\d{4}$')


def commit_clock(commit_date: str) -> str:
    """A commit's ``date`` without the UTC offset ``commit_time_text`` appends (BACK-2643): the local
    wall-clock time the bounds are compared with."""
    return _UTC_OFFSET.sub('', commit_date)


def _date_bound(text: str) -> str:
    """A bound as the commit dates are written: a zoned timestamp in local time (BACK-2309), any other time as
    ``clock_text`` writes it: the 'T' between day and time as the space (BACK-2300), since ' ' sorts before 'T' and
    `date>DTHH:MM:SS` lost the commits of day D, and the seconds a minute leaves out as ``:00`` (BACK-3252). Not
    cached: a zoned bound's answer depends on the process's local zone, and the conversion costs microseconds beside
    the commit walk. ``today`` is the local date in a where term as in ``--since`` (BACK-2758)."""
    text = resolve_today(text.strip())
    zoned = ZONED.fullmatch(text)
    if zoned:
        return local_time(zoned)
    return text if PERIOD.fullmatch(text) else clock_text(text)


def compare_commit_date(commit_date: str, operator: str, target: str) -> bool:
    """A commit's ``date`` against a where term. The date is formatted text (``2026-01-01 15:30:00 -0800``), so a bound,
    an equality or a range compares by period (``time_window.meets_period``), never as a number (BACK-1192). ``!=`` is
    not ``=``, and a regex or a wildcard reads the text."""
    if operator == '!=':
        return not compare_commit_date(commit_date, '..' if is_range(target) else '=', target)
    if operator in ('~=', '!~') or '*' in target:
        return compare_values(commit_date, operator, target)
    clock = commit_clock(commit_date)
    return meets_period(operator, target, lambda bound: period_order(clock, _date_bound(bound)))


def compare_commit_id(commit_id: str, operator: str, target: str) -> bool:
    """A commit's full id against a where term: ``=`` takes any prefix of it (ruling S5, BACK-3255), a wildcard or a range the
    whole id. ``~=`` searches the characters the answer shows."""
    if operator in NEGATIONS:
        return not compare_commit_id(commit_id, NEGATIONS[operator], target)
    if operator == '~=':
        return compare_values(commit_id[:SHOWN_HASH], operator, target)
    if operator in ('=', '==') and '*' not in target and not is_range(target):
        return commit_id.startswith(target.lower())
    return compare_values(commit_id, operator, target)


def matches_all_filters(commit_dict: Dict[str, Any], query_filters: list) -> bool:
    """Whether a commit record (``format_commit``) matches every filter, by the shared record loop; ``date`` and
    ``hash`` compare by rules of their own."""
    return query_eval.matches_all_filters(commit_dict, query_filters, comparers={'date': compare_commit_date, 'hash': compare_commit_id})
