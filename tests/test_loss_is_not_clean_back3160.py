"""An answer that lost something says so and exits 3; nothing checked is never a pass.

BACK-3153, 3160, 3161, 3162, 3165, 3200, 3240, 3263, 3296, 3297, 3307. Each case has the control that makes it clean."""
import io
import json
import os
import sqlite3
import sys

import pytest

from reveal.main import main

modes_bind = pytest.mark.skipif(os.name == 'nt' or not hasattr(os, 'geteuid') or os.geteuid() == 0, reason='needs file modes that bind')
pytestmark = pytest.mark.expects_refusal


@pytest.fixture
def run(capsys, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)

    def answer(*words, stdin=''):
        monkeypatch.setattr(sys, 'stdin', io.StringIO(stdin))
        code = 0
        try:
            main(['reveal', *map(str, words)])
        except SystemExit as done:
            code = done.code or 0
        captured = capsys.readouterr()
        return code, captured.out, captured.err
    return answer


def write(root, files):
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')


def kinds(answer):
    return [entry['type'] for entry in json.loads(answer[1])['meta']['warnings']]


@pytest.fixture
def sealed(tmp_path):
    write(tmp_path, {'t/good.py': 'def helper(): pass\n', 't/sub/m.py': 'def hidden(): helper()\n', 'ok/good.py': 'def helper(): pass\n'})
    folder = tmp_path / 't' / 'sub'

    def seal(mode=0):
        folder.chmod(mode)
    yield seal
    folder.chmod(0o755)


# --- a directory that cannot be listed (BACK-3160)

@modes_bind
@pytest.mark.parametrize('words', [['t', '--grep', 'helper'], ['diff', 'ok', 't'], ['diff', 't', 'ok'], ['t', '--meta'], ['diff', 'ok', 't/helper']])
def test_an_unlisted_directory_is_named(run, sealed, words):
    assert run(*words)[0] == 0  # control: nothing sealed
    sealed()
    code, out, _ = run(*words)
    assert code == 3 and 'enumeration(s) failed' in out and 'sub' in out
    answer = run(*words, '--format', 'json')
    assert answer[0] == 3 and 'analysis_incomplete' in kinds(answer)


@modes_bind
def test_decorator_counts_name_what_they_did_not_read(run, sealed, tmp_path):
    (tmp_path / 't' / 'sub' / 'm.py').write_text('@cached\ndef hidden(): pass\n', encoding='utf-8')
    code, out, err = run('t', '--decorator-stats')
    assert (code, err) == (0, '') and '(2 files)' in out and '@cached' in out and 'incomplete' not in out
    sealed()
    code, out, _ = run('t', '--decorator-stats')
    assert code == 3 and '(1 files)' in out and 'enumeration(s) failed' in out and 'sub' in out
    sealed(0o755)
    (tmp_path / 't' / 'good.py').chmod(0)
    code, out, _ = run('t', '--decorator-stats')
    (tmp_path / 't' / 'good.py').chmod(0o600)
    assert code == 3 and '@cached' in out and 'good.py' in out and 'could not be analyzed' in out


# --- a failed read or parse (BACK-3161, BACK-3165)

@modes_bind
def test_show_ast_fails_as_a_read_does(run, tmp_path):
    write(tmp_path, {'a.py': 'x = 1\n', 'locked.py': 'x = 1\n', 'a.csv': 'a,b\n'})
    (tmp_path / 'locked.py').chmod(0)
    assert run('a.py', '--show-ast')[0] == 0
    for name, expected in (('gone.py', 2), ('a.csv', 2), ('locked.py', 3)):
        code, out, err = run(name, '--show-ast')
        assert (code, out) == (expected, '') and name in err
    (tmp_path / 'locked.py').chmod(0o600)


@pytest.mark.parametrize('sides', [('a.py', 'bad.py/helper'), ('bad.py', 'a.py/helper')])
def test_an_element_is_not_removed_from_a_file_that_did_not_parse(run, tmp_path, sides):
    write(tmp_path, {'a.py': 'def helper():\n    return 1\n', 'b.py': 'def helper():\n    return 2\n', 'bad.py': 'def helper(:\n  x = = 3\nclass (\n'})
    assert run('diff', 'a.py', 'b.py/helper')[0] == 0
    answer = run('diff', *sides, '--format', 'json')
    assert answer[0] == 3 and 'parse_recovered' in kinds(answer)


