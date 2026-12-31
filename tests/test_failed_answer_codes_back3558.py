"""A failed read is ``analysis`` in ``meta.errors`` on every noun, in every transport (BACK-3558, BACK-3543 point 18).

One unreadable file, asked of each noun that reads files. The nouns come from the registry's own tables, so the next one
that joins them is held to the rule. A file reveal parsed through error recovery was read: it has its warning and no
error entry, which is the control.
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

import reveal
from reveal import api
from reveal.errors import AnalysisFailedError

UNREADABLE = pytest.mark.skipif(not hasattr(os, 'geteuid') or os.geteuid() == 0,
                                reason='needs a POSIX permission the reader does not have')

# Every noun that answers for a path it reads: the request on one file, and on a folder that holds only that file.
FILE_REQUESTS = {
    'ast': ['ast', 'lone/no.py'], 'calls': ['calls', 'lone/no.py', '--callers', 'a'], 'check': ['check', 'lone/no.py'],
    'contracts': ['contracts', 'lone/no.py'], 'diff': ['diff', 'lone/no.py', 'ok.py'], 'imports': ['imports', 'lone/no.py'],
    'metrics': ['metrics', 'lone/no.py'],
    'overview': ['overview', 'lone/no.py'], 'pack': ['pack', 'lone/no.py'], 'read': ['lone/no.py'],
    'grep': ['lone/no.py', '--grep', 'a'], 'surface': ['surface', 'lone/no.py'],
}
FOLDER_REQUESTS = {
    **{label: [word.replace('lone/no.py', 'lone') for word in argv] for label, argv in FILE_REQUESTS.items()
       if label not in ('diff', 'read')},
    'tree': ['lone'], 'markdown': ['markdown', 'notes'],
}
# A folder that cannot be listed.
DENIED_REQUESTS = {noun: [noun, 'denied'] for noun in
                   ('ast', 'check', 'contracts', 'imports', 'markdown', 'metrics', 'overview', 'pack', 'patches', 'surface')}
DENIED_REQUESTS.update({'calls': ['calls', 'denied', '--callers', 'a'], 'tree': ['denied'],
                        'grep': ['denied', '--grep', 'a'], 'overview-scope': ['overview', 'denied', '--imports', 'off']})
REQUESTS = {f'{where}:{label}': argv for where, table in (
    ('file', FILE_REQUESTS), ('folder', FOLDER_REQUESTS), ('denied', DENIED_REQUESTS)) for label, argv in table.items()}


@pytest.fixture
def tree(tmp_path, monkeypatch):
    for name in ('lone', 'notes', 'denied'):
        (tmp_path / name).mkdir()
    (tmp_path / 'lone' / 'no.py').write_text('def a():\n    pass\n', encoding='utf-8')
    (tmp_path / 'notes' / 'no.md').write_text('# T\n', encoding='utf-8')
    (tmp_path / 'ok.py').write_text('def a():\n    pass\n', encoding='utf-8')
    (tmp_path / 'recovered.py').write_text('def a():\n    pass\n\ndef b(:\n    pass\n', encoding='utf-8')
    locked = [tmp_path / 'lone' / 'no.py', tmp_path / 'notes' / 'no.md', tmp_path / 'denied']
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


def _codes(payload):
    return {entry.get('code') for entry in payload['meta']['errors']}


@UNREADABLE
@pytest.mark.parametrize('label', sorted(REQUESTS))
def test_a_failed_read_is_analysis_on_every_noun(tree, label):
    code, payload = _answer(*REQUESTS[label])
    assert (code, _codes(payload)) == (3, {'analysis'}), payload['meta']


@UNREADABLE
def test_an_entry_says_what_was_lost(tree):
    """The entry is the loss warning's own sentence, once, and keeps the warning's type; the warning stays."""
    _, payload = _answer('ast', 'lone')
    (entry,), (warning,) = payload['meta']['errors'], payload['meta']['warnings']
    assert entry == {'code': 'analysis', 'type': 'analysis_failed', 'message': warning['message']}
    assert 'lone/no.py' in entry['message']


@UNREADABLE
@pytest.mark.parametrize('label', ['folder:ast', 'folder:pack', 'folder:surface', 'folder:overview', 'denied:ast'])
def test_text_says_the_loss_once(tree, label):
    """The entry repeats a warning the text already prints, so the text does not print it again."""
    _, payload = _answer(*REQUESTS[label])
    done = subprocess.run([sys.executable, '-m', 'reveal', *REQUESTS[label]], capture_output=True, text=True,
                          encoding='utf-8', timeout=120)
    message = payload['meta']['errors'][0]['message']
    assert (done.stdout + done.stderr).count(message) <= 1


@UNREADABLE
def test_the_other_transports_say_it_too(tree):
    code, batch = _answer('--stdin', stdin='surface lone\nast lone\n')
    assert code == 3
    assert [_codes(row['data']) for row in batch['results']] == [{'analysis'}, {'analysis'}]
    assert _codes(api.query('surface', 'lone')) == {'analysis'}
    with pytest.raises(AnalysisFailedError) as failed:
        api.query('ast', 'lone')
    assert _codes(failed.value.result) == {'analysis'}


@UNREADABLE
def test_a_list_names_the_file_it_could_not_read(tree):
    """The loss is one the invocation records, beside the document; a refused line keeps its own code."""
    assert _codes(_answer('--stdin', stdin='lone/no.py\nok.py\n')[1]) == {'analysis'}
    code, payload = _answer('check', '--stdin', stdin='lone/no.py\nok.py\nenv://PATH\n')
    assert (code, _codes(payload)) == (3, {'analysis', 'invalid_request'})


def test_a_recovered_parse_is_not_a_failed_read(tree):
    code, payload = _answer('ast', 'recovered.py')
    assert code == 3 and payload['meta']['errors'] == []
    assert 'parse_recovered' in {warning['type'] for warning in payload['meta']['warnings']}


@UNREADABLE
def test_an_import_map_that_failed_is_analysis_once(tree):
    """overview's import map is another noun's answer: its failure is this answer's, not a malformed answer of reveal's.
    Python 3.14 lets the import walk find the loss itself where 3.12 raises, so the entry's ``file`` is not asserted."""
    code, payload = _answer('overview', 'denied')
    (entry,) = payload['meta']['errors']
    assert (code, payload['map_status'], entry['code']) == (3, 'failed', 'analysis')
    assert payload['error'] == 'Required analysis failed: no required input could be analyzed'


