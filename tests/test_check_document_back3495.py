"""``reveal check --format json`` has one shape: the same file entry, finding and summary for a named file, a directory, a list
on stdin and a front matter validation (BACK-3495; BACK-3543 points 6 and 7)."""

import ast
import json
import os
import sys
from pathlib import Path

import pytest

from conftest import _run_reveal_in

PACKAGE = Path(__file__).resolve().parent.parent / 'reveal'

ENTRY = {'file', 'total', 'detections', 'severity_counts'}
NOT_FULLY_CHECKED = {'status', 'detail', 'rule_errors'}
FINDING = {'line', 'column', 'rule_code', 'message', 'severity', 'suggestion', 'context'}
SUMMARY = {'files_checked', 'files_with_issues', 'files_errored', 'files_degraded', 'total_issues', 'severity_counts',
           'low_count', 'fail_on', 'gated_issues', 'exit_code', 'scan_disclosures', 'scan_budgets', 'items_truncated'}

# Each form of the check that answers type ``check``: how it is asked for one file.
FORMS = {
    'file': lambda name: ([name], None),
    'directory': lambda name: (['.'], None),
    'list': lambda name: (['--stdin'], f'{name}\n'),
}
# Every function that builds the document, and the form (or forms) of this file's tests that reach it. A new caller is a new
# form: add it here and to FORMS, or to VALIDATIONS.
BUILDERS = {
    ('checks.py', '_detections_result'): 'file, validation',
    ('checks.py', 'stdin_check_artifact'): 'list',
    ('cli/file_checker.py', '_report_for'): 'directory',
    ('cli/file_checker.py', '_handle_no_files_found'): 'empty directory',
}
ENTRY_BUILDERS = {
    ('checks.py', '_detections_result'): 'file, validation',
    ('checks.py', 'lose'): 'list, a file that could not be read',
    ('cli/file_checker.py', '_json_file_entries'): 'directory',
    ('cli/handlers/batch.py', '_validation_rows'): 'validation list',
}

BAD = 'import os\n\n\ndef f(x):\n    try:\n        return x()\n    except:\n        return None\n'
CLEAN = '"""Doc."""\n\nVALUE = 1\n'
BROKEN = 'def f(:\n    pass\n'
LOW = '"""Doc."""\n\nVALUE = "' + 'a' * 160 + '"\n'
INVALID_POST = '---\ntitle: x\ndate: nope\n---\n# x\n'


def _check(root: Path, form: str, text: str, *options: str, name: str = 'a.py') -> tuple:
    """(exit code, document) of the check of one file holding *text*, asked as *form*."""
    root.mkdir(exist_ok=True)
    (root / name).write_text(text, encoding='utf-8')
    args, stdin = FORMS[form](name)
    result = _run_reveal_in(root, 'check', *args, *options, '--format', 'json', stdin=stdin)
    return result.returncode, json.loads(result.stdout)


def _validate(root: Path, listed: bool, text: str, *options: str) -> tuple:
    (root / 'a.md').write_text(text, encoding='utf-8')
    args = ['--stdin'] if listed else ['a.md']
    result = _run_reveal_in(root, *args, '--validate-schema', 'hugo', *options, '--format', 'json', stdin='a.md\n' if listed else None)
    return result.returncode, json.loads(result.stdout)


@pytest.fixture
def crashing_rule(monkeypatch):
    from reveal.rules import RuleRegistry
    RuleRegistry.discover()
    rule = next(rule for rule in RuleRegistry._rules if rule.code == 'B001')

    def crash(self, *args, **kwargs):
        raise RuntimeError('INJECTED FAULT')
    monkeypatch.setattr(rule, 'check', crash)