@pytest.fixture
def huge(tmp_path, monkeypatch):
    from reveal.base import FileAnalyzer
    monkeypatch.setattr(FileAnalyzer, 'MAX_INPUT_SIZE', 200)
    write(tmp_path, {'huge.py': 'x = 1\n' * 100, 'ok.py': 'def a():\n    return 1\n'})


@pytest.mark.parametrize('words', [['huge.py'], ['huge.py', 'a'], ['huge.py', 'a', '--view', 'effects'], ['check', 'huge.py']])
def test_a_file_over_the_limit_is_a_failed_read(run, huge, words):
    code, _, err = run(*words)
    assert code == 3 and 'File too large' in err
    answer = run(*words, '--format', 'json')
    assert answer[0] == 3 and 'File too large' in json.loads(answer[1])['error']


@pytest.mark.parametrize('command', [['--stdin'], ['check', '--stdin'], ['--stdin', '--format', 'json'], ['check', '--stdin', '--format', 'json']])
def test_a_file_over_the_limit_does_not_end_the_list(run, huge, command):
    code, out, _ = run(*command, stdin='huge.py\nok.py\n')
    assert code == 3 and 'ok.py' in out


# --- the list goes on past a binary file (BACK-3240)

@pytest.mark.parametrize('command', [['check', '--stdin'], ['check', '--stdin', '--format', 'json'], ['--stdin']])
def test_a_binary_file_is_passed_over(run, tmp_path, command):
    write(tmp_path, {'high.py': 'try:\n    pass\nexcept:\n    pass\n'})
    (tmp_path / 'logo.png').write_bytes(b'\x89PNG\r\n\0\0')
    alone = run(*command, stdin='high.py\n')
    code, out, err = run(*command, stdin='logo.png\nhigh.py\n')
    assert code == alone[0] and 'high.py' in out and 'logo.png' in err


# --- health (BACK-3153, BACK-3162)

@pytest.mark.parametrize('text, code, said', [
    ('server { listen 80;\n', 3, 'do not balance'), ('', 3, 'no directive'), ('# only a comment\n', 3, 'no directive'), ('\0\1{', 3, 'not a text file'),
    ('server_tokens off;\n', 0, 'healthy'), ('server {\n    listen 80;\n    server_name a.test;\n}\n', 1, 'violation')])
def test_a_config_that_was_not_read_is_not_healthy(run, tmp_path, text, code, said):
    write(tmp_path, {'a.conf': text})
    done = run('health', 'a.conf')
    assert done[0] == code and said in done[1]


def test_health_runs_the_database_checks(run, tmp_path):
    with sqlite3.connect(tmp_path / 'ok.db') as good:
        good.executescript('create table p(id integer primary key); insert into p values(1);')
    with sqlite3.connect(tmp_path / 'fk.db') as orphan:
        orphan.executescript('create table p(id integer primary key); create table c(pid references p(id)); insert into c values(99);')
    with sqlite3.connect(tmp_path / 'bad.db') as bad:
        bad.execute('create table t(a, b)')
        bad.executemany('insert into t values(?, ?)', [(i, 'x' * 200) for i in range(2000)])
        bad.execute('create index ix on t(a)')
    for connection in (good, orphan, bad):
        connection.close()
    data = bytearray((tmp_path / 'bad.db').read_bytes())
    data[4096 * 10:4096 * 40] = b'\xab' * (4096 * 30)
    (tmp_path / 'bad.db').write_bytes(data)
    assert [run('health', f'sqlite://{name}.db')[0] for name in ('ok', 'fk', 'bad')] == [0, 1, 3]
    code, _, err = run('health', 'ok.db')
    assert code == 2 and 'reveal health sqlite://ok.db' in err


# --- ssl over an nginx config (BACK-3307)

TLS = 'server {{\n  listen 443 ssl;\n  server_name {};\n  ssl_certificate /x.pem;\n}}\n'


