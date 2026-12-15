"""``reveal pack PATH --against REF`` names the compared git ref; ``--since`` notes it until 1.0 (BACK-2871).

pack's ``since`` was a git ref where every other ``--since`` is a time window, and the other ref comparisons are
spelled ``--against``.
"""
import json
import subprocess

import pytest

from conftest import _run_reveal_direct as run
from reveal import api
from reveal.errors import RequestValidationError

pytestmark = pytest.mark.component


def _git(root, *args):
    return subprocess.run(['git', '-c', 'user.name=Reveal fixture', '-c', 'user.email=fixture@example.invalid', *args],
                          cwd=root, capture_output=True, text=True, encoding='utf-8', timeout=15, check=True)


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / 'repo'
    root.mkdir()
    _git(root, 'init', '-q')
    (root / 'changed.py').write_text('def f():\n    return 1\n', encoding='utf-8')
    (root / 'same.py').write_text('def g():\n    return 1\n', encoding='utf-8')
    _git(root, 'add', '.')
    _git(root, 'commit', '-qm', 'one')
    (root / 'changed.py').write_text('def f():\n    return 2\n', encoding='utf-8')
    _git(root, 'commit', '-qam', 'two')
    return root


def _document(*argv):
    answer = run(*argv, '--format', 'json')
    assert answer.returncode == 0, answer.stdout + answer.stderr
    return json.loads(answer.stdout)


def _without_notes(document):
    warnings = [w for w in document['meta'].get('warnings', []) if w.get('type') != 'retired_spelling']
    return {**document, 'meta': {**document['meta'], 'warnings': warnings}}


def _notes(document):
    return [w['message'] for w in document['meta'].get('warnings', []) if w.get('type') == 'retired_spelling']


@pytest.mark.parametrize('extra', [(), ('--content',)])
def test_against_names_the_changed_files_and_says_nothing(repo, extra):
    new = _document('pack', str(repo), '--against', 'HEAD~1', *extra)
    assert [f['relative'] for f in new['files'] if f.get('changed')] == ['changed.py']
    assert new['meta']['changed_files_count'] == 1
    assert not _notes(new)
    text = run('pack', str(repo), '--against', 'HEAD~1', *extra)
    assert text.returncode == 0, text.stderr
    assert 'changed.py' in text.stdout and 'deprecated' not in text.stderr


@pytest.mark.until_cut
def test_against_answers_as_since_did_and_says_nothing(repo):
    new = _document('pack', str(repo), '--against', 'HEAD~1')
    old = _document('pack', str(repo), '--since', 'HEAD~1')
    assert [f['relative'] for f in new['files'] if f.get('changed')] == ['changed.py']
    assert not _notes(new)
    assert _without_notes(old) == _without_notes(new)


@pytest.mark.until_cut
@pytest.mark.parametrize('extra', [(), ('--content',)])
def test_since_prints_one_note_naming_against_and_keeps_the_text(repo, extra):
    new = run('pack', str(repo), '--against', 'HEAD~1', *extra)
    old = run('pack', str(repo), '--since', 'HEAD~1', *extra)
    assert (old.returncode, new.returncode) == (0, 0), old.stderr + new.stderr
    assert old.stdout == new.stdout
    assert 'deprecated' not in new.stderr
    assert old.stderr.count('is deprecated') == 1
    assert '--against REF' in old.stderr


@pytest.mark.until_cut
def test_a_uri_since_is_told_the_against_flag(repo):
    notes = _notes(_document(f'pack://{repo}?since=HEAD~1'))
    assert len(notes) == 1 and "--against 'HEAD~1'" in notes[0] and '--since' not in notes[0], notes


def test_the_typed_keyword_is_against(repo):
    new = api.query('pack', str(repo), against='HEAD~1')
    assert new['meta']['changed_files_count'] == 1
    assert [f['relative'] for f in new['files'] if f.get('changed')] == ['changed.py']
    assert not _notes(new)


@pytest.mark.until_cut
def test_the_typed_since_keyword_answers_as_against(repo):
    new = api.query('pack', str(repo), against='HEAD~1')
    assert _without_notes(api.query('pack', str(repo), since='HEAD~1')) == _without_notes(new)


def test_two_different_against_refs_are_refused_and_equal_ones_are_one(repo):
    answer = run('pack', str(repo), '--against', 'HEAD~1', '--against', 'HEAD')
    assert answer.returncode == 2, answer.stdout + answer.stderr
    assert '--against HEAD~1 and --against HEAD' in answer.stderr
    assert run('pack', str(repo), '--against', 'HEAD~1', '--against', 'HEAD~1').returncode == 0
    with pytest.raises(RequestValidationError, match='against takes one value'):
        api.query('pack', str(repo), against=['HEAD~1', 'HEAD'])


@pytest.mark.until_cut
def test_two_different_refs_are_refused_and_equal_ones_are_one(repo):
    answer = run('pack', str(repo), '--against', 'HEAD~1', '--since', 'HEAD')
    assert answer.returncode == 2, answer.stdout + answer.stderr
    assert '--against' in answer.stderr and '--since' in answer.stderr
    assert run('pack', str(repo), '--against', 'HEAD~1', '--since', 'HEAD~1').returncode == 0
    with pytest.raises(RequestValidationError):
        api.query('pack', str(repo), against='HEAD~1', since='HEAD')


def test_an_against_ref_that_names_nothing_exits_2_naming_the_flag(repo):
    answer = run('pack', str(repo), '--against', 'nosuchref')
    assert answer.returncode == 2, answer.stdout + answer.stderr
    assert '--against: Cannot resolve ref: nosuchref' in answer.stdout + answer.stderr


def test_help_teaches_against_only():
    text = run('pack', '--help').stdout
    assert '--against REF' in text and '--since' not in text


def test_the_mcp_since_argument_prints_no_note(repo):
    pytest.importorskip('mcp')
    from reveal.mcp_server import reveal_pack
    shown = reveal_pack(str(repo), since='HEAD~1')
    assert 'changed.py' in shown and 'deprecated' not in shown, shown
