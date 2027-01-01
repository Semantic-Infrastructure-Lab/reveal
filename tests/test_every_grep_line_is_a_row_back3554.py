"""Every line ``--format grep`` prints on stdout is a row, ``path:line:text``, in every view that takes it (BACK-3554).

A heading, a notice, a blank line or a line that only continues the row above met a script that splits at ``:``, and the lines
freeze at 1.0. A notice goes to stderr. What has no line in a file has its noun's own row (``FORMS``). The requests are held
against the registries: a new file type, a new option of the file view or a new command that takes the format is asked too.
"""
import re

import pytest

from conftest import _run_reveal_in, production_schemes
from outline_samples import EXTENSIONS, sample_name, write_samples
from reveal.adapters.registry import get_adapter_class
from reveal.cli.invocation import COMMANDS
from reveal.cli.routing.formats import declared_output_formats
from reveal.cli.routing.path_reads import PATH_READERS, PathTarget

pytestmark = pytest.mark.cli

ROW = re.compile(r'[^\n]+?:\d+:[^\n]*')
# The nouns whose answers name no line: an environment variable is in no file, and a front matter query answers with files,
# pairs of files, or a value and its count.
FORMS = {'env': re.compile(r'env://[^:\n]+:[^\n]*'), 'markdown': re.compile(r'[^\n]+(\t[^\n]+)?')}

FILES = {
    'ok.py': 'import os\n\n\nclass K:\n    def m(self):\n        return 1\n\n\ndef f(a):\n    return a\n',
    'bad.py': 'import os\n\ndef f(:\n    return 1\n\ndef g():\n    pass\n',
    'big.py': 'def one():\n    pass\n' + ''.join(f'X{i} = {i}\n' for i in range(300)),
    'wrapped.py': 'from os import (\n    path,\n    sep)\n\n\ndef f(a,\n      b):\n    pass\n',
    'flat.py': 'x = 1\ny = 2\n', 'empty.py': '', 'long.txt': 'line\n' * 80, 'plain.txt': 'hello\n\nworld\n',
    'a.h': 'class A { public: int x(); };\n',
    'a.md': ('---\ntitle: |\n  b.md\n  two\nrelated:\n  - gone.md\n  - path: sub/b.md\n---\n# T\n[a](http://x.com/1) `split\ncode`\n\n'
             '```python\nx = 1\n```\n\n```\n\nblank first\n```\n\n' + ' '.join(f'`c{i}`' for i in range(12)) + '\n'),
    'sub/b.md': '---\nsee_also: c.md\n---\n# B\n', 'sub/c.md': '# C\n',
    'many.md': '# T\n' + ''.join(f'## S{i}\n### a\n' for i in range(40)),
    'none.md': '# only\n', 'split.md': '# `a\nb`\n\nSetext\nhead\n===\n',
    'a.html': ('<!DOCTYPE html>\n<html lang="en"><head><title>P\nq</title>\n<meta name="d" content="e">\n<script src="a.js"></script>\n'
               '<script>var x = 1;\nvar y;</script>\n<link rel="stylesheet" href="s.css">\n<style>p {}</style>\n</head><body>\n'
               '<nav id="top"><a href="ht\ntp://x.com">f</a></nav>\n<main class="wide"><form action="/go"><input name="q"></form></main>\n</body></html>\n'),
    'bare.html': '<p>x</p>\n',
    'a.csv': 'a,b\n1,2\n"3\n3",4\n\n5,6\n', 'head.csv': 'a,b\n', 'void.csv': '',
    'a.xml': '<r xmlns:x="u">\n<a k="1">t</a>\n<x:b>\n<c><d/></c>\n</x:b>\n</r>\n',
    'site.conf': 'http {\n  server {\n    listen 80;\n    server_name a.com;\n  }\n}\n',
    'open.conf': 'http {\n  server {\n    listen 80;\n    server_name a.com;\n  }\n',
    'a.sql': 'CREATE TABLE "a\nb" (id int);\n',
    'a.jsonl': '{"type": "user"}\n\n{"b": 2}\n',
}


@pytest.fixture(scope='module')
def tree(tmp_path_factory):
    root = tmp_path_factory.mktemp('rows')
    (root / 'sub').mkdir()
    for name, text in FILES.items():
        (root / name).write_text(text, encoding='utf-8', newline='\n')
    (root / 'samples').mkdir()
    (root / 'loose.ini').write_text('port 1\n', encoding='utf-8')
    write_samples(root / 'samples')
    return root


