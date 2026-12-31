"""A file's name that holds a control character is printed in git's quoted form (BACK-3315).

A name may hold any byte but ``/`` and NUL. Printed as it is, an ESC reached the terminal and a newline began a line that
reads as a row of its own (``forged.py:1:def fake()``) in the listing, in ``--grep`` and in ``--format grep``. The name is
printed as git prints it, ``"esc\\033[31mred.py"``, and only when it needs that; JSON escapes already and holds the name.

Every command that reads a path is asked, in text and in every other line format it prints: a command that is not in the
table fails ``test_every_command_is_asked``. Windows cannot create these names, so there only the spelling is tested.
"""
import json
import os
import pickle
import re
import sqlite3
import subprocess
import sys

import pytest

from conftest import _run_reveal_in
from reveal.cli.invocation import COMMANDS

pytestmark = pytest.mark.cli
posix_names = pytest.mark.skipif(sys.platform == 'win32', reason='Windows refuses a control character in a file name')

ESC = 'test_esc\x1b[31mred.py'
NEWLINE = 'test_nl\nforged.py:1:def fake(): pass #.py'
QUOTED = {ESC: r'"test_esc\033[31mred.py"', NEWLINE: r'"test_nl\nforged.py:1:def fake(): pass #.py"'}
BODY = '''import os, json
from abc import ABC, abstractmethod
from unittest import mock
import plain
class Base(ABC):
    @abstractmethod
    def go(self): ...
def needle(a):
    try:
        os.environ["HOME"]; open("x","w").write("a")
    except:
        pass
    if a:
        for i in a:
            if i:
                for j in i:
                    if j:
                        for k in j:
                            if k: print(k)
    return needle(a)
def test_x():
    with mock.patch("plain.f"): needle(1)
'''
FORGED = re.compile(r'^\W*forged\.py', re.MULTILINE)

BOTH = (ESC, NEWLINE)
# (request, the names it must show, exit). ESC and NEWLINE stand for the names; an answer that shows none tests nothing.
DIRECTORY = [
    (['.'], BOTH, 0), (['.', '--files'], BOTH, 0), (['.', '--type', 'function'], BOTH, 0), (['.', '--grep', 'needle'], BOTH, 0),
    (['.', '--grep', 'needle', '--format', 'grep'], BOTH, 0),
    (['ast', '.'], BOTH, 0), (['ast', '.', '--format', 'grep'], BOTH, 0),
    (['calls', '.', '--callers', 'needle'], BOTH, 0), (['calls', '.', '--callees', 'needle'], BOTH, 0),
    (['calls', '.', '--sort=-callers'], BOTH, 0),
    (['check', '.'], BOTH, 1), (['check', '.', '--format', 'grep'], BOTH, 1),
    (['contracts', '.'], BOTH, 0),
    (['imports', '.', '--importers'], BOTH, 0), (['imports', '.', '--unused'], BOTH, 0),
    (['metrics', '.'], BOTH, 0), (['metrics', '.', '--view', 'hotspots'], BOTH, 0),
    (['pack', '.'], BOTH, 0), (['pack', '.', '--architecture'], BOTH, 0), (['pack', '.', '--content'], BOTH, 0),
    (['patches', '.'], BOTH, 0), (['surface', '.'], BOTH, 0),
    (['imports', '.'], (), 0), (['markdown', 'docs'], (), 0), (['overview', '.'], (), 0), (['git', '.'], (), 0),
]
FILE = [
    (['{}'], 0), (['{}', '--outline'], 0), (['{}', '--typed'], 0), (['{}', '--meta'], 0), (['{}', '--format', 'grep'], 0),
    (['{}', 'needle'], 0), (['{}', 'needle', '--format', 'grep'], 0), (['{}', ':3-5'], 0), (['{}', '--grep', 'needle'], 0),
    (['{}', '--grep', 'needle', '--format', 'grep'], 0),
    (['{}', 'nosuch'], 2), (['check', '{}'], 1), (['check', '{}', '--format', 'grep'], 1), (['ast', '{}'], 0),
    (['git', '{}', '--view', 'history'], 0), (['git', '{}', '--view', 'blame'], 0),
    (['diff', 'plain.py', '{}'], 0), (['imports', '{}', '--unused'], 0),
    (['{}', '--show-ast'], 0), (['{}', '--decorator-stats'], 0), (['help://capabilities/{}'], 0), (['overview', '{}'], 0),
]
MISSING = [['{}'], ['check', '{}'], ['ast', '{}'], ['imports', '{}'], ['diff', 'plain.py', '{}'], ['health', '{}'], ['@{}'],
           ['json', '{}'], ['markdown', '{}'], ['git', '{}']]
