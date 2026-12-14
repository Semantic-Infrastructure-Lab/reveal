"""The noun form of ``api.query`` returns the flag ledger's unused-input facts in ``meta.warnings`` and prints nothing on
the caller's stderr (BACK-2742; the path read's ruling, BACK-2325 STOP 2 (a)).

``api.query('surface', DIR, top=3)`` printed the CLI's ``Note: --top has no effect on 'reveal surface' -- this subcommand
does not use it.`` on stderr and returned a ``meta.warnings`` without it: the document was built after the dispatch had
closed, so the shared JSON writer never saw the ledger's facts and the ledger printed its text note instead. ``top`` is
surface's text-only cap (its JSON is uncapped; ``limit`` caps both), so the fact is true for a JSON answer.
"""
import json

import pytest

from conftest import _run_reveal_direct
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


@pytest.mark.parametrize('noun', [pytest.param('surface', marks=pytest.mark.until_cut),
                                  pytest.param('deps', marks=pytest.mark.until_cut)])
def test_the_api_returns_the_fact_and_prints_nothing(project, capsys, noun):
    document = api.query(noun, '.', top=3)
    assert capsys.readouterr().err == ''
    assert _unused(document) == FACT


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


@pytest.mark.until_cut
def test_control_the_cli_text_still_reads_top(project):
    capped, whole = _run_reveal_direct('surface', '.', '--top', '1'), _run_reveal_direct('surface', '.')
    assert capped.returncode == whole.returncode == 0
    assert 'has no effect' not in capped.stderr
    assert 'FIRST_DIR' in whole.stdout and 'SECOND_DIR' in whole.stdout
    assert ('FIRST_DIR' in capped.stdout) != ('SECOND_DIR' in capped.stdout)  # the text view shows one of the two


@pytest.mark.until_cut
@pytest.mark.xfail(strict=True, reason='BACK-2742, BACK-2908: the CLI JSON route reads ?top for its text renderer even in JSON mode '
                                       '(cli/routing/uri.py _render_structure_top_kwargs), so the CLI ledger counts '
                                       '--top as used although the JSON is uncapped; the API judges it unused')
def test_the_cli_json_carries_the_same_fact(project):
    run = _run_reveal_direct('surface', '.', '--top', '3', '--format', 'json')
    assert run.returncode == 0, run.stderr
    assert _unused(json.loads(run.stdout)) == FACT
