"""``reveal FILE --typed --format json`` says how the file was read as ``reveal FILE --format json`` does (found with BACK-3315).

The typed document took the analyzer's warnings and errors and nothing else, so a file with a syntax error read as a clean one:
no ``meta.parse_recovered``, no ``coverage``, and no ``error`` for a file that could not be read at all. Both documents are of
one reading, so ``meta`` and ``error`` are the same, but for the note that the typed tree is generic outside Python.
"""
import json

import pytest

from conftest import _run_reveal_in
from outline_samples import EXTENSIONS, sample_name, write_samples
from reveal import api, treesitter
from reveal.core.treesitter_parse import GrammarUnavailable

pytestmark = pytest.mark.cli

FILES = {
    'bad.py': 'import os\n\ndef f(:\n    return 1\n\ndef g():\n    pass\n',
    'ok.py': 'def f():\n    return 1\n',
    'long.py': 'def one():\n    pass\n' + ''.join(f'X{i} = {i}\n' for i in range(300)),
    'bad.xml': '<a><b>', 'bad.json': '{"a": 1, "b": \n',
    'bad.yaml': 'a: [1\nb: }\n', 'open.conf': 'http {\n  server {\n    listen 80;\n    server_name a.com;\n  }\n',
    'a.h': 'class A { public: int x(); };\n', 'plain.zzz': 'words\n',
}


@pytest.fixture(scope='module')
def tree(tmp_path_factory):
    root = tmp_path_factory.mktemp('reading')
    for name, text in FILES.items():
        (root / name).write_text(text, encoding='utf-8')
    write_samples(root)
    return root


def _read(tree, name, *flags):
    run = _run_reveal_in(tree, name, *flags, '--format', 'json')
    return run.returncode, json.loads(run.stdout)


def _said(document):
    """``meta`` without the one note that is about the typed tree."""
    meta = document['meta']
    return {**meta, 'warnings': [entry for entry in meta['warnings'] if entry['type'] != 'language_not_analyzed']}


@pytest.mark.parametrize('name, code, said', [
    ('bad.py', 0, {'parse_recovered': True}),
    ('bad.json', 0, {'parse_recovered': True}),
    ('bad.yaml', 0, {'parse_recovered': True, 'parse_mode': 'tree_sitter_partial', 'confidence': 0.5}),
    ('open.conf', 0, {'parse_recovered': True, 'confidence': 0.5}),
    ('long.py', 0, {'coverage': {'code_lines': 302, 'covered_lines': 2, 'uncovered_lines': 300, 'covered_fraction': 0.007,
                                 'first_uncovered_line': 3}}),
])
def test_the_typed_answer_says_it(tree, name, code, said):
    exit_code, document = _read(tree, name, '--typed')
    assert exit_code == code
    assert {key: document['meta'].get(key) for key in said} == said


def test_a_file_its_parser_refuses_has_the_error(tree):
    code, document = _read(tree, 'bad.xml', '--typed')
    assert code == 3 and str(document.get('error')).startswith('XML parse error'), document


def test_a_file_whose_grammar_is_not_there_has_the_error(tree, monkeypatch):
    def unavailable(language, *_args, **_kwargs):
        raise GrammarUnavailable(language, RuntimeError('no network'))
    monkeypatch.setattr(treesitter, 'get_tree', unavailable)
    plain, typed = _read(tree, 'ok.py'), _read(tree, 'ok.py', '--typed')
    assert plain[1]['error']['type'] == 'parse_infrastructure_failure'
    assert typed[1].get('error') == plain[1]['error'] and typed[0] == plain[0]


@pytest.mark.parametrize('name', [*FILES, *map(sample_name, EXTENSIONS)])
def test_both_documents_say_the_same(tree, name):
    if not (tree / name).exists():
        pytest.skip('no sample of this type')
    (code, plain), (typed_code, typed) = _read(tree, name), _read(tree, name, '--typed')
    assert typed_code == code
    assert _said(typed) == _said(plain)
    assert typed.get('error') == plain.get('error')


def test_the_python_api(tree, monkeypatch):
    monkeypatch.chdir(tree)
    assert api.analyze('bad.py', typed=True)['meta']['parse_recovered'] is True


def test_control_a_clean_file_says_nothing(tree):
    code, document = _read(tree, 'ok.py', '--typed')
    assert code == 0 and 'error' not in document
    assert set(document['meta']) == {'extractable', 'warnings', 'errors'} and document['meta']['warnings'] == []


SAID_IN_TEXT = {
    'bad.py': 'Parse recovered from syntax tree-sitter could not read',
    'open.conf': 'Braces do not balance',
    'long.py': 'Partial outline: 300',
    'a.h': 'Note: The outline lists definitions only',
}


@pytest.mark.parametrize('options', [(), ('--filter', 'nosuch')], ids=['the tree', 'a filter that matches nothing'])
@pytest.mark.parametrize('name', SAID_IN_TEXT)
def test_the_typed_text_says_it_once_as_the_outline_does(tree, name, options):
    """Its JSON said so and its text did not."""
    said = SAID_IN_TEXT[name]
    assert _run_reveal_in(tree, name).stdout.count(said) == 1  # the outline
    assert _run_reveal_in(tree, name, '--typed', *options).stdout.count(said) == 1
    rows = _run_reveal_in(tree, name, '--typed', *options, '--format', 'grep')
    assert (rows.stdout.count(said), rows.stderr.count(said)) == (0, 1)


def test_control_the_typed_text_of_a_clean_file_has_no_warning(tree):
    for form in ((), ('--format', 'grep')):
        run = _run_reveal_in(tree, 'ok.py', '--typed', *form)
        assert '⚠' not in run.stdout + run.stderr
