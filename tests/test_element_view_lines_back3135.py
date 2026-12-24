"""An element view says which lines it analyzed, and refuses a selection outside its element (BACK-3129, BACK-3135)."""
import json
import subprocess
import sys

import pytest

SOURCE = '''import os


def first(a):
    b = a + 1
    c = b * 2
    return c


def second(p):
    os.remove(p)


def last(x):
    y = x
    return y
'''
TOTAL = 16


@pytest.fixture
def module(tmp_path):
    path = tmp_path / 'm.py'
    path.write_text(SOURCE, encoding='utf-8')
    return path


def reveal(*args):
    return subprocess.run([sys.executable, '-m', 'reveal', *map(str, args)],
                          capture_output=True, text=True, encoding='utf-8')


def codes(document):
    return [w.get('code') for w in document['meta']['warnings']]


@pytest.mark.parametrize('view', [
    ('--view', 'effects', '--range', '10-11'),
    ('--view', 'boundary', '--range', '10-11'),
    ('--inputs', '--range', '1-11'),
    ('--callsites', '1-11'),
])
def test_selection_outside_the_element_is_refused_naming_its_span(module, view):
    run = reveal(module, 'last', *view)
    assert run.returncode == 2, run.stdout
    assert 'selects no line of' in run.stderr and '14-16' in run.stderr


@pytest.mark.parametrize('view', [('--view', 'effects', '--range', '1-15'), ('--callsites', '1-15')])
def test_partial_overlap_names_the_lines_analyzed(module, view):
    run = reveal(module, 'last', *view, '--format', 'json')
    assert run.returncode == 0, run.stderr
    document = json.loads(run.stdout)
    assert (document['meta']['from_line'], document['meta']['to_line']) == (14, 15)
    assert 'selection_clipped' in codes(document)
    assert 'only lines 14-15' in reveal(module, 'last', *view).stderr


def test_selection_inside_the_element_says_nothing(module):
    run = reveal(module, 'last', '--view', 'effects', '--range', '15-16', '--format', 'json')
    assert 'selection_clipped' not in codes(json.loads(run.stdout))


@pytest.mark.parametrize('element', [':4', '4'])
def test_a_single_line_names_the_lines_it_covers(module, element):
    text = reveal(module, element, '--view', 'effects')
    assert f'lines 4-{TOTAL}' in text.stderr and 'end of the file' in text.stderr
    document = json.loads(reveal(module, element, '--view', 'effects', '--format', 'json').stdout)
    assert 'line_to_end_of_file' in codes(document)


@pytest.mark.parametrize('element,extra', [
    (':4-7', ()), ('first', ()), (':4', ('--range', '5-6')),
])
def test_stated_lines_get_no_end_of_file_note(module, element, extra):
    run = reveal(module, element, '--view', 'effects', *extra)
    assert run.returncode == 0 and 'end of the file' not in run.stderr


def test_the_element_read_of_a_line_is_unchanged(module):
    assert 'end of the file' not in reveal(module, ':4').stderr
