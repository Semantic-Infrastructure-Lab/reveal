"""The list of test files still to move to current spellings only shrinks (BACK-2938)."""

from conftest import CUT_PENDING, CUT_PENDING_FILE
from reveal.cli import invocation

# Lower this with every batch that takes files off the list. It never goes up.
CEILING = 649


def test_the_pending_list_only_shrinks():
    listed = CUT_PENDING_FILE.read_text(encoding='utf-8').split()
    assert listed == sorted(CUT_PENDING), 'one path per line, sorted, no duplicates'
    assert len(listed) == CEILING, f'{len(listed)} files listed: lower CEILING with the list, never raise it'
    root = CUT_PENDING_FILE.parent.parent
    assert [path for path in listed if not (root / path).is_file()] == []


def test_an_unlisted_file_runs_at_the_error_stage():
    assert invocation.REQUEST_STAGE == 'error'
    assert {row.stage for row in invocation.RETIREMENTS.values()} == {'error'}
