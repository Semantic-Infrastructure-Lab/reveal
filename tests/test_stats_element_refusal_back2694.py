"""The retired ``stats://`` refuses a positional element as ``metrics://`` and ``api.query`` do (BACK-2694).

A declared noun reads no positional element (BACK-2522, BACK-2687): ``reveal metrics://P a.py`` and
``api.query('stats://P', 'a.py')`` give the one refusal naming the URI form. The CLI's ``stats://P a.py`` took the
generic element route instead: an existing file answered a ``stats_element`` document (exit 0) and any other name said
"Element 'x' not found". It now refuses with the shared message on the CLI too (the class already binds its query as a
declared noun does: ``uses_bound_query_call``); a file's metrics are ``reveal metrics P/a.py``.
"""
import json

import pytest

from conftest import _run_reveal_direct


@pytest.fixture
def proj(tmp_path, monkeypatch):
    (tmp_path / 'a.py').write_text('def f(x):\n    return x\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.mark.parametrize('element', ['a.py', 'missing.py'])
def test_the_metrics_noun_refuses_a_second_positional_as_an_invalid_request(proj, element):
    """The current spelling: an existing file is no element document and a missing one is no 'not found'."""
    run = _run_reveal_direct('metrics', '.', element, '--format', 'json')
    assert run.returncode == 2, (run.returncode, run.stdout[:300], run.stderr)
    doc = json.loads(run.stdout)
    assert [e['code'] for e in doc['meta']['errors']] == ['invalid_request']
    assert doc['error'] == f'unrecognized arguments: {element}'
    assert 'not found' not in run.stderr
    control = _run_reveal_direct('metrics', '.', '--format', 'json')
    assert control.returncode == 0, control.stderr
    assert json.loads(control.stdout)['type'] == 'metrics_summary'
