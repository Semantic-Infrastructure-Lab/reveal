"""``reveal FILE --typed --format json`` says what it left out, as its text and the plain outline do (found with BACK-3315).

``--head 1`` listed one of three functions with an empty ``meta.warnings``: the cut was recorded on the analyzer's result and
the typed document was built without it. Each language is asked through one of its files, each cut through the flag that makes it.
"""
import json

import pytest

from conftest import _run_reveal_in
from reveal import api

pytestmark = pytest.mark.cli

FILES = {
    'a.py': ('def a():\n    pass\n\n\ndef b():\n    pass\n\n\ndef c():\n    pass\n', 'functions'),
    'a.js': ('function a() {}\nfunction b() {}\nfunction c() {}\n', 'functions'),
    'a.go': ('package a\n\nfunc A() {}\n\nfunc B() {}\n\nfunc C() {}\n', 'functions'),
    'a.md': ('# A\n\n# B\n\n# C\n', 'headings'),
}
CUTS = {'--head': (['--head', '1'], 'head'), '--tail': (['--tail', '1'], 'tail'), '--range': (['--range', '2-2'], 'range'),
        '--max-items': (['--max-items', '1'], 'max_items')}


@pytest.fixture
def tree(tmp_path):
    for name, (text, _) in FILES.items():
        (tmp_path / name).write_text(text, encoding='utf-8')
    (tmp_path / 'a.csv').write_text('a,b\n' + '1,2\n' * 30, encoding='utf-8')
    (tmp_path / 'a.tsv').write_text('a\tb\n' + '1\t2\n' * 30, encoding='utf-8')
    (tmp_path / 'a.xml').write_text('<r>' + '<e/>' * 14 + '</r>\n', encoding='utf-8')
    return tmp_path


def _cuts(answer):
    return [(entry['field'], entry['shown'], entry['total'], entry['cause'])
            for entry in answer['meta']['warnings'] if entry['type'] == 'truncated']


def _json(tree, *request):
    run = _run_reveal_in(tree, *request, '--format', 'json')
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


@pytest.mark.parametrize('cut', CUTS)
@pytest.mark.parametrize('name', FILES)
def test_a_cut_is_said(tree, name, cut):
    flags, cause = CUTS[cut]
    answer = _json(tree, name, '--typed', *flags)
    assert len(answer['tree']) == 1
    assert _cuts(answer) == [(FILES[name][1], 1, 3, cause)]


def test_a_sample_no_flag_asked_for_is_said(tree):
    answer = _json(tree, 'a.xml', '--typed')
    assert len(answer['tree']) == 10
    assert _cuts(answer) == [('children', 10, 14, 'sample')]


@pytest.mark.parametrize('name', ['a.csv', 'a.tsv'])
def test_a_sample_that_is_not_listed_is_no_cut(tree, name):
    """The rows a ``.csv`` samples have no name, so ``--typed`` lists the columns alone (BACK-3539), all of them: no list in
    the answer is cut. The outline lists the sample, and says 5 of 30."""
    answer = _json(tree, name, '--typed')
    assert [(row['category'], row['name']) for row in answer['tree']] == [('schema', 'a'), ('schema', 'b')]
    assert _cuts(answer) == []
    outline = _json(tree, name)
    assert len(outline['structure']['sample_rows']) == 5
    assert _cuts(outline) == [('sample_rows', 5, 30, 'sample')]


def test_the_python_api(tree, monkeypatch):
    monkeypatch.chdir(tree)
    assert _cuts(api.analyze('a.py', typed=True, head=1)) == [('functions', 1, 3, 'head')]


@pytest.mark.parametrize('name', FILES)
def test_control_a_whole_answer_says_no_cut(tree, name):
    answer = _json(tree, name, '--typed')
    assert len(answer['tree']) == 3 and _cuts(answer) == []


def test_a_file_its_parser_refuses_says_why(tree):
    """It exits 3 with an empty tree; ``meta.errors`` was empty too, so the document read as a file with nothing in it."""
    (tree / 'bad.xml').write_text('<a><b>', encoding='utf-8')
    run = _run_reveal_in(tree, 'bad.xml', '--typed', '--format', 'json')
    errors = json.loads(run.stdout)['meta']['errors']
    assert run.returncode == 3 and [error['code'] for error in errors] == ['analysis'], errors
    assert errors[0]['message'].startswith('XML parse error')


def test_control_the_text_said_it_once_and_still_does(tree):
    assert _run_reveal_in(tree, 'a.py', '--typed', '--head', '1').stdout.count('Truncated functions: showing 1 of 3') == 1


def test_control_the_language_note_stays(tree):
    kinds = [entry['type'] for entry in _json(tree, 'a.js', '--typed', '--head', '1')['meta']['warnings']]
    assert 'language_not_analyzed' in kinds
