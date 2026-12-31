"""``reveal.check()`` raises where ``reveal check FILE`` exits 2 or 3; it returned ``[]`` (BACK-3166, ruling R7).

``check('bad.py')`` returned an empty list for a file that does not parse, and ``check('a.py', select=['ZZZ'])`` for a rule
no reveal has: both read as clean, and a list has no place to say otherwise. The command is the oracle: each request is
run both ways, and the call returns the command's findings, or raises what the command's exit means with its text.
"""
import json
import os

import pytest

from conftest import _run_reveal_in
from reveal import api
from reveal.errors import AnalysisFailedError, RequestValidationError
from reveal.rules import RuleRegistry

pytestmark = pytest.mark.cli

FILES = {
    'high.py': 'import os\ntry:\n    x = 1\nexcept:\n    pass\n', 'clean.py': 'def f():\n    return 1\n',
    'bad.py': 'def f(:\n    x = = 3\n', 'bad.js': 'function ( { return 1; }\n', 'bad.json': '{"a": \n', 'bad.xml': '<a><b></a>',
    'bad.ipynb': 'not a notebook\n', 'good.json': '{"a": 1}\n', 'n.conf': 'server { listen 443 ssl; server_name x.com; }\n',
    'r.md': '# T\n\n[b](nope.md)\n', 'notes.zzz': 'plain text\n',
}
BROKEN = {name for name in FILES if name.startswith('bad.')}


def _tree(tmp_path, name):
    """Each file in a folder of its own: a rule that reads the project reads that file alone."""
    folder = tmp_path / 'proj'
    folder.mkdir()
    (folder / '.git').mkdir()
    (folder / name).write_text(FILES[name], encoding='utf-8')
    return folder


def _document(folder, name, *words):
    run = _run_reveal_in(folder, 'check', name, '--severity', 'low', *words, '--format', 'json')
    return run.returncode, json.loads(run.stdout)


def _rows(findings):
    return sorted((f['line'], f['rule_code'], f['message']) for f in findings)


@pytest.mark.parametrize('name', sorted(FILES))
def test_a_file_answers_or_raises_as_the_command_exits(tmp_path, monkeypatch, name):
    folder = _tree(tmp_path, name)
    code, document = _document(folder, name)
    monkeypatch.chdir(folder)
    assert (code == 3) == (name in BROKEN), document
    if code != 3:
        assert _rows(finding.to_dict() for finding in api.check(name)) == _rows(document['files'][0]['detections'])
        return
    with pytest.raises(AnalysisFailedError, match=f'^{name}: .') as failed:
        api.check(name)
    held = failed.value.result
    assert (held['type'], held['source'], held['summary']['exit_code']) == ('check', name, 3)
    assert _rows(held['files'][0]['detections']) == _rows(document['files'][0]['detections'])
    assert {w['type'] for w in held['meta']['warnings']} >= {w['type'] for w in document['meta']['warnings']}


def test_a_rule_that_crashes_is_no_clean_answer(tmp_path, monkeypatch):
    folder = _tree(tmp_path, 'high.py')
    monkeypatch.chdir(folder)
    RuleRegistry.discover()
    rule = next(rule for rule in RuleRegistry._rules if rule.code == 'B001')

    def crash(self, *args, **kwargs):
        raise RuntimeError('INJECTED')
    monkeypatch.setattr(rule, 'check', crash)
    assert _document(folder, 'high.py')[0] == 3
    with pytest.raises(AnalysisFailedError, match='rule B001 crashed.*INJECTED'):
        api.check('high.py')
    assert [finding.rule_code for finding in api.check('high.py', select=['I001'])] == ['I001']


@pytest.mark.parametrize('given,option', [({'select': ['ZZZ']}, '--select=ZZZ'), ({'ignore': ['ZZZ']}, '--ignore=ZZZ'), ({'select': ['B', 'S999']}, '--select=B,S999'),
                                          ({'select': []}, '--select='), ({'select': ()}, '--select='), ({'select': ''}, '--select='), ({'select': ['']}, '--select='), ({'ignore': ''}, '--ignore='), ({'select': ('ZZZ',)}, '--select=ZZZ'), ({'ignore': ('ZZZ',)}, '--ignore=ZZZ'), ({'select': ['b001']}, '--select=b001')], ids=str)