@pytest.mark.parametrize('form', FORMS)
def test_a_file_with_findings_has_one_entry_and_one_finding_shape(tmp_path, form):
    code, document = _check(tmp_path, form, BAD)
    [entry] = document['files']
    assert set(entry) == ENTRY
    assert entry['file'] == 'a.py'
    assert entry['total'] == len(entry['detections']) == document['summary']['total_issues'] == 2
    assert {frozenset(finding) for finding in entry['detections']} == {frozenset(FINDING)}
    assert entry['severity_counts'] == document['summary']['severity_counts']
    assert code == document['summary']['exit_code'] == 1


@pytest.mark.parametrize('form', FORMS)
def test_a_file_that_did_not_parse_says_so_in_status_and_detail(tmp_path, form):
    code, document = _check(tmp_path, form, BROKEN)
    [entry] = document['files']
    assert set(entry) == ENTRY | {'status', 'detail'}
    assert entry['status'] == 'warning' and entry['detail'].startswith('file did not parse cleanly')
    assert (document['summary']['files_degraded'], document['summary']['files_errored']) == (1, 0)
    assert code == document['summary']['exit_code'] == 3


@pytest.mark.parametrize('form', FORMS)
def test_a_file_a_rule_crashed_on_is_listed_with_the_rule(tmp_path, form, crashing_rule):
    """A directory left it out: its only loss was the rule."""
    code, document = _check(tmp_path, form, CLEAN, '--select', 'B001')
    [entry] = document['files']
    assert set(entry) == ENTRY | {'status', 'rule_errors'} and entry['status'] == 'warning'
    assert [error['rule'] for error in entry['rule_errors']] == ['B001']
    assert document['summary']['files_errored'] == 1
    assert code == document['summary']['exit_code'] == 3


@pytest.mark.parametrize('form', FORMS)
def test_a_clean_file_is_listed_where_it_was_named(tmp_path, form):
    code, document = _check(tmp_path, form, CLEAN)
    assert [set(entry) for entry in document['files']] == ([] if form == 'directory' else [ENTRY])
    assert code == document['summary']['exit_code'] == 0


@pytest.mark.parametrize('text', [BAD, CLEAN, BROKEN], ids=['findings', 'clean', 'broken'])
def test_the_document_and_its_summary_have_the_same_keys_in_every_form(tmp_path, text):
    documents = {form: _check(tmp_path / form, form, text)[1] for form in FORMS}
    assert {form: set(document['summary']) for form, document in documents.items()} == dict.fromkeys(FORMS, SUMMARY)
    top = {form: set(document) - {'scope'} for form, document in documents.items()}
    assert top == dict.fromkeys(FORMS, top['directory'])
    assert ['scope' in document for document in documents.values()] == [form == 'directory' for form in FORMS]


def test_a_directory_with_nothing_to_check_and_an_empty_list_have_the_summary_too(tmp_path):
    empty = json.loads(_run_reveal_in(tmp_path, 'check', '.', '--format', 'json').stdout)
    nothing = json.loads(_run_reveal_in(tmp_path, 'check', '--stdin', '--format', 'json', stdin='').stdout)
    for document in (empty, nothing):
        assert document['files'] == []
        assert set(document['summary']) == SUMMARY
        assert set(document['summary']['severity_counts'].values()) == {0}


@pytest.mark.parametrize('form', FORMS)
def test_the_total_counts_what_max_items_cut(tmp_path, form):
    """``total`` was the number of findings shown for a file, and of all of them (``issues``) for a directory."""
    _, document = _check(tmp_path, form, BAD, '--max-items', '1')
    [entry] = document['files']
    assert (entry['total'], len(entry['detections'])) == (2, 1)
    assert document['summary']['items_truncated'] is True
    [cut] = [warning for warning in document['meta']['warnings'] if warning['type'] == 'truncated']
    assert (cut['shown'], cut['total'], cut['cause']) == (1, 2, 'max_items')
    assert set(document['meta']) == {'warnings', 'errors'}


