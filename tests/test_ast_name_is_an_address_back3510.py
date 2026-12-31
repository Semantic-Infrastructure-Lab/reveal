"""BACK-3510: ``ast --where name=B.save`` lists the method ``save`` of class ``B``, as ``reveal FILE B.save`` reads it.

``name`` compared the bare name alone, so an address copied from a row (``Outer.Inner.deep``) listed nothing. A term that
writes a dot is an address: the whole one or its last parts, ``::`` read as a dot. A term without one is the name alone.
"""

import json

import pytest

from conftest import _run_reveal_direct
from test_ast_row_address_back2719 import SAMPLES
from reveal import api

SOURCE = '''import os.path


def save():
    return 0


class B:
    def save(self):
        return 1

    def load(self):
        return 2


class C:
    def save(self):
        return 3

    class B:
        def save(self):
            return 4
'''
# Sorted by a metric, a query reads every file in full; unsorted, a name query picks its files from their outlines.
ROUTES = {'outline': [], 'full': ['--sort=nesting_depth']}


@pytest.fixture
def project(tmp_path, monkeypatch):
    (tmp_path / 'm.py').write_text(SOURCE, encoding='utf-8')
    (tmp_path / 'other.py').write_text('def unrelated():\n    return 1\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _rows(*argv):
    result = _run_reveal_direct('ast', *argv, '--format', 'json')
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)['results']


def _names(*argv):
    return sorted(row.get('qualified_name', row['name']) for row in _rows(*argv))


@pytest.mark.parametrize('route', sorted(ROUTES))
@pytest.mark.parametrize('language', sorted(SAMPLES))
def test_the_address_a_row_prints_lists_that_row(tmp_path, monkeypatch, language, route):
    name, source, addresses = SAMPLES[language]
    (tmp_path / name).write_text(source, encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    for address in sorted(addresses):
        for spelling in (address, address.replace('.', '::')):
            found = _rows('.', '--where', f'name={spelling}', *ROUTES[route])
            assert found and {row['qualified_name'] for row in found} == {address}, spelling
        assert api.element(name, address)['line_start'] <= found[0]['line']


@pytest.mark.parametrize('route', sorted(ROUTES))
@pytest.mark.parametrize('term, expected', [
    ('name=C.save', ['C.save']),
    ('name=C.B.save', ['C.B.save']),
    ('name=B.save', ['B.save', 'C.B.save']),  # the last parts of an address are one, as in reveal FILE B.save
    ('name=B.save|C.save', ['B.save', 'C.B.save', 'C.save']),
    ('name=B.save|load', ['B.load', 'B.save', 'C.B.save']),
    ('name=B.*', ['B.load', 'B.save', 'C.B.save']),
    ('name=*.save', ['B.save', 'C.B.save', 'C.save']),
    (r'name~=^C\.', ['C.B', 'C.B.save', 'C.save']),
    ('name=X.save', []),
])
def test_a_term_with_a_dot_reads_the_address(project, route, term, expected):
    assert _names('.', '--where', term, *ROUTES[route]) == expected


@pytest.mark.parametrize('route', sorted(ROUTES))
@pytest.mark.parametrize('term, expected', [
    ('name=save', ['B.save', 'C.B.save', 'C.save', 'save']),
    ('name=B*', ['B', 'C.B']),  # not the members of B
    ('name=*B*|load', ['B', 'B.load', 'C.B']),
    ('name~=B.save', []),  # a regex's bare dot is any character of the name
    ('name~=^save$', ['B.save', 'C.B.save', 'C.save', 'save']),
    ('name=import os.path', ['import os.path']),
])
def test_control_a_term_without_one_reads_the_name_alone(project, route, term, expected):
    assert _names('.', '--where', term, *ROUTES[route]) == expected


def test_not_equal_leaves_out_exactly_what_equal_lists(project):
    everything = _names('.')
    listed, left = _names('.', '--where', 'name=B.save'), _names('.', '--where', 'name!=B.save')
    assert listed and sorted(listed + left) == everything
