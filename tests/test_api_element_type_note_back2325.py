"""``api.element(PATH, NAME, element_type=KIND)`` is a supported legacy spelling until 1.0 (D5; ruling S2 of BACK-2325).

No element spelling of the CLI names a kind and a name together (``function:foo`` is a miss; ``TYPE:N`` takes a number),
so the keyword keeps its earlier lookup unchanged and says its replacement through its RETIREMENTS row
``python:element.element_type``: in the returned document's ``meta.warnings``, and for a None in the invocation log a
host keeps. Nothing is printed on stderr. At the cut the row raises ``RequestValidationError`` with its text (BACK-2803).
"""
import re

import pytest

from reveal import api
from reveal.cli import invocation
from reveal.cli.invocation import RETIREMENTS, RetiredSpellingError, Retirement
from reveal.errors import RequestValidationError

KEY = 'python:element.element_type'
OK_PY = 'def foo():\n    return 1\n\n\nclass K:\n    def m(self):\n        return 2\n'


@pytest.fixture
def fx(tmp_path, monkeypatch):
    (tmp_path / 'ok.py').write_text(OK_PY, encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _notes(document):
    return [w for w in document['meta']['warnings'] if w.get('code') == 'retired_spelling']


@pytest.mark.expects_refusal
def test_at_the_cut_the_row_raises(fx, monkeypatch):
    monkeypatch.setitem(invocation.RETIREMENTS, KEY, Retirement(RETIREMENTS[KEY].old, RETIREMENTS[KEY].replacement,
                                                                stage='error'))
    with pytest.raises(RequestValidationError, match=f'^{re.escape(RETIREMENTS[KEY].text)}$') as caught:
        api.element('ok.py', 'foo', element_type='function')
    assert isinstance(caught.value.__cause__, RetiredSpellingError)


def test_control_the_element_read_carries_no_note(fx):
    assert _notes(api.element('ok.py', 'foo')) == []