@pytest.mark.parametrize('form', FORMS)
def test_snippets_off_leaves_context_out_of_every_form(tmp_path, form):
    _, document = _check(tmp_path, form, BAD, '--snippets', 'off')
    assert {frozenset(finding) for finding in document['files'][0]['detections']} == {frozenset(FINDING - {'context'})}


@pytest.mark.parametrize('form', FORMS)
def test_a_finding_severity_hides_is_counted_and_said_at_the_top(tmp_path, form):
    """The entry's ``severity_counts`` and the summary's are of every finding; ``total`` is of those --severity lists."""
    code, document = _check(tmp_path, form, BAD, '--severity', 'high', '--fail-on', 'medium')
    [entry] = document['files']
    assert (entry['total'], entry['severity_counts']['medium']) == (1, 1)
    assert document['summary']['severity_counts'] == entry['severity_counts']
    assert (document['summary']['fail_on'], document['summary']['gated_issues'], code) == ('medium', 2, 1)
    assert [warning['type'] for warning in document['meta']['warnings']].count('findings_hidden') == 1


def test_the_list_says_once_which_languages_a_rule_does_not_read_and_counts_every_file(tmp_path):
    for name in ('a.lua', 'b.lua'):
        (tmp_path / name).write_text('local x = 1\nreturn x\n', encoding='utf-8')
    said = {form: json.loads(_run_reveal_in(tmp_path, 'check', *args, '--format', 'json', stdin=stdin).stdout)
            ['summary']['scan_disclosures'] for form, args, stdin in (
                ('directory', ['.'], None), ('list', ['--stdin'], 'a.lua\nb.lua\n'))}
    project_wide = [note for note in said['list'] if note.startswith('I002: ')]  # a list reads files, a directory the project
    assert [note for note in said['list'] if note not in project_wide] == said['directory'] and len(project_wide) == 1
    assert any('2 file(s)' in note for note in said['list'])


@pytest.mark.skipif(sys.platform == 'win32' or not hasattr(os, 'geteuid') or os.geteuid() == 0,
                    reason='needs a file its reader may not read')
def test_a_named_file_that_cannot_be_read_is_listed(tmp_path):
    (tmp_path / 'a.py').write_text(CLEAN, encoding='utf-8')
    (tmp_path / 'locked.py').write_text(CLEAN, encoding='utf-8')
    (tmp_path / 'locked.py').chmod(0)
    try:
        result = _run_reveal_in(tmp_path, 'check', '--stdin', '--format', 'json', stdin='locked.py\na.py\ngone.py\n')
        unchecked = _run_reveal_in(tmp_path, 'check', '--stdin', '--format', 'json', stdin='locked.py\ngit://.\n')
    finally:
        (tmp_path / 'locked.py').chmod(0o600)
    document = json.loads(result.stdout)
    locked, clean = document['files']
    assert set(locked) == ENTRY | {'status', 'detail'} and set(clean) == ENTRY
    assert (locked['file'], locked['status']) == ('locked.py', 'error') and 'not readable' in locked['detail']
    assert (document['summary']['files_checked'], document['summary']['files_errored']) == (2, 1)
    assert result.returncode == document['summary']['exit_code'] == 3
    assert json.loads(unchecked.stdout)['error'].startswith('No file was checked: git://.')


@pytest.mark.parametrize('listed', [False, True], ids=['file', 'list'])
def test_a_front_matter_validation_has_the_same_entry(tmp_path, listed):
    """The two type names stay (BACK-3543 point 7)."""
    code, document = _validate(tmp_path, listed, INVALID_POST)
    assert document['type'] == ('schema_validation_batch' if listed else 'check')
    [entry] = document['results' if listed else 'files']
    assert set(entry) == ENTRY
    assert entry['file'] == 'a.md' and entry['total'] == len(entry['detections']) == 2
    assert {frozenset(finding) for finding in entry['detections']} == {frozenset(FINDING)}
    assert code == 1
    if listed:
        assert document['summary'] == {'total': 1, 'valid': 0, 'invalid': 1, 'errors': 0, 'total_issues': 2,
                                       'severity_counts': entry['severity_counts'], 'exit_code': 1}
    else:
        assert set(document['summary']) == SUMMARY and document['summary']['exit_code'] == 1