def grep(tree, *request, stdin=None):
    return _run_reveal_in(tree, *request, '--format', 'grep', stdin=stdin)


def rows_of(run, form=ROW):
    """The lines of stdout, each held to *form*."""
    lines = run.stdout.split('\n')
    assert lines.pop() == '', ascii(run.stdout[-200:])
    assert [line for line in lines if not form.fullmatch(line)] == []
    return lines


OUTLINES = [[], ['--outline'], ['--typed'], ['--all'], ['--max-items', '1']]


@pytest.mark.parametrize('view', OUTLINES, ids=' '.join)
@pytest.mark.parametrize('name', FILES)
def test_an_outline(tree, name, view):
    run = grep(tree, name, *view)
    assert run.returncode == 0, run.stderr
    rows_of(run)


@pytest.mark.parametrize('ext', EXTENSIONS)
def test_the_outline_of_every_file_type(tree, ext):
    name = f'samples/{sample_name(ext)}'
    if (tree / name).exists():
        for view in OUTLINES[:3]:
            run = grep(tree, name, *view)
            assert run.returncode == 0, run.stderr
            assert rows_of(run) or run.stderr.strip(), f'{view}: nothing said'


# option of the file view -> the requests that turn it on.
VIEWS = {
    'links': [['a.md', '--links'], ['a.html', '--links']], 'link_type': [['a.md', '--link-type', 'external']],
    'broken_only': [['a.md', '--broken-only']], 'domain': [['a.md', '--domain', 'x.com']],
    'code': [['a.md', '--code']], 'language': [['a.md', '--language', 'python']], 'inline': [['a.md', '--code', '--inline']],
    'related': [['a.md', '--related'], ['none.md', '--related']], 'related_all': [['a.md', '--related-all']],
    'related_flat': [['a.md', '--related', '--related-flat']], 'related_limit': [['a.md', '--related-all', '--related-limit', '1']],
    'related_depth': [['a.md', '--related', '--related-depth', '2']],
    'metadata': [['a.html', '--metadata']], 'semantic': [['a.html', '--semantic', 'all'], ['bare.html', '--semantic', 'all']],
    'scripts': [['a.html', '--scripts', 'all']], 'styles': [['a.html', '--styles', 'all']],
    'outline': [['ok.py', '--outline'], ['many.md', '--outline']], 'typed': [['ok.py', '--typed']],
    'filter': [['ok.py', '--typed', '--filter', 'class'], ['ok.py', '--typed', '--filter', 'zz']],
    'section': [['a.md', '--section', 'T']], 'frontmatter': [['a.md', '--frontmatter']],
    'head': [['a.csv', '--head', '1'], ['ok.py', '--head', '1']], 'tail': [['a.csv', '--tail', '1']], 'range': [['a.csv', '--range', '2-3']],
    'depth': [['many.md', '--depth', '1']], 'all': [['a.md', '--all']], 'max_items': [['a.csv', '--max-items', '1']],
    'max_snippet_chars': [['a.md', '--code', '--max-snippet-chars', '5']], 'server_name': [['site.conf', '--server-name', 'a.com']],
    'fallback': [['flat.py', '--fallback', 'off']],
}
# Every answer reads these, and none of them changes what a row is.
ANSWER_WIDE = {'format', 'output', 'copy', 'provenance', 'perf', 'breadcrumbs'}


def test_every_option_of_the_file_view_is_asked():
    class Given:  # every option is given, so that a reader that asks for a companion finds it
        def __getattr__(self, name):
            return False if name == 'related_all' else True
    targets = [PathTarget('file', suffix=suffix, typed=typed) for suffix in ('.py', '.md', '.html', '.conf') for typed in (False, True)]
    read = {dest for dest, reader in PATH_READERS.items() if any(reader.where(target, Given()) for target in targets)}
    assert read - set(VIEWS) - ANSWER_WIDE == set()


@pytest.mark.parametrize('request_', [request for requests in VIEWS.values() for request in requests], ids=' '.join)
def test_a_view(tree, request_):
    run = grep(tree, *request_)
    assert run.returncode == 0, run.stderr
    rows_of(run)