@UNREADABLE
@pytest.mark.parametrize('noun', ['contracts', 'surface'])
def test_one_lost_file_and_nothing_read_stay_apart(tree, noun):
    """The two once had two codes. ``error`` tells them apart, and it did not move: a scan that lists no folder failed,
    and one that lost a file of several is incomplete."""
    (tree / 'lone' / 'ok.py').write_text('def a():\n    pass\n', encoding='utf-8')
    nothing, some = _answer(noun, 'denied'), _answer(noun, 'lone')
    assert (nothing[0], some[0]) == (3, 3) and _codes(nothing[1]) == _codes(some[1]) == {'analysis'}
    assert nothing[1]['error'] and not some[1].get('error')


def test_no_code_the_source_writes_is_in_the_old_form():
    """The rule on the source, for a failure no request here reaches: a code is one lower-case word or several."""
    package = Path(reveal.__file__).parent
    written = {code: path.name for path in package.rglob('*.py')
               for code in re.findall(r"""['"]code['"]\s*:\s*['"](E_\w+)['"]""", path.read_text(encoding='utf-8'))}
    assert written == {}


def test_a_clean_answer_has_no_error(tree):
    code, payload = _answer('ast', 'ok.py')
    assert (code, payload['meta']['errors']) == (0, [])


def test_codex_without_its_database_is_an_invalid_request(tmp_path):
    env = {**os.environ, 'HOME': str(tmp_path), 'USERPROFILE': str(tmp_path), 'REVEAL_NO_UPDATE_CHECK': '1'}
    env.pop('CODEX_HOME', None)
    done = subprocess.run([sys.executable, '-m', 'reveal', 'codex', '--format', 'json'], capture_output=True, text=True,
                          encoding='utf-8', timeout=120, env=env)
    payload = json.loads(done.stdout)
    assert done.returncode == 2
    assert payload['meta']['errors'] == [{'code': 'invalid_request', 'message': payload['error']}]
