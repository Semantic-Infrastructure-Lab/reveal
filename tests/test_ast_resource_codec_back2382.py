"""AST URI resources follow the shared existing-path-first codec.

Every ast:// request retires (request:ast), so the codec cases run until the cut. The noun form takes the path as
typed, never decoded: each codec case that also checks what an odd path answers has a noun-form twin that lasts.
"""

import json
import subprocess
import sys
from urllib.parse import quote

import pytest

from conftest import _run_reveal_direct as run
from conftest import without_request_notes
from reveal.api import query
from reveal.adapters.ast.adapter import AstAdapter
from reveal.adapters.factory import _canonical_init


def source(path, name='alpha'):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'def {name}():\n    return 1\n', encoding='utf-8')
    return path


def uri(path):
    return 'ast://' + quote(path.as_posix(), safe='/:')


NAMES = ['space dir', 'Unicode Ω', 'amp&dir', 'percent%dir', 'plus+dir', "single'quote"]


def _noun(*argv):
    command = run('ast', *argv, '--format', 'json')
    assert command.returncode == 0, command.stderr
    return json.loads(command.stdout)


@pytest.mark.parametrize('name', NAMES)
def test_an_odd_directory_name_answers_on_the_noun_form(tmp_path, name):
    path = source(tmp_path / name / 'app.py')
    expected = query('ast', path.as_posix(), where=['name=alpha'])
    assert expected['total_results'] == 1 and expected['path'] == path.as_posix()
    assert _noun(path.as_posix(), '--where', 'name=alpha') == expected


@pytest.mark.until_cut
@pytest.mark.parametrize('transport', ['cli', 'api', 'factory'])
@pytest.mark.parametrize('name', NAMES)
def test_encoded_resource_cli_api_factory_and_literal_control(tmp_path, name, transport):
    path = source(tmp_path / name / 'app.py')
    expected = without_request_notes(query(f'ast://{path.as_posix()}?name=alpha'))  # each request's own note names its spelling (BACK-2716)
    assert expected['total_results'] == 1
    encoded = uri(path) + '?name=alpha'
    if transport == 'factory':
        adapter = _canonical_init(AstAdapter, encoded.split('://', 1)[1])
        assert adapter.path == path.as_posix()
        assert adapter.get_structure() == expected
    elif transport == 'api':
        assert without_request_notes(query(encoded)) == expected
    else:
        command = run(encoded, '--format', 'json')
        assert command.returncode == 0, command.stderr
        assert without_request_notes(json.loads(command.stdout)) == expected


@pytest.mark.parametrize('noun', ['ast', 'imports', 'metrics'])
def test_real_cli_nouns_read_an_odd_path(tmp_path, noun):
    path = source(tmp_path / 'space Ω & % +' / 'app.py')
    result = subprocess.run([sys.executable, '-m', 'reveal', noun, path.as_posix(), '--format', 'json'],
                            capture_output=True, text=True, encoding='utf-8', timeout=30)
    assert result.returncode == 0, result.stderr
    assert not json.loads(result.stdout).get('error')


@pytest.mark.until_cut  # the URI request of each noun retires (request:ast, request:imports, request:metrics)
@pytest.mark.parametrize('scheme', ['ast', 'imports', 'metrics'])
def test_real_cli_and_declared_siblings_decode_the_same_resource(tmp_path, scheme):
    path = source(tmp_path / 'space Ω & % +' / 'app.py')
    encoded = uri(path).replace('ast://', scheme + '://', 1)
    result = subprocess.run([sys.executable, '-m', 'reveal', encoded, '--format', 'json'],
                            capture_output=True, text=True, encoding='utf-8', timeout=30)
    assert result.returncode == 0, result.stderr
    assert not json.loads(result.stdout).get('error')


QUERY_LIKE_NAMES = ['name=wrong&percent%+ #雪.py', 'question?name=wrong&percent%+.py']


@pytest.mark.parametrize('filename', QUERY_LIKE_NAMES)
def test_a_query_like_noun_path_is_not_parsed_as_a_query(tmp_path, filename):
    from filename_fixture import require_filename
    require_filename(tmp_path / filename)
    path = source(tmp_path / filename)
    answer = query('ast', path.as_posix(), where=['name=alpha'], limit=1)
    assert answer['path'] == path.as_posix()
    assert answer['total_results'] == 1
    assert _noun(path.as_posix(), '--where', 'name=alpha', '--limit', '1') == answer


@pytest.mark.until_cut
@pytest.mark.parametrize('filename', QUERY_LIKE_NAMES)
def test_encoded_question_mark_is_not_reparsed_as_query(tmp_path, filename):
    from filename_fixture import require_filename
    require_filename(tmp_path / filename)
    path = source(tmp_path / filename)
    answer = query(uri(path) + '?name=alpha&limit=1')
    assert answer['path'] == path.as_posix()
    assert answer['total_results'] == 1
    command = run(uri(path) + '?name=alpha&limit=1', '--format', 'json')
    assert command.returncode == 0, command.stderr
    assert without_request_notes(json.loads(command.stdout)) == without_request_notes(answer)
    assert AstAdapter(path.as_posix(), 'name=alpha').get_structure() == without_request_notes(answer)


