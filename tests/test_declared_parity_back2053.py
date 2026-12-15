"""Phase 1 exit audit (BACK-2053): every declared noun answers alike in each of its current forms.

One table drives every noun. A noun's forms are derived, never typed (BACK-2964): an analysis noun
(``ANALYSIS_ONLY``) answers only as ``reveal NOUN T --flags``; a resource noun also answers as
``NOUN://T --flags``, and the two forms must give equal JSON (except the command spelling), exits and
visible diagnostics, provenance off/on, text, requested JSON artifacts (success and failed write) and a
rejected resource. A noun with a ``subcommand:NOUN`` retirement row has no current form: its two
spellings are compared only until the 1.0 cut. Per-noun depth lives in the test_declared_<noun>_*
files; this file is the cross-noun gate and fails if a noun is added to COMMANDS without a row here.
"""
import copy
import json

import pytest

from conftest import _run_reveal_direct, without_request_note_lines, without_request_notes, without_spelled_label
from reveal.cli.invocation import COMMANDS, RETIREMENTS
from reveal.cli.routing.declared import declared_adapter_class

# noun -> (CLI argv after the noun, URI query suffix after `noun://proj`). The query suffix is the retiring spelling:
# only argv_for(noun, 'query') reads it, for until_cut cases (D20: a resource URI takes the CLI's flags).
CASES = {
    'ast': ([], ''),
    'architecture': ([], ''),
    'calls': (['--callers', 'serve'], '?callers=serve'),
    'claude': ([], ''),
    'codex': ([], ''),
    'contracts': ([], ''),
    'deps': ([], ''),
    'diff': ([], ''),
    'env': ([], ''),
    'help': (['--match', 'callers'], '?match=callers'),  # the search (BACK-2773); its resource is the search topic
    'imports': ([], ''),
    'git': ([], ''),
    'json': ([], ''),
    'markdown': ([], ''),
    'metrics': ([], ''),
    'overview': ([], ''),
    'pack': ([], ''),
    'patches': ([], ''),
    'sqlite': ([], ''),
    'xlsx': ([], ''),
    'surface': ([], ''),
    'testability': ([], ''),
    'trace': (['--from', 'serve'], '?from=serve'),
}
NOUNS = sorted(CASES)


def _forms(noun):
    """The current spellings of a noun's request, from its declarations (never hand-typed)."""
    if f'subcommand:{noun}' in RETIREMENTS:
        return ()  # a retired noun: refused at the cut, deleted by BACK-2939
    return ('cli',) if declared_adapter_class(noun).ANALYSIS_ONLY else ('cli', 'uri')


FORMS = {noun: _forms(noun) for noun in NOUNS}
CURRENT_NOUNS = [noun for noun in NOUNS if FORMS[noun]]
RETIRED_NOUNS = [noun for noun in NOUNS if not FORMS[noun]]

# env's resource: a variable the fixture sets, never one the host owns (V042, BACK-2678).
ENV_VARIABLE = 'REVEAL_PARITY_VARIABLE'
# diff's resource: a pair of the project's directories that differ, so it walks as the other walking nouns' targets do
# (BACK-2214). One word on the subcommand, as its URI spells it (``reveal diff LEFT:RIGHT``);
# test_diff_vocabulary_back2214 holds the two-word ``reveal diff LEFT RIGHT`` and a file pair to it.
DIFF_PAIR = 'proj:proj/tests'
# A noun whose default answer is not a findings view gates the view that is (imports: BACK-1054 S4;
# metrics: the hotspots ranking, BACK-2149).
FINDINGS_VIEWS = {'imports': ['--unused'], 'metrics': ['--view', 'hotspots'],
                  'sqlite': ['--view', 'health']}  # the fixture database has an orphan foreign key

