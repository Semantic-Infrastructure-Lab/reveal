"""A scheme names the same thing in either case, wherever a request can hold one (BACK-3192, RFC 3986 3.1).

The bare URI was lowered at its route; the resource a noun reads (``json JSON://f``), a side of ``diff`` and the target of
``check`` were not. Every declared noun is asked with its own scheme, so what each says of it does not depend on its case.
"""
import sqlite3

import pytest

from conftest import _run_reveal_in
from reveal.cli.invocation import COMMANDS, RETIREMENTS

pytestmark = pytest.mark.expects_refusal

TARGETS = {'json': 'd.json', 'sqlite': 't.db', 'env': 'PATH', 'help': 'ast', 'claude': 'nosuch', 'codex': 'nosuch', 'git': 'a.py@HEAD'}
NOUNS = sorted(name for name, spec in COMMANDS.items() if spec.declared_adapter and f'subcommand:{name}' not in RETIREMENTS)


@pytest.fixture
def project(tmp_path):
    (tmp_path / 'd.json').write_text('{"a": 1}\n', encoding='utf-8')
    (tmp_path / 'a.py').write_text('def f():\n    return 1\n', encoding='utf-8')
    (tmp_path / 'b.py').write_text('def f():\n    return 2\n', encoding='utf-8')
    with sqlite3.connect(tmp_path / 't.db') as database:
        database.execute('create table t(a)')
    database.close()
    return tmp_path


def _same(root, before, scheme, after, extra=(), stdin=None):
    """The lower-case answer, after checking that the upper-case one is the same."""
    answers = [_run_reveal_in(root, *before, *([] if stdin else [f'{spelled}://{after}']), *extra,
                              stdin=f'{spelled}://{after}\n' if stdin else None) for spelled in (scheme, scheme.upper())]
    lower, upper = [(a.returncode, a.stdout.lower(), a.stderr.lower()) for a in answers]
    assert upper == lower
    return answers[0]


@pytest.mark.parametrize('noun', NOUNS)
def test_a_noun_reads_its_own_scheme_in_either_case(project, noun):
    _same(project, [noun], noun, TARGETS.get(noun, 'a.py'))


@pytest.mark.parametrize('noun, target, view', [('json', 'd.json', 'keys'), ('sqlite', 't.db', 'health')])
def test_an_answered_noun_form_keeps_its_view(project, noun, target, view):
    assert _same(project, [noun], noun, target, ['--view', view]).returncode == 0


@pytest.mark.parametrize('words', [['diff', 'FILE://a.py', 'b.py'], ['diff', 'a.py', 'FILE://b.py'], ['diff', 'FILE://a.py', 'FILE://b.py/f'],
                                   ['diff://FILE://a.py:b.py']], ids=['left', 'right', 'element', 'bare'])
def test_a_side_of_diff_is_read_in_either_case(project, words):
    upper = _run_reveal_in(project, *words)
    lower = _run_reveal_in(project, *[word.replace('FILE', 'file') for word in words])
    assert lower.returncode == upper.returncode == 0 and 'f' in upper.stdout and upper.stdout == lower.stdout


@pytest.mark.parametrize('scheme, target', [('ast', 'a.py'), ('json', 'd.json'), ('sqlite', 't.db')])
def test_check_names_a_uri_as_one(project, scheme, target):
    assert 'looks like a URI' in _same(project, ['check'], scheme, target).stderr


def test_an_unknown_flag_is_refused_the_same_way(project):
    for extra in (['--no-such-flag'], ['--stdin', '--view', 'keys']):
        _same(project, [], 'json', 'd.json', extra)
    _same(project, ['--stdin'], 'json', 'd.json', stdin=True)


def test_a_drive_letter_is_not_a_scheme():
    from reveal.utils.uri import lower_scheme
    assert lower_scheme('JSON://D.json') == 'json://D.json' and lower_scheme('C://D.json') == 'C://D.json'
