"""AST URI resources follow the shared existing-path-first codec.

Every ast:// request is refused (request:ast). The noun form takes the path as typed, never decoded: each codec case
that also checks what an odd path answers runs on the noun form.
"""

import json
import subprocess
import sys
from urllib.parse import quote

import pytest

from conftest import _run_reveal_direct as run
from reveal.api import query
from reveal.adapters.ast.adapter import AstAdapter
from reveal.adapters.factory import _canonical_init


def source(path, name='alpha'):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'def {name}():\n    return 1\n', encoding='utf-8')
    return path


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


@pytest.mark.parametrize('noun', ['ast', 'imports', 'metrics'])
def test_real_cli_nouns_read_an_odd_path(tmp_path, noun):
    path = source(tmp_path / 'space Ω & % +' / 'app.py')
    result = subprocess.run([sys.executable, '-m', 'reveal', noun, path.as_posix(), '--format', 'json'],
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


def test_a_noun_path_is_never_decoded_and_the_constructors_decode_once(tmp_path):
    literal = source(tmp_path / 'literal%20name.py', 'literal')
    source(tmp_path / 'literal name.py', 'decoded')
    assert query('ast', literal.as_posix())['results'][0]['name'] == 'literal'
    assert _noun(literal.as_posix())['results'][0]['name'] == 'literal'
    once = tmp_path / 'only%2520.py'
    source(tmp_path / 'only .py', 'too_far')
    assert _canonical_init(AstAdapter, once.as_posix()).path == once.as_posix()
    assert AstAdapter(quote(literal.as_posix(), safe='/:')).path == quote(literal.as_posix(), safe='/:')


def test_projection_failure_and_mode_identity_on_an_odd_noun_path(tmp_path):
    path = source(tmp_path / 'space name' / 'app.py')
    path.with_name('broken.py').write_text('def broken(:\n', encoding='utf-8')
    command = run('ast', path.parent.as_posix(), '--format', 'json', '--fields', 'results')
    assert command.returncode == 3, command.stderr
    assert json.loads(command.stdout)['results']
    failed = run('ast', (path.parent / 'missing').as_posix(), '--view', 'dict-heatmap', '--format', 'json')
    assert failed.returncode == 2
    assert json.loads(failed.stdout)['type'] == 'ast_dict_heatmap'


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