NOUNS = {
    'ast': [['ast', '.'], ['ast', 'wrapped.py'], ['ast', 'bad.py'], ['ast', 'ok.py', '--reveal-type', 'a'],
            ['ast', '.', '--view', 'dict-heatmap'], ['ast', '.', '--view', 'dict-schemas'], ['ast', 'ok.py', '--where', 'name=zz']],
    'check': [['check', '.', '--severity', 'low'], ['check', 'bad.py'], ['check', 'flat.py'], ['check', 'a.md', '--severity', 'low']],
    'env': [['env'], ['env', 'TWO_LINES']],
    'markdown': [['markdown', '.'], ['markdown', '.', '--view', 'links'], ['markdown', '.', '--backlinks', 'a.md'],
                 ['markdown', '.', '--view', 'aggregate', '--field', 'title'], ['markdown', '.', '--view', 'lint']],
}


def test_every_command_that_takes_the_format_is_asked():
    takes = {name for name in production_schemes() if 'grep' in (declared_output_formats(get_adapter_class(name)) or ())}
    takes |= {name for name, spec in COMMANDS.items() if 'grep' in (spec.formats or ())}
    assert takes == set(NOUNS)


@pytest.mark.parametrize('request_', [request for requests in NOUNS.values() for request in requests], ids=' '.join)
def test_a_noun(tree, monkeypatch, request_):
    monkeypatch.setenv('TWO_LINES', 'one\ntwo')
    run = grep(tree, *request_)
    assert run.returncode in (0, 1, 3), run.stderr
    rows_of(run, FORMS.get(request_[0], ROW))


@pytest.mark.parametrize('request_', [
    ['ok.py', 'f'], ['ok.py', 'K.m'], ['ok.py', ':2'], ['ok.py', ':1-3'], ['ok.py', '@1'], ['bad.py', 'g'], ['a.md', 'T'], ['many.md', 'T'],
    ['a.csv', '2'], ['a.csv', ':1'], ['a.xml', 'a'], ['site.conf', 'a.com'], ['ok.py', 'f', '--head', '1'], ['.', '--grep', 'a'],
    ['bad.py', '--grep', 'zz'],
], ids=' '.join)
def test_an_element_and_a_search(tree, request_):
    run = grep(tree, *request_)
    assert run.returncode == 0, run.stderr
    assert rows_of(run) or 'zz' in request_


@pytest.mark.parametrize('request_, listed', [
    (['--stdin'], 'ok.py\nbad.py\nopen.conf\na.html\nempty.py\ngone.py\n'), (['--stdin', '--related'], 'a.md\n'),
    (['check', '--stdin', '--severity', 'low'], 'ok.py\nbad.py\ngone.py\n'),
    (['--stdin', '--validate-schema', 'session'], 'a.md\nsub/b.md\ngone.md\nok.py\n'),
], ids=lambda value: ' '.join(value) if isinstance(value, list) else '')
def test_a_list(tree, request_, listed):
    assert rows_of(grep(tree, *request_, stdin=listed))


EXACT = {
    ('ok.py', 'f'): ['ok.py:9:def f(a):', 'ok.py:10:    return a'],
    ('ok.py', '--outline'): ['ok.py:1:import os', 'ok.py:5:K.m(self)', 'ok.py:9:f(a)', 'ok.py:4:K'],
    ('ok.py', '--typed', '--filter', 'class'): ['ok.py:4:K'],
    ('wrapped.py',): ['wrapped.py:1:from os import ( path, sep)', 'wrapped.py:6:f(a, b)'],
    ('flat.py',): ['flat.py:1:x = 1', 'flat.py:2:y = 2'],
    ('plain.txt',): ['plain.txt:1:hello', 'plain.txt:2:', 'plain.txt:3:world'],
    ('a.md', '--code'): ['a.md:13:x = 1', 'a.md:17:'],
    ('a.md', '--related'): ['a.md:9:T', 'a.md:6:gone.md:MISSING', 'a.md:7:sub/b.md:EXISTS'],
    ('a.md', '--related', '--related-depth', '2'): ['a.md:9:T', 'a.md:6:gone.md:MISSING', 'a.md:7:sub/b.md:EXISTS', 'sub/b.md:2:c.md:EXISTS'],
    ('a.html', '--scripts', 'all'): ['a.html:5:[external] a.js', 'a.html:6:[inline] var x = 1; var y;...'],
    ('a.html', '--styles', 'all'): ['a.html:8:[external] s.css', 'a.html:9:[inline] p {}...'],
    ('a.html', '--semantic', 'navigation'): ['a.html:11:<nav>'],
    ('a.html', '--links'): ['a.html:11:ht tp://x.com'],
    ('a.csv',): ['a.csv:1:a', 'a.csv:1:b', 'a.csv:2:1,2', 'a.csv:3:"3 3",4', 'a.csv:6:5,6'],
    ('a.csv', '--head', '1'): ['a.csv:1:a', 'a.csv:1:b', 'a.csv:2:1,2'],
    ('a.csv', '2'): ['a.csv:3:"3', 'a.csv:4:3",4'],
    ('head.csv',): ['head.csv:1:a', 'head.csv:1:b'],
    ('a.xml',): ['a.xml:2:a', 'a.xml:3:b', 'a.xml:4:c'],
    ('a.sql',): ['a.sql:1:"a b"'],
    # The count of records is a heading over them, at no line of the file.
    ('a.jsonl',): ['a.jsonl:1:user #1', 'a.jsonl:3:record #2'],
    ('a.jsonl', '--outline'): ['a.jsonl:1:user #1', 'a.jsonl:3:record #2'],
    ('a.jsonl', '--max-items', '1'): ['a.jsonl:1:user #1'],
    ('a.jsonl', '--typed'): ['a.jsonl:1:user #1', 'a.jsonl:3:record #2'],
}


