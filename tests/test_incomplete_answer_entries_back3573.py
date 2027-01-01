"""An incomplete answer names every file and folder it could not read in ``meta.errors``, not only the first kind it met
(BACK-3573; the rule is OUTPUT_CONTRACT's, BACK-3558)."""
import json
import os
import subprocess
import sys

import pytest

from reveal.utils.answer_errors import note_errors

UNREADABLE = pytest.mark.skipif(not hasattr(os, 'geteuid') or os.geteuid() == 0,
                                reason='needs a POSIX permission the reader does not have')


@pytest.fixture
def tree(tmp_path, monkeypatch):
    """A project with an unreadable file and a folder that cannot be listed in ``t``, and a folder with no fault."""
    for name in ('t/locked', 'clean'):
        (tmp_path / name).mkdir(parents=True)
    (tmp_path / 'pyproject.toml').write_text('[project]\nname = "x"\n', encoding='utf-8')
    for name in ('t/ok.py', 't/no.py', 't/locked/in.py', 'clean/a.py'):
        (tmp_path / name).write_text('import os\n\n\ndef a():\n    return os.sep\n', encoding='utf-8')
    locked = [tmp_path / 't' / 'no.py', tmp_path / 't' / 'locked']
    for path in locked:
        path.chmod(0)
    monkeypatch.chdir(tmp_path)
    yield tmp_path
    for path in locked:
        path.chmod(0o700)


def _answer(*argv, stdin=None):
    done = subprocess.run([sys.executable, '-m', 'reveal', *argv, '--format', 'json'], capture_output=True, text=True,
                          encoding='utf-8', timeout=120, input=stdin, env={**os.environ, 'REVEAL_NO_UPDATE_CHECK': '1'})
    return done.returncode, json.loads(done.stdout)


def _told(payload):
    """Which of the two losses ``meta.errors`` names, and how often."""
    assert {entry['code'] for entry in payload['meta']['errors']} == {'analysis'}, payload['meta']
    texts = [f"{entry.get('file', '')} {entry['message']}" for entry in payload['meta']['errors']]
    return {name: sum(name in text for text in texts) for name in ('no.py', 'locked')}


@UNREADABLE
@pytest.mark.parametrize('argv', [['contracts', 't'], ['ast', 't'], ['imports', 't'], ['overview', 't'], ['surface', 't'],
                                  ['calls', 't', '--callers', 'a'], ['metrics', 't'], ['check', 't', '--select', 'B001']],
                         ids=lambda argv: argv[0])
def test_a_lost_file_and_a_lost_folder_are_both_named_once(tree, argv):
    code, payload = _answer(*argv)
    assert (code, _told(payload)) == (3, {'no.py': 1, 'locked': 1})


@UNREADABLE
def test_the_metadata_of_a_folder_names_the_folder_it_could_not_list(tree):
    code, payload = _answer('t', '--meta')
    [entry] = payload['meta']['errors']
    assert (code, entry['code'], entry['type'], entry['unit']) == (3, 'analysis', 'analysis_incomplete', 'directories')
    assert 'locked' in entry['message']
    code, payload = _answer('clean', '--meta')
    assert (code, payload['meta']['errors']) == (0, [])


@UNREADABLE
@pytest.mark.parametrize('argv,stdin', [(['check', 'clean'], None), (['check', 'clean/a.py'], None),
                                        (['check', '--stdin'], 'clean/a.py\n')], ids=['folder', 'file', 'list'])
def test_a_project_wide_rule_that_lost_files_elsewhere_says_so(tree, argv, stdin):
    """Nothing in ``clean`` is lost; I002 reads the whole project for cycles and could not."""
    code, payload = _answer(*argv, '--select', 'I002', stdin=stdin)
    assert payload['summary']['scan_disclosures'], payload['summary']
    messages = [entry['message'] for entry in payload['meta']['errors']]
    assert code == 3 and messages and set(messages) <= set(payload['summary']['scan_disclosures'])
    assert any('locked' in text for text in messages) and any('could not be read' in text for text in messages)
    assert {(entry['code'], entry['type']) for entry in payload['meta']['errors']} == {('analysis', 'analysis_failed')}


@UNREADABLE
def test_its_text_says_each_reason_once(tree):
    done = subprocess.run([sys.executable, '-m', 'reveal', 'check', 'clean', '--select', 'I002'], capture_output=True,
                          text=True, encoding='utf-8', timeout=120, env={**os.environ, 'REVEAL_NO_UPDATE_CHECK': '1'})
    assert done.returncode == 3 and (done.stdout + done.stderr).count('could not be read') == 1, done.stdout + done.stderr


@pytest.mark.parametrize('rule,setting', [('I002', 'REVEAL_I002_MAX_FILES'), ('D005', 'REVEAL_D005_MAX_FILES'), ('I002', None)],
                         ids=['I002 capped', 'D005 capped', 'I002 recovered a parse'])
def test_a_capped_scan_and_a_recovered_parse_are_no_failed_read(tmp_path, monkeypatch, rule, setting):
    """Control: both leave the check incomplete, and every file was read."""
    (tmp_path / 'clean').mkdir()
    (tmp_path / 'pyproject.toml').write_text('[project]\nname = "x"\n', encoding='utf-8')
    (tmp_path / 'clean' / 'a.py').write_text('A = 1\n', encoding='utf-8')
    (tmp_path / 'b.py').write_text('def b():\n    pass\n\ndef c(:\n    pass\n', encoding='utf-8')
    if setting:
        monkeypatch.setenv(setting, '1')
    monkeypatch.chdir(tmp_path)
    code, payload = _answer('check', 'clean', '--select', rule)
    assert code == 3 and payload['summary']['scan_disclosures'] and payload['meta']['errors'] == []


FILE = {'type': 'analysis_failed', 'message': '1 file lost: a.py', 'files': ['a.py'], 'failures': [{'path': 'a.py'}]}
FOLDER = {'type': 'analysis_incomplete', 'unit': 'directories', 'message': '1 folder lost: d', 'failures': [{'path': 'd'}]}
RESTATED = {'code': 'analysis', 'type': 'analysis_incomplete', 'unit': 'directories', 'message': '1 folder lost: d'}


@pytest.mark.parametrize('present,added', [
    ([], ['1 file lost: a.py', '1 folder lost: d']),
    ([{'code': 'analysis', 'file': 'a.py', 'message': 'denied'}], ['1 folder lost: d']),
    ([{'code': 'analysis', 'file': 'other.py', 'message': 'denied'}], ['1 file lost: a.py', '1 folder lost: d']),
    ([RESTATED], ['1 file lost: a.py']),
    ([{**RESTATED, 'message': 'head: 1 folder lost: d'}], ['1 file lost: a.py']),
    ([{'code': 'analysis', 'message': 'the whole answer failed'}], []),
    ([{'code': 'invalid_request', 'message': 'another line'}], ['1 file lost: a.py', '1 folder lost: d']),
], ids=['none', 'the file', 'another file', 'the folder', 'the folder of one side', 'the answer itself', 'a refusal'])
def test_a_loss_is_added_unless_an_entry_tells_it(present, added):
    result = {'meta': {'warnings': [FILE, FOLDER], 'errors': list(present)}}
    for _ in range(2):  # an answer is completed where it is made and again where it is written
        note_errors(result, lost=True)
        assert [entry['message'] for entry in result['meta']['errors'][len(present):]] == added
