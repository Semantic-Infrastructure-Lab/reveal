"""The noun form of ``api.query`` returns the flag ledger's unused-input facts in ``meta.warnings`` and prints nothing on
the caller's stderr (BACK-2742; the path read's ruling, BACK-2325 STOP 2 (a)).

``api.query('surface', DIR, top=3)`` printed the CLI's ``Note: --top has no effect on 'reveal surface' -- this subcommand
does not use it.`` on stderr and returned a ``meta.warnings`` without it: the document was built after the dispatch had
closed, so the shared JSON writer never saw the ledger's facts and the ledger printed its text note instead. ``top`` is
surface's text-only cap (its JSON is uncapped; ``limit`` caps both), so the fact is true for a JSON answer.
"""

import pytest

from reveal import api

SOURCE = 'import os\n\n\ndef main():\n    print(os.environ.get("FIRST_DIR"))\n    print(os.environ.get("SECOND_DIR"))\n'
FACT = [{'type': 'unused_flag', 'code': 'unused_flag', 'fields': ['--top'],
         'message': 'Input --top has no effect for this operation.'}]


@pytest.fixture
def project(tmp_path, monkeypatch):
    (tmp_path / 'm.py').write_text(SOURCE, encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _unused(document):
    return [w for w in document['meta']['warnings'] if w.get('code') == 'unused_flag']


def test_the_api_returns_a_current_controls_fact_and_prints_nothing(project, capsys):
    """One named file is never skipped by the walk policy, so ``respect_gitignore`` has nothing to do."""
    document = api.query('ast', 'm.py', respect_gitignore='off')
    assert capsys.readouterr().err == ''
    assert _unused(document) == [{**FACT[0], 'fields': ['--respect-gitignore'],
                                  'message': 'Input --respect-gitignore has no effect for this operation.'}]


def test_control_a_read_control_draws_no_fact(project, capsys):
    document = api.query('surface', '.', limit=1)
    assert capsys.readouterr().err == ''
    assert _unused(document) == []
    assert len(document['surfaces']['env']) == 1  # limit is read: it capped two variables to one