@pytest.mark.parametrize('flags', [['--check'], ['--check', '--validate-nginx']])
def test_no_certificate_checked_is_no_pass(run, tmp_path, monkeypatch, flags):
    from reveal.adapters.ssl import adapter
    monkeypatch.setattr(adapter, 'check_ssl_health', lambda host, port=443, *_, **__: {
        'type': 'ssl_check', 'host': host, 'port': port, 'status': 'pass', 'checks': [], 'summary': {}, 'exit_code': 0, 'certificate': {'days_until_expiry': 90, 'common_name': host}})
    write(tmp_path, {'plain.conf': 'server {\n  listen 80;\n  server_name a.test;\n}\n', 'good.conf': TLS.format('a.test')})
    for path, expected in (('gone.conf', 2), ('none-*.conf', 2), ('plain.conf', 3)):
        code, out, _ = run(f'ssl://nginx://{tmp_path}/{path}', *flags)
        assert code == expected and 'PASS' not in out, path
    assert run('health', f'ssl://nginx://{tmp_path}/gone.conf')[0] == 3
    monkeypatch.setattr(adapter.SSLAdapter, '_scan_nginx_files', lambda self, extract: (
        [('good.conf', ['a.test'])], [{'file': 'lost.conf', 'error': 'FileNotFoundError'}]))
    code, out, err = run(f'ssl://nginx://{tmp_path}/*.conf', *flags)
    assert code == 3 and '✅ PASS' not in out, out + err


# --- a rule that could not run (BACK-3200)

def test_an_unavailable_rule_is_an_incomplete_check(run, tmp_path, monkeypatch):
    from reveal.rules.imports.I002 import I002
    write(tmp_path, {'p/a.py': '"""A."""\nimport os\nprint(os.sep)\n', 'p/b.py': '"""B."""\nX = 1\n'})
    assert run('check', 'p', '--select', 'I002,B001')[0] == run('check', 'p/a.py', '--select', 'B001')[0] == 0
    monkeypatch.setattr(I002, 'check', lambda self, path, *_: self.unavailable('the index failed', path))
    code, out, _ = run('check', 'p', '--select', 'I002,B001')
    assert code == 3 and 'No issues found' not in out


def test_a_long_chain_of_imports_is_walked():
    from collections import defaultdict
    from pathlib import Path
    from reveal.analyzers.imports.types import ImportGraph
    graph = ImportGraph(files={}, dependencies=defaultdict(set), reverse_deps=defaultdict(set))
    files = [Path(f'/p/m{i}.py') for i in range(5000)]
    graph.files = {file: [] for file in files}
    for one, two in zip(files, files[1:]):
        graph.add_dependency(one, two)
    assert graph.find_cycle_groups() == [] and graph.find_cycles() == []
    graph.add_dependency(files[-1], files[0])
    assert graph.find_cycle_groups() == [sorted(files)] and graph.find_cycles() == [[*files, files[0]]]


# --- front matter that is not YAML (BACK-3263)

@pytest.mark.parametrize('front, said', [
    ('title: a: b\ntopics: [x]\n', 'mapping values are not allowed'), ('title: [x\n', 'Failed to parse'), ('- a\n- b\n', 'not a mapping')])
@pytest.mark.parametrize('flags', [[], ['--select', 'F004']])
def test_front_matter_that_cannot_be_read_is_not_valid(run, tmp_path, front, said, flags):
    write(tmp_path, {'a.md': f'---\n{front}---\n# a\n', 'good.md': '---\ntitle: a\n---\n# a\n'})
    assert run('good.md', '--validate-schema', 'mkdocs', *flags)[0] == 0
    code, out, _ = run('a.md', '--validate-schema', 'mkdocs', *flags)
    assert code == 1 and said in out and 'No issues found' not in out
    rows = json.loads(run('--stdin', '--validate-schema', 'mkdocs', *flags, '--format', 'json', stdin='a.md\ngood.md\n')[1])['results']
    assert [(row['file'], bool(row['total'])) for row in rows] == [('a.md', True), ('good.md', False)]


@pytest.mark.parametrize('front, said, fix', [
    ('title: a: b\n---\n', 'mapping values', 'Quote a value that holds a colon'), ('title: x\n# a\n', 'no closing ---', 'a line that holds only ---'),
    ('- a\n---\n', 'not a mapping', '`key: value`'), ('date: 2001-02-30\n---\n', 'Failed to parse front matter YAML: day', 'Correct the value')],
    ids=['yaml', 'unclosed', 'list', 'value'])