# What a command answers about is not a file of the tree, or its target is a file only a noun of its own reads (OTHER).
NOT_A_TREE = {'health', 'xlsx', 'claude', 'codex', 'help', 'dev', 'offline', 'env'}
OTHER = {'json': 'data\x1b.json', 'sqlite': 'data\x1b.db'}
DOCUMENT = 'docs/a\x1b.md'


def shown(run):
    """What a reader sees; Windows' own line ends are not a control character of ours."""
    return (run.stdout + run.stderr).replace('\r\n', '\n')


def assert_clean(run):
    text = shown(run)
    assert not re.search('[\x00-\x08\x0b-\x1f\x7f]', text), ascii(text[:600])
    assert not FORGED.search(text), text[:600]


@pytest.fixture(scope='module')
def tree(tmp_path_factory):
    root = tmp_path_factory.mktemp('names')
    for name in ('plain.py', ESC, NEWLINE):
        (root / name).write_text(BODY, encoding='utf-8')
    (root / 'docs').mkdir()
    (root / DOCUMENT).write_text('---\nrelated: ["b\\x1b.md"]\n---\n# needle\n[x](gone.md)\n', encoding='utf-8')
    (root / OTHER['json']).write_text('{"key": [1, 2]}\n', encoding='utf-8')
    base = sqlite3.connect(root / OTHER['sqlite'])
    base.execute('create table t (a integer)')
    base.commit()
    base.close()
    git = ['git', '-C', str(root), '-c', 'user.name=a', '-c', 'user.email=a@example.com']
    subprocess.run([*git, 'init', '-q'], check=True, timeout=60)
    subprocess.run([*git, 'add', '.'], check=True, timeout=60)
    subprocess.run([*git, 'commit', '-qm', 'x'], check=True, timeout=60)
    return root


def test_every_command_is_asked():
    asked = {request[0] for request, *_ in DIRECTORY + FILE} | set(OTHER)
    assert not (set(COMMANDS) - asked - NOT_A_TREE), 'a command that reads a path is not asked here'


@posix_names
@pytest.mark.parametrize('request_, names, code', DIRECTORY, ids=lambda value: ' '.join(value) if isinstance(value, list) else '')
def test_a_tree(tree, request_, names, code):
    run = _run_reveal_in(tree, *request_)
    assert code is None or run.returncode == code, shown(run)[:600]
    assert_clean(run)
    for name in names:
        assert QUOTED[name] in run.stdout, run.stdout[:1500]


@posix_names
@pytest.mark.parametrize('name', BOTH, ids=['esc', 'newline'])
@pytest.mark.parametrize('request_, code', FILE, ids=lambda value: ' '.join(value) if isinstance(value, list) else '')
def test_a_file(tree, request_, code, name):
    run = _run_reveal_in(tree, *[word.format(name) for word in request_])
    assert run.returncode == code, shown(run)[:600]
    assert_clean(run)
    assert QUOTED[name][1:-1] in shown(run), shown(run)[:1500]


@pytest.mark.parametrize('request_', MISSING, ids=' '.join)
def test_a_name_that_is_not_there_is_quoted_in_the_error(tree, request_):
    if sys.platform == 'win32' and request_[0] == 'git':
        pytest.skip('git on Windows rejects the argument before reveal names it')
    run = _run_reveal_in(tree, *[word.format('nosuch\x1b\nforged.py') for word in request_])
    assert run.returncode in (2, 3), shown(run)[:600]
    assert_clean(run)
    assert r'nosuch\033\nforged.py' in shown(run), shown(run)[:600]


