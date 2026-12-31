"""A kind is found by its singular and by its plural, whatever the language calls it (BACK-3521).

``ast --kind struct`` listed Rust's structs and ``--kind enum`` nothing: ten singulars were in a table, and an analyzer may
emit any category. The rule is asked of every category in every language here: the words come from the elements the samples
hold, not from a list of kinds, and ``test_every_declared_category_has_a_sample`` fails for a declaration without a sample.
"""
import json
import re
import zipfile
from pathlib import Path

import pytest

import reveal
from conftest import _run_reveal_direct as run
from reveal.adapters.ast.analysis import analyze_file_outcome
from reveal.adapters.ast.filtering import KIND_CATEGORIES, kinds
from reveal.base import FileAnalyzer
from reveal.elements import MarkdownElement, PythonElement, TypedElement
from reveal.registry import _ANALYZER_REGISTRY, get_analyzer, get_analyzer_mapping
from reveal.structure import TypedStructure
from reveal.type_system import RevealType

C = 'enum E { A };\nunion U { int i; };\nstruct S { int i; };\n#include <stdio.h>\nint f(void) { return 1; }\n'
TS = "import a from 'a';\nenum E { A }\ninterface I { x: number }\ntype T = string;\nnamespace N { export const x = 1; }\nclass K { m() {} }\nfunction f() {}\n"

# file name -> source that holds one element of each category its analyzer emits.
SAMPLES = {
    'a.c': C,
    'a.cpp': C + 'namespace n { class K { void m() {} }; }\n',
    'a.m': '#import <a.h>\nstruct S { int i; };\nint f(void) { return 1; }\n',
    'a.cs': ('using System;\nnamespace N {\ninterface I { }\nenum E { A }\ndelegate void D();\nstruct S { }\n'
             'class K { int P { get; set; } void M() { } }\n}\n'),
    'a.dart': "import 'a.dart';\nmixin M { }\nextension X on int { }\nenum E { a }\ntypedef T = int;\nclass K { void m() { } }\nvoid f() { }\n",
    'a.go': 'package a\nimport "os"\ntype I interface { M() }\ntype T int\ntype S struct { x int }\nfunc (s S) M() { }\nfunc f() { }\n',
    'a.java': 'import a.b;\ninterface I { }\nenum E { A }\nclass K { void m() { } }\n',
    'a.kt': 'import a.b\ninterface I\ntypealias T = Int\nclass K { fun m() { } }\nfun f() { }\n',
    'a.php': ('<?php\nnamespace N;\nuse A\\B;\ninterface I { }\ntrait T { }\nenum E { case A; }\nclass K { function m() { } }\n'
              'function f() { }\n'),
    'a.rs': ('use a::b;\ntrait I { }\nenum E { A }\ntype T = i32;\nmod n { }\nstruct S { x: i32 }\nimpl S { fn m(&self) { } }\n'
             'fn f() { }\n'),
    'a.scala': 'import a.b\ntrait I { }\nobject O { }\nenum E { case A }\nclass K { type T = Int; def m() = 1 }\n',
    'a.swift': 'import A\nprotocol I { }\ntypealias T = Int\nclass K { func m() { } }\nfunc f() { }\n',
    'a.zig': ('const std = @import("std");\nconst E = enum { a };\nconst U = union { a: u32 };\n'
              'const S = struct { a: u32, fn m(s: S) void { _ = s; } };\nfn f() void { }\ntest "t" { }\n'),
    'a.ts': TS, 'a.tsx': TS, 'a.js': "import a from 'a';\nclass K { m() {} }\nfunction f() {}\n",
    'a.py': 'import os\n\n\nclass K:\n    def m(self):\n        pass\n\n\ndef f():\n    pass\n',
    'a.rb': "require 'a'\nclass K\n  def m\n  end\nend\ndef f\nend\n",
    'a.lua': 'local a = require("a")\nlocal K = {}\nfunction K:m() end\nfunction f() end\n',
    'a.gd': 'const A = preload("res://a.gd")\nclass K:\n\tfunc m():\n\t\tpass\nfunc f():\n\tpass\n',
    'a.ex': 'defmodule A do\n  def f(x), do: x\nend\n',
    'a.sh': 'X=1\nf() { echo; }\n',
    'a.bat': 'set X=1\ncall :f\ncall other.bat\ngoto :eof\n:f\necho 1\n',
    'a.ps1': 'class K { [void] m() { } }\nfunction f { }\n',
    'a.sql': 'CREATE TABLE t (id INT);\nCREATE FUNCTION f() RETURNS INT AS $$ SELECT 1; $$ LANGUAGE sql;\n',
    'a.graphql': ('type T { a: Int }\ntype Query { q: Int }\ntype Mutation { m: Int }\ntype Subscription { s: Int }\nenum E { A }\n'
                  'interface I { a: Int }\nunion U = T\nscalar Date\ninput N { a: Int }\nfragment F on T { a }\n'),
    'a.proto': ('syntax = "proto3";\npackage a;\nservice S { rpc R (M) returns (M); }\nmessage M { int32 a = 1; }\n'
                'enum E { A = 0; }\n'),
    'a.tf': ('resource "a" "r" { }\ndata "a" "d" { }\nvariable "v" { }\noutput "o" { value = 1 }\nlocals { a = 1 }\nmodule "m" { }\n'
             'provider "p" { }\n'),
    'a.xml': '<a xmlns:x="urn:x"><b><d/></b><x:c/></a>\n',
    'a.json': '{"a": 1}\n', 'a.yaml': 'a: 1\n', 'a.toml': 'a = 1\n[s]\nb = 2\n', 'a.ini': '[s]\na = 1\n',
    'a.jsonl': '{"a": 1}\n', 'a.csv': 'a,b\n1,2\n', 'a.md': '# H\n', 'a.rst': 'H\n=\n\ntext\n',
    'a.ipynb': json.dumps({'cells': [{'cell_type': 'code', 'source': ['x = 1'], 'metadata': {}, 'outputs': []}],
                           'metadata': {}, 'nbformat': 4, 'nbformat_minor': 5}),
    'nginx.conf': ('http {\n  map $a $b {\n    default 1;\n  }\n  upstream u {\n    server a;\n  }\n'
                   '  server {\n    listen 80;\n    location / {\n      root /a;\n    }\n  }\n}\n'),
    'redis.conf': '# a comment\nport 1\n',
    'Dockerfile': 'ARG A\nFROM a\nLABEL a=b\nENV A=1\nWORKDIR /a\nCOPY a b\nRUN a\nEXPOSE 80\nENTRYPOINT ["a"]\nCMD ["a"]\n',
}