APP = '''\
import os
import sys
from abc import ABC, abstractmethod
from dataclasses import dataclass


class Store(ABC):
    @abstractmethod
    def get(self, key):
        ...


@dataclass
class Item:
    name: str


def load(key):
    return os.getenv(key)


def serve(key):
    if key:
        return load(key)
    return None


def branchy(x):
    if x == 0:
        return 0
    if x == 1:
        return 1
    if x == 2:
        return 2
    if x == 3:
        return 3
    if x == 4:
        return 4
    if x == 5:
        return 5
    if x == 6:
        return 6
    if x == 7:
        return 7
    if x == 8:
        return 8
    if x == 9:
        return 9
    if x == 10:
        return 10
    if x == 11:
        return 11
    if x == 12:
        return 12
    if x == 13:
        return 13
    if x == 14:
        return 14
    if x == 15:
        return 15
    if x == 16:
        return 16
    if x == 17:
        return 17
    if x == 18:
        return 18
    if x == 19:
        return 19
    if x == 20:
        return 20
    if x == 21:
        return 21
    if x == 22:
        return 22
    if x == 23:
        return 23
    if x == 24:
        return 24
    return -1
'''


@pytest.fixture
def project(_parity_project_dir, monkeypatch):
    """The parity tree, with every retirement row as shipped: a retired noun is refused here as it is for a user."""
    base, claude, codex = _parity_project_dir
    monkeypatch.chdir(base)
    # Environment tests can reload the implementation and replace the registry class.
    ClaudeAdapter = declared_adapter_class('claude')
    monkeypatch.setattr(ClaudeAdapter, 'CLAUDE_HOME', claude)
    monkeypatch.setattr(ClaudeAdapter, 'CONVERSATION_BASE', claude / 'projects')
    CodexAdapter = declared_adapter_class('codex')
    monkeypatch.setattr(CodexAdapter, 'CODEX_HOME', codex)
    monkeypatch.setattr(CodexAdapter, 'CODEX_DB', codex / 'state_5.sqlite')
    monkeypatch.setenv(ENV_VARIABLE, 'parity-value')  # env's resource (BACK-2626)
    return base / 'proj'


@pytest.fixture
def retired_project(project):
    """The parity tree for an until_cut case of a retired noun: its rows must still note, or the case compares refusals."""
    for noun in RETIRED_NOUNS:
        for key in (f'subcommand:{noun}', f'scheme:{noun}'):
            assert RETIREMENTS[key].stage == 'note', (key, RETIREMENTS[key].stage)
    return project


def resource_for(noun, resource='proj'):
    """The noun's resource standing for the project: each noun names its own kind of thing."""
    if resource == 'proj':
        resource = {'claude': 'sessions', 'codex': 'sessions', 'sqlite': 'app.db', 'xlsx': 'book.xlsx',
                    'env': ENV_VARIABLE, 'help': 'search', 'diff': DIFF_PAIR}.get(noun, resource)
    elif noun == 'diff':
        resource = f'{resource}:{resource}'
    if noun == 'json':
        resource += '/data.json'
    return resource


def argv_for(noun, spelling, resource='proj'):
    """``cli``: ``reveal NOUN T --flags``; ``uri``: ``NOUN://T --flags`` (resource nouns only); ``query``: the retiring
    ``NOUN://T?query`` spelling, for until_cut cases."""
    cli, query = CASES[noun]
    resource = resource_for(noun, resource)
    if spelling == 'cli':
        return [noun, resource, *cli]
    if spelling == 'query':
        return [f'{noun}://{resource}{query}']
    if spelling != 'uri' or declared_adapter_class(noun).ANALYSIS_ONLY:
        raise ValueError(f'{noun} has no {spelling!r} form')  # an analysis noun's URI retires at the cut
    return [f'{noun}://{resource}', *cli]


def _walk_flags(noun):
    return ['--respect-gitignore=off'] if declared_adapter_class(noun).RESOURCE_SPEC.walks else []


def run(noun, spelling, *extra, resource='proj'):
    return _run_reveal_direct(*argv_for(noun, spelling, resource), *_walk_flags(noun), *extra)


def _retirements(document):
    if not isinstance(document, dict):
        return []
    return [w for key in ('meta', 'metadata') for w in ((document.get(key) or {}).get('warnings') or [])
            if isinstance(w, dict) and w.get('code') == 'retired_spelling']


def assert_current(result):
    """A current spelling answers with no retirement note: neither a request note nor any retired_spelling record."""
    assert 'deprecated' not in result.stderr, result.stderr
    assert without_request_note_lines(result.stdout) == result.stdout
    try:
        document = json.loads(result.stdout)
    except ValueError:
        return
    assert _retirements(document) == [], _retirements(document)


