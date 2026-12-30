"""A path line of a list answers as its direct request does, whatever option the run was given (BACK-3244).

``echo a.py | reveal --stdin --limit 3`` printed the outline and exited 0 where ``reveal a.py --limit 3`` exits 2: the text
list read each file below the route that judges options. So it also answered with flags 1.0 removed (``--boundary``), dropped
``--grep`` and ``--sort``, and ended at the first file a handler exits on.

The options come from the main parser, not from a list here: for each, the text list, the JSON list and ``@FILE`` are
compared with the direct requests (exit, answer, 'has no effect' notes), over one file of each kind.
"""
import json

import pytest

from conftest import _run_reveal_in
from option_cells import options, words

from reveal.cli.parser import create_argument_parser
from reveal.cli.routing import PATHLESS_FLAGS
from reveal.cli.routing.file import STDIN_BLIND_FLAGS

pytestmark = [pytest.mark.cli, pytest.mark.expects_refusal]  # the removed flags are refused in-process, which is the point

FILES = {
    'a.py': 'import os\n\n\ndef f(x):\n    return g(x)\n\n\ndef g(y):\n    return y\n',
    'r.md': '---\ntitle: T\n---\n# H\n\ntext [a](http://x.com) and [b](nope.md)\n\n```python\nx = 1\n```\n\n## J\nmore\n',
    'p.html': '<html><head><title>t</title><script>a()</script></head><body><h1>x</h1></body></html>\n',
    'n.conf': 'server { listen 80; server_name x.com; }\n',
}
# Options the list itself reads or refuses, so no line has them: which lines it takes, what one run does once.
OF_THE_LIST = {
    'ext': 'keeps the lines with these extensions', 'section': 'names one element of one file, refused for a list (BACK-1765)',
    'validate_schema': 'one report over the list, not one per line; the options beside it: test_every_option_is_read_or_refused_back3191', 'stdin': 'the list', 'copy': 'copies the whole run', 'perf': 'times the whole run',
    'format': 'the JSON list is its own column here',
}
# Modes that answer without the list, or refuse it.
MODES = {*PATHLESS_FLAGS, *STDIN_BLIND_FLAGS, 'help_all'}
# What shapes the JSON list's one document, and so is not a line's there.
OF_THE_DOCUMENT = {'summary', 'only_failures'}

OPTIONS = {spelling: action for spelling, action in options(create_argument_parser('test'))
           if action.dest not in OF_THE_LIST and action.dest not in MODES}


@pytest.fixture(scope='module')
def files(tmp_path_factory):
    root = tmp_path_factory.mktemp('lines')
    for name, text in FILES.items():
        (root / name).write_text(text, encoding='utf-8')
    (root / 'list.txt').write_text('\n'.join(FILES) + '\n', encoding='utf-8')
    return root


def _exits_in(listed):
    """Each line's exit in a JSON list's document; empty when the run was refused before a line was read (exit 2)."""
    try:
        entries = json.loads(listed.stdout).get('results', [])
    except ValueError:
        entries = []
    assert [entry['request'] for entry in entries] == list(FILES) or (listed.returncode, entries) == (2, []), listed.stdout[:300]
    return {entry['request']: entry['exit_code'] for entry in entries}


def _differences(root, given, in_json=True):
    """How each list form's answer to *given* differs from the direct requests'; empty when it does not."""
    direct = [_run_reveal_in(root, name, *given) for name in FILES]
    expected = max(run.returncode for run in direct), ''.join(run.stdout for run in direct)
    noted = sum(run.stderr.count('has no effect') for run in direct)
    stdin, found = '\n'.join(FILES) + '\n', []
    for form, listed in (('--stdin', _run_reveal_in(root, '--stdin', *given, stdin=stdin)),
                         ('@FILE', _run_reveal_in(root, '@list.txt', *given))):
        if (listed.returncode, listed.stdout) != expected:
            found.append(f'{form}: exit {listed.returncode}, {len(listed.stdout)} characters; the direct requests: exit '
                         f'{expected[0]}, {len(expected[1])} characters ({[run.returncode for run in direct]})')
        elif listed.stderr.count('has no effect') != noted:
            found.append(f"{form}: {listed.stderr.count('has no effect')} notes, the direct requests: {noted}")
    if in_json:
        listed = _run_reveal_in(root, '--stdin', '--format', 'json', *given, stdin=stdin)
        exits = _exits_in(listed)
        for name in FILES:
            alone = _run_reveal_in(root, name, '--format', 'json', *given).returncode
            if exits.get(name, listed.returncode) != alone:
                found.append(f'--stdin --format json: {name} exit {exits.get(name, listed.returncode)}, alone {alone}')
    return found


@pytest.mark.parametrize('spelling', sorted(OPTIONS))
def test_a_line_answers_as_its_direct_request(files, spelling):
    action = OPTIONS[spelling]
    assert _differences(files, words(spelling, action), action.dest not in OF_THE_DOCUMENT) == []


