"""BACK-3501 (Scott 2026-12-28): an element view's JSON says what every other answer says, in the words the options use now.

``meta.view`` names the view or operation that answered (it was ``meta.flag``), an ``--inputs`` row is ``kind: input``, as
the same row under ``--view boundary`` is (it was ``dep``, for the retired ``--deps``), and an ``--outputs`` row is
``kind: output`` (it was ``mutation``, for ``--mutations``). ``ELEMENT_REQUESTS`` has one request per handler, held to
``ELEMENT_HANDLERS``, so an answer added later is asked too; the guard ``test_payload_key_names_back2991.py`` reads it.
"""
import json

import pytest

from conftest import _run_reveal_direct
from reveal import api
from reveal.nav_handlers import ELEMENT_HANDLERS

SOURCE = '''import logging

log = logging.getLogger(__name__)


class Store:
    def save(self, items, value: int | None):
        total = len(items)
        first = items["k"]
        for item in items:
            log.info("saving %s", item)
            self.count = total
            total += helper(item, first)
        return total if value is None else value
'''
SAVE = 'Store.save'
# answer (an ELEMENT_HANDLERS key, or a line operation) -> (element, controls, meta.view). Controls are the Python API's
# keywords; ``_words`` spells them as the command line's flags.
ELEMENT_REQUESTS = {
    'boundary': (SAVE, {'view': 'boundary'}, 'boundary'),
    'flow': (SAVE, {'view': 'flow'}, 'flow'),
    'exits': (SAVE, {'view': 'exits'}, 'exits'),
    'effects:ordinary': (SAVE, {'view': 'effects'}, 'effects'),
    'effects:loops': (SAVE, {'view': 'effects', 'in_loops': True}, 'effects'),
    'effects:state': (SAVE, {'view': 'effects', 'state': True}, 'effects'),
    'inputs': (SAVE, {'inputs': True}, 'inputs'),
    'outputs': (':8-9', {'outputs': True}, 'outputs'),
    'callsites': (SAVE, {'callsites': '10-13'}, 'callsites'),
    'varflow': (SAVE, {'varflow': 'total'}, 'varflow'),
    'keys': (SAVE, {'keys': 'items'}, 'keys'),
    'narrow': (SAVE, {'narrow': 'value'}, 'narrow'),
    'scope': (':12', {'scope': True}, 'scope'),
    'around': (':12', {'around': '1'}, 'around'),
}
LINE_OPERATIONS = {'scope', 'around'}  # answered before ELEMENT_HANDLERS (_dispatch_nav)


def request_words(controls):
    """*controls* as command-line words: ``in_loops=True`` is ``--in-loops``, ``view='flow'`` is ``--view flow``."""
    return [word for name, value in controls.items()
            for word in ('--' + name.replace('_', '-'), *(() if value is True else (value,)))]


@pytest.fixture
def source(tmp_path, monkeypatch):
    (tmp_path / 'store.py').write_text(SOURCE, encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return 'store.py'


def _cli(source, element, controls):
    run = _run_reveal_direct(source, element, *request_words(controls), '--format', 'json')
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


def test_every_element_answer_is_asked():
    assert set(ELEMENT_REQUESTS) == set(ELEMENT_HANDLERS) | LINE_OPERATIONS


@pytest.mark.parametrize('answer', sorted(ELEMENT_REQUESTS))
def test_an_element_answer_names_itself_in_meta_view_on_every_transport(source, answer):
    from reveal.mcp_server import reveal_run
    element, controls, view = ELEMENT_REQUESTS[answer]
    documents = {'cli': _cli(source, element, controls),
                 'api': api.element(source, element, **controls),
                 'mcp': json.loads(reveal_run([source, element, *request_words(controls), '--format', 'json']))}
    assert {name: document['meta'].get('view') for name, document in documents.items()} == dict.fromkeys(documents, view)
    assert not [name for name, document in documents.items() if 'flag' in document['meta']]
    assert documents['cli']['findings'], 'the request finds rows, so the row words below and in the guard are read'
    assert documents['api']['findings'] == documents['mcp']['findings'] == documents['cli']['findings']


def test_inputs_rows_are_inputs_as_boundary_calls_them(source):
    inputs = _cli(source, SAVE, {'inputs': True})['findings']
    boundary = _cli(source, SAVE, {'view': 'boundary'})['findings']
    assert {row['var']: row['kind'] for row in inputs} == {
        row['var']: row['kind'] for row in boundary if row['kind'] in ('input', 'builtin')}
    assert {row['kind'] for row in inputs} == {'input', 'builtin'}


def test_outputs_rows_are_outputs(source):
    rows = _cli(source, ':8-9', {'outputs': True})['findings']
    assert [(row['kind'], row['var']) for row in rows] == [('output', 'total'), ('output', 'first')]


def test_cross_calls_is_a_mode_of_varflow(source):
    """``--varflow X --cross-calls`` is the varflow answer in its cross_calls mode, as ``--view effects --in-loops`` is
    effects in its loops mode; it called itself ``cross_varflow``, which nobody can type (BACK-3543 point 16)."""
    meta = _cli(source, SAVE, {'varflow': 'total', 'cross_calls': True})['meta']
    assert (meta.get('view'), meta.get('mode')) == ('varflow', 'cross_calls')
    loops = _cli(source, SAVE, {'view': 'effects', 'in_loops': True})['meta']
    assert (loops['view'], loops['mode']) == ('effects', 'loops')


def test_every_name_in_meta_view_can_be_typed(source):
    """``meta.view`` is a word of the command line that asked: the value of ``--view``, or the operation's own option."""
    requests = [*ELEMENT_REQUESTS.values(), (SAVE, {'varflow': 'total', 'cross_calls': True}, None)]
    for element, controls, _ in requests:
        typed = {controls.get('view'), *(name for name in controls if name != 'view')}
        assert _cli(source, element, controls)['meta']['view'] in typed, controls


def test_sibling_the_mcp_parameter_flag_and_the_text_answers_are_untouched(source):
    """``flag`` of ``reveal_nav`` is a parameter, not this key, and no text answer prints either word."""
    from reveal.mcp_server import reveal_nav
    by_flag = reveal_nav(source, SAVE, flag='inputs')
    assert by_flag.strip() == _run_reveal_direct(source, SAVE, '--inputs').stdout.strip()
    assert 'INPUT' in by_flag and 'BUILTIN' in by_flag
