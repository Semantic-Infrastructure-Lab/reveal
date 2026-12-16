"""Which definition a callee walk reaches: C++ out-of-line definitions, same-named definitions, ambiguity (BACK-2939).

Ported from the removed ``reveal trace`` tests (BACK-1399, BACK-1400): the walk is ``calls --callees NAME --depth N
--detail full``, whose ``definitions`` list is one entry per definition reached and whose ``levels`` hold each call
edge, marked ``ambiguous`` with its ``candidates`` when a bare name has several definitions and nothing picks one.
"""
import os
import textwrap
from pathlib import Path

import pytest

from reveal.adapters.calls.adapter import CallsAdapter

pytestmark = pytest.mark.component


def _write(root, name, text):
    (Path(root) / name).write_text(textwrap.dedent(text), encoding='utf-8')


def _walk(root, name, depth=2):
    return CallsAdapter(str(root), f'callees={name}&depth={depth}&detail=full').get_structure()


def _edges(result):
    return [edge for level in result['levels'] for edge in level['callees']]


@pytest.fixture
def cpp(tmp_path):
    """A C++ out-of-line definition is stored as ``Client::poll``: a bare ``poll`` root or call site must reach it."""
    _write(tmp_path, 'client.cpp', """\
        int Client::poll() {
            return drain();
        }

        int Client::drain() {
            return 0;
        }

        int run(Client &c) {
            return c.poll();
        }
    """)
    return tmp_path


def test_a_bare_root_finds_the_out_of_line_definition(cpp):
    definitions = _walk(cpp, 'poll')['definitions']
    assert [(d['name'], d['line']) for d in definitions] == [('poll', 1), ('drain', 5)]


def test_a_qualified_root_still_works(cpp):
    assert _walk(cpp, 'Client::poll', depth=1)['definitions'][0]['line'] == 1


def test_a_call_site_expands_into_the_out_of_line_definition(cpp):
    definitions = _walk(cpp, 'run', depth=3)['definitions']
    assert [d['name'] for d in definitions] == ['run', 'poll', 'drain']
    assert all(d.get('file') for d in definitions), definitions


@pytest.fixture
def twins(tmp_path):
    """Two unrelated ``run()`` functions: definitions are separate, never one merged by bare name."""
    _write(tmp_path, 'a.py', 'def run():\n    alpha()\n\ndef alpha():\n    pass\n')
    _write(tmp_path, 'b.py', 'def run():\n    beta()\n\ndef beta():\n    pass\n')
    return tmp_path


def test_each_root_definition_keeps_its_own_callees(twins):
    result = _walk(twins, 'run')
    pairs = [(Path(e['caller_file']).name, e['caller'], e['callee']) for e in _edges(result)]
    assert sorted(pairs) == [('a.py', 'run', 'alpha'), ('b.py', 'run', 'beta')]
    assert [(Path(d['file']).name, d['name']) for d in result['definitions']] == [
        ('a.py', 'run'), ('b.py', 'run'), ('a.py', 'alpha'), ('b.py', 'beta')]


def test_a_file_selector_picks_one_definition(twins):
    result = _walk(twins, 'b.py:run')
    assert [d['name'] for d in result['definitions']] == ['run', 'beta']
    assert {Path(d['file']).name for d in result['definitions']} == {'b.py'}


def test_an_ambiguous_callee_is_marked_not_merged(twins):
    _write(twins, 'main.py', 'def main():\n    run()\n')
    result = _walk(twins, 'main')
    edge, = _edges(result)
    assert edge['ambiguous'] and edge['expanded'] is False
    assert sorted(Path(c['file']).name for c in edge['candidates']) == ['a.py', 'b.py']
    assert 'alpha' not in [d['name'] for d in result['definitions']]


def test_an_ambiguous_callee_resolves_through_the_callers_import(twins):
    _write(twins, 'main.py', 'from b import run\n\ndef main():\n    run()\n')
    result = _walk(twins, 'main')
    assert [(d['name'], Path(d['file']).name) for d in result['definitions']] == [
        ('main', 'main.py'), ('run', 'b.py'), ('beta', 'b.py')]


def test_an_ambiguous_callee_resolves_to_a_same_file_definition(twins):
    _write(twins, 'c.py', 'def main():\n    run()\n\ndef run():\n    gamma()\n\ndef gamma():\n    pass\n')
    result = _walk(twins, 'main')
    assert [d['name'] for d in result['definitions']] == ['main', 'run', 'gamma']


def test_an_anonymous_class_callee_is_not_named_after_its_body(tmp_path):
    _write(tmp_path, 'Exec.java', """\
        class Exec {
            void go() {
                pool.submit(new AbstractRunnable() {
                    public void doRun() { executePipelines(); executePipelines(); }
                }.wrap());
            }
        }
    """)
    # A definition is named for the function, never for an anonymous class body. (The call edge's own ``callee`` text is
    # the call expression and does carry the body, collapsed to one line: a calls label, not a definition name.)
    names = [d['name'] for d in _walk(tmp_path, 'go', depth=1)['definitions']]
    assert names and all(len(name) <= 80 and '\n' not in name for name in names), names
