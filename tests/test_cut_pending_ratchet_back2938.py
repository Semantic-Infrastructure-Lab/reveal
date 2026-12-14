"""The list of test files still to move to current spellings only shrinks (BACK-2938)."""

import re
from pathlib import Path

import pytest

from conftest import CUT_PENDING, CUT_PENDING_FILE
from reveal.cli import invocation

# Lower this with every batch that takes files off the list. It goes up only when the check itself gets stricter.
CEILING = 433
# `until_cut` decorators in the tests: change it with the batch that marks them, so each new one shows in the diff.
# The cut deletes the marked tests.
MARKS = 361
_MARK = re.compile(r'^\s*@pytest\.mark\.until_cut\b', re.MULTILINE)


def test_the_pending_list_only_shrinks():
    listed = CUT_PENDING_FILE.read_text(encoding='utf-8').split()
    assert listed == sorted(CUT_PENDING), 'one path per line, sorted, no duplicates'
    assert len(listed) == CEILING, f'{len(listed)} files listed: lower CEILING with the list, never raise it'
    root = CUT_PENDING_FILE.parent.parent
    assert [path for path in listed if not (root / path).is_file()] == []


def test_an_unlisted_file_runs_at_the_error_stage():
    assert invocation.REQUEST_STAGE == 'error'
    assert {row.stage for row in invocation.RETIREMENTS.values()} == {'error'}


def test_the_until_cut_marks_are_counted():
    sources = [path.read_text(encoding='utf-8') for path in Path(__file__).parent.rglob('test_*.py')]
    assert sum(len(_MARK.findall(source)) for source in sources) == MARKS
    whole_file = re.compile(r'^pytestmark\b.*until_cut', re.MULTILINE)
    assert not any(whole_file.search(source) for source in sources), 'mark tests, not a whole file'


@pytest.mark.until_cut
def test_a_marked_test_keeps_the_shipped_stages():
    assert invocation.REQUEST_STAGE == 'note'
