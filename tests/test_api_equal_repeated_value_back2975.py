"""A setting given twice with equal values is one setting on the noun-form API too (COMMAND_MODEL "Conflicting values";
BACK-2975). The CLI and the URI form already accept it once."""
import pytest

from reveal import api
from reveal.errors import RequestValidationError


@pytest.fixture
def project(tmp_path, monkeypatch):
    (tmp_path / 'app.py').write_text('def a():\n    return b()\n\n\ndef b():\n    return 1\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)


@pytest.mark.parametrize('noun,controls,single', [
    ('calls', {'sort': '-callers', 'limit': [1, 1]}, {'sort': '-callers', 'limit': 1}),
    ('ast', {'limit': (2, 2, 2)}, {'limit': 2}),
    ('ast', {'sort': ['-complexity', '-complexity']}, {'sort': '-complexity'}),
])
def test_equal_values_are_one_setting(project, noun, controls, single):
    assert api.query(noun, '.', **controls) == api.query(noun, '.', **single)


@pytest.mark.parametrize('noun,controls', [
    ('calls', {'sort': '-callers', 'limit': [1, 2]}), ('ast', {'sort': ['-complexity', 'name']}),
    ('ast', {'limit': [1, True]})])  # True is no row count: 1 == True in Python only
def test_different_values_still_conflict(project, noun, controls):
    with pytest.raises(RequestValidationError):
        api.query(noun, '.', **controls)