_W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
_ODF = ' '.join(f'xmlns:{part}="urn:oasis:names:tc:opendocument:xmlns:{name}:1.0"' for part, name in
                (('office', 'office'), ('text', 'text'), ('table', 'table'), ('draw', 'drawing')))


def _odf(body):
    return {'content.xml': f'<office:document-content {_ODF}><office:body>{body}</office:body></office:document-content>'}


_TABLE = '<table:table table:name="T"><table:table-row><table:table-cell><text:p>a</text:p></table:table-cell></table:table-row></table:table>'
# file name -> the parts of the archive.
OFFICE = {
    'a.docx': {'word/document.xml': (f'<w:document {_W}><w:body><w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>H</w:t></w:r></w:p>'
                                     '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>a</w:t></w:r></w:p></w:tc></w:tr></w:tbl></w:body></w:document>'),
               'word/media/a.png': 'x'},
    'a.odt': {**_odf(f'<office:text><text:h text:outline-level="1">H</text:h>{_TABLE}</office:text>'), 'Pictures/a.png': 'x'},
    'a.ods': _odf(f'<office:spreadsheet>{_TABLE}</office:spreadsheet>'),
    'a.odp': _odf('<office:presentation><draw:page draw:name="S"/></office:presentation>'),
}

IRREGULAR = {'classes': 'class', 'properties': 'property', 'queries': 'query', 'children': 'child'}
# Categories with one name: what they hold is not counted, or it is a Dockerfile instruction.
ONE_NAME = {'data', 'media', 'overview', 'package', 'schema', 'summary',
            'arg', 'cmd', 'copy', 'entrypoint', 'env', 'expose', 'from', 'label', 'run', 'workdir'}


def singular(category):
    if category in ONE_NAME:
        return category
    assert category in IRREGULAR or category.endswith('s'), f'{category}: what is one of them called?'
    return IRREGULAR.get(category, category[:-1])


