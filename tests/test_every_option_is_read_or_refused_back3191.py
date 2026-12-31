"""Every option of the main parser, beside every answer a path, a mode or ``reveal://`` gives, is read or refused
(BACK-3191, BACK-3193).

``reveal a.py --select B001`` printed the outline and "has no effect", exit 0, which reads as a clean check;
``reveal . --type class --files`` answered one and noted the other. An option was judged only when someone had listed
it, so each new one was noted by default. Now the reader table (``reveal/cli/routing/path_reads.py``) decides, and an
option with no row is refused.

Generated from the parser: each option is tried with a valid value, in text and in JSON, on each answer, and one of four
things must be true: it exits 2, the answer changes, the file it names is written, or the cell is listed below with the
reason why an unchanged answer is right. "Has no effect" is allowed for the three presentation options only.
"""
import json

import pytest

from conftest import _run_reveal_in
from option_cells import options, samples, takes_value, verdict

from reveal.cli.parser import create_argument_parser
from reveal.cli.routing import path_reads

pytestmark = [pytest.mark.cli, pytest.mark.expects_refusal]

ANSWERS = {
    'tree': ['.'], 'files': ['.', '--files'], 'summary': ['.', '--meta'], 'tree-grep': ['.', '--grep', 'f'],
    'tree-name': ['.', '--name', 'f'], 'tree-kind': ['.', '--type', 'function'], 'tree-language': ['.', '--type', 'python'],
    'file': ['a.py'], 'file-meta': ['a.py', '--meta'], 'file-grep': ['a.py', '--grep', 'f'], 'file-name': ['a.py', '--name', 'f'],
    'file-kind': ['a.py', '--type', 'function'], 'file-sort': ['a.py', '--sort', 'name'], 'typed': ['a.py', '--typed'],
    'element': ['a.py', 'f'], 'line': ['a.py:4'], 'view': ['a.py', 'f', '--view', 'boundary'],
    'markdown': ['r.md'], 'section': ['r.md', 'H'], 'html': ['p.html'], 'nginx': ['n.conf'],
    'schema': ['r.md', '--validate-schema', 'session'], 'schema-list': ['--stdin', '--validate-schema', 'session'],
    'conflicts': ['n.conf', '--check-conflicts'],
    'extract': ['n.conf', '--extract', 'domains'], 'show-ast': ['a.py', '--show-ast'], 'decorators': ['.', '--decorator-stats'], 'agent-help': ['--agent-help'],
    'reveal': ['reveal://analyzers'], 'reveal-check': ['reveal://', '--check', '--select', 'V016'],
}
LISTED = 'r.md\nt.markdown\na.py\n'  # what the list form is given; no other answer reads it
MODES = ('show-ast', 'decorators', 'agent-help', 'conflicts', 'extract')  # they print text only

# The options that shape how an answer is printed: one with nothing to shape says so and exits 0 (BACK-2744).
NOTED = {'max_items', 'max_snippet_chars', 'breadcrumbs'}
# option -> why an answer it does not change is right, on every answer.
SATISFIED = {
    'all': 'the answer is already every row (BACK-3044)',
    'breadcrumbs': 'a piped answer has none to hide',
    'provenance': 'JSON carries it; a text answer has no place for it',
    'copy': 'the clipboard, not the answer', 'perf': 'a log beside the answer', 'fallback': 'no file here needs a fallback',
}
# (answer, option) -> why; '*' is every answer.
CELLS = {
    ('files', 'desc'): '--files lists newest first', ('file-sort', 'asc'): 'a sort is ascending',
    ('*', 'outline'): 'JSON always holds the nesting --outline prints, and so does --typed',
    ('*', 'depth'): 'the file is shallower than that',
    ('tree-name', 'sort'): 'the rows are in that order', ('file-name', 'sort'): 'the rows are in that order',
    ('*', 'fields'): 'a text answer says to add --format json',
    ('extract', 'canonical_only'): 'no site here is marked canonical',
    ('markdown', 'frontmatter'): 'the text answer says to add --format json',
}
# A valid value that changes these files, where option_cells' does not.
VALUES = {'exclude': '*.py', 'ext': 'md', 'related_depth': '2', 'related_limit': '1', 'log_path': 'n.log', 'depth': '1',
          'max_entries': '1', 'dir_limit': '1', 'respect_gitignore': 'off', 'breadcrumbs': 'off', 'fallback': 'off',
          'group': 'off', 'ignore': 'V016,F', 'link_type': 'external', 'limit': '1'}
