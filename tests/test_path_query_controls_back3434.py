"""``reveal PATH --name/--type/--sort/--limit/--ext`` asks the ast noun with typed controls (BACK-3432, BACK-3434, BACK-3191).

They were joined into an ``ast://PATH?...`` string unescaped: a ``?`` in the path was 'Path not found', and ``--name
'operator&&'`` searched for ``operator``. ``--ext`` beside ``--name`` or ``--type KIND`` searched every file. ``--type
LANGUAGE`` read a hand-made table that knew 21 words, so ``--type typescript`` left out ``.mts`` and ``--type cpp`` was an
element kind nothing has.
"""
import json
import os

import pytest

from conftest import _run_reveal_in
from test_ast_kind_words_back3521 import ask, samples, singular  # noqa: F401 -- samples is the fixture

from reveal import registry
from reveal.adapters.ast.filtering import kinds
from reveal.base import FileAnalyzer
from reveal.registry import display_name_for_extension, get_all_analyzers

pytestmark = pytest.mark.cli

EXTENSIONS = sorted(ext for ext in get_all_analyzers() if ext.startswith('.'))
# The extensions that are also what an element is called: --type means the element, --ext the files.
KINDS_TOO = {'.service', '.properties'}  # a .proto's services, C#'s properties


@pytest.fixture(scope='module')
def tree(tmp_path_factory):
    root = tmp_path_factory.mktemp('query')
    for name, text in {
        'a.py': 'def alpha():\n    pass\n\n\nclass Alpha:\n    pass\n', 'a%20b&c.py': 'def alpha():\n    pass\n',
        'b.ts': 'export function alpha() {}\n', 'c.mts': 'export function alpha() {}\n', 'D.PY': 'def alpha():\n    pass\n',
        'op.cpp': 'struct A {\n  bool operator&&(int x) { return 1; }\n  int operatorx() { return 2; }\n};\n',
    }.items():
        (root / name).write_text(text, encoding='utf-8')
    return root


def _rows(tree, *words):
    run = _run_reveal_in(tree, *words, '--format', 'json')
    assert run.returncode == 0, run.stderr
    return sorted((os.path.basename(row['file']), row['name']) for row in json.loads(run.stdout)['results'])


@pytest.mark.parametrize('pattern,names', [('operator&&', {'operator&&'}), ('operator', {'operator&&', 'operatorx'}),
                                           ('operator(&&|x)', {'operator&&', 'operatorx'})])
def test_a_pattern_is_taken_whole(tree, pattern, names):
    assert {name for _, name in _rows(tree, 'op.cpp', '--name', pattern)} == names


@pytest.mark.parametrize('name', ['a%20b&c.py', pytest.param('we?ird.py', marks=pytest.mark.skipif(
    os.name == 'nt', reason='Windows allows no ? in a file name'))])
def test_a_path_is_taken_whole(tree, name):
    if '?' in name:
        (tree / name).write_text('def alpha():\n    pass\n', encoding='utf-8')
    try:
        assert _rows(tree, name, '--name', 'alpha') == _rows(tree, name, '--type', 'function') == [(name, 'alpha')]
    finally:
        if '?' in name:
            (tree / name).unlink()


@pytest.mark.parametrize('words', [['--name', 'alpha'], ['--type', 'function'], ['--name', 'alpha', '--type', 'function', '--sort=-name']],
                         ids=' '.join)
def test_ext_applies_beside_a_query(tree, words):
    every = _rows(tree, '.', *words)
    assert {name for name, _ in every} >= {'a.py', 'b.ts', 'c.mts'}
    for ext, kept in (('ts', {'b.ts'}), ('.ts,mts', {'b.ts', 'c.mts'}), ('py', {'a.py', 'a%20b&c.py', 'D.PY'})):
        assert _rows(tree, '.', *words, '--ext', ext) == [row for row in every if row[0] in kept]


@pytest.mark.parametrize('extra', [[], ['--name', 'alpha'], ['--files']], ids=str)
def test_a_language_and_an_extension_are_one_question(tree, extra):
    run = _run_reveal_in(tree, '.', '--type', 'python', '--ext', 'ts', *extra)
    assert run.returncode == 2 and '--type python' in run.stderr and '--ext ts' in run.stderr and not run.stdout


def test_a_language_beside_a_name_keeps_its_files(tree):
    assert {name for name, _ in _rows(tree, '.', '--name', 'alpha', '--type', 'typescript')} == {'b.ts', 'c.mts'}