@posix_names
@pytest.mark.parametrize('noun', OTHER)
def test_a_noun_with_a_file_of_its_own(tree, noun):
    run = _run_reveal_in(tree, noun, OTHER[noun])
    assert run.returncode == 0, shown(run)[:600]
    assert_clean(run)


@posix_names
@pytest.mark.parametrize('rest', [[], ['needle'], ['--links'], ['--links', '--format', 'grep'], ['--related'], ['--related', '--format', 'grep'], ['--related', '--related-flat'], ['--outline'], ['--code'],
                                  ['--section', 'needle', '--format', 'grep'], ['--validate-schema', 'beth']], ids=' '.join)
def test_a_document(tree, rest):
    run = _run_reveal_in(tree, DOCUMENT, *rest)
    assert_clean(run)
    assert r'a\033.md' in shown(run) or rest == ['--code'] or '--related-flat' in rest, shown(run)[:600]
    if '--related' in rest:
        assert r'b\033.md' in run.stdout, run.stdout


@posix_names
def test_a_file_at_a_revision(tree):
    for request in ([f'git://{ESC}@HEAD'], ['git', f'git://{ESC}@HEAD']):
        run = _run_reveal_in(tree, *request)
        assert_clean(run)
        assert QUOTED[ESC] in shown(run), shown(run)[:600]


@posix_names
def test_a_list_of_files(tree):
    for request in (['--stdin'], ['--stdin', '--grep', 'needle'], ['check', '--stdin'], ['--stdin', '--validate-schema', 'beth']):
        run = _run_reveal_in(tree, *request, stdin=f'{ESC}\n{DOCUMENT}\nzz\x1b.py\n')
        assert_clean(run)
        assert r'a\033.md' in shown(run) and r'zz\033.py' in shown(run), shown(run)[:600]


@posix_names
def test_a_grep_row_is_the_quoted_name_then_the_line(tree):
    """One hit is one line, and the row is the name, the line and the text: exactly these."""
    rows = _run_reveal_in(tree, '.', '--grep', 'def needle', '--format', 'grep').stdout.splitlines()
    assert sorted(rows) == sorted(f'{name}:8:def needle(a):' for name in ['plain.py', *QUOTED.values()])


@posix_names
def test_a_file_of_a_folder_is_quoted_whole(tmp_path):
    (tmp_path / 'a\tb').mkdir()
    (tmp_path / 'a\tb' / 'x "y" é.py').write_text('def needle(): pass\n', encoding='utf-8')
    grep = _run_reveal_in(tmp_path, '.', '--grep', 'needle', '--format', 'grep')
    assert grep.stdout.splitlines() == [r'"a\tb/x \"y\" é.py":1:def needle(): pass']
    listing = _run_reveal_in(tmp_path, '.').stdout
    assert r'"a\tb"/' in listing and '── x "y" é.py' in listing, listing


@posix_names
def test_control_json_holds_the_name_itself(tree):
    rows = json.loads(_run_reveal_in(tree, 'ast', '.', '--format', 'json').stdout)['results']
    assert {ESC, NEWLINE, 'plain.py'} == {row['file'] for row in rows}
    entries = json.loads(_run_reveal_in(tree, '.', '--format', 'json').stdout)['entries']
    assert {ESC, NEWLINE} <= {entry['name'] for entry in entries}
    failed = json.loads(_run_reveal_in(tree, ESC, 'nosuch', '--format', 'json').stdout)
    assert failed['source'] == ESC and ESC in failed['error']


@posix_names
def test_control_a_files_content_is_printed_as_it_is(tmp_path):
    """The policy is for names: the text of a file is data and is not rewritten, even where it spells a name of the tree."""
    (tmp_path / 'x\n    y.py').write_text('def f():\n    x\n    y.py\n', encoding='utf-8')
    run = _run_reveal_in(tmp_path, 'x\n    y.py', 'f')
    assert re.search(r'x\n\s*\d*\s*y\.py', run.stdout), run.stdout


