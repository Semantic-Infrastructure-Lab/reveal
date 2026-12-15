"""BACK-2615: json's vocabulary under D20.

The first bare words of a json:// query (?schema ?flatten ?gron ?type ?keys ?length) are legacy spellings of
--view; each answers as its view with a note naming it, one view named twice is one setting, and two different
views exit 2 naming both. A dataset field called ``type`` stays a data predicate.
"""
import json

import pytest
from conftest import _run_reveal_direct as run, without_request_notes

VIEWS = {'schema': 'schema', 'flatten': 'flatten', 'gron': 'flatten', 'type': 'type', 'keys': 'keys',
         'length': 'length'}


@pytest.fixture
def rows(tmp_path):
    path = tmp_path / 'rows.json'
    path.write_text(json.dumps([{'type': 'a', 'n': 1}, {'type': 'b', 'n': 2}]), encoding='utf-8')
    return path


def _answer(*argv):
    response = run(*argv, '--format', 'json')
    return response.returncode, (json.loads(response.stdout) if response.stdout.strip() else None), response.stderr


def _note(answer):
    return [w for w in answer['meta']['warnings'] if w.get('field') == 'request:json']


# What each view answers on the fixture, established by running the current spelling (the legacy test below compared
# the selector with it, which was the only check on the answer).
VIEW_ANSWERS = {
    'schema': ('json_schema', {'schema': {'Array': {'type': 'str', 'n': 'int'}}}),
    'flatten': ('json_flatten', {'line_count': 7, 'lines': ['json = []', 'json[0] = {}', 'json[0].type = "a"',
                                                            'json[0].n = 1', 'json[1] = {}', 'json[1].type = "b"',
                                                            'json[1].n = 2']}),
    'type': ('json_type', {'value_type': 'Array[Object[2 keys]]', 'is_container': True, 'length': 2}),
    'keys': ('json_keys', {'indices': [0, 1], 'count': 2}),
    'length': ('json_length', {'length': 2, 'value_type': 'Array[Object[2 keys]]'}),
}


@pytest.mark.parametrize('view', sorted(VIEW_ANSWERS))
def test_view_answers_without_a_note(rows, view):
    code, doc, _ = _answer('json', str(rows), '--view', view)
    kind, fields = VIEW_ANSWERS[view]
    assert code == 0 and doc['type'] == kind
    assert {key: doc[key] for key in fields} == fields
    assert _note(doc) == [] and doc['meta']['warnings'] == []


@pytest.mark.parametrize('view', sorted(VIEW_ANSWERS))
def test_the_same_view_twice_is_one_setting(rows, view):
    code, both, _ = _answer('json', str(rows), '--view', view, '--view', view)
    _, single, _ = _answer('json', str(rows), '--view', view)
    assert code == 0 and both == single and both['type'] == VIEW_ANSWERS[view][0]


def test_two_different_views_exit_2_naming_both(rows):
    code, _, err = _answer('json', str(rows), '--view', 'keys', '--view', 'schema')
    assert code == 2
    assert '--view keys' in err and '--view schema' in err


def test_a_type_field_filter_is_a_where_term(rows):
    code, doc, _ = _answer('json', str(rows), '--where', 'type=a')
    assert code == 0 and doc['type'] == 'json_value' and doc['value'] == [{'type': 'a', 'n': 1}]
    assert doc['meta']['warnings'] == []


@pytest.mark.until_cut
@pytest.mark.parametrize('word,view', sorted(VIEWS.items()))
def test_bare_selector_is_the_view_with_its_note(rows, word, view):
    code, new, _ = _answer('json', str(rows), '--view', view)
    legacy_code, old, _ = _answer(f'json://{rows}?{word}')
    assert code == legacy_code == 0
    replacements = [w['replacement'] for w in _note(old)]  # the path is shell-quoted on Windows: check the words
    assert len(replacements) == 1 and replacements[0].startswith('reveal ') and 'rows.json' in replacements[0]
    assert replacements[0].endswith(f' --view {view}')
    assert _note(new) == []
    assert without_request_notes(old) == new


@pytest.mark.until_cut
@pytest.mark.parametrize('word,view', sorted(VIEWS.items()))
def test_selector_and_the_same_view_are_one_setting(rows, word, view):
    code, both, _ = _answer(f'json://{rows}?{word}&view={view}')
    _, single, _ = _answer(f'json://{rows}?view={view}')
    assert code == 0 and without_request_notes(both) == without_request_notes(single)


@pytest.mark.until_cut
def test_selector_and_a_different_view_exit_2_naming_both(rows):
    code, doc, err = _answer(f'json://{rows}?keys&view=schema')
    assert code == 2
    assert 'keys' in (err + json.dumps(doc)) and 'view' in (err + json.dumps(doc))


@pytest.mark.until_cut
def test_a_type_field_stays_a_data_predicate(rows):
    code, doc, _ = _answer(f'json://{rows}?type=a')
    assert code == 0 and doc['type'] == 'json_value' and doc['value'] == [{'type': 'a', 'n': 1}]
    assert _note(doc) and 'view' not in _note(doc)[0]['replacement']
