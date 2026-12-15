"""Bound API URI resources use the declared codec without serializing bound paths."""
import json
import sys
from pathlib import Path
from urllib.parse import quote

import pytest

from conftest import _run_reveal_direct as run, _assert_same_answer_source_spelling, without_request_notes
from reveal.api import query
from reveal.adapters.factory import _canonical_init
from reveal.adapters.overview import OverviewAdapter


@pytest.mark.parametrize('scheme', ['overview', 'surface', 'contracts'])
def test_unusual_directory_has_the_same_api_and_cli_answer(tmp_path, scheme):
    root = tmp_path / 'project Ω & %'
    root.mkdir()
    (root / 'app.py').write_text('def main():\n    return 1\n', encoding='utf-8')
    command = run(scheme, root.as_posix(), '--format', 'json')
    assert command.returncode == 0, command.stderr
    answer = query(scheme, root.as_posix())
    assert answer['source'] == root.as_posix()
    _assert_same_answer_source_spelling(answer, json.loads(command.stdout))


@pytest.mark.until_cut
@pytest.mark.parametrize('scheme', ['overview', 'surface', 'contracts'])
def test_encoded_directory_has_the_same_api_and_cli_answer(tmp_path, scheme):
    root = tmp_path / 'project Ω & %'
    root.mkdir()
    (root / 'app.py').write_text('def main():\n    return 1\n', encoding='utf-8')
    uri = f'{scheme}://{quote(root.as_posix(), safe="/:")}'
    command = run(uri, '--format', 'json')
    assert command.returncode == 0, command.stderr
    _assert_same_answer_source_spelling(query(uri), json.loads(command.stdout))


FILENAMES = [
    'module & %.py',
    pytest.param('module? & %.py', marks=pytest.mark.skipif(
        sys.platform == 'win32', reason="Windows cannot represent '?' in filenames")),
]


@pytest.mark.parametrize('filename', FILENAMES)
def test_unusual_filename_is_bound_once_and_its_limit_applies(tmp_path, filename):
    path = tmp_path / filename
    path.write_text('VALUE=1\n', encoding='utf-8')
    answer = query('overview', path.as_posix(), limit=1)
    expected = run('overview', path.as_posix(), '--limit', '1', '--format', 'json')
    assert expected.returncode == 0, expected.stderr
    assert answer == json.loads(expected.stdout)
    assert answer['path'] == path.as_posix()
    components = answer['map']['components']
    assert (len(components['rows']), components['total'], components['omitted']) == (1, 1, 0)


@pytest.mark.until_cut
@pytest.mark.parametrize('filename', FILENAMES)
def test_encoded_filename_is_bound_once_and_typed_top_still_applies(tmp_path, filename):
    path = tmp_path / filename
    path.write_text('VALUE=1\n', encoding='utf-8')
    uri = f'overview://{quote(path.as_posix(), safe="/:")}'
    answer = query(uri + '?top=1', top=0)
    expected = run(uri + '?top=0', '--format', 'json')
    assert expected.returncode == 0, expected.stderr
    assert without_request_notes(answer) == without_request_notes(json.loads(expected.stdout))  # BACK-2716
    assert answer['path'] == path.as_posix()
    assert answer['map']['components']['rows'] == []
    assert answer['map']['components']['total'] == 1


def test_a_literal_percent_path_is_the_target_as_typed(tmp_path):
    for name in ('literal%20name.py', 'literal name.py'):
        (tmp_path / name).write_text('VALUE=1\n', encoding='utf-8')
    path = tmp_path / 'literal%20name.py'
    answer = query('overview', path.as_posix(), imports='off')
    assert answer['path'] == path.as_posix()


@pytest.mark.until_cut
def test_existing_literal_percent_resource_wins_over_decoded_resource(tmp_path):
    for name in ('literal%20name.py', 'literal name.py'):
        (tmp_path / name).write_text('VALUE=1\n', encoding='utf-8')
    path = tmp_path / 'literal%20name.py'
    answer = query(f'overview://{path.as_posix()}', no_imports=True)
    assert answer['path'] == path.as_posix()


@pytest.mark.until_cut
def test_bad_original_query_is_not_rescued_by_typed_override(tmp_path):
    path = tmp_path / 'space name.py'
    path.write_text('VALUE=1\n', encoding='utf-8')
    uri = f'overview://{quote(path.as_posix(), safe="/:")}?top=bad'
    with pytest.raises(ValueError, match='top'):
        query(uri, top=0)


def test_declared_factory_binds_uri_but_raw_and_typed_resources_stay_literal(tmp_path):
    class Recorder:
        RESOURCE_SPEC = OverviewAdapter.RESOURCE_SPEC
        PARAM_SPECS = OverviewAdapter.PARAM_SPECS
        CANONICAL_EMPTY_RESOURCE = '.'

        def __init__(self, resource='', query=None, *, params=None):
            self.resource, self.query, self.params = resource, query, params

    path = tmp_path / 'space name.py'
    path.write_text('VALUE=1\n', encoding='utf-8')
    encoded = quote(path.as_posix(), safe='/:')
    assert Path(_canonical_init(Recorder, encoded).resource) == path
    from reveal.utils.query_parser import ResourceSpec
    class RawRecorder(Recorder):
        RESOURCE_SPEC = ResourceSpec()
    assert _canonical_init(RawRecorder, encoded).resource == encoded
    literal = str(tmp_path / 'question?name.py')
    bound = _canonical_init(Recorder, literal, params={'limit': 0})
    assert bound.resource == literal and bound.params == {'limit': 0}


@pytest.mark.parametrize('mutation', ['source', 'count', 'diagnostic'])
def test_source_spelling_comparison_preserves_every_other_fact(mutation):
    left = {'source': r'C:\project\app.py', 'total': 2,
            'meta': {'warnings': [{'message': 'keep diagnostic'}]}}
    right = {'source': 'C:/project/app.py', 'total': 2,
             'meta': {'warnings': [{'message': 'keep diagnostic'}]}}
    _assert_same_answer_source_spelling(left, right)
    if mutation == 'source':
        right['source'] = 'C:/different/app.py'
    elif mutation == 'count':
        right['total'] = 1
    else:
        right['meta']['warnings'] = []
    with pytest.raises(AssertionError):
        _assert_same_answer_source_spelling(left, right)
