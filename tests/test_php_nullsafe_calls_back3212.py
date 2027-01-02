"""PHP's nullsafe call ``$x?->run()`` is a call, as ``$x->run()`` is (BACK-3212).

The grammar gives it a node kind of its own, ``nullsafe_member_call_expression``, which no call table named: no caller,
no callee, "Side effects: none" for ``$db?->execute("DELETE ...")``, and no key read for ``$row?->get('id')``.
Each row states the answer itself; the plain arrow beside it is the control.
"""
import json

import pytest

from conftest import _run_reveal_direct as run
from reveal.adapters.ast.surface_facts import Call, extract_facts

pytestmark = pytest.mark.component

SOURCE = '''<?php
class A { function run() { return 1; } function b() { return $this; } }
function plain(A $x) { return $x->run(); }
function nullsafe(?A $x) { return $x?->run(); }
function chain($x) { return $x?->b()?->run(1); }
function reference($x) { return $x?->run(...); }
function property($x) { return $x?->run; }
function write_plain($db) { $db->execute("DELETE"); }
function write_nullsafe($db) { $db?->execute("DELETE"); }
function key_plain($row) { return $row->get('id'); }
function key_nullsafe($row) { return $row?->get('id'); }
'''


@pytest.fixture
def source(tmp_path):
    path = tmp_path / 'n.php'
    path.write_text(SOURCE, encoding='utf-8')
    return path.as_posix()


def _json(*argv):
    result = run(*argv, '--format', 'json')
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_callers_lists_the_nullsafe_ones(source):
    rows = [(row['caller'], row['call_lines'])
            for level in _json('calls', source, '--callers', 'run')['levels'] for row in level['callers']]
    # A property read (`$x?->run`, line 7) is no call.
    assert sorted(rows) == [('chain', [5]), ('nullsafe', [4]), ('plain', [3]), ('reference', [6])]


@pytest.mark.parametrize('name, calls', [
    ('plain', ['$x->run']), ('nullsafe', ['$x->run']), ('property', []),
])
def test_callees_names_it_as_the_plain_call(source, name, calls):
    assert _json('calls', source, '--callees', name)['matches'][0]['calls'] == calls


def test_a_nullsafe_chain_is_two_calls(source):
    calls = _json('calls', source, '--callees', 'chain')['matches'][0]['calls']
    assert [call.rsplit('->', 1)[1] for call in calls] == ['run', 'b']


@pytest.mark.parametrize('name, line', [('write_plain', 8), ('write_nullsafe', 9)])
def test_the_effect_of_a_nullsafe_call_is_classified(source, name, line):
    effects = [(e['kind'], e['line'], e['callee']) for e in _json(source, name, '--view', 'effects')['findings']]
    assert effects == [('db', line, '$db->execute')]


@pytest.mark.parametrize('name, line', [('key_plain', 10), ('key_nullsafe', 11)])
def test_the_key_a_nullsafe_get_reads_is_listed(source, name, line):
    result = run(source, name, '--keys', '$row')
    assert result.returncode == 0, result.stderr
    assert f'id  READ L{line}' in result.stdout


@pytest.mark.parametrize('arrow', ['->', '?->'])
def test_a_surface_rule_can_match_it(arrow):
    """Surface rules read calls as facts: receiver, name and arguments."""
    facts = [f for f in extract_facts(f'<?php\n$client{arrow}get("/x");\n', 'php') if isinstance(f, Call)]
    assert [(f.receiver, f.name, f.line) for f in facts] == [('$client', 'get', 2)]
