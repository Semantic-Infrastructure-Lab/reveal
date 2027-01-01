"""A builtin is called by its own name; a method that shares the name is not one (BACK-3227, BACK-3234).

``self.filter(q)``, ``q.filter(1)`` and ``re.compile(p)`` each end in the name of a Python builtin, and ``ast``,
``calls --callees``, the callee walk and the ``calls --sort=-callers`` ranking each compared that last segment with
the builtin names: a project's own methods were hidden, and a walk stopped at them saying "(no calls detected)".
An attribute call never reaches the builtins module, except through it (``builtins.open``).
"""
import json

import pytest

from conftest import _run_reveal_direct as run
from reveal.conventions import PYTHON_BUILTINS

pytestmark = pytest.mark.component

SOURCE = '''import builtins
import re


def deep(q):
    return q


class Store:
    def filter(self, q):
        return deep(q)

    def run(self):
        print(self)
        return self.filter(2)


def outer(items):
    store = Store()
    re.compile("x")
    items.filter(1)
    builtins.open("f")
    len(items)
    return store.run()
'''
# Ruby has no builtin names to hide: `map` is the receiver's method.
RUBY = 'def each_one(xs)\n  xs.map { |x| x }\nend\n'


@pytest.fixture
def root(tmp_path):
    (tmp_path / 's.py').write_text(SOURCE, encoding='utf-8')
    (tmp_path / 'r.rb').write_text(RUBY, encoding='utf-8')
    return tmp_path.as_posix()


def _json(*argv):
    result = run(*argv, '--format', 'json')
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def _ast_calls(root, *flags):
    rows = _json('ast', f'{root}/s.py', '--kind', 'function', *flags)['results']
    return {row['name']: row['calls'] for row in rows}


def test_ast_lists_a_method_call_named_like_a_builtin(root):
    calls = _ast_calls(root)
    assert calls['outer'] == ['Store', 're.compile', 'items.filter', 'store.run']
    assert calls['run'] == ['self.filter']


def test_ast_builtins_still_adds_the_real_ones(root):
    assert _ast_calls(root, '--builtins')['outer'] == [
        'Store', 're.compile', 'items.filter', 'builtins.open', 'len', 'store.run']


def test_callees_lists_it_and_counts_only_the_builtins_as_hidden(root):
    answer = _json('calls', root, '--callees', 'outer')
    assert answer['matches'][0]['calls'] == ['Store', 're.compile', 'items.filter', 'store.run']
    assert answer['builtins_hidden'] == 2  # builtins.open and len


def test_the_walk_follows_a_project_method_named_like_a_builtin(root):
    answer = _json('calls', root, '--callees', 'run', '--depth', '3')
    edges = [(level['level'], edge['caller'], edge['callee'], edge.get('callee_def_line'))
             for level in answer['levels'] for edge in level['callees']]
    assert edges == [(1, 'run', 'filter', 10), (2, 'filter', 'deep', 5)]


def test_the_ranking_counts_it_as_callers_does(root):
    ranked = {entry['name']: [c['caller'] for c in entry['callers']]
              for entry in _json('calls', root, '--sort=-callers')['entries']}
    callers = [row['caller'] for level in _json('calls', root, '--callers', 'filter')['levels'] for row in level['callers']]
    assert sorted(callers) == ['outer', 'run']
    assert sorted(ranked['filter']) == ['outer', 'run']


def test_the_ranking_still_leaves_out_a_call_of_the_builtin_itself(tmp_path):
    (tmp_path / 'm.py').write_text('class Box:\n    def open(self):\n        return 1\n\n\n'
                                   'def a(box):\n    return box.open()\n\n\ndef b(path):\n    return open(path)\n',
                                   encoding='utf-8')
    entries = {e['name']: e for e in _json('calls', tmp_path.as_posix(), '--sort=-callers')['entries']}
    assert [c['caller'] for c in entries['open']['callers']] == ['a']


def test_a_language_with_no_builtins_hides_nothing(root):
    assert _json('calls', root, '--callees', 'each_one')['matches'][0]['calls'] == ['xs.map']


def test_no_builtin_name_hides_an_attribute_call(tmp_path):
    """The rule over every builtin name this Python has: `box.NAME()` stays, `NAME()` is hidden."""
    names = sorted(PYTHON_BUILTINS - {'True', 'False', 'None'})
    (tmp_path / 'm.py').write_text('def attribute(box):\n' + ''.join(f'    box.{name}()\n' for name in names)
                                   + '\n\ndef bare():\n' + ''.join(f'    {name}()\n' for name in names), encoding='utf-8')
    rows = _json('ast', f'{tmp_path.as_posix()}/m.py', '--kind', 'function')['results']
    calls = {row['name']: row['calls'] for row in rows}
    assert calls == {'attribute': [f'box.{name}' for name in names], 'bare': []}
