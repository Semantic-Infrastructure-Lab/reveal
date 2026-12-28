"""The one time-window codec (COMMAND_MODEL "Time window", Scott 2026-11-22, BACK-2728).

``--since``/``--until`` take one grammar on every noun that reads them: ``today``, a period (``YYYY``, ``YYYY-MM``,
``YYYY-MM-DD``) or a time (``YYYY-MM-DD[T ]HH:MM[:SS[.f]]``, an optional ``Z`` or ``+HH:MM``/``-HH:MM``), on the
calendar. Each noun declares its bound with ``time_window_param``, so a malformed one is an invalid request (exit 2
naming the control and the forms) before analysis, on every transport. The codec returns the text unchanged: each noun
keeps its own comparison (Claude and Codex compare text through ``window_start``/``window_end``, Git at the bound's precision,
Metrics from the bound's start, ``bound_start``), and ``resolve_today`` gives ``today`` one meaning, the local date.
The rule lives on the declaration, never in the binder keyed on the word: Pack's ``since`` is a git ref.

The grammar is the one ``where`` terms on a date are written in (BACK-2277, BACK-2300, BACK-2309), and the period rule they
are compared by is here too: ``meets_period``, for git's commit dates and, through ``compare_date``, for dates in data.
"""
import re
from datetime import date, datetime, timezone
from functools import lru_cache
from typing import Any, Callable, Dict, Optional, Tuple, overload

from .query_parser import CliBinding, ParamSpec, ParamValueError, one_value

# A bound written as a year, a month or a day, no time: `date>2026`, `date>2026-02`,
# `date>2026-02-01`.
PERIOD = re.compile(r'\d{4}(-\d{2}(-\d{2})?)?')
# A timestamp written with 'T' between the day and the time: `2026-02-01T12:00:00`.
T_SEPARATED = re.compile(r'(\d{4}-\d{2}-\d{2})T(\d)')
# A timestamp with a zone: `2026-02-01T12:00:00Z`, `2026-02-01 12:00+02:00`, `...12:00:00-1200`.
ZONED = re.compile(r'(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?) ?(Z|[+-]\d{2}:?\d{2})',
                   re.IGNORECASE)
# Any time of a day, zoned or not, its fields captured for the calendar check.
_TIME = re.compile(r'(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?(?: ?(?:Z|[+-](\d{2}):?(\d{2})))?',
                   re.IGNORECASE)
TODAY = 'today'
FORMS = ('today, a period (YYYY, YYYY-MM or YYYY-MM-DD) or a time (YYYY-MM-DD[T ]HH:MM[:SS[.f]], optional Z, +HH:MM '
         'or -HH:MM)')


def _is_day(year: int, month: int, day: int) -> bool:
    try:
        date(year, month, day)
    except ValueError:  # month 13, February 30, year 0
        return False
    return True


def is_time_bound(value: Any) -> bool:
    """Whether *value* is written in the grammar and names a real day and time (``2026-02-30`` does not)."""
    if not isinstance(value, str) or not value.isascii():  # \d matches every script's digits
        return False
    if value == TODAY:
        return True
    if PERIOD.fullmatch(value):
        year, month, day = (int(part) for part in (value.split('-') + ['1', '1'])[:3])
        return _is_day(year, month, day)
    time = _TIME.fullmatch(value)
    if time is None:
        return False
    year, month, day, hour, minute, second, zone_hours, zone_minutes = (int(part or 0) for part in time.groups())
    return _is_day(year, month, day) and hour < 24 and minute < 60 and second < 60 and zone_hours < 24 \
        and zone_minutes < 60


def time_bound(name: str) -> Callable[[Any], str]:
    """The converter of the time bound *name*: the text unchanged, or an invalid request naming *name* and the forms. A
    typed list of equal bounds is that bound, two different ones are an invalid request naming both (a setting)."""
    def convert(value: Any) -> str:
        text = one_value(value) if isinstance(value, (list, tuple)) else value
        if not is_time_bound(text):
            raise ParamValueError(f'{name} must be {FORMS}, got {text!r}')
        return str(text)  # a str: is_time_bound accepts nothing else
    return convert