SKIPPED = {'disable_breadcrumbs': 'it writes the user configuration', 'stdin': 'the other lists: test_list_lines_answer_as_direct_back3244',
           'format': 'the formats of an answer: test_a_mode_prints_text_only and the contract tests', 'perf': 'it writes a log',
           'copy': 'the clipboard'}


@pytest.fixture(scope='module')
def tree(tmp_path_factory):
    root = tmp_path_factory.mktemp('options')
    (root / 'sub').mkdir()
    files = {
        'a.py': 'import os\n\n\n@staticmethod\ndef f(x):\n    if x:\n        return g(x)\n    return os.getenv("F")\n\n\n'
                'def g(y):\n    return y\n\n\nclass K:\n    def F(self):\n        return f(1)\n\n    def fz(self):\n        pass\n',
        'b.py': '@property\ndef f2(x):\n    return x\n',
        'r.md': '---\ntitle: T\nrelated: [s.md]\n---\n# H\n\nF [a](http://x.com) [b](nope.md) `in`\n\n```python\nf = 1\n```\n\n'
                '```bash\nls f\n```\n\n## J\nmore\n\n### L\nf\n',
        's.md': '---\ntitle: S\nrelated: [u.md]\n---\n# S\n', 'u.md': '# U\n', 't.markdown': '# T\n',
        'p.html': '<html><head><title>t</title><script>f()</script><style>b{}</style></head><body><nav>'
                  '<a href="http://x.com">f</a> <a href="/q">F</a></nav><h1>x</h1></body></html>',
        'n.conf': 'server { listen 443 ssl; server_name x.com; root /srv; }\nserver { listen 80; server_name y.com; }\n',
        '.gitignore': 'ign.py\n', 'ign.py': '@z\ndef f3(): pass\n', 'sub/c.ts': 'export function f(){}\n', 'sub/d.ts': '// F\n',
    }
    for name, text in files.items():
        (root / name).write_text(text, encoding='utf-8')
    return root


def _judged(tree, base, before, words):
    sink = tree / 'sink.json'
    sink.unlink(missing_ok=True)
    return verdict(before, _run_reveal_in(tree, *base, *words, stdin=LISTED), sink)


def _cells(given):
    for spelling, action in options(create_argument_parser('test')):
        if spelling not in given and action.dest not in SKIPPED:
            value = VALUES.get(action.dest) or (samples(action)[0] if takes_value(action) else None)
            yield action.dest, [spelling] if value is None else [spelling, value]


def _allowed(answer, dest, verdict):
    if verdict == 'noted':
        return dest in NOTED
    return verdict != 'same' or dest in SATISFIED or dest in NOTED or (answer, dest) in CELLS or ('*', dest) in CELLS


@pytest.mark.parametrize('answer,form', [(answer, form) for answer in sorted(ANSWERS) for form in ('text', 'json')
                                         if form == 'text' or answer not in MODES])
def test_an_option_is_read_or_refused(tree, monkeypatch, answer, form):
    if answer == 'reveal':  # its --check runs every rule about reveal, 25 s: that one rule runs tells as well that it is read
        monkeypatch.setenv('REVEAL_RULES_SELECT', 'V001')
    base = ANSWERS[answer] + (['--format', 'json'] if form == 'json' else [])
    before = _run_reveal_in(tree, *base, stdin=LISTED)
    verdicts = {' '.join(words): (dest, _judged(tree, base, before, words)) for dest, words in _cells(base)}
    assert {words: verdict for words, (dest, verdict) in verdicts.items() if not _allowed(answer, dest, verdict)} == {}
    assert len(verdicts) > 100


@pytest.mark.parametrize('form', ['text', 'json'])
def test_a_schema_report_over_a_list_refuses_what_it_refuses_on_a_file(tree, form):
    """``echo doc.md | reveal --stdin --validate-schema session --links`` answered as if ``--links`` was not there, and so
    for every option but the ones it reads; the list alone reads ``--ext``."""
    alone, listed = ANSWERS['schema'], ANSWERS['schema-list']
    unlike = {}
    for dest, words in _cells(alone + listed):
        runs = [_run_reveal_in(tree, *base, *words, '--format', form, stdin='r.md\n') for base in (alone, listed)]
        if (runs[0].returncode == 2) != (runs[1].returncode == 2):
            unlike[' '.join(words)] = [run.returncode for run in runs]
        elif runs[1].returncode == 2 and form == 'json' and '--output' not in words:
            assert not runs[1].stdout or json.loads(runs[1].stdout)['error'], words
    assert unlike == {'--ext md': [2, 1]}
    (tree / 'list.txt').write_text('r.md\n', encoding='utf-8')
    refused = _run_reveal_in(tree, '@list.txt', '--validate-schema', 'session', '--links', '--format', form)
    assert refused.returncode == 2 and '--links is not read by --validate-schema' in refused.stderr
    if form == 'json':
        document = json.loads(refused.stdout)
        assert (document['type'], document['meta']['errors'][0]['code']) == ('schema_validation_batch', 'invalid_request')


