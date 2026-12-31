"""BACK-3510: ``ast --where name=B.save`` lists the method ``save`` of class ``B``, as ``reveal FILE B.save`` reads it.

``name`` compared the bare name alone, so an address copied from a row (``Outer.Inner.deep``) listed nothing. A term that
writes a dot is an address: the whole one or its last parts, ``::`` read as a dot. A term without one is the name alone.
"""

import json
from pathlib import Path, PurePath

import pytest
import yaml

from conftest import _run_reveal_direct
from test_ast_row_address_back2719 import SAMPLES
from reveal import api
from reveal.adapters.ast import adapter as ast_adapter
from reveal.adapters.ast.analysis import analyze_file_outcome

CONFORMANCE_DIR = Path(__file__).parent / 'fixtures' / 'conformance'
LANGUAGES = sorted(yaml.safe_load((CONFORMANCE_DIR / 'expected.yaml').read_text(encoding='utf-8')))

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


@pytest.mark.parametrize('term, read', [
    ('name=B.save', ['m.py']),  # nothing in caller.py is named B.save, though save is in its text
    ('name=save', ['caller.py', 'm.py']),  # a name alone can be an import's, which only the text shows
    ('name=X.save', []),
])
def test_an_address_reads_in_full_only_the_files_that_define_it(project, monkeypatch, term, read):
    """The outline has each definition's address, so the file's text is searched for the whole term, for an import's name
    (BACK-3554): searching for ``save`` read every file with that word in it."""
    (project / 'caller.py').write_text('def go(b):\n    b.save()\n', encoding='utf-8')
    full = []
    real = ast_adapter.try_add_file_structure

    def counted(path, *args, **kwargs):
        full.append(PurePath(path).name)
        return real(path, *args, **kwargs)
    monkeypatch.setattr(ast_adapter, 'try_add_file_structure', counted)
    answer = api.query('ast', '.', where=[term])
    assert sorted(full) == read
    assert {row['file'] for row in answer['results']} == ({'m.py'} if read else set())


@pytest.mark.parametrize('language', LANGUAGES)
def test_control_the_outline_lists_every_definition_with_its_address(language):
    """What lets an address skip the text of a file: no definition is in the full read alone."""
    [sample] = (CONFORMANCE_DIR / language).glob('sample.*')

    def definitions(outline):
        structure, failure = analyze_file_outcome(str(sample), outline)
        assert failure is None
        return sorted((row['category'], row['name'], row.get('qualified_name', ''), row['line'])
                      for row in structure['elements'] if row['category'] != 'imports')
    assert definitions(True) == definitions(False) != []


@pytest.mark.parametrize('route', sorted(ROUTES))
@pytest.mark.parametrize('term, left_out', [
    # As text B.load and B.save stand between A and C too, but a range is of names: those of the classes B and C.
    ('name!=A..C|zzz', ['B', 'C', 'C.B']),
    ('name!=B.load|zzz', ['B.load']),  # the control: an address among the alternatives
])
def test_a_range_among_alternatives_reads_the_name_alone(project, route, term, left_out):
    kept = _names('.', '--where', term, *ROUTES[route])
    assert kept and sorted(kept + left_out) == _names('.')


@pytest.mark.parametrize('route', sorted(ROUTES))
@pytest.mark.parametrize('term, expected', [
    ('name=os.path', []),  # the end of `import xml.os.path`, which is a statement and no address
    ('name=import xml.os.path', ['import xml.os.path']),
])
def test_an_import_has_no_address(tmp_path, monkeypatch, route, term, expected):
    (tmp_path / 'i.py').write_text('import xml.os.path\n\n\ndef f():\n    return 1\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    assert _names('.', '--where', term, *ROUTES[route]) == expected


@pytest.mark.parametrize('route', sorted(ROUTES))
@pytest.mark.parametrize('term, expected', [
    ('name=B.save', ['ns::B::save']),
    ('name=B::save', ['ns::B::save']),
    ('name=ns.B.save', ['ns::B::save']),
    ('name=save', ['save']),
])
def test_a_row_whose_own_name_has_colons_is_read_with_dots(tmp_path, monkeypatch, route, term, expected):
    """A C++ member defined outside its class is a row named ``ns::B::save``."""
    (tmp_path / 'm.cpp').write_text('namespace ns {\nclass B {\npublic:\n    void save();\n};\n}\n\nvoid ns::B::save() {}\n\n'
                                    'int save() {\n    return 0;\n}\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    assert _names('.', '--where', term, *ROUTES[route]) == expected
