"""BACK-2624: contracts' vocabulary under D20.

--implementations on|off is the switch (--no-implementations its legacy flag); --implementations-limit N is the
nested cap (--impls its legacy flag). The old words answer as before, each with its note, and two spellings of one
control that disagree exit 2. The nested cap is never the result limit: JSON keeps every implementer.
"""
import json
import textwrap

import pytest
from conftest import _run_reveal_direct as run

from reveal import api
from reveal.errors import RequestValidationError


@pytest.fixture
def project(tmp_path):
    body = ['from abc import ABC, abstractmethod', '', '', 'class Base(ABC):', '    @abstractmethod',
            '    def go(self): ...', '']
    for n in range(8):
        body += ['', f'class Impl{n}(Base):', '    def go(self): return 1', '']
    (tmp_path / 'mod.py').write_text('\n'.join(body), encoding='utf-8')
    return tmp_path


def _cli(*argv):
    response = run(*argv, '--format', 'json')
    return response.returncode, (json.loads(response.stdout) if response.stdout.strip() else None), response.stderr


def _noted(answer, key):
    return [w for w in answer['meta']['warnings'] if w.get('field') == key]


def _impls(answer):
    return answer['abstract_classes'][0]['implementations']


def test_implementations_off_removes_the_edges_and_on_keeps_them(project):
    assert len(_impls(api.query('contracts', str(project)))) == 8
    assert _impls(api.query('contracts', str(project), implementations=False)) == []
    code, off, _ = _cli('contracts', str(project), '--implementations', 'off')
    assert code == 0 and _impls(off) == [] and off['meta']['warnings'] == []
    code, on, _ = _cli('contracts', str(project), '--implementations', 'on')
    assert code == 0 and len(_impls(on)) == 8


def test_implementations_limit_caps_the_text_only(project):
    code, new, _ = _cli('contracts', str(project), '--implementations-limit', '2')
    assert code == 0 and new['implementations_limit'] == 2 and len(_impls(new)) == 8  # JSON keeps every implementer
    assert _noted(new, 'param:contracts.impls') == []
    text = run('contracts', str(project), '--implementations-limit', '2').stdout
    assert 'and 6 more' in text and '--implementations-limit 0 lists all' in text


def test_the_noun_form_takes_the_canonical_words_without_a_note(project):
    answer = api.query('contracts', str(project), implementations=False, implementations_limit=1)
    assert _impls(answer) == [] and answer['implementations_limit'] == 1
    assert answer['meta']['warnings'] == []
    with pytest.raises(RequestValidationError, match='implementations.limit'):
        api.query('contracts', str(project), implementations_limit=-1)


def test_the_answer_names_the_cap_as_the_option_does(project):
    """No key of the answer holds a spelling a contracts option retired (BACK-3501): the cap was ``implementations_limit``."""
    from reveal.adapters.contracts import ContractsAdapter
    retired = {old.name for spec in ContractsAdapter.PARAM_SPECS for old in spec.legacy}
    assert 'impls' in retired
    for limit in (0, 2):
        code, answer, _ = _cli('contracts', str(project), '--implementations-limit', str(limit))
        assert code == 0 and answer['implementations_limit'] == limit
        assert [key for key in answer if key in retired or key.split('_')[0] in retired] == []
