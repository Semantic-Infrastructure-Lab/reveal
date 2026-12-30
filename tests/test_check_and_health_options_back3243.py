"""Every option ``reveal check`` and ``reveal health`` accept is read or refused, on each of their answers and in each form
(BACK-3242, BACK-3243, BACK-3247, BACK-3503, BACK-3518).

``reveal check a.py --exclude a.py`` checked a.py and said "has no effect", exit 0; ``reveal check --stdin --profile nope``
said nothing at all; ``--profile-rules --format json`` printed text. An option was judged after the answer, by whether some
code had looked at it. Now a table says who reads it (``reveal/cli/routing/command_reads.py``), before any file is read,
and an option with no row is refused.

Generated from the two parsers: each option is tried with a valid value on each answer, and it exits 2, or the answer
changes, or the cell is listed below with the reason why an unchanged answer is right.
"""
import json
import re
import sqlite3
import subprocess

import pytest

from conftest import _run_reveal_in, refused_without_answer
from option_cells import options, samples, takes_value, verdict

from reveal.cli.invocation import COMMANDS

pytestmark = [pytest.mark.cli, pytest.mark.expects_refusal]

CHECK = {'file': ['a.py'], 'directory': ['.'], 'changed': ['.', '--changed', 'HEAD~1..HEAD'],
         'nothing changed': ['sub', '--changed', 'HEAD~1..HEAD'], 'profile-rules': ['.', '--profile-rules'], 'list': ['--stdin']}
HEALTH = {'file': ['ok.conf'], 'database': ['sqlite://ok.db'], 'list': ['--stdin'], 'configured': ['--all']}
LISTED = {'check': 'a.py\nb.py\n', 'health': 'ok.conf\nbad.conf\n'}

# Refused whatever is checked: spellings that were removed, and options only another command reads.
NEVER = {'check': {'also_json', 'verbose', 'only_failures', 'advanced', 'config', 'rules', 'explain'}, 'health': {'also_json', 'verbose'}}
REMOVED = re.compile('--no-')  # --no-group: the switch's dest is its current spelling's too
WALK = {'exclude', 'recursive', 'respect_gitignore'}
REFUSED = {
    ('check', 'file'): WALK | {'limit', 'changed', 'profile_rules'}, ('check', 'list'): WALK | {'changed', 'profile_rules'},
    ('check', 'directory'): set(), ('check', 'changed'): set(), ('check', 'nothing changed'): set(),
    ('check', 'profile-rules'): {'fail_on', 'severity', 'limit', 'max_items', 'output', 'group', 'snippets'},
    ('health', 'file'): {'expiring_within', 'output'}, ('health', 'database'): {'expiring_within', 'output'},
    ('health', 'list'): {'expiring_within', 'output', 'health_all'}, ('health', 'configured'): {'expiring_within', 'output'},
}
# The options that shape how an answer is printed: one with nothing to shape says so and exits 0 (BACK-2744).
NOTED = {'max_items', 'max_snippet_chars', 'breadcrumbs'}
# (command, answer, format, option) -> why an answer it does not change is right; '*' is every one.
SAME = {
    ('check', '*', '*', 'provenance'): 'JSON carries it; another answer has no place for it',
    ('health', '*', 'text', 'provenance'): 'JSON carries it',
    ('health', '*', '*', 'breadcrumbs'): 'health prints no hints',
    ('check', 'directory', '*', 'recursive'): 'a directory is walked', ('check', 'changed', '*', 'recursive'): 'a directory is walked',
    ('check', 'profile-rules', '*', 'recursive'): 'a directory is walked',
    ('check', '*', 'json', 'group'): 'JSON lists each finding', ('check', '*', 'grep', 'group'): 'grep lists each finding',
    ('check', '*', 'grep', 'snippets'): 'a grep line holds no source',
    ('check', 'profile-rules', '*', 'exit_zero'): 'it exits 0',
    ('check', 'nothing changed', '*', '*'): 'there is nothing to check, so nothing to hide, cap or fail on',
    ('check', 'changed', '*', 'respect_gitignore'): 'no changed file is ignored', ('check', 'changed', '*', 'limit'): 'one file changed',
    ('health', 'configured', '*', '*'): 'a healthy target', ('health', 'database', '*', '*'): 'a healthy target, already the configured one',
    ('health', 'file', '*', 'fail_on'): 'a healthy target',
}
VALUES = {'exclude': 'b.py', 'respect_gitignore': 'off', 'breadcrumbs': 'on', 'group': 'off', 'snippets': 'off', 'severity': 'high',
          'limit': '1', 'max_items': '1', 'changed': 'HEAD~1..HEAD', 'select': 'B001', 'ignore': 'B', 'fail_on': 'none', 'profile': 'maintenance'}