def test_a_validation_row_says_why_a_file_was_not_validated(tmp_path, monkeypatch):
    """A line that is no Markdown file has no row (test_validation_list_follows_check_back3559)."""
    from reveal import checks
    validate = checks.collect_schema_detections

    def unreadable(analyzer, path, schema, args):
        if path == 'b.md':
            raise PermissionError(13, 'Permission denied')
        return validate(analyzer, path, schema, args)
    monkeypatch.setattr(checks, 'collect_schema_detections', unreadable)
    for name in ('a.md', 'b.md'):
        (tmp_path / name).write_text(INVALID_POST.replace('nope', '2026-01-01'), encoding='utf-8')
    result = _run_reveal_in(tmp_path, '--stdin', '--validate-schema', 'hugo', '--format', 'json', stdin='a.md\nb.md\ngone.md\n')
    document = json.loads(result.stdout)
    valid, lost = document['results']
    assert set(valid) == ENTRY and set(lost) == ENTRY | {'status', 'detail'}
    assert (lost['status'], lost['detail']) == ('error', 'PermissionError: Permission denied')
    assert [document['summary'][key] for key in ('total', 'valid', 'invalid', 'errors', 'exit_code')] == [2, 1, 0, 1, 3]


def test_the_failure_of_the_python_check_holds_the_same_document(tmp_path, monkeypatch):
    from reveal import check
    from reveal.errors import AnalysisFailedError
    (tmp_path / 'a.py').write_text(BROKEN, encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    with pytest.raises(AnalysisFailedError) as raised:
        check('a.py')
    [entry] = raised.value.result['files']
    assert set(entry) == ENTRY | {'status', 'detail'}
    assert set(raised.value.result['summary']) == SUMMARY


def _callers(name: str) -> set:
    """(module, function) of each call of *name* in reveal's own code."""
    found = set()
    for path in PACKAGE.rglob('*.py'):
        text = path.read_text(encoding='utf-8')
        if name not in text:
            continue
        for function in ast.walk(ast.parse(text)):
            if isinstance(function, ast.FunctionDef) and any(
                    isinstance(node, ast.Call) and getattr(node.func, 'id', getattr(node.func, 'attr', None)) == name
                    for node in ast.walk(function)):
                found.add((path.relative_to(PACKAGE).as_posix(), function.name))
    return found


def test_every_builder_of_the_document_is_a_form_tested_here():
    assert _callers('check_report') - {('cli/file_checker.py', 'report')} == set(BUILDERS)
    assert _callers('file_entry') == set(ENTRY_BUILDERS)


@pytest.mark.parametrize('form', FORMS)
def test_the_grep_lines_are_the_same_in_every_form(tmp_path, form):
    """Unchanged: the control beside the JSON."""
    (tmp_path / 'a.py').write_text(BAD, encoding='utf-8')
    args, stdin = FORMS[form]('a.py')
    result = _run_reveal_in(tmp_path, 'check', *args, '--format', 'grep', stdin=stdin)
    assert sorted(line.split(':')[:4] for line in result.stdout.splitlines()) == [
        ['a.py', '1', '1', 'I001'], ['a.py', '7', '5', 'B001']]
    assert result.returncode == 1


@pytest.mark.parametrize('form', FORMS)
def test_the_totals_and_the_exit_are_the_same_in_every_form(tmp_path, form):
    """Unchanged: a low finding is not listed, and is counted by the exit of --fail-on low alone."""
    code, document = _check(tmp_path, form, LOW)
    assert (code, document['summary']['total_issues'], document['summary']['files_checked']) == (0, 0, 1)
    code, _ = _check(tmp_path, form, LOW, '--fail-on', 'low')
    assert code == 1