def runs(noun, *extra, resource='proj'):
    """The request in each of the noun's current forms, each checked to carry no retirement note."""
    results = {form: run(noun, form, *extra, resource=resource) for form in FORMS[noun]}
    for result in results.values():
        assert_current(result)
    return results


def parity_stderr(stderr):
    """Two forms of one request print the same diagnostics; only the error label echoes the spelling (BACK-2749: the
    label is outside parity, and BACK-2957 is open, so it is neither compared nor asserted here)."""
    return without_spelled_label(stderr)


def assert_equal_stdout(noun, left, right):
    if left.strip().startswith('{'):
        assert_equal_answers(noun, json.loads(left), json.loads(right))
    else:
        assert left == right


def assert_equal_answers(noun, left, right):
    """Only the command spelling may differ; all analysis and diagnostics stay exact."""
    a, b = copy.deepcopy(left), copy.deepcopy(right)
    if 'execution' in a:
        assert a['execution']['command'].startswith(f'reveal {noun} ')
        assert b['execution']['command'].startswith(f'reveal {noun}://')
        del a['execution']['command']
        del b['execution']['command']
    assert a == b


def assert_forms_alike(noun, results, *, stdout=True):
    """Where a noun has two current forms, they answer alike (D20); a single form has nothing to compare with."""
    if len(results) < 2:
        return
    a, b = results['cli'], results['uri']
    assert a.returncode == b.returncode, (a.stderr, b.stderr)
    if stdout:
        assert_equal_stdout(noun, a.stdout, b.stdout)
    assert parity_stderr(a.stderr) == parity_stderr(b.stderr)


def test_every_declared_noun_has_a_row():
    declared = sorted(n for n, spec in COMMANDS.items() if spec.declared_adapter)
    assert declared == NOUNS


def test_the_forms_split_the_nouns_by_their_declarations():
    """Each class is present, so a derivation that put every noun in one class cannot pass the rest vacuously."""
    analysis = [n for n in CURRENT_NOUNS if FORMS[n] == ('cli',)]
    resource = [n for n in CURRENT_NOUNS if FORMS[n] == ('cli', 'uri')]
    assert analysis and resource and RETIRED_NOUNS
    assert sorted(analysis + resource + RETIRED_NOUNS) == NOUNS
    assert all(declared_adapter_class(n).ANALYSIS_ONLY for n in analysis)
    assert not any(declared_adapter_class(n).ANALYSIS_ONLY for n in resource)
    with pytest.raises(ValueError):
        argv_for(analysis[0], 'uri')


@pytest.mark.parametrize('provenance', [False, True])
@pytest.mark.parametrize('noun', CURRENT_NOUNS)
def test_json_answers_match(project, noun, provenance):
    extra = ['--format', 'json'] + (['--provenance'] if provenance else [])
    results = runs(noun, *extra)
    for form, result in results.items():
        assert result.returncode == 0, (form, result.stderr)
        answer = json.loads(result.stdout)
        assert answer.get('type'), 'an empty answer would compare equal vacuously'
        if provenance:
            prefix = f'reveal {noun} ' if form == 'cli' else f'reveal {noun}://'
            assert answer['execution']['command'].startswith(prefix)
    assert_forms_alike(noun, results)


@pytest.mark.parametrize('noun', CURRENT_NOUNS)
def test_text_output_matches(project, noun):
    results = runs(noun)
    for form, result in results.items():
        assert result.returncode == 0, (form, result.stderr)
        assert result.stdout.strip()
    assert_forms_alike(noun, results)


@pytest.mark.parametrize('noun', CURRENT_NOUNS)
def test_requested_artifact_equals_the_primary_json(project, tmp_path, noun):
    docs = {}
    for form in FORMS[noun]:
        artifact = tmp_path / f'{form}.json'
        result = run(noun, form, '--output', f'json={artifact}')
        assert result.returncode == 0, result.stderr
        assert_current(result)
        docs[form] = json.loads(artifact.read_text(encoding='utf-8'))
        primary = run(noun, form, '--format', 'json')
        assert primary.returncode == 0, primary.stderr
        assert docs[form] == json.loads(primary.stdout)
        assert docs[form].get('type')
    if len(docs) == 2:
        assert_equal_answers(noun, docs['cli'], docs['uri'])