SKIPPED = {'copy': 'the clipboard', 'perf': 'it writes a log',
           'format': 'test_the_cost_table_is_text_only and the columns here', 'stdin': 'an answer here'}
# ten bare excepts (B001, one line under --group), a broad one (medium), a long line (low), a complex function (its hint)
SOURCE = 'import json\n\n\ndef f(x):\n' + '    try:\n        x()\n    except:\n        x = 1\n' * 11 + \
         '    return x\n\n\ndef g(x):\n    try:\n        return x\n    except Exception:\n        pass\n\n\nLONG = "' + 'x' * 160 + '"\n'


@pytest.fixture(scope='module')
def tree(tmp_path_factory):
    root = tmp_path_factory.mktemp('checked')
    (root / 'sub').mkdir()
    for name, text in {'a.py': SOURCE, 'sub/ok.py': 'def ok():\n    return 1\n', '.gitignore': 'ign.py\n*.db\n', 'ign.py': SOURCE,
                       'ok.conf': 'events { worker_connections 10; }\n',
                       'bad.conf': 'server { listen 443 ssl; server_name x.com; root /srv; }\n',
                       '.reveal.yaml': 'health:\n  targets: ["sqlite://ok.db"]\n'}.items():
        (root / name).write_text(text, encoding='utf-8')
    with sqlite3.connect(root / 'ok.db') as database:
        database.execute('create table t(a int)')
    database.close()
    git = ['git', '-c', 'user.name=x', '-c', 'user.email=x@example.com', '-c', 'core.autocrlf=false']
    for words in (['init', '-q', '-b', 'main'], ['add', '.'], ['commit', '-qm', 'one']):
        subprocess.run([*git, *words], cwd=root, check=True, timeout=60, capture_output=True)
    (root / 'b.py').write_text(SOURCE, encoding='utf-8')
    for words in (['add', 'b.py'], ['commit', '-qm', 'two']):
        subprocess.run([*git, *words], cwd=root, check=True, timeout=60, capture_output=True)
    return root


@pytest.fixture(autouse=True)
def every_hint(monkeypatch):
    """A hint shown once ever is shown each time, and only when --breadcrumbs asks: whether it is read shows in the
    answer, whatever the user's own configuration says."""
    monkeypatch.setenv('REVEAL_BREADCRUMBS', 'off')
    from reveal.utils import breadcrumbs
    monkeypatch.setattr(breadcrumbs, '_show_hint_once', lambda hint, lines: [breadcrumbs._emit(line) for line in lines] or True)
    monkeypatch.setattr(breadcrumbs, '_show_breadcrumb_hint_once', lambda: None)


def _normal(text):
    """A cost table without its times, and so in no order."""
    return sorted(re.sub(r'\d+\.\d+(s| *%)', '', text).split('\n')) if 'wall time' in text else text


def _cells(command, given=()):
    for spelling, action in options(COMMANDS[command].load()[0]):
        if spelling not in given and action.dest not in SKIPPED:
            value = (VALUES.get(action.dest) or samples(action)[0]) if takes_value(action) else None
            yield spelling, action.dest, [spelling] if value is None else [spelling, value]


def _never(command, spelling, dest):
    return dest in NEVER[command] or bool(REMOVED.match(spelling))


