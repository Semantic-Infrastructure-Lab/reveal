"""``reveal diff`` of a file ``reveal FILE`` refuses is an invalid request, exit 2, as there (BACK-3554 point 42).

It was answered as a failed analysis: a ``ValueError``, ``adapter_error``, exit 3. A plain text file has no analyzer
either, but ``reveal README`` reads it: it has nothing to compare, and is declined as JSON is, exit 0 (BACK-3573).
"""
import json

import pytest

from conftest import _run_reveal_direct

pygit2 = pytest.importorskip('pygit2')

PNG = b'\x89PNG\r\n\x1a\n\x00\x01\xff'
LATIN = b'caf\xe9 au lait\n'  # not UTF-8: `reveal FILE` refuses it, whatever its bytes decode to with replacement
TEXTS = ('README', 'Makefile')


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """A repository of two commits with a picture, a Python file, a JSON file, a Rakefile and files of plain text, one of
    them not UTF-8; the first three differ."""
    repo = pygit2.init_repository(str(tmp_path))
    parents = []
    for index in range(2):
        (tmp_path / 'logo.png').write_bytes(PNG + bytes([index]))
        (tmp_path / 'app.py').write_text(f'def add(a):\n    return a + {index}\n', encoding='utf-8')
        (tmp_path / 'data.json').write_text(f'{{"a": {index}}}\n', encoding='utf-8')
        (tmp_path / 'Rakefile').write_text('def build\nend\n', encoding='utf-8')
        (tmp_path / 'README').write_text('hi\n', encoding='utf-8')
        (tmp_path / 'Makefile').write_text('all:\n\techo\n', encoding='utf-8')
        (tmp_path / 'LATIN').write_bytes(LATIN)
        for name in ('logo.png', 'app.py', 'data.json', 'Rakefile', 'LATIN', *TEXTS):
            repo.index.add(name)
        repo.index.write()
        signature = pygit2.Signature('Ann', 'ann@example.com', 1700000000 + index, 0)
        parents = [repo.create_commit('HEAD', signature, signature, f'commit {index}', repo.index.write_tree(), parents)]
    (tmp_path / 'other.png').write_bytes(PNG)
    monkeypatch.chdir(tmp_path)
    return tmp_path


PAIRS = {
    'two pictures': ('logo.png', 'other.png'),
    'the left side': ('logo.png', 'app.py'),
    'the right side': ('app.py', 'logo.png'),
    'a file URI': ('file://logo.png', 'app.py'),
    'a folder against it': ('.', 'logo.png'),
    'one element': ('logo.png', 'app.py/add'),
    'git REF/path': ('git://HEAD~1/logo.png', 'app.py'),
    'git path@REF': ('git://logo.png@HEAD~1', 'app.py'),
    'git path@REF on the right': ('app.py', 'git://logo.png@HEAD~1'),
}


def _refused(sides):
    run = _run_reveal_direct('diff', *sides, '--format', 'json')
    doc = json.loads(run.stdout)
    return run.returncode, [error['code'] for error in doc['meta']['errors']], doc.get('error')


@pytest.mark.parametrize('pair', list(PAIRS))
def test_a_file_no_analyzer_reads_is_an_invalid_request(folder, pair):
    assert _refused(PAIRS[pair]) == (2, ['invalid_request'], 'No analyzer found for file: logo.png')


@pytest.mark.parametrize('form', ['{}', 'git://HEAD/{}', 'git://{}@HEAD'])
@pytest.mark.parametrize('name', TEXTS)
def test_plain_text_is_declined_as_json_is(folder, name, form):
    """``reveal README`` reads the file, so it is no invalid request: it has no functions to compare (BACK-3573)."""
    assert _run_reveal_direct(name).returncode == 0
    side = form.format(name)
    for sides, declined in (((side, side), side), (('app.py', side), side), (('.', side), side), (('data.json', side), 'data.json')):
        run = _run_reveal_direct('diff', *sides, '--format', 'json')
        doc = json.loads(run.stdout)
        assert (run.returncode, doc.get('applicable'), doc['meta']['errors']) == (0, False, []), sides
        assert f'diff:// compares functions, classes and imports; {declined} (' in doc['reason'], sides


