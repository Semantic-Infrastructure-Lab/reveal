"""mysql:// lists are whole and their counts true (BACK-1382).

``/tables`` and ``/indexes`` cut their lists with a literal ``LIMIT 50`` and counted what was left: a server with 400
unused indexes answered ``unused_count: 50``, and the table alerts were judged on the 50 busiest tables only.
"""
from unittest.mock import MagicMock

import pytest

from reveal.adapters.mysql.adapter import MySQLAdapter
from reveal.adapters.mysql.renderer import MySQLRenderer

pytestmark = pytest.mark.component

STATUS = {'enabled': True, 'counters_reset_detected': False, 'likely_reset_time': None}
TIMING = {'server_start_time': '2026-01-01T00:00:00+00:00', 'snapshot_time': 'now'}


class _Server:
    """Answers a query with its rows, honouring a literal LIMIT as the server would."""

    def __init__(self, rows_of):
        self.rows_of, self.queries = rows_of, []

    def __call__(self, query):
        self.queries.append(query)
        words = query.split()
        rows = next(rows for needle, rows in self.rows_of if needle in query)
        return rows[:int(words[words.index('LIMIT') + 1])] if 'LIMIT' in words else rows


def _adapter(rows_of):
    adapter = MySQLAdapter('mysql://u:p@localhost/db')
    adapter.conn = MagicMock()
    adapter.conn.get_snapshot_context.return_value = dict(TIMING)
    adapter.conn.get_performance_schema_status.return_value = dict(STATUS)
    adapter._execute_query = _Server(rows_of)
    return adapter


def _table(n, reads=10):
    return {'table_name': f't{n}', 'reads': reads, 'writes': 5, 'read_time_ps': 0, 'write_time_ps': 0,
            'total_time_ps': 7_200_000_000_000_000 if n == 119 else 0}


def test_every_table_is_counted_and_judged(capsys):
    result = _adapter([('by_table', [_table(n) for n in range(120)])]).get_element('tables')
    assert result['table_count'] == len(result['tables']) == 120
    assert [a['table'] for a in result['alerts']] == ['t119']  # past the old cut
    MySQLRenderer._render_tables(result)
    out = capsys.readouterr().out
    assert 'MySQL Table I/O (120 tables)' in out
    assert '... and 70 more (--format json lists all)' in out
    assert 't49:' in out and 't50:' not in out


def test_every_unused_index_is_counted(capsys):
    unused = [{'object_schema': 'a', 'object_name': 'b', 'index_name': f'i{n}'} for n in range(400)]
    result = _adapter([('count_star = 0', unused), ('count_star > 0', [])]).get_element('indexes')
    assert result['unused_count'] == len(result['unused']) == 400
    MySQLRenderer._render_indexes(result)
    out = capsys.readouterr().out
    assert 'Unused Indexes: 400' in out and '... and 350 more' in out


def test_control_a_short_list_has_no_footer(capsys):
    MySQLRenderer._render_tables(_adapter([('by_table', [_table(0)])]).get_element('tables'))
    assert 'more' not in capsys.readouterr().out