def _assert_failed_write(noun, sink, *, current):
    results = {form: run(noun, form, *sink) for form in FORMS[noun]}
    for form, result in results.items():
        assert result.returncode == 3, (form, result.stderr)
        assert result.stdout.strip()
        assert result.stdout == run(noun, form).stdout, 'the answer is kept as the request alone prints it'
        assert 'artifact' in result.stderr.lower()
        assert 'Traceback' not in result.stderr
        if current:
            assert_current(result)
    assert_forms_alike(noun, results)


@pytest.mark.parametrize('noun', CURRENT_NOUNS)
def test_failed_artifact_write_keeps_the_answer_and_exits_three(project, tmp_path, noun):
    # A directory cannot be written as a file on any platform.
    _assert_failed_write(noun, ['--output', f'json={tmp_path}'], current=True)


@pytest.mark.until_cut
@pytest.mark.parametrize('noun', CURRENT_NOUNS)
def test_failed_also_json_write_keeps_the_answer_and_exits_three(project, tmp_path, noun):
    """--also-json is --output json=PATH until the cut (flag:--also-json)."""
    _assert_failed_write(noun, ['--also-json', str(tmp_path)], current=False)


@pytest.mark.parametrize('fmt', ['text', 'json'])
@pytest.mark.parametrize('noun', CURRENT_NOUNS)
def test_missing_resource_is_rejected_alike(project, noun, fmt):
    """The noun's default answer on a resource that does not exist: exit 2 naming it, in each form alike."""
    target = resource_for(noun, 'proj/absent.py' if noun == 'git' else 'absent')
    results = {}
    for form in FORMS[noun]:
        request = [noun, target] if form == 'cli' else [f'{noun}://{target}']
        results[form] = _run_reveal_direct(*request, *_walk_flags(noun), '--format', fmt)
    for form, result in results.items():
        assert_current(result)
        assert result.returncode == 2, (form, result.stderr)
        assert 'absent' in result.stderr, result.stderr  # the resource itself is what is missing
        if fmt == 'json':
            assert 'absent' in json.loads(result.stdout)['error']
        else:
            assert not result.stdout
    assert_forms_alike(noun, results)


@pytest.mark.parametrize('gate', ['findings', 'none'])
@pytest.mark.parametrize('noun', CURRENT_NOUNS)
def test_fail_on_means_the_same_before_after_and_on_a_uri(project, noun, gate):
    """The project carries an unused import and a branchy function, so a declared gate has something to match."""
    flags = FINDINGS_VIEWS.get(noun, CASES[noun][0])
    target = resource_for(noun)
    spellings = {
        'after': [noun, target, *flags, '--fail-on', gate],
        'before': ['--fail-on', gate, noun, target, *flags],
    }
    if 'uri' in FORMS[noun]:
        spellings['uri'] = [f'{noun}://{target}', *flags, '--fail-on', gate]
    results = {k: _run_reveal_direct(*v, '--format', 'json', *_walk_flags(noun)) for k, v in spellings.items()}
    if gate == 'none':
        expected = 0
    elif 'findings' in declared_adapter_class(noun).FINDINGS_POLICIES:
        expected = 1
    else:
        expected = 2
    for name, result in results.items():
        assert result.returncode == expected, (name, result.stderr)
        assert_current(result)
        if expected == 2:
            assert 'not supported' in result.stderr, (name, result.stderr)
        else:
            assert json.loads(result.stdout).get('type')
    assert results['after'].stdout == results['before'].stdout
    assert results['after'].stderr == results['before'].stderr
    if 'uri' in results:
        assert_equal_stdout(noun, results['after'].stdout, results['uri'].stdout)
        assert parity_stderr(results['after'].stderr) == parity_stderr(results['uri'].stderr)


VALUE_CASES = [
    ['--max-items', '0'], ['--max-items', '1'], ['--max-items', '-1'], ['--max-items', 'abc'],
    ['--max-snippet-chars', '0'], ['--max-snippet-chars', '-3'], ['--fields', 'nope'],
    ['--format', 'json', '--max-items', '0'], ['--format', 'json', '--fields', 'type'], ['--format', 'bogus'],
    # the global --all reaches a noun's subcommand as it reaches its URI (BACK-2654 item 1c)
    ['--all'], ['--format', 'json', '--all'],
]


