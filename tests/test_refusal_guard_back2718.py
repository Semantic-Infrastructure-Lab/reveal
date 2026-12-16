"""The 1.0 cut (BACK-2718): every retired spelling ships at the error stage, and a test refused one fails unless it means
to be (tests/conftest.py ``_refusal_guard``)."""

from types import SimpleNamespace

import pytest

from conftest import _REFUSED, pytest_runtest_makereport
from reveal.cli import invocation


def test_every_row_and_the_request_note_ship_at_the_error_stage():
    assert invocation.REQUEST_STAGE == 'error'
    assert {row.stage for row in invocation.RETIREMENTS.values()} == {'error'}
    assert invocation.Retirement('old', 'new').stage == 'error'  # a row with no stage is refused too


def test_a_note_stage_row_says_it_works_until_the_next_major_version():
    assert invocation.Retirement('old', 'new', 'note').text == 'old is deprecated and works until 2.0; use new.'
    assert invocation.Retirement('old', 'new').text == 'old is deprecated; use new.'


@pytest.mark.parametrize('refused, outcome', [(['param:surface.top'], 'failed'), ([], 'skipped')])
def test_an_xfail_mark_does_not_absorb_a_refusal(refused, outcome):
    report = SimpleNamespace(when='teardown', outcome='skipped', wasxfail='reason', longrepr=None)
    hook = pytest_runtest_makereport(SimpleNamespace(stash={_REFUSED: refused}), call=None)
    next(hook)
    with pytest.raises(StopIteration):
        hook.send(report)
    assert report.outcome == outcome
    assert hasattr(report, 'wasxfail') == (outcome == 'skipped')


@pytest.mark.expects_refusal
def test_a_test_that_means_to_be_refused_is_not_failed_for_it():
    with pytest.raises(invocation.RetiredSpellingError):
        invocation.retirement_note('scheme:stats')
