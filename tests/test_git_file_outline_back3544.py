"""``reveal git FILE@REF --format json`` gives the outline of the file as ``reveal FILE --format json`` does (BACK-3544).

It put the analyzer's raw result under ``structure``: a second envelope whose ``source`` was the temp file the blob was
written to, and, for a file that does not parse, an ``error`` nothing read, so a broken document exited 0.
"""
import json
import subprocess
import tempfile

import pytest

from conftest import _run_reveal_direct as run
from outline_samples import EXTENSIONS, sample_name, write_samples
from reveal import api
from reveal.registry import get_analyzer

pytest.importorskip('pygit2')

BROKEN = {'open.conf': 'server {\n  listen 80;\n  location / {\n    root /a;\n', 'half.toml': 'a = 1\nb = = 2\n',
          'bad.xml': '<root></bad>', 'bad.docx': 'not zip', 'empty.xml': '<root/>', 'notes.unknown_kind': 'text\n'}
# What the document of a path read says of the path read itself: a ref has no element read to point at.
READ_ONLY = {'extractable'}
# What git's own answer adds.
GIT_ONLY = {'blob_text', 'blob_analysis'}
ARCHIVES = {'docx', 'xlsx', 'pptx', 'odt', 'ods', 'odp'}


def git(*argv):
    subprocess.run(['git', '-c', 'user.name=a', '-c', 'user.email=a@example.com', '-c', 'commit.gpgsign=false', '-c', 'core.autocrlf=false',
                    *argv], check=True, capture_output=True, timeout=60)


@pytest.fixture(scope='module')
def repository(tmp_path_factory):
    root = tmp_path_factory.mktemp('outlines_at_a_ref')
    write_samples(root)
    for name, text in BROKEN.items():
        (root / name).write_text(text, encoding='utf-8', newline='\n')
    git('-C', str(root), 'init', '-q')
    git('-C', str(root), 'add', '-f', '.')
    git('-C', str(root), 'commit', '-qm', 'one')
    return root


@pytest.fixture(autouse=True)
def in_repository(repository, monkeypatch):
    monkeypatch.chdir(repository)


def at_head(name):
    result = run('git', f'{name}@HEAD', '--format', 'json')
    return result.returncode, json.loads(result.stdout)


def read_at_a_ref(ext):
    """git picks the analyzer by the suffix alone, with no generic fallback, and hands it the blob's text, so a file named by
    its whole name, a fallback language and a zip archive are not outlined at a ref."""
    return ext.startswith('.') and get_analyzer(sample_name(ext), allow_fallback=False) is not None and ext[1:] not in ARCHIVES


OUTLINED = [ext for ext in EXTENSIONS if ext.startswith('.') and ext[1:] not in ARCHIVES]


def test_the_extensions_a_ref_does_not_outline_are_the_ones_named_here():
    unread = {ext for ext in EXTENSIONS if not read_at_a_ref(ext)}
    fallbacks = {ext for ext in EXTENSIONS if ext.startswith('.') and get_analyzer(sample_name(ext), allow_fallback=False) is None}
    assert unread == {'dockerfile', *('.' + kind for kind in ARCHIVES), *fallbacks}
    assert len(OUTLINED) > 60


@pytest.mark.parametrize('ext', OUTLINED)
def test_the_outline_at_a_ref_is_the_files_own(ext):
    name = sample_name(ext)
    code, answer = at_head(name)
    if not read_at_a_ref(ext):
        assert (code, answer['structure'], answer['meta']['blob_analysis']) == (0, {}, {'available': False})
        assert 'analyzer' not in answer
        return
    document = json.loads(run(name, '--format', 'json').stdout)
    assert code == 0 and answer['type'] == 'git_file_structure'
    for rows in document['structure'].values():  # the answer names its file once, in `path`
        for row in rows if isinstance(rows, list) else [rows]:
            if isinstance(row, dict):
                row.pop('file', None)
    for key in ('analyzer', 'structure', 'relationships'):
        assert answer.get(key) == document.get(key), key
    assert ({key: value for key, value in answer['meta'].items() if key not in GIT_ONLY}
            == {key: value for key, value in document['meta'].items() if key not in READ_ONLY})


@pytest.mark.parametrize('name', [*(sample_name(ext) for ext in EXTENSIONS), *BROKEN])
def test_no_temp_path_and_one_envelope(name):
    _, answer = at_head(name)
    text = json.dumps(answer)
    assert tempfile.gettempdir() not in text
    assert text.count('"contract_version"') == 1
    assert not {'type', 'source', 'meta', 'error', '_has_errors'} & set(answer['structure'])


def test_the_python_api_gives_the_same_answer():
    answer = json.loads(json.dumps(api.query('git', 'sample.toml@HEAD'), default=str))
    assert answer == at_head('sample.toml')[1]
    assert answer['analyzer']['language'] == 'toml'


def test_a_recovered_parse_keeps_what_the_analyzer_said_of_it():
    code, answer = at_head('open.conf')
    assert code == 3
    assert [warning['type'] for warning in answer['meta']['warnings']] == ['unbalanced_braces', 'analysis_incomplete']
    assert (answer['analyzer']['language'], answer['meta']['confidence']) == ('nginx', 0.5)
    code, answer = at_head('half.toml')
    assert (code, answer['meta']['confidence'], answer['meta']['parse_mode']) == (3, 0.5, 'tree_sitter_partial')
    assert [warning['type'] for warning in answer['meta']['warnings']] == ['analysis_incomplete']


@pytest.mark.parametrize('name, cause', [('bad.xml', 'XML parse error: mismatched tag'), ('bad.docx', 'Invalid ZIP archive')])
def test_a_file_that_does_not_parse_fails_and_says_why(name, cause):
    code, answer = at_head(name)
    assert code == 3 and answer['error'].startswith(cause)
    assert cause in run('git', f'{name}@HEAD').stderr


@pytest.mark.parametrize('name, said', [('empty.xml', False), ('notes.unknown_kind', True)])
def test_the_text_says_no_analysis_only_when_there_is_none(name, said):
    result = run('git', f'{name}@HEAD')
    assert result.returncode == 0
    assert ('no structured analysis available' in result.stdout) is said