def rejection(stderr):
    """The request's error lines, which a typed command and its URI answer alike (label read as ``Error (NAME)``)."""
    return [line for line in without_spelled_label(stderr).splitlines() if line.startswith('Error')]


def parser_errors(stderr):
    """The parser's ``reveal NOUN: error: ...`` lines, without the usage synopsis printed above them."""
    return [line for line in stderr.splitlines() if ': error: ' in line]


def ignored_flags(stderr):
    """The flags a 'has no effect' note names; the sentence names the spelling, so compare the flags."""
    return sorted(line.split()[2] for line in stderr.splitlines() if line.startswith('Note: ') and 'has no effect' in line)


@pytest.mark.parametrize('flags', VALUE_CASES, ids=' '.join)
@pytest.mark.parametrize('noun', CURRENT_NOUNS)
def test_option_values_are_read_alike(project, noun, flags):
    """Zero, negative, malformed and unused values: same exit, same stdout, same ignored-flag notes. A rejected value
    is judged in each form on its own: the parser names the option it rejected."""
    results = runs(noun, *flags)
    option = [flag for flag in flags if flag.startswith('--')][-1]
    for form, result in results.items():
        if result.returncode == 2:
            assert not result.stdout
            assert 'usage:' in result.stderr and f'argument {option}' in result.stderr, (form, result.stderr)
        else:
            assert result.returncode == 0 and result.stdout.strip(), (form, result.stderr)
    if len(results) == 2:
        a, b = results['cli'], results['uri']
        assert a.returncode == b.returncode, (a.stderr, b.stderr)
        assert_equal_stdout(noun, a.stdout, b.stdout)
        assert ignored_flags(a.stderr) == ignored_flags(b.stderr)
        # A parser rejection is compared by its error line: the usage synopsis above it is each parser's own.
        assert parser_errors(a.stderr) == parser_errors(b.stderr)


@pytest.mark.until_cut
@pytest.mark.parametrize('noun', CURRENT_NOUNS)
def test_verbose_is_read_alike_until_the_cut(project, noun):
    """--verbose is --detail full (flag:--verbose): the request answers, or is rejected alike where the answer reads no
    detail (rule 4; BACK-2654). The Detail rule on --detail lives in the conformance file (column 4)."""
    results = {form: run(noun, form, '--verbose') for form in FORMS[noun]}
    for form, result in results.items():
        if result.returncode == 2:
            assert not result.stdout and rejection(result.stderr), (form, result.stderr)
        else:
            assert result.returncode == 0 and result.stdout.strip(), (form, result.stderr)
    if len(results) == 2:
        a, b = results['cli'], results['uri']
        assert a.returncode == b.returncode, (a.stderr, b.stderr)
        assert_equal_stdout(noun, a.stdout, b.stdout)
        assert rejection(a.stderr) == rejection(b.stderr)


@pytest.mark.parametrize('legacy', [False, pytest.param(True, marks=pytest.mark.until_cut)],
                         ids=['metrics-view', 'metrics-legacy-hotspots'])
def test_all_lifts_the_cap_the_selected_answer_reads(project, legacy):
    """BACK-2654 item 1c: `reveal metrics PATH --all` answers (the subcommand used to exit 2 "unsupported control
    '--all'"), and the cap it lifts is the one the selected answer reads: the hotspots ranking's 10 rows. The legacy
    --hotspots spelling and its query URI are compared until the cut."""
    branches = ''.join(f'    if x == {i}:\n        return {i}\n' for i in range(12))
    created = [project / f'hot_{n}.py' for n in range(14)]
    for path in created:
        path.write_text(f'def {path.stem}(x):\n{branches}    return -1\n', encoding='utf-8')

    def answer(*flags):
        if legacy:
            a = _run_reveal_direct('metrics', 'proj', '--hotspots', '--no-gitignore', '--format', 'json', *flags)
            b = _run_reveal_direct('metrics://proj?hotspots=true', '--no-gitignore', '--format', 'json', *flags)
            assert a.returncode == b.returncode == 0, (a.stderr, b.stderr)
            left, right = without_request_notes(json.loads(a.stdout)), without_request_notes(json.loads(b.stdout))
            assert_equal_answers('metrics', left, right)
            return left
        a = _run_reveal_direct('metrics', 'proj', '--view', 'hotspots', '--respect-gitignore', 'off',
                               '--format', 'json', *flags)
        assert a.returncode == 0, a.stderr
        assert_current(a)
        return json.loads(a.stdout)

    def ranked(result):
        return len(result.get('hotspots') or result.get('file_hotspots') or [])

    try:
        capped, lifted = answer(), answer('--all')
        assert ranked(capped) == 10 and ranked(lifted) > 10, (ranked(capped), ranked(lifted))
    finally:
        for path in created:
            path.unlink(missing_ok=True)


