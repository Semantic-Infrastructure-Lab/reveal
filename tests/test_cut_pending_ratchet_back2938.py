"""The list of test files still to move to current spellings only shrinks (BACK-2938)."""

import re
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from conftest import (_CUT_REFUSED, _CUT_SHIPPED, CUT_PENDING, CUT_PENDING_FILE, pytest_runtest_makereport,
                      pytest_runtest_teardown)
from reveal.cli import invocation

# Lower this with every batch that takes files off the list. It goes up only when the check itself gets stricter.
CEILING = 0
# `until_cut` marks in the tests, decorators and `pytest.param(marks=...)` alike: change it with the batch that marks them, so each new one shows in the diff.
# The cut deletes the marked tests.
MARKS = 1666
_MARK = re.compile(r'pytest\.mark\.until_cut\b')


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


@pytest.mark.parametrize('refused, outcome', [(['param:surface.top'], 'failed'), ([], 'skipped')])
def test_an_xfail_mark_does_not_absorb_a_refusal(refused, outcome):
    report = SimpleNamespace(when='teardown', outcome='skipped', wasxfail='reason', longrepr=None)
    hook = pytest_runtest_makereport(SimpleNamespace(stash={_CUT_REFUSED: refused}), call=None)
    next(hook)
    with pytest.raises(StopIteration):
        hook.send(report)
    assert report.outcome == outcome
    assert hasattr(report, 'wasxfail') == (outcome == 'skipped')


def test_the_rows_are_restored_after_the_tests_own_undo():
    before = dict(invocation.RETIREMENTS)
    key = next(iter(before))
    hook = pytest_runtest_teardown(SimpleNamespace(stash={_CUT_SHIPPED: before}))
    next(hook)
    invocation.RETIREMENTS[key] = replace(before[key], stage='note')  # what a fixture finalizer puts back
    with pytest.raises(StopIteration):
        hook.send(None)
    assert invocation.RETIREMENTS[key] == before[key]


def test_the_shipped_stages_are_the_cuts():
    # Since the flip (BACK-2718) every row ships at the error stage, and the request note is refused too.
    assert invocation.REQUEST_STAGE == 'error'
    assert invocation.Retirement('old', 'new').stage == 'error'