def test_a_rule_selection_that_names_no_rule_is_an_invalid_request(tmp_path, monkeypatch, given, option):
    folder = _tree(tmp_path, 'high.py')
    refused = _run_reveal_in(folder, 'check', 'high.py', option)
    assert refused.returncode == 2
    monkeypatch.chdir(folder)
    with pytest.raises(RequestValidationError) as raised:
        api.check('high.py', **given)
    said = str(raised.value).split(' (reveal help')[0]
    assert said in refused.stderr and ('unknown rule code' in said or 'names no rule' in said)


@pytest.mark.parametrize('given,rules', [({'select': ['B']}, ['B001']), ({'select': ['B', 'I001']}, ['B001', 'I001']), ({'select': 'B,I001'}, ['B001', 'I001']),
                                         ({'select': ['B001', 'I001'], 'ignore': ['I']}, ['B001']), ({'select': ['B'], 'ignore': []}, ['B001']),
                                         ({'select': ('B',), 'ignore': ()}, ['B001']), ({'select': ('B', 'I001'), 'ignore': ('I',)}, ['B001']), ({'select': 'B,I001', 'ignore': 'I'}, ['B001']),
                                         ({'select': [' B001 ']}, ['B001'])], ids=str)
def test_a_selection_that_names_rules_runs_them(tmp_path, monkeypatch, given, rules):
    monkeypatch.chdir(_tree(tmp_path, 'high.py'))
    assert sorted({finding.rule_code for finding in api.check('high.py', **given)}) == rules


def test_an_empty_sequence_ignores_nothing(tmp_path, monkeypatch):
    """``ignore=()`` raised, as the text ``''`` does; a caller's own empty collection of codes is no blank shell variable."""
    monkeypatch.chdir(_tree(tmp_path, 'high.py'))
    every = _rows(finding.to_dict() for finding in api.check('high.py'))
    assert every
    for nothing in (None, [], ()):
        assert _rows(finding.to_dict() for finding in api.check('high.py', ignore=nothing)) == every, repr(nothing)


def test_a_file_no_analyzer_reads_is_an_invalid_request(tmp_path, monkeypatch):
    folder = _tree(tmp_path, 'clean.py')
    (folder / 'logo.png').write_bytes(b'\x89PNG\x00\x00')
    assert _document(folder, 'logo.png')[0] == 2
    monkeypatch.chdir(folder)
    with pytest.raises(RequestValidationError, match='No analyzer found for file .logo.png'):
        api.check('logo.png')


@pytest.mark.skipif(os.name == 'nt' or not hasattr(os, 'geteuid') or os.geteuid() == 0, reason='needs a file mode that binds')
def test_a_file_that_cannot_be_read_still_raises_its_own_error(tmp_path, monkeypatch):
    folder = _tree(tmp_path, 'clean.py')
    monkeypatch.chdir(folder)
    (folder / 'clean.py').chmod(0)
    try:
        with pytest.raises(PermissionError):
            api.check('clean.py')
    finally:
        (folder / 'clean.py').chmod(0o600)
    with pytest.raises(FileNotFoundError):
        api.check('gone.py')
    with pytest.raises(IsADirectoryError):
        api.check('.')


def test_a_project_scan_that_lost_a_file_is_not_the_whole_answer(tmp_path, monkeypatch):
    """D005 compares the file with its neighbours: one it cannot read leaves the check incomplete, exit 3. The findings
    there were are in the error's document."""
    folder = _tree(tmp_path, 'high.py')
    (folder / 'bad.py').write_text(FILES['bad.py'], encoding='utf-8')
    assert _document(folder, 'high.py')[0] == 3
    monkeypatch.chdir(folder)
    with pytest.raises(AnalysisFailedError, match='D005') as failed:
        api.check('high.py')
    assert 'B001' in {row['rule_code'] for row in failed.value.result['files'][0]['detections']}
    assert [finding.rule_code for finding in api.check('high.py', select=['B'])] == ['B001']
    assert 'B001' in {finding.rule_code for finding in api.check('high.py', ignore=['D005'])}  # as the docstring says


def test_a_check_of_one_file_leaves_the_projects_cycles_to_a_selection(tmp_path, monkeypatch):
    """I002 reads the whole project: ``reveal check FILE`` runs it when it is selected (BACK-2853), and so does the call."""
    folder = _tree(tmp_path, 'clean.py')
    (folder / 'a.py').write_text('import b\nprint(b)\n', encoding='utf-8')
    (folder / 'b.py').write_text('import a\nprint(a)\n', encoding='utf-8')
    monkeypatch.chdir(folder)
    assert [finding.rule_code for finding in api.check('a.py', select=['I002'])] == ['I002']
    assert 'I002' not in {finding.rule_code for finding in api.check('a.py')}