@pytest.fixture(scope='module')
def samples(tmp_path_factory):
    root = tmp_path_factory.mktemp('kinds')
    for name, source in SAMPLES.items():
        (root / name).write_text(source, encoding='utf-8')
    for name, parts in OFFICE.items():
        with zipfile.ZipFile(root / name, 'w') as archive:
            for part, text in parts.items():
                archive.writestr(part, text)
    return root


def categories(path):
    structure, failure = analyze_file_outcome(str(path))
    assert structure and not failure, failure
    return {kind for element in structure['elements'] for kind in kinds(element)}


def ask(path, *argv):
    """The rows ast lists, and its ``unknown_type_value`` messages."""
    result = run('ast', path.as_posix(), *argv, '--all', '--format', 'json')
    assert result.returncode == 0, result.stderr
    document = json.loads(result.stdout)
    return document['results'], [warning['message'] for warning in document['meta']['warnings'] if warning['type'] == 'unknown_type_value']


def others(rows, left_out):
    return [row for row in rows if row not in left_out]


@pytest.mark.parametrize('name', [*SAMPLES, *OFFICE])
def test_the_singular_and_the_plural_list_the_same_rows(samples, name):
    path = samples / name
    everything, _ = ask(path)
    for category in sorted(categories(path)):
        held, unknown = ask(path, '--kind', category)
        assert held and not unknown, category
        one = singular(category)
        for word in dict.fromkeys((category, one)):
            assert ask(path, '--kind', word) == (held, []), word
            assert ask(path, '--where', f'kind={word}') == (held, []), word
            assert ask(path, '--where', f'kind!={word}') == (others(everything, held), []), word


def test_the_case_of_the_word_does_not_matter(samples):
    """``--kind Struct`` listed the structs and ``--kind Structs`` nothing."""
    held, _ = ask(samples, '--kind', 'structs')
    assert held
    for word in ('struct', 'Struct', 'STRUCT', 'Structs', 'STRUCTS'):
        assert ask(samples, '--kind', word) == (held, []), word
        assert not {row['category'] for row in ask(samples, '--where', f'kind!={word}')[0]} & {'structs'}, word


def test_a_category_with_a_capital_letter_is_found_as_it_is_typed(tmp_path, monkeypatch):
    """No analyzer of reveal has one; a plugin's may, and ``--kind dataClasses`` listed its rows until the word was lowered."""
    class WidgetAnalyzer(FileAnalyzer):
        def get_structure(self, **_):
            return {'dataClasses': [{'name': 'A', 'line': 1, 'line_end': 1}], 'widgets': [{'name': 'B', 'line': 1, 'line_end': 1}]}

    monkeypatch.setitem(_ANALYZER_REGISTRY, '.wid', WidgetAnalyzer)
    path = tmp_path / 'a.wid'
    path.write_text('x\n', encoding='utf-8')
    for word, names in (('Widget', ['B']), ('widgets', ['B']), ('dataClasses', ['A']), ('dataClass', ['A']), ('dataClass|widget', ['A', 'B'])):
        rows, unknown = ask(path, '--kind', word)
        assert ([row['name'] for row in rows], unknown) == (names, []), word
        assert ask(path, '--where', f'kind!={word}')[0] == others(ask(path)[0], rows), word


def test_every_declared_category_has_a_sample(samples):
    """An analyzer that declares a category of its own needs an element of it here, so that its word is asked for."""
    held = {}
    for path in samples.iterdir():
        held.setdefault(get_analyzer(str(path)), set()).update(categories(path))
    declared = {(analyzer, category) for analyzer in get_analyzer_mapping().values()
                for category in vars(analyzer).get('DECLARATION_CATEGORIES', ())}
    assert declared
    assert not [(analyzer.__name__, category) for analyzer, category in declared if category not in held.get(analyzer, ())]


def test_no_word_means_two_categories(samples):
    """The singular of one category is no other category, and the table of words does not send it elsewhere."""
    every = set().union(*(categories(path) for path in samples.iterdir()))
    assert not [category for category in every if singular(category) != category and singular(category) in every]
    assert not [category for category in every if KIND_CATEGORIES.get(singular(category), category) != category]