@pytest.mark.parametrize('noun', ['ast', 'calls', 'git', 'metrics'])
def test_all_beside_a_different_limit_is_one_invalid_request_in_every_form(project, noun):
    """--all sets the noun's limit, so beside --limit 1 it names both flags and exits 2 in each form (rule 1). It
    sets the cap of an answer that reads it: calls' ranking (its callers answer has none, BACK-2656)."""
    ranking = {'calls': ['--sort=-callers']}.get(noun, CASES[noun][0])
    target = resource_for(noun)
    results = {}
    for form in FORMS[noun]:
        request = [noun, target] if form == 'cli' else [f'{noun}://{target}']
        results[form] = _run_reveal_direct(*request, *ranking, *_walk_flags(noun), '--all', '--limit', '1')
    for form, result in results.items():
        assert result.returncode == 2, (form, result.stderr)
        assert_current(result)
        assert not result.stdout
        assert rejection(result.stderr) == [
            f'Error ({noun}): --limit conflicts with --all: both set limit with different values; give one']
    assert_forms_alike(noun, results)


@pytest.mark.parametrize('noun', CURRENT_NOUNS)
def test_a_harmless_warning_is_shown_and_never_makes_a_complete_answer_fail(project, monkeypatch, noun):
    adapter = declared_adapter_class(noun)
    original = adapter.get_structure
    calls = []

    def observed(self, **kwargs):
        calls.append(noun)
        result = original(self, **kwargs)
        result.setdefault('meta', {}).setdefault('warnings', []).append(
            {'type': 'informational', 'message': 'harmless observation'})
        return result

    monkeypatch.setattr(adapter, 'get_structure', observed)
    results = runs(noun, '--format', 'json')
    for form, result in results.items():
        assert result.returncode == 0, (form, result.stderr)
        warnings = json.loads(result.stdout)['meta']['warnings']
        assert warnings.count({'type': 'informational', 'message': 'harmless observation'}) == 1
        assert warnings[-1]['message'] == 'harmless observation'
    assert len(calls) == len(FORMS[noun]), 'the patched entry point was not the one the noun runs'
    assert_forms_alike(noun, results)


# The retired nouns (BACK-2939 deletes them, their CASES rows and everything below this line).

def retirement_record(noun, spelling):
    key = f'{"subcommand" if spelling == "cli" else "scheme"}:{noun}'
    entry = RETIREMENTS[key]
    return {'type': 'retired_spelling', 'code': 'retired_spelling', 'message': entry.text,
            'field': key, 'old': entry.old, 'replacement': entry.replacement, 'stage': entry.stage}


def without_retirement_note(noun, answer, spelling):
    """Validate the spelling's one complete retirement record before removing exactly that record."""
    result = without_request_notes(copy.deepcopy(answer))  # the URI request's own note (BACK-2716)
    warnings = result['meta']['warnings']
    expected = retirement_record(noun, spelling)
    assert [w for w in warnings if w.get('code') == 'retired_spelling' or w.get('type') == 'retired_spelling'] == [
        expected]
    warnings.remove(expected)
    return result


