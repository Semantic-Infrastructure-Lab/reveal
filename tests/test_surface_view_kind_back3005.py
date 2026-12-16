"""A value of ``--kind`` given to ``--view`` names the control it belongs to (BACK-3005).

``reveal surface src --view env`` exited 2 with ``view must be one of dir, got 'env'`` and never said that ``env`` is a
``--kind``. The refusal's seam is the declared-value check of ``bind_prepared_params``, so every noun with two
controls that share a word gets the sentence.
"""
import json

import pytest

from conftest import _run_reveal_direct
from reveal import api
from reveal.errors import RequestValidationError

pytestmark = pytest.mark.mcp

SAYS = "view must be one of dir, got 'env'; 'env' is a --kind value: use --kind env"


@pytest.fixture
def project(tmp_path, monkeypatch):
    (tmp_path / 'a.py').write_text('def f():\n    return 1\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_text_names_the_kind(project):
    run = _run_reveal_direct('surface', '.', '--view', 'env')
    assert run.returncode == 2
    assert f'Error (reveal surface): {SAYS}' in run.stderr


def test_json_names_the_kind(project):
    run = _run_reveal_direct('surface', '.', '--view', 'env', '--format', 'json')
    assert run.returncode == 2
    assert json.loads(run.stdout)['error'] == SAYS


def test_the_uri_and_the_api_say_it_too(project):
    run = _run_reveal_direct('surface://.?view=env')
    assert run.returncode == 2 and SAYS in run.stderr
    with pytest.raises(RequestValidationError, match="use --kind env"):
        api.query('surface', '.', view='env')


def test_a_value_that_is_neither_keeps_the_plain_message(project):
    """Negative control: a word that is no kind either gets the old sentence, exactly."""
    run = _run_reveal_direct('surface', '.', '--view', 'zzz', '--format', 'json')
    assert run.returncode == 2
    assert json.loads(run.stdout)['error'] == "view must be one of dir, got 'zzz'"


def test_the_right_spelling_still_answers(project):
    run = _run_reveal_direct('surface', '.', '--kind', 'env', '--format', 'json')
    assert run.returncode in (0, 1), run.stderr


def test_a_noun_whose_kind_has_no_declared_choices_is_unchanged(project):
    """Sibling control: ast's --kind is open, so a --view value that looks like a kind keeps the plain sentence."""
    run = _run_reveal_direct('ast', '.', '--view', 'function', '--format', 'json')
    assert run.returncode == 2
    assert json.loads(run.stdout)['error'] == 'view must be one of dict-heatmap, dict-schemas, got \'function\''