@pytest.mark.parametrize('given', [
    ('--grep', 'f', '--ignore-case'), ('--grep', 'f', '--head', '1'), ('--grep', 'f', '--links'), ('--grep', 'f', '--name', 'f'),
    ('--sort', 'name', '--desc'), ('--name', 'f', '--limit', '1'), ('--typed', '--filter', 'function'), ('--meta', '--links'),
], ids=' '.join)
def test_two_options_on_a_line(files, given):
    """The options a companion makes readable, and pairs a direct request refuses."""
    assert _differences(files, given) == []


@pytest.mark.parametrize('format_words', [[], ['--format', 'json']], ids=['text', 'json'])
def test_ext_keeps_lines_and_is_not_a_line_option(files, format_words):
    """``--ext`` is the list's own filter: the kept line answers without it (a direct file read refuses it)."""
    stdin = '\n'.join(FILES) + '\n'
    listed = _run_reveal_in(files, '--stdin', '--ext', 'py', *format_words, stdin=stdin)
    alone = _run_reveal_in(files, '--stdin', *format_words, stdin='a.py\n')
    assert (listed.returncode, listed.stdout) == (0, alone.stdout)


@pytest.mark.parametrize('words', [['--name', 'f'], ['--check']], ids=' '.join)
def test_a_list_file_takes_no_file_sink(files, words):
    """One file holds one result: each line of ``@FILE`` would write over the last one's, as ``--stdin`` already refuses."""
    listed = _run_reveal_in(files, '@list.txt', *words, '--output', 'json=sink.json')
    assert (listed.returncode, (files / 'sink.json').exists()) == (2, False) and 'one file holds one result' in listed.stderr
    alone = _run_reveal_in(files, 'a.py', '--name', 'f', '--output', 'json=alone.json')
    assert (alone.returncode, (files / 'alone.json').exists()) == (0, True)


@pytest.mark.parametrize('name', ['check', '@x', 'overview'])
def test_a_file_named_like_a_request_is_a_path_line(tmp_path, name):
    (tmp_path / name).write_text('one\n', encoding='utf-8')
    code = _run_reveal_in(tmp_path, '--stdin', stdin=f'{name}\n').returncode
    document = json.loads(_run_reveal_in(tmp_path, '--stdin', '--format', 'json', stdin=f'{name}\n').stdout)
    assert (code, document['results'][0]['exit_code'], document['results'][0]['data']['source']) == (0, 0, name)


def test_a_list_goes_on_past_a_line_it_refuses(files):
    """The mixed list: a type-bound option exits 2 on the file that does not read it, and the others answer."""
    run = _run_reveal_in(files, '--stdin', '--links', stdin='a.py\nr.md\n')
    assert run.returncode == 2 and '--links is not read by the file view' in run.stderr and 'a.py failed (exit 2)' in run.stderr
    assert run.stdout == _run_reveal_in(files, 'r.md', '--links').stdout != ''


def test_an_element_beside_a_list_is_an_invalid_request(files):
    run = _run_reveal_in(files, '@list.txt', 'f')
    assert (run.returncode, run.stdout) == (2, '') and "'f'" in run.stderr


@pytest.mark.parametrize('command', [['--stdin'], ['--stdin', '--format', 'json'], ['check', '--stdin'], ['check', '--stdin', '--format', 'json']],
                         ids=' '.join)
def test_a_file_reveal_does_not_read_is_passed_over(files, command):
    """An added image in ``git diff --name-only`` fails no list (BACK-3240, BACK-3514); the JSON list had an exit-2 entry."""
    (files / 'logo.png').write_bytes(b'\x89PNG\x00\x00')
    run = _run_reveal_in(files, *command, stdin='logo.png\nr.md\n')
    assert run.returncode == 0 and 'logo.png is not a file reveal reads, skipping' in run.stderr
    if 'json' in command:
        document = json.loads(run.stdout)
        assert [entry.get('request') or entry['file'] for entry in document.get('results') or document['files']] == ['r.md']
        assert [entry['code'] for entry in document['meta']['warnings']] == ['input_skipped']


def test_a_line_whose_configuration_is_wrong_fails_as_it_does_alone(tmp_path):
    (tmp_path / 'bad').mkdir()
    (tmp_path / 'bad' / '.reveal.yaml').write_text('display:\n  breadcrumbs: maybe\n', encoding='utf-8')
    for name in ('bad/a.py', 'ok.py'):
        (tmp_path / name).write_text('def f():\n    return 1\n', encoding='utf-8')
    alone = _run_reveal_in(tmp_path, 'bad/a.py')
    listed = _run_reveal_in(tmp_path, '--stdin', stdin='bad/a.py\nok.py\n')
    assert (alone.returncode, listed.returncode) == (2, 2) and 'ok.py' in listed.stdout and 'breadcrumbs' in alone.stderr
    assert alone.stderr.strip().splitlines()[0] in listed.stderr


@pytest.mark.parametrize('format_words', [[], ['--format', 'json']], ids=['text', 'json'])
def test_a_missing_path_and_a_directory_are_passed_over(files, format_words):
    """Not the direct request's exit 2: ``git diff --name-only`` lists deleted files (BACK-1426)."""
    run = _run_reveal_in(files, '--stdin', *format_words, stdin='gone.py\n.\nr.md\n')
    assert run.returncode == 0 and 'r.md' in run.stdout
    said = run.stderr + run.stdout
    assert 'gone.py not found, skipping' in said and '. is a directory, skipping' in said