def test_a_trait_is_what_the_language_calls_one(samples):
    """``--kind trait`` listed every language's interfaces, and in PHP, which has both, left the traits out. What the source
    calls a trait is one (BACK-3525): Rust's and Scala's are kept as interfaces, and still answer to that word too."""
    traits, found = [], set()
    for name in SAMPLES:
        rows, _ = ask(samples / name)
        lines = (samples / name).read_text(encoding='utf-8').split('\n')
        called = [row for row in rows if lines[row['line'] - 1].startswith('trait ')]
        for word in ('trait', 'traits', 'Trait'):
            assert ask(samples / name, '--kind', word)[0] == called, (name, word)
        assert ask(samples / name, '--where', 'kind!=trait')[0] == others(rows, called), name
        assert ask(samples / name, '--kind', 'interface')[0] == [row for row in rows if row['category'] == 'interfaces'], name
        found |= {name} if called else set()
        traits += called
    assert found == {'a.php', 'a.rs', 'a.scala'}
    together = [(row['name'], row['line']) for row in ask(samples, '--kind', 'trait')[0]]
    assert sorted(together) == sorted((row['name'], row['line']) for row in traits)


@pytest.mark.parametrize('word, category', KIND_CATEGORIES.items())
def test_a_word_of_the_table_lists_what_it_did(samples, word, category):
    held, _ = ask(samples, '--kind', category)
    kept_as = {'methods': {'functions'}, 'traits': {'traits', 'interfaces'}}.get(category, {category})
    assert held and {row['category'] for row in held} == kept_as
    assert ask(samples, '--kind', word) == (held, [])


def test_alternatives_and_a_name_beside_the_kind(samples):
    """``--kind enum`` with a name picks its files from an outline, another path than the full scan."""
    rust = samples / 'a.rs'
    everything, _ = ask(rust)
    held = [row for row in everything if row['category'] in ('enums', 'structs')]
    assert len(held) == 2
    for either in ('enum|struct', 'enum,struct', 'enums|struct', 'ENUM|structs'):
        assert ask(rust, '--kind', either) == (held, []), either
        assert ask(rust, '--where', f'kind!={either}') == (others(everything, held), []), either
    rows, (message,) = ask(rust, '--kind', 'enum|functoin')
    assert [row['category'] for row in rows] == ['enums'] and "has type 'functoin' (" in message
    named, _ = ask(samples, '--where', 'name=E', '--kind', 'enums')
    assert len(named) > 5
    assert ask(samples, '--where', 'name=E', '--kind', 'enum') == (named, [])
    assert ask(samples, '--where', 'name=E', '--where', 'kind!=struct', '--kind', 'enum') == (named, [])


@pytest.mark.parametrize('word, category', [*KIND_CATEGORIES.items(), ('enum', 'enums'), ('type', 'types'), ('query', 'queries'), ('Struct', 'structs')])
def test_a_word_beside_a_wildcard_is_still_a_kind(samples, word, category):
    """``kind=enu*|struct`` listed the enums, no struct, and a warning that nothing has type ``struct`` (BACK-3525)."""
    everything, _ = ask(samples)
    held, _ = ask(samples, '--kind', f'{category}|properties')
    beside, unknown = ask(samples, '--where', 'kind=prop*')
    assert beside and not unknown and len(held) > len(beside)
    for either in (f'{word}|prop*', f'prop*|{word}', f'prop*,{word}', f'{category}|prop*'):
        assert ask(samples, '--where', f'kind={either}') == (held, []), either
        assert ask(samples, '--where', f'kind!={either}') == (others(everything, held), []), either


@pytest.mark.parametrize('option', [('--kind', '{}'), ('--where', 'kind={}')], ids=['kind', 'where'])
def test_a_wildcard_reads_the_category_as_it_is_stored(samples, option):
    """A wildcard is no word: ``enu*`` finds ``enums`` and ``*num`` does not, which ``--kind`` read as ``*nums`` too. A
    misspelled word beside one is named as typed."""
    rust = samples / 'a.rs'

    def listed(kind):
        rows, unknown = ask(rust, option[0], option[1].format(kind))
        return [row['name'] for row in rows], [message.split(' (')[0] for message in unknown]

    assert listed('enu*') == listed('*nums') == (['E'], [])
    assert listed('*num') == ([], ["No scanned element has type '*num'"])
    assert listed('*num|structt') == ([], ["No scanned element has type '*num', 'structt'"])
    assert listed('enu*|functoin') == (['E'], ["No scanned element has type 'functoin'"])