def _allowed(command, answer, form, dest, said):
    if said == 'noted':
        return dest in NOTED
    return said != 'same' or dest in NOTED or any(
        (command, a, f, d) in SAME for a in (answer, '*') for f in (form, '*') for d in (dest, '*'))


ANSWERS = [('check', answer, form) for answer in CHECK for form in ('text', 'json', 'grep') if (answer, form) not in
           (('profile-rules', 'json'), ('profile-rules', 'grep'))] + [('health', answer, form) for answer in HEALTH for form in ('text', 'json')]


@pytest.mark.parametrize('command,answer,form', ANSWERS, ids=str)
def test_an_option_is_read_or_refused(tree, command, answer, form):
    base = [command, *{'check': CHECK, 'health': HEALTH}[command][answer], *([] if form == 'text' else ['--format', form])]
    before = _run_reveal_in(tree, *base, stdin=LISTED[command])
    assert before.returncode in (0, 1) and before.stdout, before.stderr
    said = {}
    for spelling, dest, words in _cells(command, base):
        sink = tree / 'sink.json'
        sink.unlink(missing_ok=True)
        said[spelling, dest] = verdict(before, _run_reveal_in(tree, *base, *words, stdin=LISTED[command]), sink, _normal)
    assert {spelling: v for (spelling, dest), v in said.items() if not _allowed(command, answer, form, dest, v)} == {}
    refused = {dest for (spelling, dest), v in said.items() if v == 'refused' and not _never(command, spelling, dest)}
    text_only = {'profile_rules'} if form != 'text' and command == 'check' and answer not in ('file', 'list') else set()
    assert refused == REFUSED[command, answer] | text_only
    assert {v for (spelling, dest), v in said.items() if _never(command, spelling, dest)} == {'refused'}


def test_an_empty_range_says_nothing_about_the_options(tree):
    """Every CI log of an empty diff said the gate it was given has no effect (O1, N14)."""
    run = _run_reveal_in(tree, 'check', 'sub', '--changed', 'HEAD~1..HEAD', '--fail-on', 'high', '--limit', '5', '--severity', 'low', '--group', 'off')
    assert (run.returncode, run.stderr) == (0, '') and 'No supported files among' in run.stdout


GATES = sorted(next(action.choices for spelling, action in options(COMMANDS['check'].load()[0]) if spelling == '--fail-on'))
REFUSALS = {'an option it does not read': ['a.py', '--exclude', 'x'], 'no such path': ['nope.py'], 'no such profile': ['.', '--profile', 'nope'],
            'no such range': ['.', '--changed', 'nope'], 'the cost table': ['.', '--profile-rules']}


@pytest.mark.parametrize('form', ['text', 'json'])
@pytest.mark.parametrize('gate', GATES)
@pytest.mark.parametrize('why', sorted(REFUSALS))
def test_a_refused_check_exits_2_whatever_gate_it_was_given(tree, why, gate, form):
    """``--fail-on low``, ``medium`` and ``high`` ended every refusal in a traceback, exit 1: findings, to a CI job."""
    run = _run_reveal_in(tree, 'check', *REFUSALS[why], '--fail-on', gate, '--format', form)
    assert (run.returncode, 'Traceback' in run.stderr) == (2, False), run.stderr[-300:]
    assert run.stderr.startswith('Error (reveal check): ') and refused_without_answer(run, form)


@pytest.mark.parametrize('command,words', [('check', ['a.py', '--severity', 'high']), ('health', ['ok.conf', '--summary'])], ids=str)
def test_an_option_whose_row_is_missing_is_refused(tree, monkeypatch, command, words):
    """The table fails closed: an option added to a parser without a reader is refused, never noted."""
    from reveal.cli.routing import command_reads
    assert _run_reveal_in(tree, command, *words).returncode in (0, 1)
    monkeypatch.delitem(command_reads.COMMAND_READERS[command], words[1][2:])
    run = _run_reveal_in(tree, command, *words)
    assert run.returncode == 2 and f'{words[1]} is not read by' in run.stderr and not run.stdout