def test_plain_text_of_another_repository_is_declined_too(folder, tmp_path_factory, monkeypatch):
    """``git://PATH@REF`` reads the repository PATH is in, not the one the command runs in."""
    (folder / 'sub').mkdir()
    for start, side in ((tmp_path_factory.mktemp('elsewhere'), (folder / 'README').as_posix()), (folder / 'sub', '../README')):
        monkeypatch.chdir(start)
        run = _run_reveal_direct('diff', f'git://{side}@HEAD', f'git://{side}@HEAD', '--format', 'json')
        assert (run.returncode, json.loads(run.stdout).get('applicable')) == (0, False), run.stderr


@pytest.mark.parametrize('form', ['{}', 'git://HEAD/{}', 'git://{}@HEAD'])
def test_text_that_is_not_utf_8_is_refused_by_both(folder, form):
    """Control: the bytes decide, not a decoded copy of them."""
    assert _run_reveal_direct('LATIN').returncode == 2
    assert _refused((form.format('LATIN'), 'app.py')) == (2, ['invalid_request'], 'No analyzer found for file: LATIN')


def test_a_helm_template_is_refused_by_both(folder):
    """Control: text that ``reveal FILE`` refuses by decision (BACK-2902)."""
    (folder / 'chart' / 'templates').mkdir(parents=True)
    (folder / 'chart' / 'Chart.yaml').write_text('name: x\n', encoding='utf-8')
    (folder / 'chart' / 'templates' / 'a.yaml').write_text('a: {{ .Values.a }}\n', encoding='utf-8')
    side = 'chart/templates/a.yaml'
    assert _run_reveal_direct(side).returncode == 2
    assert _refused((side, 'app.py'))[:2] == (2, ['invalid_request'])


def test_the_text_and_the_api_refuse_it_too(folder):
    from reveal import api
    from reveal.errors import RequestValidationError
    run = _run_reveal_direct('diff', 'logo.png', 'other.png')
    assert (run.returncode, run.stdout) == (2, '') and 'No analyzer found for file: logo.png' in run.stderr
    with pytest.raises(RequestValidationError, match='No analyzer found for file: logo.png'):
        api.query('diff://logo.png:other.png')


@pytest.mark.parametrize('sides,code,applicable', [(('git://HEAD~1/app.py', 'app.py'), 0, True),
                                                   (('data.json', 'data.json'), 0, False)])
def test_a_file_an_analyzer_reads_is_answered_as_before(folder, sides, code, applicable):
    """Control: code is compared, and a file with no functions is declined, exit 0."""
    run = _run_reveal_direct('diff', *sides, '--format', 'json')
    assert run.returncode == code and json.loads(run.stdout).get('applicable', True) is applicable


def test_a_folder_with_such_a_file_in_it_is_compared(folder):
    """Control: only a side the caller names is refused."""
    run = _run_reveal_direct('diff', 'git://HEAD~1/.', '.', '--format', 'json')
    assert run.returncode == 0, run.stderr
    assert [warning['files'] for warning in json.loads(run.stdout)['meta']['warnings']] == [['app.py', 'data.json']]


def test_an_analyzer_that_fails_is_still_a_failed_analysis(folder, monkeypatch):
    """Control: exit 3 is left for a file that has an analyzer."""
    from reveal.analyzers.python import PythonAnalyzer

    def broken(self, *args, **kwargs):
        raise ValueError('the parser broke')
    monkeypatch.setattr(PythonAnalyzer, 'get_structure', broken)
    code, errors, message = _refused(('app.py', 'app.py'))
    assert code == 3 and errors == ['adapter_error'] and message == 'the parser broke'


def test_a_file_reveal_cannot_read_at_a_ref_is_not_the_request_s_fault(folder):
    """Control: a Rakefile has an analyzer, by its name, which the copy of the blob loses (BACK-3548): reveal's failure."""
    assert _run_reveal_direct('diff', 'Rakefile', 'Rakefile').returncode == 0
    assert _refused(('git://HEAD/Rakefile', 'Rakefile'))[:2] == (3, ['adapter_error'])
    assert _refused(('git://Rakefile@HEAD', 'Rakefile'))[:2] == (0, [])  # declined as not applicable