@posix_names
def test_a_name_inside_a_finding(tmp_path):
    """M102 names the module by its folders, in its message and in the excerpt: neither begins a line."""
    package = tmp_path / 'm\nforged.py:1:x'
    package.mkdir()
    for folder in (tmp_path, package):
        (folder / '__init__.py').write_text('', encoding='utf-8')
    (package / 'c.py').write_text('import os\n\n\ndef f():\n    return os\n', encoding='utf-8')
    for form in ('text', 'grep'):
        run = _run_reveal_in(tmp_path, 'check', '.', '--select', 'M102', '--severity', 'low', '--format', form)
        assert 'M102' in run.stdout and r'm\nforged.py:1:x' in run.stdout, run.stdout
        assert_clean(run)


def test_a_name_a_pool_worker_found_is_quoted_by_the_parent():
    """A row crosses the pool as a pickle; the parent, which prints it, has not met its names."""
    from reveal.utils import shown_names
    from reveal.utils.posix import to_posix
    row = pickle.dumps({'file': to_posix('d/esc\x1b.py'), 'name': 'plain'})
    shown_names._noted.clear()
    assert shown_names.shown_names(pickle.loads(row)) == {'file': r'"d/esc\033.py"', 'name': 'plain'}


@pytest.mark.parametrize('name, printed', [
    ("a b'c.py", "a b'c.py"), ('café.py', 'café.py'), ('a"b.py', 'a"b.py'), ('\u202e.py', '\u202e.py'),
    ('a\x1b[0m.py', r'"a\033[0m.py"'), ('\x7f\x01', r'"\177\001"'), ('\a\b\t\n\v\f\r', r'"\a\b\t\n\v\f\r"'),
    ('é"\n', r'"é\"\n"'), ('bad\udcff.py', r'"bad\377.py"'), ('\n\\', r'"\n\\"')], ids=ascii)
def test_the_form_is_gits(name, printed):
    from reveal.utils.shown_names import quoted_name
    assert quoted_name(name) == printed


@posix_names
@pytest.mark.skipif(sys.platform == 'darwin', reason='APFS refuses a name that is not UTF-8')
@pytest.mark.parametrize('request_', [['.'], ['ast', '.'], ['.', '--grep', 'needle', '--format', 'grep'], ['check', '.']], ids=' '.join)
def test_a_name_that_is_not_utf8(tmp_path, request_):
    """Each byte that is no UTF-8 is its octal, as git writes it: the whole folder's answer ended in a traceback."""
    with open(os.path.join(os.fsencode(tmp_path), b'bad\xff.py'), 'w', encoding='utf-8') as file:
        file.write('def needle():\n    try:\n        return 1\n    except:\n        pass\n')
    run = subprocess.run([sys.executable, '-m', 'reveal', *request_], cwd=tmp_path, capture_output=True, timeout=120,
                         env={**os.environ, 'PYTHONIOENCODING': 'utf-8', 'PYTHONPATH': os.pathsep.join(sys.path)})
    assert run.returncode == (1 if request_[0] == 'check' else 0), run.stderr[-600:]
    assert rb'"bad\377.py"' in run.stdout, run.stdout


@posix_names
def test_the_mcp_tools(tree, monkeypatch):
    from reveal import mcp_server
    monkeypatch.chdir(tree)
    index = ['calls', '.', '--callers', 'needle']  # asked twice: the second answers from the first request's index
    for answer in (mcp_server.reveal_run(index), mcp_server.reveal_run(index), mcp_server.reveal_structure('.'), mcp_server.reveal_grep('.', 'needle'), mcp_server.reveal_run(['ast', '.']),
                   mcp_server.reveal_structure(ESC), mcp_server.reveal_element(ESC, 'nosuch')):
        assert '\x1b' not in answer and not FORGED.search(answer), ascii(answer[:600])
        assert QUOTED[ESC][1:-1] in answer, answer[:600]