@pytest.mark.parametrize('command', ['check', 'health'])
def test_every_option_has_a_row_and_every_row_an_option(command):
    from reveal.cli.routing.command_reads import COMMAND_READERS
    dests = {action.dest for _, action in options(COMMANDS[command].load()[0])}
    assert dests == set(COMMAND_READERS[command])


# --- the forms of one check ---------------------------------------------------------------------------------------------

def _findings(run):
    return [(row['file'], row['detections']) for row in json.loads(run.stdout)['files'] if row['detections']]


@pytest.mark.parametrize('spelling,dest,words', [cell for cell in _cells('check') if cell[1] not in ('limit',)], ids=str)
def test_a_list_of_one_file_answers_as_the_file(tree, spelling, dest, words):
    """``--limit`` counts files, so a list reads it and one file does not. What each form prints is the same answer."""
    sink = tree / 'sink.json'
    alone, listed = (_run_reveal_in(tree, 'check', *target, *words, stdin='a.py\n') for target in (['a.py'], ['--stdin']))
    assert (listed.returncode, listed.stdout) == (alone.returncode, alone.stdout), listed.stderr
    in_json = [_run_reveal_in(tree, 'check', *target, *words, '--format', 'json', stdin='a.py\n') for target in (['a.py'], ['--stdin'])]
    assert in_json[0].returncode == in_json[1].returncode == alone.returncode
    if alone.returncode != 2:
        assert _findings(in_json[0]) == _findings(in_json[1])
    sink.unlink(missing_ok=True)


@pytest.mark.parametrize('command,target', [('check', 'a.py'), ('health', 'ok.conf')])
def test_a_line_that_is_the_command_answers_as_the_command(tree, command, target):
    (tree / 'line.txt').write_text(f'{command} {target}\n', encoding='utf-8')
    unlike = {}
    for spelling, dest, words in _cells(command):
        if dest in ('output', 'also_json', 'only_failures', 'summary'):  # the list's own there
            continue
        alone, line = _run_reveal_in(tree, command, target, *words), ' '.join([command, target, *words])
        for form, run in (('--stdin', _run_reveal_in(tree, '--stdin', stdin=line + '\n')),
                          ('--stdin --format json', _run_reveal_in(tree, '--stdin', '--format', 'json', stdin=line + '\n'))):
            if run.returncode != alone.returncode or (form == '--stdin' and run.stdout != alone.stdout):
                unlike[form, spelling] = (alone.returncode, run.returncode)
    assert unlike == {}
    assert _run_reveal_in(tree, '@line.txt').stdout == _run_reveal_in(tree, command, target).stdout


def test_mcp_refuses_what_the_command_does(tree, monkeypatch):
    from reveal import mcp_server
    monkeypatch.chdir(tree)
    unlike = {}
    for spelling, dest, words in _cells('check'):
        if dest not in ('output',):
            alone = _run_reveal_in(tree, 'check', 'a.py', *words).returncode
            failed = type(mcp_server.reveal_run(['check', 'a.py', *words])) is not str
            if failed != (alone == 2):
                unlike[spelling] = (alone, failed)
    assert unlike == {}
    for given in ({'severity': 'high'}, {'select': 'B006'}, {'ignore': 'B'}):
        words = [word for name, value in given.items() for word in (f'--{name}', value)]
        assert mcp_server.reveal_check('a.py', **given).startswith(_run_reveal_in(tree, 'check', 'a.py', *words).stdout)


# --- check --stdin and the caps -----------------------------------------------------------------------------------------

@pytest.fixture(scope='module')
def many(tmp_path_factory):
    root = tmp_path_factory.mktemp('many')
    for name in ('a.py', 'b.py', 'c.py'):
        (root / name).write_text('def f(x):\n' + '    try:\n        x()\n    except:\n        x = 1\n' * 2, encoding='utf-8')
    (root / 'ok.py').write_text('def ok():\n    return 1\n', encoding='utf-8')
    return root


FORMS = [['.'], ['--stdin']]


def _check(root, form, *words):
    return _run_reveal_in(root, 'check', *form, *words, stdin='a.py\nok.py\nb.py\nc.py\n')


