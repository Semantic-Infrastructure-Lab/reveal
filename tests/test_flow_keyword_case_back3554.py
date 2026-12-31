"""``keyword`` in the rows of ``--view flow`` and ``--scope`` is lower case, as ``kind`` is (BACK-3554 point 41).

``--view exits`` said ``"kind": "return"`` of the line that ``--view flow`` called ``"keyword": "RETURN"``. Text keeps its
capitals.
"""
import json
from pathlib import Path

import pytest

from conftest import _run_reveal_direct as run
from reveal import api
from test_element_views_back2627 import LANGUAGES, target

SOURCE = '''def pick(rows):
    for row in rows:
        try:
            if row:
                return row
        except ValueError:
            raise
    return None
'''
FLOW = [('for', 2, 7), ('try', 3, 7), ('if', 4, 5), ('return', 5, 5), ('except', 6, 7), ('raise', 7, 7), ('return', 8, 8)]


@pytest.fixture
def source(tmp_path, monkeypatch):
    (tmp_path / 'pick.py').write_text(SOURCE, encoding='utf-8', newline='\n')
    (tmp_path / 'notes.md').write_text('# One\n\n## Two\n\ntext\n', encoding='utf-8', newline='\n')
    monkeypatch.chdir(tmp_path)
    return 'pick.py'


def findings(*argv):
    result = run(*argv, '--format', 'json')
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)['findings']


def spans(rows):
    return [(row['keyword'], row['line_start'], row['line_end']) for row in rows]


def test_a_flow_row_names_its_statement_in_lower_case(source):
    assert spans(findings(source, 'pick', '--view', 'flow', '--nesting-depth', '9')) == FLOW
    assert spans(api.element(source, 'pick', view='flow', nesting_depth=9)['findings']) == FLOW


@pytest.mark.parametrize('kind,words', [('if', ['if']), ('loop', ['for']), ('try', ['try', 'except'])])
def test_kind_still_selects_the_rows(source, kind, words):
    """The selection reads the collector's own words, before the answer spells them."""
    assert [row['keyword'] for row in findings(source, 'pick', '--view', 'flow', '--kind', kind, '--nesting-depth', '9')] == words


@pytest.mark.parametrize('name,line,chain', [
    ('pick.py', 5, [('def', 1, 8), ('for', 2, 7), ('try', 3, 7), ('if', 4, 5)]), ('notes.md', 5, [('h1', 1, 5), ('h2', 3, 5)])])
def test_a_scope_row_is_lower_case_too(source, name, line, chain):
    assert spans(findings(name, f':{line}', '--scope')) == chain


@pytest.mark.parametrize('language', LANGUAGES)
def test_every_keyword_of_every_language_is_lower_case(language):
    path, element, selected, _, _ = target(language)
    path = (Path(__file__).resolve().parent.parent / path).as_posix()
    line = ':' + selected.split('-')[0]
    words = {row['keyword'] for argv in ((element, '--view', 'flow', '--nesting-depth', '9'), (line, '--scope'))
             for row in findings(path, *argv)}
    assert words and {word for word in words if word != word.lower()} == set()


def test_the_text_keeps_its_capitals(source):
    """Control: the text, and the JSON ``label`` that is its line, are as they were."""
    assert 'EXCEPT' in run(source, 'pick', '--view', 'flow').stdout
    assert 'FOR' in run(source, ':5', '--scope').stdout
    assert findings(source, 'pick', '--view', 'flow')[0]['label'].startswith('FOR')