def test_the_suggestion_fits_what_is_wrong_and_an_ignored_rule_is_silent(run, tmp_path, front, said, fix):
    write(tmp_path, {'a.md': f'---\n{front}'})
    code, out, _ = run('a.md', '--validate-schema', 'mkdocs')
    assert code == 1 and said in out and fix in out and out.count('💡') == 1
    for ignored in ('F001', 'F'):
        assert run('a.md', '--validate-schema', 'mkdocs', '--ignore', ignored)[0] == 0
    assert said in run('a.md', '--validate-schema', 'mkdocs', '--ignore', 'F004')[1]


@pytest.mark.parametrize('text', ['---\n# Title\n\ntext\n', '---\n\ntext\n\n---\n# Title\n', '---\n\n# Title\n', '---\n@x is not YAML\n---\n'],
                         ids=['rule', 'two-rules', 'heading', 'not-yaml'])
def test_a_page_that_starts_with_a_rule_has_no_front_matter(run, tmp_path, text):
    write(tmp_path, {'a.md': text, 'none.md': '# Title\n'})
    code, out, _ = run('a.md', '--validate-schema', 'mkdocs')
    assert (code, out) == (1, run('none.md', '--validate-schema', 'mkdocs')[1].replace('none.md', 'a.md'))
    assert 'missing front matter' in out and 'Failed to parse' not in out


@pytest.mark.parametrize('text', ['---\n---\n# a\n', '---\n# a comment\n---\n', '---\n"title": x\n---\n', '---\n\ntitle: x\n---\n', '---\n? a\n: b\n---\n'])
def test_front_matter_that_reads_is_front_matter(run, tmp_path, text):
    write(tmp_path, {'a.md': text})
    code, out, _ = run('a.md', '--validate-schema', 'mkdocs', '--ignore', 'F002')  # F002: it is empty
    assert (code, 'F001' in out) == (0, False)


# --- imports (BACK-3296, BACK-3297)

@modes_bind
def test_entrypoints_keeps_the_scans_own_warnings(run, tmp_path):
    write(tmp_path, {'pyproject.toml': '[project]\nname="x"\nversion="1"\n', 'app/a.py': 'import app.b\n', 'app/b.py': 'x=1\n',
                     'tests/test_a.py': 'import app.b\n', 'sealed/z.py': 'import app.a\n'})
    assert run('imports', '.', '--entrypoints')[0] == 0
    (tmp_path / 'sealed').chmod(0)
    answer = run('imports', '.', '--entrypoints', '--format', 'json')
    (tmp_path / 'sealed').chmod(0o755)
    assert answer[0] == 3 and {'analysis_incomplete', 'test_files_in_entrypoints'} <= set(kinds(answer))


@pytest.mark.parametrize('allowed, expected', [
    ('[]', [('models/user.py', '../lib/helper.py'), ('models/user.py', 'db/session.py')]), ('[../lib]', [('models/user.py', 'db/session.py')]),
    ('[../lib, db]', [])])
def test_layers_are_judged_for_a_file_and_across_the_project(run, tmp_path, allowed, expected):
    write(tmp_path, {
        'pyproject.toml': '[project]\nname="x"\nversion="1"\n',
        '.reveal.yaml': 'architecture:\n  layers:\n    - name: domain\n      paths: [models]\n      allow_imports: ' + allowed + '\n',
        'lib/__init__.py': '', 'lib/helper.py': 'def h(): pass\n', 'src/__init__.py': '', 'src/db/__init__.py': '', 'src/models/__init__.py': '',
        'src/db/session.py': 'class S: pass\n', 'src/models/user.py': 'import os\nfrom lib.helper import h\nfrom src.db.session import S\nh(); S(); os\n'})

    def rows(target):
        report = json.loads(run('imports', target, '--violations', '--format', 'json')[1])
        return [(row['from_file'], row['to_file']) for row in report['violations']]
    assert sorted(rows('src')) == expected and sorted(rows('src/models/user.py')) == expected
    code, out, _ = run('imports', '.', '--violations')
    assert code == 0 and 'No scanned file belongs to a layer' in out and '✅' not in out
    assert ('✅ No violations found' in run('imports', 'src', '--violations')[1]) is (expected == [])