def _cuts(run):
    return {entry['field']: (entry['shown'], entry['total'], entry['cause'])
            for entry in json.loads(run.stdout)['meta']['warnings'] if entry['type'] == 'truncated'}


@pytest.mark.parametrize('form', FORMS, ids=' '.join)
def test_a_typed_limit_caps_the_files_in_json(many, form):
    every, capped = _check(many, form, '--format', 'json'), _check(many, form, '--limit', '1', '--format', 'json')
    assert [name for name, _ in _findings(every)] == ['a.py', 'b.py', 'c.py'] and _cuts(every) == {}
    assert _findings(capped) == _findings(every)[:1] and _cuts(capped) == {'files': (1, 3, 'limit')}
    whole = [json.loads(run.stdout)['summary'] for run in (every, capped)]
    assert [(s['files_checked'], s['files_with_issues'], s['total_issues']) for s in whole] == [(4, 3, 6)] * 2
    assert capped.returncode == every.returncode == 1
    for uncut in ('0', '3', '50'):
        run = _check(many, form, '--limit', uncut, '--format', 'json')
        assert _findings(run) == _findings(every) and _cuts(run) == {}


@pytest.mark.parametrize('form', FORMS, ids=' '.join)
def test_a_typed_limit_caps_the_files_in_grep_and_text(many, form):
    grep = _check(many, form, '--limit', '1', '--format', 'grep')
    assert {line.split(':')[0] for line in grep.stdout.splitlines()} == {'a.py'} and 'showing 1 of 3' in grep.stderr
    text = _check(many, form, '--limit', '2')
    assert [name for name in ('a.py', 'b.py', 'c.py') if f'{name}: Found 2 issues' in text.stdout] == ['a.py', 'b.py']
    assert '+1 more file with 2 issues hidden (--limit 2)' in text.stdout and grep.returncode == text.returncode == 1


@pytest.mark.parametrize('form', FORMS, ids=' '.join)
def test_max_items_is_one_budget_over_the_files(many, form):
    run = _check(many, form, '--max-items', '3', '--format', 'json')
    assert [len(found) for _, found in _findings(run)] == [2, 1] and _cuts(run) == {'detections': (3, 6, 'max_items')}
    assert json.loads(run.stdout)['summary']['total_issues'] == 6
    text = _check(many, form, '--max-items', '3').stdout
    assert text.count('B001 Bare') == 3 and text.count('Truncated detections: showing 3 of 6') == 1
    assert [name for name in ('a.py', 'b.py', 'c.py') if f'{name}: Found 2 issues' in text] == ['a.py', 'b.py', 'c.py']


def test_both_caps_count_what_each_one_cut(many):
    for form in FORMS:
        assert _cuts(_check(many, form, '--limit', '2', '--max-items', '3', '--format', 'json')) == {
            'files': (2, 3, 'limit'), 'detections': (3, 4, 'max_items')}, form


@pytest.mark.parametrize('form', FORMS, ids=' '.join)
def test_a_file_sink_holds_the_capped_answer(many, tmp_path, form):
    _check(many, form, '--limit', '1', '--output', f'json={tmp_path / "s.json"}', '--output', f'grep={tmp_path / "s.txt"}')
    held = json.loads((tmp_path / 's.json').read_text(encoding='utf-8'))
    assert [row['file'] for row in held['files'] if row['detections']] == ['a.py'] and held['summary']['total_issues'] == 6
    assert {line.split(':')[0] for line in (tmp_path / 's.txt').read_text(encoding='utf-8').splitlines()} == {'a.py'}


def test_a_file_whose_findings_are_cut_is_not_clean(many):
    """``reveal check a.py --max-items 0`` said "No issues found" and exited 1."""
    run = _run_reveal_in(many, 'check', 'a.py', '--max-items', '0')
    assert run.returncode == 1 and 'No issues' not in run.stdout and 'a.py: Found 2 issues' in run.stdout
    assert 'showing 0 of 2' in run.stdout


