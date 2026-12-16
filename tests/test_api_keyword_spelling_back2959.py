"""The Python API's keywords are the controls with underscores, and its refusal names them (BACK-2959).

Scott 2026-12-15: underscore keywords are the Python spelling (``api.query('metrics', '.', code_only=True)``). A
hyphenated keyword was refused with a list of command-line flags (``--code-only``) a Python caller cannot pass; the
refusal now also names each control as the keyword the API takes, and says which keyword a hyphenated one meant.
"""
import pytest

from reveal import api
from reveal.errors import UnsupportedOverrideError


@pytest.fixture
def project(tmp_path, monkeypatch):
    (tmp_path / 'a.py').write_text('import os\n\n\ndef f():\n    return os.sep\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.mark.parametrize('noun,hyphenated,keyword', [
    ('metrics', 'code-only', 'code_only'),
    ('imports', 'scan-limit', 'scan_limit'),
])
def test_a_hyphenated_keyword_is_refused_naming_the_underscore_keyword(project, noun, hyphenated, keyword):
    with pytest.raises(UnsupportedOverrideError) as raised:
        api.query(noun, '.', **{hyphenated: True if keyword == 'code_only' else 5})
    message = str(raised.value)
    assert message.startswith(f"unsupported control '{hyphenated}'")
    assert f"'{hyphenated}' is {keyword}=" in message
    assert f' {keyword}=' in message.partition('as Python keywords:')[2]


def test_an_unknown_keyword_lists_the_python_keywords(project):
    with pytest.raises(UnsupportedOverrideError) as raised:
        api.query('metrics', '.', bogus=1)
    keywords = str(raised.value).partition('as Python keywords:')[2]
    assert 'code_only=' in keywords and '--' not in keywords


def test_the_underscore_keyword_answers(project):
    assert api.query('metrics', '.', code_only=True)['type'].startswith('metrics')