@overload
def resolve_today(value: str) -> str: ...
@overload
def resolve_today(value: None) -> None: ...
def resolve_today(value: Optional[str]) -> Optional[str]:
    """``today`` as the local date (``YYYY-MM-DD``), the one meaning on every noun; any other bound unchanged."""
    return date.today().isoformat() if value == TODAY else value


def bound_start(value: str) -> str:
    """The first instant of a valid bound, as text ``datetime.fromisoformat`` reads: a period's first day, today's
    date, a time as written (a lowercase zone ``z`` upper-cased). Metrics' churn walk starts there."""
    value = resolve_today(value)
    if PERIOD.fullmatch(value):
        return value + '-01' * ((10 - len(value)) // 3)
    return value[:-1] + 'Z' if value.endswith('z') else value


def period_order(moment: str, bound: str) -> int:
    """Where *moment* (``YYYY-MM-DD HH:MM:SS``) lies against *bound*: -1 before it, 0 in it, 1 after it, compared at the
    bound's precision (BACK-2277, months BACK-2300, years BACK-2309).

    A period bound names the whole period, so `date>P` is after the end of P, `date<P` before its start, `date>=P` and
    `date<=P` include all of it, and `date=P` is any time in it. Compared as the full text, a moment in P sorts after 'P',
    so `date<=P` lost P, `date>P` kept it and `date=P` matched nothing. A time bound compares the time.
    """
    at = moment[:len(bound)] if PERIOD.fullmatch(bound) else moment
    return (at > bound) - (at < bound)


_MEETS: Dict[str, Callable[[int], bool]] = {
    '=': lambda order: order == 0, '>': lambda order: order > 0, '<': lambda order: order < 0,
    '>=': lambda order: order >= 0, '<=': lambda order: order <= 0}


def meets_period(operator: str, target: str, order: Callable[[str], int]) -> bool:
    """Whether a moment meets ``operator target``, *order* placing it against one bound (``period_order``). A range
    ``a..b`` includes both periods, and an open end does not limit it."""
    if operator == '..':
        low, high = (end.strip() for end in target.split('..', 1))
        return (not low or order(low) >= 0) and (not high or order(high) <= 0)
    return _MEETS[operator](order(target))


def local_time(zoned: 're.Match[str]', *, utc: bool = False) -> str:
    """A zoned timestamp as the local wall-clock time (or UTC) the compared dates are written in.

    ``format_commit`` writes ``date`` as the local time of the machine running reveal (with its
    UTC offset since BACK-2643, which ``commit_clock`` drops before comparing). So `date>2026-02-01T12:00:00Z` compared the digits
    '12:00:00' with local times (BACK-2309); converted, it names the same instant. One hour a
    year is ambiguous: in the hour a DST change repeats, two instants print the same local
    time, in the commit dates and in the converted bound alike.
    """
    day, clock, zone = zoned.groups()
    if '.' in clock:
        whole, fraction = clock.split('.', 1)
        # Normalize to exactly six digits (datetime's microsecond precision).
        clock = f'{whole}.{fraction[:6]:0<6}'
    try:
        moment = datetime.fromisoformat(f'{day}T{clock}{_offset(zone)}').astimezone(timezone.utc if utc else None)
    except ValueError as error:  # not a calendar time: month 13, hour 25
        raise ValueError(f"date bound {zoned.group(0)!r} is not a time: {error}") from error
    except (OverflowError, OSError) as error:  # before 1970 on Windows, past year 9999
        raise ValueError(f"date bound {zoned.group(0)!r} is outside the times this platform "
                         f"converts to local time") from error
    fraction = f'.{moment.microsecond:06d}' if moment.microsecond else ''
    return moment.strftime('%Y-%m-%d %H:%M:%S') + fraction


def _offset(zone: str) -> str:
    return '+00:00' if zone.upper() == 'Z' else f'{zone[:3]}:{zone[-2:]}'


def _clock_text(text: str) -> str:
    """A date or a time as written, its zone dropped, in the one form that orders as text: ``YYYY-MM-DD HH:MM:SS[.f]``. A
    day is its start, and so are a year and a month."""
    zoned = ZONED.fullmatch(text)
    day, clock = zoned.group(1, 2) if zoned else (bound_start(text)[:10], text[11:] or '00:00')
    whole, _, fraction = clock.partition('.')
    fraction = fraction.rstrip('0')
    return f"{day} {whole}{':00' if len(whole) == 5 else ''}{'.' + fraction if fraction else ''}"


def _data_order(text: str, bound: str) -> int:
    """``period_order`` of a date found in data: two times with a zone compare as instants, any other pair by the clock
    as it is written, the zone of either one left out."""
    bound = resolve_today(bound)
    zoned = ZONED.fullmatch(text), ZONED.fullmatch(bound)
    if zoned[0] and zoned[1]:
        at, limit = (datetime.fromisoformat(f'{day}T{clock}{_offset(zone)}') for day, clock, zone in
                     (zoned[0].groups(), zoned[1].groups()))
        return (at > limit) - (at < limit)
    return period_order(_clock_text(text), bound if PERIOD.fullmatch(bound) else _clock_text(bound))


@lru_cache(maxsize=256)
def _are_bounds(operator: str, target: str) -> bool:
    ends = [end.strip() for end in target.split('..', 1)] if operator == '..' else [target]
    return any(ends) and all(is_time_bound(end) for end in ends if end)


def compare_date(value: Any, operator: str, target: str) -> Optional[bool]:
    """Whether a date in data (a YAML date, or text that is wholly a date or a time) meets ``operator target`` by the
    period rule git's commit dates have (``meets_period``), or None when either one is no date (BACK-3252).

    ``=P`` asks for a date inside P, so a value that names a longer period (the month ``2026-02``) is not equal to one of
    its days, though it orders as its start.
    """
    if not _are_bounds(operator, target):
        return None
    text = str(value)
    if text == TODAY or not is_time_bound(text):
        return None
    if operator == '=' and PERIOD.fullmatch(text) and len(text) < len(resolve_today(target)):
        return False
    return meets_period(operator, target, lambda bound: _data_order(text, bound))


def window_start(bound: str, *, utc: bool) -> str:
    """*bound* as text that orders against timestamps written ``YYYY-MM-DDTHH:MM:SS`` in local time (or UTC): ``today``
    resolved, the day and time joined by 'T', a zoned time converted to the instant it names (BACK-2757). A period or
    an unzoned time keeps its digits."""
    text = resolve_today(bound)
    zoned = ZONED.fullmatch(text)
    if zoned:
        text = local_time(zoned, utc=utc)
    return text.replace(' ', 'T', 1)


def window_end(bound: str, *, utc: bool) -> str:
    """The upper limit of *bound* for the same comparison: every timestamp inside the written period or second."""
    return window_start(bound, utc=utc) + '~'  # '~' sorts after every character a timestamp continues with


def time_window_param(name: str, description: str, *, answers: Tuple[str, ...] = (), requires: Tuple[str, ...] = (),
                      examples: Tuple[str, ...] = (), role: Optional[str] = None,
                      metavar: Optional[str] = None) -> ParamSpec:
    """The one declaration of a noun's time bound (``since``/``until``): a scalar setting with its flag, read with the
    shared codec. *description* says what the bound limits; the forms are appended."""
    return ParamSpec(name, 'string', f'{description}. Takes {FORMS}', None, time_bound(name), examples, role=role,
                     cli=CliBinding((f'--{name}',), metavar=metavar), answers=answers, requires=requires)