@pytest.mark.parametrize('words,said', [(['--profile', 'nope'], "Unknown profile 'nope'"), (['--rules'], 'help://rules'), (['--verbose'], 'detail'),
                                        (['--exclude', 'a.py'], '--exclude'), (['--explain', 'B001'], 'help://rules')], ids=str)
def test_a_list_refuses_before_it_reads_a_line(many, words, said):
    for form in ([], ['--format', 'json']):
        run = _run_reveal_in(many, 'check', '--stdin', *words, *form, stdin='a.py\n')
        assert run.returncode == 2 and said.lower() in run.stderr.lower(), (run.returncode, run.stderr)
        assert not run.stdout if not form else json.loads(run.stdout)['meta']['errors'][0]['code'] == 'invalid_request'


def test_a_projects_own_profile_reaches_a_list(many, tmp_path):
    (tmp_path / '.reveal.yaml').write_text('profiles:\n  mine:\n    select: [E501]\n', encoding='utf-8')
    (tmp_path / 'a.py').write_text('try:\n    pass\nexcept:\n    pass\n', encoding='utf-8')
    alone, listed = (_run_reveal_in(tmp_path, 'check', *form, '--profile', 'mine', stdin='a.py\n') for form in (['a.py'], ['--stdin']))
    assert (listed.returncode, listed.stdout) == (alone.returncode, alone.stdout) and alone.returncode == 0


# --- the cost table, the directory hints, health -------------------------------------------------------------------------

@pytest.mark.parametrize('form', ['json', 'grep'])
def test_the_cost_table_is_text_only(tree, monkeypatch, form):
    run = _run_reveal_in(tree, 'check', '.', '--profile-rules', '--format', form)
    assert run.returncode == 2 and f'--format {form} is not supported by' in run.stderr and 'Profiled' not in run.stdout
    monkeypatch.setenv('REVEAL_FORMAT', form)  # a session's preference is no request
    assert 'Profiled' in _run_reveal_in(tree, 'check', '.', '--profile-rules').stdout


def test_a_format_the_session_prefers_is_noted_once(tree, monkeypatch):
    """It added "--format has no effect on 'reveal check'", where no --format was typed."""
    monkeypatch.setenv('REVEAL_FORMAT', 'json')
    run = _run_reveal_in(tree, 'check', '.', '--profile-rules')
    assert run.stderr.count('Note:') == 1 and 'REVEAL_FORMAT=json is not supported' in run.stderr, run.stderr


def test_the_cost_table_counts_the_changed_files(tree):
    run = _run_reveal_in(tree, 'check', '.', '--profile-rules', '--changed', 'HEAD~1..HEAD')
    assert run.returncode == 0 and 'Profiled 1 files' in run.stdout and not run.stderr


def test_a_directory_check_reads_breadcrumbs(tree):
    assert 'Pre-Commit Workflow' in _run_reveal_in(tree, 'check', '.', '--breadcrumbs', 'on').stdout
    assert 'Pre-Commit Workflow' not in _run_reveal_in(tree, 'check', '.').stdout


@pytest.mark.parametrize('command,words', [('health', ['--select', 'B']), ('health', ['--respect-gitignore', 'off']), ('health', ['--no-gitignore']),
                                           ('health', ['--disable-breadcrumbs']), ('check', ['--disable-breadcrumbs'])], ids=str)
def test_a_command_offers_no_option_none_of_its_answers_reads(tree, command, words):
    run = _run_reveal_in(tree, command, 'ok.conf', *words)
    assert run.returncode == 2 and not run.stdout
    assert words[0] not in _run_reveal_in(tree, command, '--help').stdout


def test_health_names_the_target_an_option_needs(tree):
    run = _run_reveal_in(tree, 'health', 'ok.conf', '--expiring-within', '7')
    assert run.returncode == 2 and 'ssl://' in run.stderr
    both = _run_reveal_in(tree, 'health', 'ok.conf', 'bad.conf', '--summary', '--only-failures')
    assert (both.returncode, both.stderr) == (1, '')
