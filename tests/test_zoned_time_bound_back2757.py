"""BACK-2757: a zoned --since/--until bound names an instant on Claude and Codex, as on git."""
from datetime import datetime, timezone

import pytest

from reveal.adapters.codex.handlers.sessions import _apply_date_range
from reveal.adapters.claude.history import _history_entry
from reveal.adapters.claude.handlers.post_process import _rows_in_date_window
from reveal.utils.time_window import window_end, window_start

# One instant, written in two zones.
AT_NOON_UTC = '2026-05-10T12:00:00Z'
SAME_AS_PLUS5 = '2026-05-10T17:00:00+05:00'


def _local(utc_text):
    moment = datetime.fromisoformat(utc_text).replace(tzinfo=timezone.utc)
    return moment.astimezone().strftime('%Y-%m-%dT%H:%M:%S')


@pytest.mark.parametrize('bound', [AT_NOON_UTC, SAME_AS_PLUS5, '2026-05-10 12:00:00+00:00'])
def test_codex_compares_instants_in_utc(bound):
    rows = [{'updated_at': '2026-05-10T11:00:00Z'}, {'updated_at': '2026-05-10T13:00:00Z'}]
    assert _apply_date_range(rows, bound, '') == [rows[1]]
    assert _apply_date_range(rows, '', bound) == [rows[0]]


@pytest.mark.parametrize('bound', [AT_NOON_UTC, SAME_AS_PLUS5])
def test_claude_compares_instants_in_local_time(bound):
    rows = [{'modified': _local('2026-05-10T11:00:00')}, {'modified': _local('2026-05-10T13:00:00')}]
    assert _rows_in_date_window(rows, {'since': bound, 'until': ''}) == [rows[1]]
    assert _rows_in_date_window(rows, {'since': '', 'until': bound}) == [rows[0]]


def test_space_separated_since_does_not_admit_the_whole_day():
    rows = [{'updated_at': '2026-05-10T11:00:00Z'}, {'updated_at': '2026-05-10T13:00:00Z'}]
    assert _apply_date_range(rows, '2026-05-10 12:00', '') == [rows[1]]


def test_history_since_a_time_keeps_later_prompts_of_that_day():
    stamp = datetime(2026, 5, 10, 13, 0).timestamp() * 1000
    assert _history_entry({'display': 'x', 'timestamp': stamp}, '2026-05-10T12:00', '', '') is not None


@pytest.mark.parametrize('bound', ['2026', '2026-05', '2026-05-10'])
def test_a_period_until_covers_the_whole_period(bound):
    assert '2026-05-10T13:59:59Z' <= window_end(bound, utc=True)
