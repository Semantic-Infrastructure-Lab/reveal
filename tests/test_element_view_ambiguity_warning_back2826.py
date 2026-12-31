"""An element view's JSON names an ambiguous element in ``meta.warnings`` and prints no note on stderr (BACK-2826).

``reveal amb.py run --view boundary --format json`` printed BACK-1400's ``Note: 'run' matches 2 definitions; showing run
(line 1). To pick one: ...`` on stderr and an empty ``meta.warnings``, and ``api.element('amb.py', 'run',
view='boundary')`` printed it on the caller's stderr: the view's JSON did not say which of two definitions it analyzed.
The JSON now carries one ``ambiguous_element`` warning with every candidate's address; text keeps its stderr note.
"""
import json

import pytest

from conftest import _run_reveal_direct
from reveal import api

pytestmark = pytest.mark.component

AMB = 'def run():\n    return 1\n\n\ndef run():\n    return 2\n\n\ndef solo():\n    return 3\n'
VIEWS = ['boundary', 'effects', 'flow', 'exits']


@pytest.fixture
def amb(tmp_path, monkeypatch):
    (tmp_path / 'amb.py').write_text(AMB, encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _ambiguous(document):
    return [w for w in document['meta']['warnings'] if w.get('code') == 'ambiguous_element']


def _assert_names_both(document):
    [warning] = _ambiguous(document)
    assert warning['type'] == 'navigation_warning'
    assert warning['message'].startswith("'run' matches 2 definitions; showing run (line 1)")
    assert [(c['address'], c['selected']) for c in warning['candidates']] == [(':1-2', True), (':5-6', False)]
    assert (document['meta']['line_start'], document['meta']['line_end']) == (1, 2)  # the one it names as shown


@pytest.mark.parametrize('view', VIEWS)
def test_the_json_carries_the_fact_and_stderr_says_nothing(amb, view):
    run = _run_reveal_direct('amb.py', 'run', '--view', view, '--format', 'json')
    assert run.returncode == 0, run.stderr
    assert 'matches 2 definitions' not in run.stderr
    _assert_names_both(json.loads(run.stdout))


def test_the_api_returns_the_fact_and_prints_nothing(amb, capsys):
    document = api.element('amb.py', 'run', view='boundary')
    assert capsys.readouterr().err == ''
    _assert_names_both(document)
    assert document == json.loads(_run_reveal_direct('amb.py', 'run', '--view', 'boundary', '--format', 'json').stdout)


@pytest.mark.parametrize('view', VIEWS)
def test_control_text_keeps_its_note(amb, view):
    run = _run_reveal_direct('amb.py', 'run', '--view', view)
    assert run.returncode == 0, run.stderr
    assert "Note: 'run' matches 2 definitions; showing run (line 1). To pick one:" in run.stderr
    assert 'amb.py :5-6   # run, line 5' in run.stderr


def test_control_a_single_definition_draws_no_fact(amb, capsys):
    document = api.element('amb.py', 'solo', view='boundary')
    assert capsys.readouterr().err == ''
    assert _ambiguous(document) == []


def test_control_the_plain_element_read_is_unchanged(amb):
    run = _run_reveal_direct('amb.py', 'run', '--format', 'json')
    assert run.returncode == 0 and 'matches' not in run.stderr
    document = json.loads(run.stdout)
    assert _ambiguous(document) == []  # it names them in its own `candidates`
    assert [c['address'] for c in document['candidates']] == [':1-2', ':5-6']