def test_the_cells_listed_as_right_are_cells(tree):
    dests = {action.dest for _, action in options(create_argument_parser('test'))}
    assert set(SATISFIED) | NOTED | set(SKIPPED) | {dest for _, dest in CELLS} <= dests


@pytest.mark.parametrize('dest,words', [('links', ['r.md', '--links']), ('exclude', ['.', '--exclude', 'x'])], ids=str)
def test_an_option_whose_row_is_missing_is_refused(tree, monkeypatch, dest, words):
    """The table fails closed: an option added to the parser without a reader is refused, never noted."""
    assert _run_reveal_in(tree, *words).returncode == 0
    monkeypatch.delitem(path_reads.PATH_READERS, dest)
    run = _run_reveal_in(tree, *words)
    assert run.returncode == 2 and f'--{dest} is not read by' in run.stderr and not run.stdout


def test_every_option_has_a_row_or_was_removed():
    from reveal.cli.invocation import retired_flag_key
    undeclared = {spelling for spelling, action in options(create_argument_parser('test'))
                  if path_reads.reader_of(action.dest) is path_reads.reader_of('no such option')}
    assert {spelling for spelling in undeclared if retired_flag_key(spelling) is None} == set()


@pytest.mark.parametrize('words', [['a.py'], ['.'], ['a.py', '--grep', 'f']], ids=' '.join)
def test_config_names_the_variable_that_replaced_it(tree, words):
    """It said that check never read ``--config``: check took REVEAL_CONFIG=FILE in its place, and that command runs."""
    from reveal.cli.invocation import RETIREMENTS
    run = _run_reveal_in(tree, *words, '--config', 'x.yaml')
    assert run.returncode == 2 and not run.stdout
    assert RETIREMENTS['flag:check.--config'].replacement + ' PATH' in run.stderr, run.stderr


def test_no_refusal_says_that_an_option_reads_nothing_and_goes_on():
    """"it reads nothing: the ranking is ..." is no sentence: an option that nothing reads says only what to do instead."""
    from reveal.cli.routing.command_reads import COMMAND_READERS
    target = path_reads.PathTarget(view='file', suffix='.py')
    said = {(name, dest): reader.instead(target, 'a.py') for name, table in {'path': path_reads.PATH_READERS, **COMMAND_READERS}.items()
            for dest, reader in table.items()}
    assert {row: text for row, text in said.items() if 'nothing:' in text} == {}
    assert said['path', 'exclude'] == 'it is read by a directory listing'
    assert {row: text for row, text in said.items() if text.startswith('it reads ')} == {}  # the option does not read the answer


@pytest.mark.parametrize('words', [['a.py', '--name', 'f', '--ext', 'py'], ['a.py', '--show-ast', '--limit', '3'], ['--agent-help', '--limit', '3'],
                                   ['.', '--decorator-stats', '--limit', '3'], ['r.md', '--validate-schema', 'session', '--limit', '3']],
                         ids=' '.join)
def test_a_refusal_does_not_advise_what_the_answer_refuses(tree, words):
    """``a.py --show-ast --limit 3`` said to give ``--head N``, and ``a.py --name f --ext py`` that ``--ext`` reads a
    ``--name`` query."""
    said = _run_reveal_in(tree, *words).stderr
    assert 'is not read by' in said and '--head' not in said and '--max-entries' not in said
    assert '--ext' not in words or 'of a directory' in said


@pytest.mark.parametrize('words,named', [
    (['.', '--type', 'class', '--files'], ['--files', '--type']), (['.', '--grep', 'f', '--type', 'class'], ['--grep', '--type']),
    (['a.py', '--grep', 'f', '--sort', 'name'], ['--grep', '--sort']), (['a.py', '--meta', '--name', 'f'], ['--meta', '--name']),
    (['a.py', '--show-ast', '--name', 'f'], ['--show-ast', '--name']), (['a.py', '--show-ast', '--grep', 'f'], ['--show-ast', '--grep']),
    (['.', '--decorator-stats', '--files'], ['--decorator-stats', '--files']), (['a.py', '--show-ast', '--meta'], ['--show-ast', '--meta']),
    (['a.py:4', 'g'], [':4', "'g'"]), (['n.conf', '--check-conflicts', '--extract', 'domains'], ['--extract', '--check-conflicts']),
], ids=lambda value: ' '.join(value) if '.' in value[0] else '')
def test_two_answers_chosen_are_refused_naming_both(tree, words, named):
    run = _run_reveal_in(tree, *words)
    assert run.returncode == 2 and not run.stdout and all(name in run.stderr for name in named), (run.returncode, run.stderr)