@pytest.mark.parametrize('words,said', [
    (['--name', 'alpha', '--ext', 'ts,mts'], 'name~=alpha AND --ext ts,mts'), (['--ext', '.py', '--type', 'function'], '--ext .py AND kind==function'),
    (['--name', 'alpha', '--type', 'typescript'], 'name~=alpha AND --type typescript'), (['--name', 'alpha'], 'name~=alpha'),
    (['--name', 'zz', '--ext', 'py'], 'name~=zz AND --ext py')], ids=str)
def test_the_answer_echoes_the_files_as_they_were_asked_for(tree, words, said):
    """It said ``file~=(?i:\\.(py))$``, and on no match that 'file' is not a filter key."""
    run = _run_reveal_in(tree, '.', *words)
    assert run.returncode == 0 and f'Filter: {said}\n' in run.stdout and 'not a recognized filter' not in run.stdout


@pytest.fixture(scope='module')
def one_of_each(tmp_path_factory):
    root = tmp_path_factory.mktemp('languages')
    for ext in EXTENSIONS:
        (root / f'x{ext}').write_text('x\n', encoding='utf-8')
    return root


def _listed(root, word):
    run = _run_reveal_in(root, '.', '--files', '--type', word)
    assert run.returncode == 0, run.stderr
    return {ext for ext in EXTENSIONS if any(line.endswith(f'x{ext}') for line in run.stdout.splitlines())}


@pytest.mark.parametrize('ext', [ext for ext in EXTENSIONS if ext not in KINDS_TOO])
def test_every_registered_extension_names_its_language(one_of_each, ext):
    listed, name = _listed(one_of_each, ext[1:]), display_name_for_extension(ext)
    assert ext in listed
    if name:
        assert listed == {other for other in EXTENSIONS if display_name_for_extension(other) == name}


@pytest.mark.parametrize('word,ext', [('typescript', '.mts'), ('javascript', '.cjs'), ('cpp', '.cc'), ('C++', '.hpp'), ('csharp', '.cs'),
                                      ('c#', '.cs'), ('swift', '.swift'), ('scala', '.scala'), ('bash', '.sh'), ('shell', '.bash'),
                                      ('html', '.htm'), ('yaml', '.yml')])
def test_a_language_is_named_by_its_name_or_its_grammar(one_of_each, word, ext):
    assert ext in _listed(one_of_each, word)


@pytest.mark.parametrize('kind,named', [('function', 'alpha'), ('class', 'Alpha'), ('struct', 'A')])
def test_an_element_kind_is_still_a_kind(tree, kind, named):
    assert named in {name for _, name in _rows(tree, '.', '--type', kind)}


def test_on_a_file_a_type_is_a_kind(tree):
    run = _run_reveal_in(tree, 'a.py', '--type', 'python')
    assert run.returncode == 0 and "No scanned element has type 'python'" in run.stdout


@pytest.mark.parametrize('words,named', [(['--name', '('], 'name~=('), (['--type', 'function', '--limit', '-1'], '--limit')], ids=str)
def test_a_refusal_names_the_option_typed(tree, words, named):
    run = _run_reveal_in(tree, '.', *words)
    assert run.returncode == 2 and named in run.stderr and 'ast://' not in run.stderr


def test_the_answer_is_the_ast_nouns_own(tree):
    ours = json.loads(_run_reveal_in(tree, 'op.cpp', '--name', 'operator&&', '--sort=-name', '--limit', '1', '--format', 'json').stdout)
    noun = json.loads(_run_reveal_in(tree, 'ast', 'op.cpp', '--where', 'name~=operator&&', '--sort=-name', '--limit', '1',
                                     '--format', 'json').stdout)
    assert ours == noun


@pytest.fixture(scope='module')
def kind_words(samples):  # noqa: F811
    """The plural and the singular of every category a query of a directory finds, read from the elements of the samples.
    A Dockerfile's ``cmd`` is none: no directory query reads a Dockerfile, so ``--type cmd`` lists the batch files."""
    held = {kind for row in ask(samples)[0] for kind in kinds(row)}
    return sorted(held | {singular(category) for category in held})


def test_a_kind_word_is_a_kind_before_it_is_a_language(samples, kind_words):  # noqa: F811
    """``--type service`` listed the ``.ini`` files, exit 0, where ``--type services`` and ``ast --kind service`` list a
    .proto's services: ``.service`` is an extension reveal reads. A kind added to an analyzer, or an extension to the
    registry, that makes another such word is caught here."""
    from reveal.cli.routing.path_reads import selected_answers
    from argparse import Namespace
    read_as_files = [word for word in kind_words for word in (word, word.upper())
                     if 'ast' not in selected_answers(samples, Namespace(type=word))]
    assert read_as_files == []
    assert {f'.{word}' for word in kind_words if f'.{word}' in EXTENSIONS} == KINDS_TOO  # the collisions there are
    assert len(kind_words) > 40


