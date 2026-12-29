"""Every main-parser flag, against every path-read view, is read, refused or the view's own selector (BACK-3046).

``reveal PATH FLAG`` used to print ``Note: FLAG has no effect on ...`` and exit 0 for a flag its view never reads
(``--links`` on a Python file, ``--exclude`` on a file, ``--server-name`` on a directory), which an agent reading the exit
code never saw. Since the 1.0 ruling (consistency over past consumers) such a flag exits 2 naming what reads it, from
the declarations in ``reveal/cli/routing/path_reads.py``.

The matrix is generated from the parser, not listed by hand: a flag added to the parser that a view neither reads nor
refuses fails ``test_no_flag_is_noted_and_ignored``, so it has to be declared in ``PATH_READERS``.
"""
import pytest

from conftest import _run_reveal_direct

from reveal.cli.parser import create_argument_parser
from reveal.cli.routing import path_reads
from reveal.cli.routing.path_reads import PATH_READERS, PathTarget

# The flags that choose which answer a path read gives. Two of them together (``--files --meta``) still note the one
# that lost; that is the next task (BACK-3047), so a flag that is one of these is judged alone, not beside another.
VIEW_SELECTORS = frozenset({'meta', 'files', 'grep', 'name', 'type', 'sort', 'show_ast', 'decorator_stats'})
# Flags read by a view a path read can take only with a companion this matrix does not build.
COMPANIONS = frozenset({'asc', 'desc'})
# 'x' is no range, so every view refuses the value first; tests/test_file_slicing_back1548.py tries real ones.
UNTRIED = frozenset({'range'})

ARGS = {'since': '2020-01-01', 'until': '2030-01-01'}

SHAPES = {  # name -> (argv template, the PathTarget it is)
    'tree': (['{d}'], 'tree', 'dir'),
    'files': (['{d}', '--files'], 'files', 'dir'),
    'meta': (['{d}', '--meta'], 'meta', 'dir'),
    'dir-grep': (['{d}', '--grep', 'f'], 'grep', 'dir'),
    'dir-name': (['{d}', '--name', 'f'], 'ast', 'dir'),
    'py': (['{d}/a.py'], 'file', '.py'),
    'py-grep': (['{d}/a.py', '--grep', 'f'], 'grep', '.py'),
    'py-typed': (['{d}/a.py', '--typed'], 'file', '.py'),
    'py-name': (['{d}/a.py', '--name', 'f'], 'ast', '.py'),
    'element': (['{d}/a.py', 'f'], 'element', '.py'),
    'md': (['{d}/r.md'], 'file', '.md'),
    'html': (['{d}/p.html'], 'file', '.html'),
    'conf': (['{d}/n.conf'], 'file', '.conf'),
}


@pytest.fixture(scope='module')
def tree(tmp_path_factory):
    root = tmp_path_factory.mktemp('declared')
    d = root / 'd'
    d.mkdir()
    (d / 'a.py').write_text('def f():\n    return 1\n\n\ndef g():\n    return f()\n', encoding='utf-8')
    (d / 'r.md').write_text('---\ntitle: T\n---\n# H\n\ntext [a](http://x.com) and [b](nope.md)\n', encoding='utf-8')
    (d / 'p.html').write_text('<html><head><title>t</title></head><body><h1>x</h1></body></html>', encoding='utf-8')
    (d / 'n.conf').write_text('server { listen 80; server_name x.com; }\n', encoding='utf-8')
    return d


def _flags():
    """(dest, spelling, argv) of every main-parser option with a spelling a path read can be given."""
    seen = {}
    for action in create_argument_parser('test')._actions:
        if not action.option_strings or action.dest in ('help', 'version') or action.dest in seen:
            continue
        spelling = next((s for s in action.option_strings if s.startswith('--')), action.option_strings[0])
        if action.nargs == 0:
            value = []
        elif action.choices:
            value = [str(next(iter(action.choices)))]
        elif action.dest in ARGS:
            value = [ARGS[action.dest]]
        elif action.type is int or action.dest in ('depth', 'head', 'tail', 'max_entries', 'dir_limit', 'limit'):
            value = ['1']
        else:
            value = ['x']
        seen[action.dest] = (spelling, [spelling, *value])
    return seen


FLAGS = _flags()


def _target(shape_name, tree):
    template, view, kind = SHAPES[shape_name]
    argv = [part.format(d=tree) for part in template]
    suffix = '' if kind == 'dir' else kind
    return argv, PathTarget(view=view, is_dir=kind == 'dir', suffix=suffix, typed='--typed' in template)


def _problems(dest, tree, readers):
    """What is wrong with *dest* on each shape, given the declarations *readers*; empty when it is read or refused."""
    spelling, argv = FLAGS[dest]
    problems = []
    for name in SHAPES:
        base, target = _target(name, tree)
        if dest in VIEW_SELECTORS | UNTRIED or (dest in COMPANIONS and target.view == 'ast'):
            continue
        run = _run_reveal_direct(*base, *argv)
        reader = readers.get(dest)
        if reader is not None and not reader.where(target, _Given(dest, argv, base)):
            if run.returncode != 2 or spelling not in run.stderr:  # this route's or an older guard's refusal
                problems.append(f'{name}: {spelling} should exit 2 naming its readers, got {run.returncode}: '
                                f'{run.stderr.strip()[:140]}')
        elif run.returncode == 0 and 'has no effect' in run.stderr and dest not in ('all', 'breadcrumbs'):
            problems.append(f'{name}: {spelling} is noted and ignored, exit 0: {run.stderr.strip()[:140]}')
        elif reader is not None and 'is not read by' in run.stderr and spelling in run.stderr:
            problems.append(f'{name}: {spelling} is declared read here but refused: {run.stderr.strip()[:140]}')
    return problems


class _Given:
    """The parsed flags a Reader's ``where`` may consult, built from the argv the matrix runs."""

    def __init__(self, dest, argv, base):
        self.extract = 'x' if dest == 'extract' else None
        self.diagnose = dest == 'diagnose'
        self.typed = '--typed' in base


@pytest.mark.expects_refusal  # the removed spellings are refused in-process, which is the point
@pytest.mark.parametrize('dest', sorted(FLAGS))
def test_no_flag_is_noted_and_ignored(dest, tree):
    """A flag a view does not read exits 2 naming what does; one it reads answers; never 'has no effect' with exit 0."""
    assert not _problems(dest, tree, PATH_READERS)


@pytest.mark.expects_refusal
def test_a_flag_missing_from_the_declarations_is_caught(tree, monkeypatch):
    """The negative control: with ``--links`` undeclared the matrix reports it noted and ignored, exit 0."""
    monkeypatch.delitem(PATH_READERS, 'links')
    problems = _problems('links', tree, PATH_READERS)
    assert any('is noted and ignored' in problem for problem in problems), problems


def test_every_declared_flag_is_a_parser_flag():
    assert set(PATH_READERS) <= set(FLAGS), set(PATH_READERS) - set(FLAGS)
    assert path_reads.PATH_READERS is PATH_READERS