def test_a_noun_path_is_never_decoded_and_the_constructors_decode_once(tmp_path):
    literal = source(tmp_path / 'literal%20name.py', 'literal')
    source(tmp_path / 'literal name.py', 'decoded')
    assert query('ast', literal.as_posix())['results'][0]['name'] == 'literal'
    assert _noun(literal.as_posix())['results'][0]['name'] == 'literal'
    once = tmp_path / 'only%2520.py'
    source(tmp_path / 'only .py', 'too_far')
    assert _canonical_init(AstAdapter, once.as_posix()).path == once.as_posix()
    assert AstAdapter(quote(literal.as_posix(), safe='/:')).path == quote(literal.as_posix(), safe='/:')


@pytest.mark.until_cut
def test_literal_existing_percent_precedence_and_exactly_one_decode(tmp_path):
    literal = source(tmp_path / 'literal%20name.py', 'literal')
    source(tmp_path / 'literal name.py', 'decoded')
    raw_uri = 'ast://' + literal.as_posix()
    for spelling in (raw_uri, uri(literal)):
        assert query(spelling)['results'][0]['name'] == 'literal'
        command = run(spelling, '--format', 'json')
        assert command.returncode == 0, command.stderr
        assert json.loads(command.stdout)['results'][0]['name'] == 'literal'


@pytest.mark.until_cut  # a URI decode error: the noun form decodes nothing
@pytest.mark.parametrize('suffix', ['%FF', '%00'])
def test_invalid_resource_rejects_before_analysis(tmp_path, monkeypatch, suffix):
    def unexpected(self):
        pytest.fail('invalid URI reached source analysis')
    monkeypatch.setattr(AstAdapter, '_collect_structures', unexpected)
    encoded = f'ast://{tmp_path.as_posix()}/{suffix}'
    with pytest.raises(ValueError):
        query(encoded)
    command = run(encoded, '--format', 'json')
    assert command.returncode == 2, command.stderr
    assert json.loads(command.stdout)['error']


def test_projection_failure_and_mode_identity_on_an_odd_noun_path(tmp_path):
    path = source(tmp_path / 'space name' / 'app.py')
    path.with_name('broken.py').write_text('def broken(:\n', encoding='utf-8')
    command = run('ast', path.parent.as_posix(), '--format', 'json', '--fields', 'results')
    assert command.returncode == 3, command.stderr
    assert json.loads(command.stdout)['results']
    failed = run('ast', (path.parent / 'missing').as_posix(), '--view', 'dict-heatmap', '--format', 'json')
    assert failed.returncode == 2
    assert json.loads(failed.stdout)['type'] == 'ast_dict_heatmap'


@pytest.mark.until_cut
def test_projection_failure_and_mode_identity_survive_encoding(tmp_path):
    path = source(tmp_path / 'space name' / 'app.py')
    path.with_name('broken.py').write_text('def broken(:\n', encoding='utf-8')
    command = run(uri(path.parent), '--format', 'json', '--fields', 'results')
    assert command.returncode == 3, command.stderr
    assert json.loads(command.stdout)['results']
    missing = uri(path.parent / 'missing') + '?show=dict-heatmap'
    failed = run(missing, '--format', 'json')
    assert failed.returncode == 2
    assert json.loads(failed.stdout)['type'] == 'ast_dict_heatmap'


@pytest.mark.until_cut  # a keyword over a URI query string: both are the ast:// request
def test_declared_api_overrides_preserve_raw_query_codec(tmp_path):
    path = source(tmp_path / 'space name.py')
    literal = 'ast://' + path.as_posix()
    expected = query(literal + '?limit=1')
    assert expected['total_results'] == 1
    overridden = query(literal + '?limit=1', limit=0)
    assert len(overridden['results']) == 1 and overridden['total_results'] == 1  # limit=0: no cap (BACK-2654)
    with pytest.raises(ValueError, match='limit'):
        query(literal + '?limit=bad', limit=0)
    assert query(literal + '?name=alpha%26beta')['results'] == []


def test_resource_schema_declares_existing_path_first():
    assert AstAdapter.get_schema()['resource']['uri_codec'] == 'existing-path-first'


@pytest.mark.parametrize('path', ['C:/reveal-missing-drive-path/only%2520.py',
                                  r'C:\reveal-missing-drive-path\only%2520.py'])
def test_missing_windows_drive_is_not_multifile_colon_syntax(path):
    assert AstAdapter(path).path == path


@pytest.mark.parametrize('path', ['first.py:second.py', 'C:/first.py:D:/second.py'])
def test_actual_multifile_colon_syntax_still_rejects(path):
    with pytest.raises(ValueError, match='multi-file colon syntax'):
        AstAdapter(path)