@pytest.mark.parametrize('request_', EXACT, ids=' '.join)
def test_the_rows(tree, request_):
    assert grep(tree, *request_).stdout.split('\n') == [*EXACT[request_], '']


def test_every_inline_snippet_has_its_row(tree):
    """Text shows ten; grep, which holds rows for another program, had the same ten and a line that said so."""
    rows = rows_of(grep(tree, 'a.md', '--code', '--inline'))
    assert [row.rpartition(':')[2] for row in rows[2:]] == ['split code', *(f'c{i}' for i in range(12))]


@pytest.mark.parametrize('request_, said', [
    (['bad.py'], 'Parse recovered from syntax'), (['bad.py', '--outline'], 'Parse recovered from syntax'), (['open.conf'], 'Braces do not balance'),
    (['big.py'], 'Partial outline'), (['a.h'], 'Note: The outline lists definitions only'), (['empty.py'], '(empty file)'),
    (['long.txt'], 'No structure available (80 lines)'), (['head.csv'], 'Empty CSV file'), (['void.csv'], 'appears to be empty'),
    (['loose.ini'], 'Empty or invalid configuration file'), (['a.html'], 'prints no row'), (['a.html', '--metadata'], 'prints no row'),
    (['ok.py', '--typed', '--filter', 'zz'], "No elements matching filter 'zz'"),
], ids=lambda value: ' '.join(value) if isinstance(value, list) else '')
def test_a_notice_is_said_on_stderr(tree, request_, said):
    run = grep(tree, *request_)
    assert run.returncode == 0 and said in run.stderr and said not in run.stdout, (run.stdout[:300], run.stderr[:300])


@pytest.mark.parametrize('request_, line', [
    (['bad.py'], '⚠️  Parse recovered from syntax'), (['a.md', '--code'], '  Python (1 blocks):'), (['a.html'], 'Title: P'),
    (['a.html', '--scripts', 'all'], '  :5      [external] a.js'), (['ok.py', 'f'], 'ok.py:9-10 | f'), (['a.csv'], '  1. a=1, b=2'),
    (['a.csv', '2'], 'a.csv | row 2'), (['a.md', '--code', '--inline'], '    ... and 3 more'), (['flat.py'], 'File: flat.py (12B, 2 lines)'),
], ids=lambda value: ' '.join(value) if isinstance(value, list) else '')
def test_control_text_prints_what_it_did(tree, request_, line):
    assert line in _run_reveal_in(tree, *request_).stdout


def test_typed_rows_say_on_stderr_what_the_view_does_not_read(tree):
    """``--typed`` reads Python's element kinds only: beside the rows of another language that is a notice, not a row."""
    run = grep(tree, 'a.sql', '--typed')
    assert rows_of(run) == ['a.sql:1:"a b"']
    assert '⚠ W-CAP-1: --typed: Python-specific element semantics apply to Python only' in run.stderr, run.stderr
    assert 'W-CAP-1' not in grep(tree, 'ok.py', '--typed').stderr