def test_a_word_the_scan_has_no_category_for_is_still_named_as_typed(samples):
    python = samples / 'a.py'
    everything, _ = ask(python)
    for word in ('enum', 'enums', 'Functoin', 'functoin', 'enumses', 'clas'):
        rows, (message,) = ask(python, '--kind', word)
        assert not rows and f"has type '{word}' (types here: classes, functions, imports, methods)" in message
        rows, (message,) = ask(python, '--where', f'kind!={word}')
        assert rows == everything and f"has type '{word}' (" in message


@pytest.mark.parametrize('name', [*SAMPLES, *OFFICE])
def test_the_typed_outline_names_a_category_by_its_singular(samples, name):
    """``--typed`` counted a GraphQL file's queries as ``querie`` and called an XML element's children ``children``: it had a
    rule of its own for the singular (BACK-3530). A heading is a section there, and a table of the outline whose rows are no
    elements is not there (BACK-3539)."""
    path = (samples / name).as_posix()
    structure = json.loads(run(path, '--format', 'json').stdout)['structure']
    held = {category for category, rows in structure.items() if isinstance(rows, list) and any(isinstance(row, dict) for row in rows)}
    held -= {'a.xml': {'namespaces'}, 'a.csv': {'sample_rows'}}.get(name, set())
    assert held or name == 'redis.conf'  # no section and no key that INI has
    typed = json.loads(run(path, '--typed', '--format', 'json').stdout)
    counted = typed['stats'].keys() - {'total', 'roots', 'max_depth'}
    assert counted == {'section' if category == 'headings' else singular(category) for category in held}
    assert {row['category'] for row in typed['tree']} <= counted


@pytest.mark.parametrize('name', [*SAMPLES, *OFFICE])
def test_the_typed_outline_answers_for_every_analyzer(samples, name):
    """``reveal FILE.xml --typed`` exited 3 on a file with an element inside an element: the row's own ``children`` took the
    place of the ones the outline computes (BACK-3536)."""
    path = (samples / name).as_posix()
    shown, document = run(path, '--typed'), run(path, '--typed', '--format', 'json')
    assert (shown.returncode, shown.stderr, document.returncode, document.stderr) == (0, '', 0, '')
    answer = json.loads(document.stdout)
    assert len(answer['tree']) == answer['stats']['roots'] and answer['source'] == path
    assert f"Elements: {answer['stats']['total']} " in shown.stdout or not answer['tree'] and 'No structure available' in shown.stdout


@pytest.mark.parametrize('element_class', [TypedElement, PythonElement, MarkdownElement])
def test_a_row_does_not_replace_what_an_element_computes(element_class):
    """An analyzer's row may have any key: one named as a property or a method of the element is no value for it."""
    computed = {key: 'from the row' for key in dir(element_class) if not key.startswith('_')}
    kind = RevealType(name='t', extensions=[], scheme='t', element_class=element_class)
    typed = TypedStructure.from_analyzer_output({'things': [{**computed, 'name': 'N', 'line': 2, 'line_end': 3}]}, 'a.t', kind)
    assert typed.to_tree()['roots'][0]['path'] == 'N'


def test_every_kind_the_help_shows_is_one(samples):
    """``--kind async_function`` was an example in the shipped help; no analyzer has such a kind, so it listed nothing (BACK-3529)."""
    every = set().union(*(categories(path) for path in samples.iterdir()))
    accepted = every | {singular(category) for category in every} | {'KIND'}
    docs = Path(reveal.__file__).parent / 'docs'
    shown = {(page.name, word) for page in docs.rglob('*.md') for line in page.read_text(encoding='utf-8').split('\n')
             for _, words in re.findall(r"reveal ast [^#`]*?(--kind[ =]'?|kind!?=)([\w|,]+)", line) for word in re.split('[|,]', words)}
    assert len({word for _, word in shown}) > 3
    assert not {(page, word) for page, word in shown if word not in accepted}


@pytest.mark.parametrize('transport', ['api', 'mcp'])
def test_api_and_mcp_read_the_word_as_the_cli_does(samples, transport):
    path = (samples / 'a.rs').as_posix()

    def rows(term):
        if transport == 'api':
            from reveal import api
            return api.query('ast', path, where=[term])['results']
        from reveal.mcp_server import reveal_run
        return json.loads(reveal_run(['ast', path, '--where', term, '--format', 'json']))['results']

    if transport == 'mcp':
        pytest.importorskip('mcp')
    assert [row['name'] for row in rows('kind=enums')] == ['E']
    assert rows('kind=enum') == rows('kind=enums')
    assert rows('kind!=enum') == rows('kind!=enums')