@pytest.mark.parametrize('words', [['.', '--name', 'f', '--type', 'function', '--sort=-name'], ['.', '--type', 'python', '--sort', 'name'],
                                   ['.', '--files', '--type', 'python'], ['a.py', '--name', 'f', '--sort', 'name', '--desc']], ids=' '.join)
def test_one_query_of_several_options_answers(tree, words):
    run = _run_reveal_in(tree, *words)
    assert run.returncode == 0 and run.stdout and 'no effect' not in run.stderr


@pytest.mark.parametrize('words', [['.', '--meta', '--output', 'json=sink.json'], ['a.py', '--meta', '--output', 'json=sink.json'],
                                   ['.', '--meta', '--format', 'grep'], ['a.py', '--meta', '--format', 'grep'],
                                   ['.', '--decorator-stats', '--output', 'text=sink.json']], ids=' '.join)
def test_a_format_or_file_the_summary_does_not_write_is_refused(tree, words):
    run = _run_reveal_in(tree, *words)
    assert run.returncode == 2 and not run.stdout and not (tree / 'sink.json').exists(), (run.returncode, run.stdout[:80])


@pytest.mark.parametrize('answer', MODES)
def test_a_mode_prints_text_only(tree, monkeypatch, answer):
    run = _run_reveal_in(tree, *ANSWERS[answer], '--format', 'json')
    assert run.returncode == 2 and '--format json is not supported by' in run.stderr
    monkeypatch.setenv('REVEAL_FORMAT', 'json')  # a session's preference is no request
    preferred = _run_reveal_in(tree, *ANSWERS[answer])
    assert preferred.returncode == 0 and preferred.stderr.count('Note:') == 1, preferred.stderr  # and no "--format has no effect"


SINK = ['--output', 'json=sink.json']


@pytest.mark.parametrize('words,source', [
    *[(['n.conf', *report], 'n.conf') for report in (['--extract', 'domains'], ['--check-conflicts'], ['--check-acl'], ['--diagnose'],
                                                     ['--cpanel-certs'], ['--global-audit', *SINK])],
    (['a.py', '--meta', *SINK], 'a.py'), (['.', '--meta', *SINK], '.'), (['a.py', *SINK], 'a.py'), (['.', *SINK], '.'),
    (['a.py', '--grep', 'f', *SINK], 'a.py'), (['.', '--grep', 'f', *SINK], '.'), (['a.py', '--show-ast'], 'a.py'),
    (['@list.txt', *SINK], '@list.txt'), (['--stdin', *SINK], 'stdin')], ids=str)
def test_a_format_or_file_that_is_refused_says_so_in_json(tree, words, source):
    """It exited 2 with an empty stdout; ``--show-ast --format json``, refused beside it, printed its document."""
    (tree / 'list.txt').write_text('a.py\n', encoding='utf-8')
    run = _run_reveal_in(tree, *words, '--format', 'json', stdin='a.py\n')
    assert run.returncode == 2 and run.stdout and not (tree / 'sink.json').exists(), run.stderr
    document = json.loads(run.stdout)
    error, = document['meta']['errors']
    assert (document['source'], error['code'], document['error']) == (source, 'invalid_request', error['message'])
    assert run.stderr == f"Error: {error['message']}\n"
    in_text = _run_reveal_in(tree, *words, stdin='a.py\n')
    assert '--output' not in words or (in_text.returncode, in_text.stdout, in_text.stderr) == (2, '', run.stderr)


@pytest.mark.parametrize('words', [['--sort=-name', '--asc'], ['--sort', 'name', '--desc', '--asc'], ['--files', '--desc', '--asc']], ids=' '.join)
def test_both_directions_are_refused(tree, words):
    assert _run_reveal_in(tree, '.', *words).returncode == 2


def test_the_python_api_refuses_what_the_command_does(tree, monkeypatch):
    from reveal import api
    from reveal.errors import RequestValidationError
    monkeypatch.chdir(tree)
    for controls in ({'select': 'B001'}, {'files': True}, {'depth': 1}, {'related_limit': 1}):
        with pytest.raises(RequestValidationError, match='is not read by'):
            api.analyze('a.py', **controls)
    assert [warning['type'] for warning in api.analyze('a.py', head=1)['meta']['warnings']] == ['truncated']
    assert api.analyze('a.py', all=True) == api.analyze('a.py')
