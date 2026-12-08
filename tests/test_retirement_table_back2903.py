"""BACK-2903: the generated migration table never names a retired or removed spelling as a replacement.

The cut's CHANGELOG table comes from scripts/retirement_table.py. A request row (`calls://PATH?uncalled=true`)
rendered the key's own flag as its replacement (`reveal calls PATH --uncalled`), although that flag retires too
and errors at the cut; and a removed option (`overview --no-git`) was offered as the way to spell a request
that already exits 2. The row must carry where the reader ends up.
"""
from scripts.retirement_table import migration_rows
from reveal.cli.invocation import RETIREMENTS


def _request_rows():
    return {row['key']: row for row in migration_rows() if row['kind'] == 'request'}


def test_a_key_whose_own_spelling_retires_is_replaced_by_that_rows_destination():
    rows = _request_rows()
    checked = 0
    for key, row in rows.items():
        noun, _, name = key.partition(':')[2].partition('.')
        own = RETIREMENTS.get(f'param:{noun}.{name}')
        if not name or own is None:
            continue
        checked += 1
        assert own.replacement in row['replacement'], (key, row['replacement'])
    assert checked >= 9  # calls root/uncalled/modules/external/top, metrics hotspots/top, overview top, surface top


def test_the_task_examples_name_only_current_spellings():
    rows = _request_rows()
    for key, retired_flag in [('request:calls.uncalled', '--uncalled'), ('request:calls.modules', '--modules'),
                              ('request:calls.external', '--external'), ('request:calls.root', '--root'),
                              ('request:metrics.hotspots', '--hotspots'), ('request:metrics.top', '--top'),
                              ('request:overview.top', '--top'), ('request:surface.top', '--top')]:
        assert f' {retired_flag}' not in rows[key]['replacement'], rows[key]


def test_a_removed_option_is_listed_as_removed_not_as_a_flag():
    rows = _request_rows()
    for key, flag in [('request:overview.no_git', '--no-git'), ('request:overview.tests', '--tests')]:
        replacement = rows[key]['replacement']
        assert flag not in replacement and replacement.startswith('removed'), (key, replacement)