@pytest.mark.parametrize('ext', sorted(KINDS_TOO))
def test_a_word_that_is_both_answers_as_the_kind_and_its_files_are_named_by_ext(samples, tmp_path, ext):  # noqa: F811
    word = ext[1:]
    rows = _rows(samples, '.', '--type', word)
    noun = json.loads(_run_reveal_in(samples, 'ast', '.', '--kind', word, '--format', 'json').stdout)['results']
    assert rows and rows == sorted((os.path.basename(row['file']), row['name']) for row in noun)
    kept = [row for row in rows if row[0].endswith('.proto')]
    assert _rows(samples, '.', '--type', word, '--ext', 'proto') == kept  # --ext is another question here
    refused = _run_reveal_in(samples, '.', '--type', word, '--files')
    assert refused.returncode == 2 and '--files and --type' in refused.stderr
    (tmp_path / f'x{ext}').write_text('[a]\nb = 1\n', encoding='utf-8')
    (tmp_path / 'a.py').write_text('def f():\n    pass\n', encoding='utf-8')
    listed = _run_reveal_in(tmp_path, '.', '--files', '--ext', word)
    assert (listed.returncode, listed.stdout.split()[-1]) == (0, f'x{ext}')
    empty = _run_reveal_in(tmp_path, '.', '--type', word)
    assert empty.returncode == 0 and f"No scanned element has type '{word}'" in empty.stdout


@pytest.mark.parametrize('word,held_by', [('trait', 'a.rs'), ('traits', 'a.scala'), ('Trait', 'a.php'), ('interface', 'a.rs'), ('query', 'a.graphql'),
                                          ('queries', 'a.graphql'), ('child', 'a.xml'), ('children', 'a.xml'), ('PROPERTIES', 'a.cs')])
def test_a_kind_word_lists_what_ast_lists_for_it(samples, word, held_by):  # noqa: F811
    """A Rust trait is an interface and a trait, ``children`` is no regular plural: the words are the ast noun's, whichever
    way they are asked. A directory query reads no XML, so its ``child`` is on the file alone."""
    for target in ('.', held_by):
        ours, noun = (json.loads(_run_reveal_in(samples, *words, '--all', '--format', 'json').stdout)
                      for words in ((target, '--type', word), ('ast', target, '--kind', word)))
        assert ours == noun, target
    assert ours['results']


@pytest.mark.parametrize('word,names', [('dataClasses', ['A']), ('dataClass', ['A']), ('Widget', ['B']), ('widgets', ['B'])])
def test_a_plugins_kind_is_a_kind_before_it_is_a_language(tmp_path, monkeypatch, word, names):
    """A plugin's category may have a capital letter, and ``ast --kind dataClass`` finds it as it is typed. ``--type`` lowered
    the word before it asked whether it is a kind, so beside an extension of that name it listed the files."""
    class WidgetAnalyzer(FileAnalyzer):
        KINDS = ('dataClasses', 'widgets')

        def get_structure(self, **_):
            return {'dataClasses': [{'name': 'A', 'line': 1, 'line_end': 1}], 'widgets': [{'name': 'B', 'line': 1, 'line_end': 1}]}

    for ext in ('.dataclass', '.dataclasses', '.widget', '.widgets'):
        monkeypatch.setitem(registry._ANALYZER_REGISTRY, ext, WidgetAnalyzer)
    registry._drop_extension_caches()
    try:
        (tmp_path / 'a.widget').write_text('x\n', encoding='utf-8')
        assert _rows(tmp_path, 'ast', '.', '--kind', word) == [('a.widget', name) for name in names]
        assert _rows(tmp_path, '.', '--type', word) == [('a.widget', name) for name in names]
        listed = _run_reveal_in(tmp_path, '.', '--files', '--type', 'dataclass')  # in small letters it names no category
        assert (listed.returncode, listed.stdout.split()[-1]) == (0, 'a.widget')
    finally:
        monkeypatch.undo()
        registry._drop_extension_caches()


@pytest.mark.parametrize('word', ['python', 'py', 'ini', 'cmd'])
def test_a_language_is_no_kind(samples, word):  # noqa: F811
    assert _run_reveal_in(samples, '.', '--type', word, '--files').returncode == 0