@pytest.mark.until_cut
@pytest.mark.parametrize('noun', RETIRED_NOUNS)
def test_a_retired_nouns_spellings_differ_only_by_their_own_note(retired_project, noun):
    """architecture, trace (BACK-2066 slice D), testability (BACK-2160) and deps (BACK-1054 S4): each spelling
    carries its own complete retired_spelling record and note; without them the two answers are equal."""
    a, b = run(noun, 'cli', '--format', 'json'), run(noun, 'query', '--format', 'json')
    assert a.returncode == b.returncode == 0, (a.stderr, b.stderr)
    left = without_retirement_note(noun, json.loads(a.stdout), 'cli')
    right = without_retirement_note(noun, json.loads(b.stdout), 'query')
    assert left.get('type'), 'an empty answer would compare equal vacuously'
    assert_equal_answers(noun, left, right)
    # The JSON answers carry the notes, so neither is also on stderr (BACK-2659); text prints each.
    assert [[line for line in without_request_note_lines(r.stderr).splitlines() if 'deprecated' in line]
            for r in (a, b)] == [[], []]
    a, b = run(noun, 'cli'), run(noun, 'query')
    assert a.returncode == b.returncode == 0, (a.stderr, b.stderr)
    assert without_request_note_lines(a.stdout) == without_request_note_lines(b.stdout)
    notes = [[line for line in without_request_note_lines(r.stderr).splitlines() if 'deprecated' in line]
             for r in (a, b)]
    assert notes == [[f'note: {RETIREMENTS[f"subcommand:{noun}"].text}'], [f'note: {RETIREMENTS[f"scheme:{noun}"].text}']]


def test_the_comparison_fails_on_a_changed_count_or_dropped_diagnostic():
    answer = {'type': 'x', 'total': 2, 'meta': {'warnings': [{'message': 'incomplete'}]}}
    changed = copy.deepcopy(answer)
    changed['total'] = 1
    with pytest.raises(AssertionError):
        assert_equal_answers('x', answer, changed)
    changed = copy.deepcopy(answer)
    changed['meta']['warnings'].clear()
    with pytest.raises(AssertionError):
        assert_equal_answers('x', answer, changed)


def test_a_current_form_with_a_retirement_note_is_caught():
    """assert_current's positive control: a request note on stderr or a retired_spelling record in the JSON fails it."""
    class Result:
        def __init__(self, stdout, stderr=''):
            self.stdout, self.stderr, self.returncode = stdout, stderr, 0
    assert_current(Result('{"type": "x", "meta": {"warnings": []}}'))
    with pytest.raises(AssertionError):
        assert_current(Result('plain\n', 'note: an ast:// request is deprecated and works until 1.0; use reveal ast .\n'))
    with pytest.raises(AssertionError):
        assert_current(Result(json.dumps({'type': 'x', 'meta': {'warnings': [{'code': 'retired_spelling'}]}})))


@pytest.mark.until_cut
@pytest.mark.parametrize('field', ['type', 'code', 'message', 'field', 'old', 'replacement', 'stage'])
@pytest.mark.parametrize('mutation', ['missing', 'changed'])
def test_a_retirement_note_must_match_the_complete_central_record(field, mutation):
    warning = retirement_record('architecture', 'cli')
    if mutation == 'missing':
        del warning[field]
    else:
        warning[field] = 'corrupted'
    answer = {'meta': {'warnings': [warning]}}
    with pytest.raises(AssertionError):
        without_retirement_note('architecture', answer, 'cli')


@pytest.mark.until_cut
@pytest.mark.parametrize('copies', [0, 2])
def test_a_retirement_note_must_appear_exactly_once(copies):
    answer = {'meta': {'warnings': [retirement_record('architecture', 'cli')] * copies}}
    with pytest.raises(AssertionError):
        without_retirement_note('architecture', answer, 'cli')


@pytest.mark.until_cut
@pytest.mark.parametrize('change', ['count', 'diagnostic'])
def test_removing_the_note_still_rejects_analysis_and_diagnostic_loss(change):
    left = {'type': 'overview', 'total': 2, 'meta': {'warnings': [
        retirement_record('architecture', 'cli'), {'type': 'informational', 'message': 'keep me'}]}}
    right = copy.deepcopy(left)
    right['meta']['warnings'][0] = retirement_record('architecture', 'query')
    assert_equal_answers('architecture', without_retirement_note('architecture', left, 'cli'),
                         without_retirement_note('architecture', right, 'query'))
    if change == 'count':
        right['total'] = 1
    else:
        right['meta']['warnings'].pop()
    with pytest.raises(AssertionError):
        assert_equal_answers('architecture', without_retirement_note('architecture', left, 'cli'),
                             without_retirement_note('architecture', right, 'query'))
