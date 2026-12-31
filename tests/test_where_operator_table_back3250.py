"""One operator table for ``--where``: an operator means the same on every noun that takes field filters (BACK-3250).

The nouns come from the registry: each one that declares a filter-expression control has rows here, or a line in
``CLOSED`` saying why its terms are not field comparisons, so a new noun fails ``test_every_where_noun_is_covered``
until it is added. The rows are the same everywhere, spelled for each noun; an answer is the names of the rows it lists.

What is asserted: a term is the text that was typed, read by the kind of the field's value. ``author=yes`` finds the
author ``yes`` (it was turned into a bool first, and found the text ``true`` instead), and integers compare exactly
(json compared them as floats, so an id above 2**53 answered another record; BACK-3507). On a list, ``!=`` and ``!~``
answer the rows ``=`` and ``~=`` leave out: a row that holds the value beside another one was kept (BACK-3251). A row
without the field differs from every value, on every noun: only ``F!=null`` leaves it out. ``*`` is the one wildcard and the
pattern is the whole value: ``an*`` found Hanna on four nouns and not on ast (BACK-3253). A date, quoted or not, compares by
git's rule, a range may be open at either end, and a bound no value can be compared with is refused (BACK-3252, BACK-3354).
A field the noun does not have is named under every operator: a noun that declares its fields refuses it, and one whose
fields come from the data warns when nothing it scanned has the field (BACK-3254). ``!F`` answers the rows whose field is
missing, null, ``""``, ``[]`` or ``{}``, and a bare ``F`` the others (ruling M3). A range between numbers lists no text that is
no number, as ``>=`` and ``<=`` do not, and a text equals itself though it holds ``..`` (BACK-3252).
"""
import json
import time
from datetime import datetime
from pathlib import PureWindowsPath
from typing import get_type_hints

import pytest

from conftest import _run_reveal_direct as run
from reveal.adapters.git import params as git_params
from reveal.adapters.registry import BUILTIN_SCHEMES, get_adapter_class
from reveal.reveal_types import ASTElement
from reveal.utils import query_eval
from reveal.utils.filter_values import DATE
from reveal.utils.query_parser import parse_where_filters

NAMES = ('alice', 'Royal', 'yes', 'no', 'true')
ALICE_N = 1  # the number the word "yes" was compared as
BIG = 2 ** 53  # the first integer a float shares with its neighbour
CODES = {'alice': '00123', 'Royal': '123', 'yes': '1.10', 'no': '50.0', 'true': '1e2'}  # text, not numbers
DATES = {'alice': '2026-03-01', 'Royal': '2025-03-01', 'yes': '2026-12-01', 'no': '2026-01-01', 'true': '2026-02-28'}
PATHS = {'alice': '../x', 'Royal': 'wait...', 'yes': '-1', 'no': '', 'true': 'a..b'}
OPT = {'no': 'x', 'true': 'y'}  # the other rows have no such field
NEST = {name: {} if name == 'yes' else {'a': 1} for name in NAMES}
DECORATORS = {'alice': '@cache\n', 'Royal': '@app.route("/x")\n'}
TAGS = {'alice': ['python', 'code'], 'Royal': ['go'], 'yes': [], 'no': ['Python'], 'true': ['rust', None]}

NOONS = {name: int(datetime.fromisoformat(f'{day}T12:00').timestamp())  # a commit's time: noon on this machine's clock
         for name, day in DATES.items()}

# A noun whose where has a grammar of its own: any other field or operator is refused. (request, why)
CLOSED = {
    'claude': (['claude', '--where', 'session=x'], 'session~=TEXT and tool==NAME only'),
    'codex': (['codex', '--where', 'session=x'], 'session~=TEXT only'),
    'help': (['help', 'adapters', '--where', 'internal=maybe'], 'internal=true or internal=false only'),
    'patches': (['patches', '.', '--where', 'patches=5'], 'patches>=N and categories>=N only'),
}


def _rows():
    return [{'name': name, 'n': ALICE_N + index, 'flag': name == 'alice', 'big': BIG + index, 'tags': TAGS[name],
             'note': None if name == 'alice' else name, 'code': CODES[name], 'memo': f'{name}\nend',
             'when': DATES[name], 'nest': NEST[name], 'path': PATHS[name], **({'opt': OPT[name]} if name in OPT else {})}
            for index, name in enumerate(NAMES)]


def _json(root):
    (root / 'rows.json').write_text(json.dumps(_rows()), encoding='utf-8')
    return ['json', (root / 'rows.json').as_posix()], lambda doc: [row['name'] for row in doc['value']]


def _markdown(root):
    for row in _rows():
        fields = '\n'.join(f'{key}: {json.dumps(value)}' for key, value in row.items()) + f"\nday: {row['when']}"
        (root / f"{row['name']}.md").write_text(f'---\n{fields}\n---\n# T\n', encoding='utf-8')
    return ['markdown', root.as_posix()], lambda doc: [_stem(row['path']) for row in doc['results']]


def _ast(root):
    body = ''.join(f"{DECORATORS.get(name, '')}def {name}({'x: int' if name == 'alice' else ''}){' -> List[int]' if name == 'alice' else ''}:\n"
                   "    return 1\n\n" for name in NAMES if name not in OPT)
    body += ''.join(f'class {owner}:\n    def {name}(self):\n        return 1\n\n' for name, owner in OPT.items())
    (root / 'mod.py').write_text(body, encoding='utf-8')
    return ['ast', (root / 'mod.py').as_posix()], lambda doc: [row['name'] for row in doc['results']
                                                               if row['name'] in NAMES]  # not the two classes


def _git(root):
    pygit2 = pytest.importorskip('pygit2')
    repo, parents = pygit2.init_repository(str(root)), []
    for name in NAMES:
        (root / 'f.txt').write_text(name, encoding='utf-8')
        repo.index.add('f.txt')
        repo.index.write()
        who = pygit2.Signature(name, 'a@example.com', NOONS[name], 0)
        parents = [repo.create_commit('HEAD', who, who, name, repo.index.write_tree(), parents)]
    return ['git', root.as_posix(), '--view', 'history'], lambda doc: [row['message'] for row in doc['commits']]


def _metrics(root):
    for name in NAMES:
        (root / f'{name}.py').write_text('x = 1\n', encoding='utf-8')
    return ['metrics', root.as_posix()], lambda doc: [_stem(row['file']) for row in doc['files']]


def _stem(path):
    return PureWindowsPath(path).stem  # reads both separators


# noun -> its rows and the field that holds each kind of value (None: the noun has no such field).
NOUNS = {
    'json': dict(build=_json, date='when', yaml_date=None, path='path', text='name', number='n', flag='flag', big='big', list='tags', null='note', missing='opt', code='code',
                 memo='memo'),
    'markdown': dict(build=_markdown, date='when', yaml_date='day', path='path', text='name', number='n', flag='flag', big='big', list='tags', null='note', missing='opt', code='code',
                 memo='memo'),
    'ast': dict(build=_ast, date=None, yaml_date=None, path=None, text='name', number='lines', flag='has_annotations', big=None,  # numbers are counts
                list=None, null=None, missing='owner', code=None, memo=None),
    'git': dict(build=_git, date='date', yaml_date=None, path=None, text='author', number='timestamp', flag=None, big=None,  # epoch seconds
                list=None, null=None, missing=None, code=None, memo=None),  # every commit has every field
    'metrics': dict(build=_metrics, date=None, yaml_date=None, path=None, text='file', suffix='.py', number='lines', flag=None, big=None,  # counts
                    list=None, null=None, missing=None, code=None, memo=None),  # every file has every count
}
KINDS = ('text', 'number', 'flag', 'big', 'list', 'null', 'missing', 'code', 'memo', 'date', 'yaml_date', 'path')


def with_field(kind):
    return [noun for noun, fields in NOUNS.items() if fields[kind]]


@pytest.fixture
def answer(tmp_path):
    """``answer(noun, term, ...)``: the names of the rows *noun* lists for the terms, or its exit code when refused."""
    built = {}

    def ask(noun, *terms):
        if noun not in built:
            built[noun] = NOUNS[noun]['build'](tmp_path)
        argv, names = built[noun]
        result = run(*argv, *[word for term in terms for word in ('--where', term)], '--format', 'json')
        if result.returncode == 2:
            return 2
        assert result.returncode == 0, result.stderr
        return sorted(names(json.loads(result.stdout)))
    return ask


@pytest.fixture
def warned(tmp_path):
    """``warned(noun, term, ...)``: the messages of the ``unknown_filter_field`` warnings, or the exit code when refused."""
    built = {}

    def ask(noun, *terms, more=()):
        if noun not in built:
            built[noun] = NOUNS[noun]['build'](tmp_path)[0]
        result = run(*built[noun], *more, *[word for term in terms for word in ('--where', term)], '--format', 'json')
        return result.returncode or _unknown_fields(result)
    return ask


def _unknown_fields(result):
    warnings = json.loads(result.stdout)['meta']['warnings']
    return [warning['message'] for warning in warnings if warning['type'] == 'unknown_filter_field']


def but(*left_out):
    return sorted(set(NAMES) - set(left_out))


def test_every_where_noun_is_covered():
    declared = {scheme for scheme in BUILTIN_SCHEMES
                for spec in getattr(get_adapter_class(scheme), 'PARAM_SPECS', ()) if spec.role == 'filter-expression'}
    assert declared == set(NOUNS) | set(CLOSED)


@pytest.mark.parametrize('noun', CLOSED)
def test_a_closed_noun_refuses_a_term_outside_its_grammar(noun):
    request, _why = CLOSED[noun]
    assert run(*request).returncode == 2


# --- text stays the text that was typed (BACK-3250) ---------------------------------------------------------------

@pytest.mark.parametrize('word', ['alice', 'yes', 'no', 'true'])
@pytest.mark.parametrize('noun', NOUNS)
def test_a_text_field_is_compared_with_the_typed_text(answer, noun, word):
    term = word + NOUNS[noun].get('suffix', '')
    field = NOUNS[noun]['text']
    assert answer(noun, f'{field}={term}') == [word]
    assert answer(noun, f'{field}!={term}') == but(word)


@pytest.mark.parametrize('noun', with_field('flag'))
def test_a_bool_field_still_reads_every_spelling_of_a_bool(answer, noun):
    field = NOUNS[noun]['flag']
    for word in ('true', 'TRUE', 'yes', '1'):
        assert answer(noun, f'{field}={word}') == ['alice'], word
        assert answer(noun, f'{field}!={word}') == but('alice'), word
    for word in ('false', 'no', '0'):
        assert answer(noun, f'{field}={word}') == but('alice'), word


@pytest.mark.parametrize('noun', with_field('number'))
def test_a_number_field_is_not_equal_to_a_word(answer, noun):
    """``n=yes`` answered the row whose number is 1. A noun that knows the field is a number refuses the word."""
    assert answer(noun, f"{NOUNS[noun]['number']}=yes") in ([], 2)


def test_a_number_field_is_still_equal_to_its_number(answer):
    for noun in ('json', 'markdown'):
        assert answer(noun, 'n=1') == answer(noun, 'n=1.0') == ['alice']
        assert answer(noun, 'n!=1') == but('alice')


def test_the_ast_echo_holds_the_value_the_field_has(tmp_path):
    """``query`` in the answer: text for a text field, a number or a bool where the field holds one."""
    argv, _ = _ast(tmp_path)

    def echo(term, field):
        result = run(*argv, '--where', term, '--format', 'json')
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)['query'][field]['value']
    assert echo('has_annotations=true', 'has_annotations') is True
    assert echo('lines>1', 'lines') == 1 and echo('lines>1', 'lines') is not True
    assert echo('name=yes', 'name') == 'yes'
    assert echo('lines=1', 'lines') == 1 and echo('lines=1', 'lines') is not True


def _echoed(document):
    """Each value of a where term that the answer repeats: ``query.F.value`` and ``filters[].value``."""
    entries = [part for entry in (document.get('query') or {}).values() for part in (entry if isinstance(entry, list) else [entry])]
    return [entry['value'] for entry in entries + (document.get('filters') or [])]


@pytest.mark.parametrize('noun', NOUNS)
def test_an_echoed_term_holds_the_typed_text(tmp_path, noun):
    """markdown echoed ``answer=yes`` as true and ``n=1`` as true, which is not what it compared (BACK-3510). ast reads a
    declared count or bool as such (the test above); json, git and metrics repeat no term."""
    argv, _ = NOUNS[noun]['build'](tmp_path)
    field, open_fields = NOUNS[noun]['text'], noun in ('json', 'markdown')
    for value in ('yes', 'true', '1', '0', '2.50', '1..5', 'a*', 'null'):
        for term in (f'{field}={value}', f'{field}!={value}', *([f'n={value}'] if open_fields else [])):
            result = run(*argv, '--where', term, '--format', 'json')
            assert result.returncode == 0, result.stderr
            held = _echoed(json.loads(result.stdout))
            assert held == [value] * {'markdown': 2, 'ast': 1}.get(noun, 0), term
    if noun == 'markdown':
        result = run(*argv, '--where', 'n>1', '--where', 'n<=3', '--where', '!opt', '--format', 'json')
        assert _echoed(json.loads(result.stdout)) == ['1', '3', '', '1', '3', '']


# --- integers compare exactly (BACK-3507) -------------------------------------------------------------------------

@pytest.mark.parametrize('noun', with_field('big'))
def test_integers_of_any_size_compare_exactly(answer, noun):
    second = BIG + 1  # Royal's; as a float it is alice's
    assert answer(noun, f'big={second}') == ['Royal']
    assert answer(noun, f'big!={second}') == but('Royal')
    assert answer(noun, f'big>{BIG}') == but('alice')
    assert answer(noun, f'big<={second}') == ['Royal', 'alice']
    assert answer(noun, f'big={second}..{second}') == ['Royal']


@pytest.mark.parametrize('noun', with_field('code'))
def test_text_spelled_as_a_number_is_compared_as_text(answer, noun):
    """``zip=123`` answered ``"00123"`` too, and ``version=1.1`` answered ``"1.10"`` (ruling S4)."""
    field = NOUNS[noun]['code']
    for name, code in CODES.items():
        assert answer(noun, f'{field}={code}') == [name]
        assert answer(noun, f'{field}!={code}') == but(name)
    for other in ('1.1', '50', '100', '0123'):
        assert answer(noun, f'{field}={other}') == [], other
    assert answer(noun, f'{field}>=100') == ['Royal', 'alice', 'true']  # an order still reads a number in the text


# --- * is the only wildcard, and the pattern is the whole value (BACK-3253, ruling S6) -----------------------------

@pytest.mark.parametrize('pattern, names', [('al*', ['alice']), ('*al', ['Royal']), ('*al*', ['Royal', 'alice']),
                                            ('a*e', ['alice']), ('*', sorted(NAMES)), ('y*s*', ['yes']),
                                            ('al?ce*', []), ('[a]lice*', [])])
@pytest.mark.parametrize('noun', NOUNS)
def test_a_wildcard_is_anchored_at_both_ends(answer, noun, pattern, names):
    """``al*`` answered Royal on every noun but ast; ast alone read ``?`` and ``[a]``, and only beside a ``*``."""
    field, term = NOUNS[noun]['text'], pattern + NOUNS[noun].get('suffix', '')
    assert answer(noun, f'{field}={term}') == names
    assert answer(noun, f'{field}!={term}') == but(*names)


@pytest.mark.parametrize('noun', NOUNS)
def test_a_wildcard_keeps_the_case_rule_of_the_noun(answer, noun):
    field, suffix = NOUNS[noun]['text'], NOUNS[noun].get('suffix', '')
    assert answer(noun, f'{field}=AL*{suffix}') == ([] if noun == 'ast' else ['alice'])


@pytest.mark.parametrize('noun', with_field('memo'))
def test_a_wildcard_crosses_a_line_end(answer, noun):
    field = NOUNS[noun]['memo']
    assert answer(noun, f'{field}=alice*') == answer(noun, f'{field}=al*end') == ['alice']
    assert answer(noun, f'{field}=alice') == answer(noun, f'{field}=*alice') == []


@pytest.mark.parametrize('noun', with_field('number'))
def test_a_wildcard_reads_a_number_as_its_text(answer, noun):
    """metrics refused ``lines=1*`` ("is a number, and '1*' is not"), and ast refused ``lines!=1*``."""
    field = NOUNS[noun]['number']
    held = answer(noun, f'{field}=1*')
    assert held == (['alice'] if noun in ('json', 'markdown') else [] if noun == 'ast' else sorted(NAMES))
    assert answer(noun, f'{field}!=1*') == but(*held)


@pytest.mark.parametrize('noun', with_field('flag'))
def test_a_wildcard_reads_a_bool_as_true_or_false(answer, noun):
    assert answer(noun, f"{NOUNS[noun]['flag']}=t*") == ['alice']


def test_a_wildcard_on_a_commit_date_negates_too(answer):
    assert answer('git', 'date=2026-*') == but('Royal')
    assert answer('git', 'date!=2026-*') == ['Royal']


def test_a_bracket_in_an_ast_pattern_is_itself(tmp_path):
    (tmp_path / 'mod.py').write_text('@cache[1]\ndef f(x: Dict[str, int]) -> Dict[str, int]:\n    return x\n', encoding='utf-8')
    for term in ('return_type=Dict[*]', 'param_type=Dict[*]', 'decorator=*[1]', 'return_type=Dict*'):
        result = run('ast', (tmp_path / 'mod.py').as_posix(), '--where', term, '--format', 'json')
        assert [row['name'] for row in json.loads(result.stdout)['results']] == ['f'], term


@pytest.mark.parametrize('noun, source', [('ast', 'def {}(): pass\n'), ('json', '[{{"name": "{}"}}]')], ids=['ast', 'json'])
def test_a_wildcard_that_nearly_matches_costs_about_what_one_that_matches_does(tmp_path, noun, source):
    """Each ``*`` gave back what it had read and tried again, so ``*a*a*b`` on a name of 3,000 letters took 11 s on ast and
    40 s on json, against 0.4 s. Measured in this process's own CPU time, which other work on the machine does not add to."""
    path = tmp_path / ('mod.py' if noun == 'ast' else 'rows.json')
    path.write_text(source.format('a' * 2000), encoding='utf-8')

    def ask(term):
        started = time.process_time()
        result = run(noun, path.as_posix(), '--where', term, '--format', 'json')
        spent = time.process_time() - started
        assert result.returncode == 0, result.stderr
        return len(json.loads(result.stdout)['results' if noun == 'ast' else 'value']), spent

    ask('name=*b')  # the first request imports the noun
    found, control = ask('name=*a*a*a')
    assert found == 1
    found, spent = ask('name=*a*a*b')
    assert found == 0
    assert spent < 3 * control + 1.5, f'{spent:.1f} s, and {control:.1f} s for a pattern that matches'


# --- dates compare by period, a range may be open, a bound with no order is refused (BACK-3252, BACK-3354) ----------

DATED = [(noun, fields[kind]) for noun, fields in NOUNS.items() for kind in ('date', 'yaml_date') if fields[kind]]


@pytest.mark.parametrize('term, names', [
    ('>2026-01-01', ['alice', 'true', 'yes']), ('>=2026-01-01', ['alice', 'no', 'true', 'yes']),
    ('<2026-01-01', ['Royal']), ('<=2026-01-01', ['Royal', 'no']), ('=2026-03-01', ['alice']),
    ('=2026-01', ['no']), ('=2026', ['alice', 'no', 'true', 'yes']), ('!=2026', ['Royal']),
    ('>2026-01', ['alice', 'true', 'yes']), ('<=2026-02', ['Royal', 'no', 'true']), ('<2026-02', ['Royal', 'no']),
    ('>2025', ['alice', 'no', 'true', 'yes']), ('>2026', []),
    ('=2026-01..2026-02', ['no', 'true']), ('=2026-03-01..', ['alice', 'yes']), ('=..2025', ['Royal']),
    ('=2026-*', ['alice', 'no', 'true', 'yes']), ('~=-03-', ['Royal', 'alice']),
])
@pytest.mark.parametrize('noun, field', DATED)
def test_a_date_compares_by_period(answer, noun, field, term, names):
    assert answer(noun, field + term) == names


@pytest.fixture
def listed(tmp_path):
    """``listed(values, term)``: the *values* of a JSON field that meet the term."""
    def ask(values, term):
        (tmp_path / 'v.json').write_text(json.dumps([{'at': value} for value in values]), encoding='utf-8')
        result = run('json', (tmp_path / 'v.json').as_posix(), '--where', f'at{term}', '--format', 'json')
        assert result.returncode == 0, result.stderr
        return [row['at'] for row in json.loads(result.stdout)['value']]
    return ask


def test_a_time_compares_as_written_and_as_an_instant_when_both_sides_have_a_zone(listed):
    utc, ahead, bare, day = '2026-02-01T23:30:00.000Z', '2026-02-01T23:30:00+02:00', '2026-02-01 23:30', '2026-02-01'
    times = [utc, ahead, bare, day]
    assert listed(times, '=2026-02-01') == times                        # a period: the clock as written
    assert listed(times, '=2026-02-01T21:30:00Z') == [ahead]            # both zoned: the instant
    assert listed(times, '>=2026-02-01T22:00:00Z') == [utc, bare]       # the value has no zone: the clocks
    assert listed(times, '=2026-02-01T23:30:00') == [utc, ahead, bare]  # the bound has no zone: the clocks
    assert listed(times, '<2026-02-01T12:00') == [day]                  # a day orders as its start
    zero = '0001-01-01T00:00:00Z'
    assert listed([zero, utc], '<2026-01-01T00:00:00+02:00') == [zero]


def test_a_month_orders_as_its_start_and_is_in_no_shorter_period(listed):
    months = ['2026-01', '2026-02', '2026-03']
    assert listed(months, '>=2026-02') == listed(months, '>=2026-02-01') == ['2026-02', '2026-03']
    assert listed(months, '=2026') == months
    assert listed(months, '=2026-02') == ['2026-02']
    assert listed(months, '=2026-02-01') == []


def test_text_that_is_no_date_is_left_to_the_other_rules(listed):
    values = ['2026-02-30', '2026-02-01 and on', 'today', '20260201', 'v2026-02-01']
    assert listed(values, '>2026-01-01') == []
    assert listed(values, '=today') == ['today']
    assert listed(['\uff12026-02-01T00:00:00Z'], '<2027-01-01T00:00:00Z') == []  # a full-width 2 is a digit to a regex


@pytest.mark.parametrize('noun', NOUNS)
def test_a_text_range_may_be_open_and_keeps_the_case_rule_of_the_noun(answer, noun):
    field = NOUNS[noun]['text']
    assert answer(noun, f'{field}=a..n') == ['alice']
    assert answer(noun, f'{field}=n..') == (['no', 'true', 'yes'] if noun == 'ast' else ['Royal', 'no', 'true', 'yes'])
    assert answer(noun, f'{field}=..b') == (['Royal', 'alice'] if noun == 'ast' else ['alice'])


@pytest.mark.parametrize('noun', with_field('path'))
def test_a_parent_path_and_an_ellipsis_are_text_not_a_range(answer, noun):
    assert answer(noun, 'path=../x') == ['alice']
    assert answer(noun, 'path=wait...') == ['Royal']
    assert answer(noun, 'path=a..b') == ['true']  # a range, which the text a..b lies in


@pytest.mark.parametrize('noun', with_field('flag'))
def test_a_bool_has_no_order(answer, noun):
    field = NOUNS[noun]['flag']
    assert answer(noun, f'{field}>0') == answer(noun, f'{field}<=1') == []
    assert answer(noun, f'{field}=0..1') == (2 if noun == 'ast' else [])  # ast knows the field is a bool, which no range holds


@pytest.mark.parametrize('bound', ['m', '25&status=active', '2026-13', ''])
@pytest.mark.parametrize('operator', ['>', '<', '>=', '<='])
@pytest.mark.parametrize('noun', NOUNS)
def test_a_bound_that_is_no_number_and_no_date_is_refused(answer, noun, operator, bound):
    """ast and metrics refused it; json, markdown and git answered nothing, or the wrong rows, exit 0 (ruling S2)."""
    assert answer(noun, NOUNS[noun]['text'] + operator + bound) == 2
    assert answer(noun, NOUNS[noun]['text'] + operator + '5') == []


@pytest.mark.parametrize('term', ['date>abc', 'date>1', 'date=2026-13', 'date=2026-02..abc', 'date!=abc', 'timestamp>abc',
                                  'timestamp=abc', 'timestamp>2026-01-01'])
def test_a_commit_field_refuses_a_value_of_another_kind(answer, term):
    """As a number field of ast and metrics does (W1 finding 8)."""
    assert answer('git', term) == 2


@pytest.mark.parametrize('bound', ['nan', 'NaN', '-nan'])
@pytest.mark.parametrize('noun', NOUNS)
def test_nan_is_no_number(answer, noun, bound):
    """No number is above, below or equal to nan, so ``complexity>nan`` answered nothing and ``complexity!=nan`` everything,
    exit 0, where ``complexity>abc`` exits 2: Python's float() reads the word (BACK-3252). A name may be Nan."""
    fields = NOUNS[noun]
    for field in (fields['number'], fields['text']):
        for operator in ('>', '<', '>=', '<='):
            assert answer(noun, field + operator + bound) == 2, field + operator
            assert answer(noun, field + operator + '0') != 2, field + operator
    typed = noun not in ('json', 'markdown')  # there only the data tells what a field holds, and it may be this text
    for term in ('={}', '!={}', '={}..5', '=5..{}'):
        assert (answer(noun, fields['number'] + term.format(bound)) == 2) == typed, term
        assert answer(noun, fields['number'] + term.format('5')) != 2, term
    assert answer(noun, f"{fields['text']}={bound}") == []


def test_the_text_nan_is_text_in_the_data(listed):
    assert listed(['nan', 'Nan', 5, None], '=nan') == ['nan', 'Nan']
    assert listed(['nan', 'zed', 'abc', 5], '=nan..') == ['nan', 'zed']  # an end that is text: text order


def test_two_conditions_in_one_term_name_the_repeated_flag(tmp_path):
    argv, _ = _json(tmp_path)
    result = run(*argv, '--where', 'n>=2&flag=true')
    assert result.returncode == 2 and "'2&flag=true'" in result.stderr and 'repeat --where' in result.stderr


# --- a range between numbers, a text that holds "..", a bound written to the minute (BACK-3252, ruled 2026-12-28) ----

@pytest.mark.parametrize('noun', NOUNS)
def test_a_range_between_numbers_lists_no_text_that_is_no_number(answer, noun):
    """``priority=5..`` listed the text ``high`` too, which ``priority>=5`` does not."""
    field = NOUNS[noun]['text']
    for bounds, ordered in (('5..', '>=5'), ('..5', '<=5'), ('-1..', '>=-1'), ('..1e9', '<=1e9')):
        assert answer(noun, f'{field}={bounds}') == answer(noun, field + ordered) == [], bounds
        assert answer(noun, f'{field}!={bounds}') == sorted(NAMES), bounds
    assert answer(noun, f'{field}=5..m') == answer(noun, f'{field}=..m')  # an end that is text: text order


def test_a_range_between_numbers_still_reads_a_number_in_a_text(listed):
    values = ['1.10.2', '1.5', 'high', 7, None, '2.0']
    assert listed(values, '=1.0..2.0') == ['1.5', '2.0']
    assert listed(values, '=5..') == listed(values, '>=5') == [7]
    assert listed(values, '=..5') == listed(values, '<=5') == ['1.5', '2.0']
    assert listed(values, '=..') == ['1.10.2', '1.5', 'high', 7, '2.0']  # neither end given: no limit
    assert listed(values, '=1.0..z') == ['1.10.2', '1.5', 'high', '2.0']
    assert listed(['2026-02-01', '2027', 'v2026'], '=2025..2026') == ['2026-02-01']  # years are dates first


def _write_dotted(noun, root):
    """One row whose text, such as ``z/../a``, lies outside the range it spells, and one
    other: (request, field, text, the key of the rows, how many hold the text)."""
    if noun == 'json':
        (root / 'd.json').write_text('[{"at": "z/../a"}, {"at": "q"}, {"at": ["q", "z/../a"]}]', encoding='utf-8')
        return ['json', (root / 'd.json').as_posix()], 'at', 'z/../a', 'value', 2
    if noun == 'markdown':
        for name, text in (('a', 'z/../a'), ('b', 'q')):
            (root / f'{name}.md').write_text(f'---\nat: {text}\n---\n', encoding='utf-8')
        return ['markdown', root.as_posix()], 'at', 'z/../a', 'results', 1
    if noun == 'ast':
        (root / 'm.py').write_text('def f() -> int["z..A"]:\n    pass\n\n\ndef g() -> int:\n    pass\n', encoding='utf-8')
        return ['ast', (root / 'm.py').as_posix()], 'return_type', 'int["z..A"]', 'results', 1
    if noun == 'metrics':
        for name in ('z..a', 'q'):
            (root / f'{name}.py').write_text('x = 1\n', encoding='utf-8')
        return ['metrics', root.as_posix()], 'file', 'z..a.py', 'files', 1
    pygit2 = pytest.importorskip('pygit2')
    repo, parents = pygit2.init_repository(str(root)), []
    for message in ('z/../a', 'q'):
        who = pygit2.Signature('w', 'a@example.com', NOONS['alice'], 0)
        parents = [repo.create_commit('HEAD', who, who, message, repo.index.write_tree(), parents)]
    return ['git', root.as_posix(), '--view', 'history'], 'message', 'z/../a', 'commits', 1


@pytest.mark.parametrize('noun', NOUNS)
def test_a_text_that_holds_two_dots_equals_itself(tmp_path, noun):
    """``path=a/../b`` was only a range, so it did not find that path and said nothing; ``!=`` listed it."""
    argv, field, text, rows, held = _write_dotted(noun, tmp_path)

    def count(term):
        result = run(*argv, '--where', field + term, '--format', 'json')
        assert result.returncode == 0, result.stderr
        return len(json.loads(result.stdout)[rows])
    everything = count('~=.')
    assert count(f'={text}') == count(f'=={text}') == held
    assert count(f'!={text}') == everything - held
    assert count(f'={text.upper()}') == (0 if noun == 'ast' else held)  # the noun's case rule
    assert count(f'={text}x') == 0


@pytest.mark.parametrize('term, names', [
    ('=2026-03-01 12:00', ['alice']), ('=2026-03-01T12:00', ['alice']), ('!=2026-03-01 12:00', but('alice')),
    ('>2026-03-01 12:00', ['yes']), ('>=2026-03-01 12:00', ['alice', 'yes']), ('<2026-03-01 12:00', ['Royal', 'no', 'true']),
    ('<=2026-03-01 12:00', ['Royal', 'alice', 'no', 'true']), ('=2026-03-01 12:00..2026-03-01 12:00', ['alice']),
    ('=..2026-03-01T12:00', ['Royal', 'alice', 'no', 'true']), ('=2026-03-01 12:00:00', ['alice']),
    ('=2026-03-01 12:00:01', []), ('=2026-03-01 11:59', []), ('=2026-03-01', ['alice'])])
def test_a_bound_written_to_the_minute_starts_at_its_first_second(answer, listed, term, names):
    """The commits are made at noon. git compared the digits, so ``12:00`` was before 12:00:00 and equal to no commit."""
    assert answer('git', f'date{term}') == names
    noons = {f'{day}T12:00:00': name for name, day in DATES.items()}
    assert sorted(noons[value] for value in listed(list(noons), term)) == names  # json answers the same


# --- on a list, a negated operator is the negation (BACK-3251) -----------------------------------------------------

@pytest.mark.parametrize('noun', with_field('list'))
def test_a_list_field_equals_any_of_its_items(answer, noun):
    field = NOUNS[noun]['list']
    assert answer(noun, f'{field}=python') == ['alice', 'no']
    assert answer(noun, f'{field}~=^py') == ['alice', 'no']


@pytest.mark.parametrize('positive, negative', [('=', '!='), ('~=', '!~')])
@pytest.mark.parametrize('value', ['python', 'code', 'go', 'null', 'absent'])
@pytest.mark.parametrize('noun', with_field('list'))
def test_a_negated_operator_on_a_list_answers_the_other_rows(answer, noun, value, positive, negative):
    field = NOUNS[noun]['list']
    held = answer(noun, f'{field}{positive}{value}')
    assert answer(noun, f'{field}{negative}{value}') == but(*held)


@pytest.mark.parametrize('noun', with_field('null'))
def test_not_equal_to_null_leaves_out_a_null(answer, noun):
    field = NOUNS[noun]['null']
    assert answer(noun, f'{field}=null') == ['alice']
    assert answer(noun, f'{field}!=null') == answer(noun, f'{field}!=NULL') == but('alice')
    assert answer(noun, f'{field}!=Royal') == but('Royal')  # a null is still not equal to a text


# --- a missing value differs from every value (BACK-3251, ruling S1) -----------------------------------------------

@pytest.mark.parametrize('noun', with_field('missing'))
def test_a_row_without_the_field_answers_only_the_negated_operators(answer, noun):
    field = NOUNS[noun]['missing']
    assert answer(noun, f'{field}=x') == answer(noun, f'{field}~=^x') == ['no']
    assert answer(noun, f'{field}!=x') == but('no')
    assert answer(noun, f'{field}!~^x') == but('no')
    assert answer(noun, f'{field}!=null') == answer(noun, f'{field}~=.') == sorted(OPT)
    assert answer(noun, f'{field}=null') == but(*OPT)


def test_a_document_without_front_matter_is_a_row_without_the_field(tmp_path):
    (tmp_path / 'old.md').write_text('---\nstatus: archived\n---\n# T\n', encoding='utf-8')
    (tmp_path / 'other.md').write_text('---\ntitle: x\n---\n# T\n', encoding='utf-8')
    (tmp_path / 'bare.md').write_text('# T\n', encoding='utf-8')

    def listed(term):
        result = run('markdown', tmp_path.as_posix(), '--where', term, '--format', 'json')
        assert result.returncode == 0, result.stderr
        return sorted(_stem(row['path']) for row in json.loads(result.stdout)['results'])
    assert listed('status=archived') == listed('status~=arch') == ['old']
    assert listed('!status') == ['bare', 'other']
    assert listed('status!=archived') == listed('status!~arch') == listed('status=null') == ['bare', 'other']
    assert listed('status!=null') == ['old']


# --- a field the noun does not have is named under every operator (BACK-3254, ruling M1) ---------------------------

EVERY_TERM = ('{}=2', '{}==2', '{}!=2', '{}~=2', '{}!~2', '{}>2', '{}<2', '{}>=2', '{}<=2', '{}=1..2', '{}=2*', '{}=null',
              '{}!=null', '!{}', '{}')
OPEN = [noun for noun in NOUNS for spec in get_adapter_class(noun).PARAM_SPECS
        if spec.role == 'filter-expression' and spec.open_fields]  # its fields come from the data (COMMAND_MODEL)


def test_every_operator_is_among_the_terms():
    table = {*query_eval.ORDERED_OPS, *query_eval._COMPARISONS, *query_eval.NEGATIONS, '?', '!'} - {'=='}  # read as =
    assert {parse_where_filters([term.format('f')])[0].op for term in EVERY_TERM} == table


@pytest.mark.parametrize('template', EVERY_TERM)
@pytest.mark.parametrize('noun', NOUNS)
def test_a_field_the_noun_does_not_have_is_named(warned, noun, template):
    """``nmae!=alice`` listed every row, exit 0, and said nothing; so did ``!~``, ``!nmae`` and ``nmae=null``."""
    messages = warned(noun, template.format('nmae'))
    if noun not in OPEN:
        assert messages == 2  # its fields are declared, and this is not one
    else:
        assert len(messages) == 1 and "'nmae'" in messages[0]


@pytest.mark.parametrize('template', EVERY_TERM[:-2])
def test_a_metrics_path_no_file_has_is_named(warned, template):
    """A dotted path is declared by its first part, so only the files can tell."""
    messages = warned('metrics', template.format('elements.nmae'))
    assert len(messages) == 1 and "'elements.nmae'" in messages[0]


@pytest.mark.parametrize('template', EVERY_TERM[:-2])
@pytest.mark.parametrize('noun', NOUNS)
def test_a_field_the_noun_has_is_not_named(warned, noun, template):
    for kind in ('text', 'number', 'missing', 'null'):
        if NOUNS[noun][kind]:
            assert warned(noun, template.format(NOUNS[noun][kind])) in ([], 2), kind  # 2: a word against a number


@pytest.mark.parametrize('noun', OPEN)
def test_only_the_unknown_field_is_named_and_rows_are_still_listed(warned, answer, noun):
    message, = warned(noun, 'nmae!=x', f"{NOUNS[noun]['text']}=alice")
    assert "'nmae'" in message and f"'{NOUNS[noun]['text']}'" not in message
    assert answer(noun, 'nmae!=x') == sorted(NAMES)


def test_the_aggregate_view_names_an_unknown_filter_field(warned):
    more = ('--view', 'aggregate', '--field', 'name')
    for term in ('nmae=x', 'nmae!=x', '!nmae'):
        message, = warned('markdown', term, more=more)
        assert "'nmae'" in message
    assert warned('markdown', 'opt!=x', more=more) == []


def test_a_field_is_unknown_only_when_something_was_scanned_and_no_row_has_the_key(tmp_path):
    """An empty array and an empty folder have no rows to tell by, and a key that is null everywhere is a key."""
    (tmp_path / 'empty').mkdir()
    (tmp_path / 'empty.json').write_text('[]', encoding='utf-8')
    (tmp_path / 'null.json').write_text('[{"a": null, "b": {"c": null}}]', encoding='utf-8')
    for argv, fields in ((['json', 'empty.json'], 'a'), (['json', 'null.json'], 'a'), (['json', 'null.json'], 'b.c'),
                         (['markdown', 'empty'], 'a'), (['ast', 'empty'], 'a')):
        for template in ('{}=x', '{}!=x', '!{}'):
            result = run(argv[0], (tmp_path / argv[1]).as_posix(), '--where', template.format(fields), '--format', 'json')
            assert result.returncode == 0 and _unknown_fields(result) == [], (argv, template)


def test_an_ast_field_the_noun_names_is_no_typo_where_no_element_has_it(tmp_path):
    (tmp_path / 'mod.py').write_text('class A:\n    pass\n', encoding='utf-8')
    for term in ('complexity>5', 'nesting_depth!=1', 'return_type!=int', 'decorator=x'):
        result = run('ast', (tmp_path / 'mod.py').as_posix(), '--where', term, '--format', 'json')
        assert result.returncode == 0 and _unknown_fields(result) == [], term


def test_a_document_the_text_search_left_out_still_shows_its_fields(tmp_path):
    (tmp_path / 'a.md').write_text('---\ntitle: a\n---\nneedle\n', encoding='utf-8')
    (tmp_path / 'b.md').write_text('---\ndraft: true\n---\nother\n', encoding='utf-8')
    for more in ((), ('--view', 'aggregate', '--field', 'title')):
        for term, named in (('!draft', 0), ('!drfat', 1)):
            result = run('markdown', tmp_path.as_posix(), '--match', 'needle', '--where', term, *more, '--format', 'json')
            assert result.returncode == 0 and len(_unknown_fields(result)) == named, (more, term)


# --- a bare field is present and not empty, !F is the rest (ruling M3, W1 finding 4) --------------------------------

@pytest.mark.parametrize('noun, field', [(noun, fields[kind]) for noun, fields in NOUNS.items() for kind in KINDS
                                         if fields[kind]])
def test_a_bare_field_and_its_negation_split_the_rows(answer, noun, field):
    """ast answered no row to either, and metrics refused a count (``'' is not a number``) and answered no file to ``file``.
    json refused a request whose only terms are bare fields, as the name of a view (``Unknown query: v``, BACK-3514)."""
    held = answer(noun, field)
    assert held not in ([], 2)
    assert answer(noun, f'!{field}') == but(*held)


def test_bare_fields_alone_are_conditions_on_a_value_that_is_no_list_too(tmp_path):
    """json: two bare fields are two conditions, and on an object they are unread and say so, as ``v=1`` is (BACK-3514)."""
    (tmp_path / 'rows.json').write_text('[{"v": 1, "w": 2}, {"v": 3}, {"w": 4}]', encoding='utf-8')
    (tmp_path / 'object.json').write_text('{"v": 1}', encoding='utf-8')

    def ask(name, *terms):
        result = run('json', (tmp_path / name).as_posix(), *[word for term in terms for word in ('--where', term)], '--format', 'json')
        assert result.returncode == 0, result.stderr
        document = json.loads(result.stdout)
        return document['value'], [warning['type'] for warning in document['meta'].get('warnings', [])]
    assert ask('rows.json', 'v', 'w') == ([{'v': 1, 'w': 2}], [])
    assert ask('object.json', 'v') == ask('object.json', 'v=1') == ({'v': 1}, ['control_unread_by_data'])


@pytest.mark.parametrize('noun', with_field('list'))
def test_an_empty_list_mapping_or_text_is_not_present(answer, noun):
    for field, empty in (('tags', 'yes'), ('nest', 'yes'), ('path', 'no'), ('note', 'alice')):
        assert answer(noun, f'!{field}') == [empty], field
        assert answer(noun, field) == but(empty), field
    assert answer(noun, '!n') == answer(noun, '!flag') == []  # a number and a bool are present, false included
    assert answer(noun, '!opt') == but(*OPT)


@pytest.mark.parametrize('field, held', [
    ('decorator', ['a']), ('param_type', ['a', 'm']), ('return_type', ['a']), ('complexity', ['a', 'b', 'm']),
    ('nesting_depth', ['a', 'b', 'm']), ('owner', ['m']), ('name', ['C', 'a', 'b', 'm']), ('kind', ['C', 'a', 'b', 'm']),
    ('lines', ['C', 'a', 'b', 'm']), ('has_annotations', ['C', 'a', 'b', 'm'])])
def test_an_ast_element_has_a_field_or_does_not(tmp_path, field, held):
    (tmp_path / 'mod.py').write_text('@cache\ndef a(x: int) -> int:\n    return x\n\n\ndef b(x):\n    return x\n\n\n'
                                     'class C:\n    def m(self, y: str):\n        return y\n', encoding='utf-8')

    def listed(term):
        result = run('ast', (tmp_path / 'mod.py').as_posix(), '--where', term, '--format', 'json')
        assert result.returncode == 0, result.stderr
        return sorted(row['name'] for row in json.loads(result.stdout)['results'])
    assert listed(field) == held
    assert listed(f'!{field}') == sorted({'C', 'a', 'b', 'm'} - set(held))


@pytest.mark.parametrize('noun, field', [('ast', field) for field in ('complexity', 'nesting_depth', 'lines', 'line', 'callers')]
                         + [('metrics', field) for field in ('lines', 'complexity', 'max_complexity', 'quality', 'elements.functions',
                                                             'elements.nmae')])
def test_a_number_field_takes_null(tmp_path, noun, field):
    """``complexity=null`` exited 2 (``'null' is not a number``), where ``!complexity`` lists the elements without it
    (BACK-3514)."""
    (tmp_path / 'mod.py').write_text('class C:\n    pass\n\n\ndef f():\n    return 1\n', encoding='utf-8')

    def listed(*terms):
        result = run(noun, (tmp_path / 'mod.py').as_posix(), *[word for term in terms for word in ('--where', term)], '--format', 'json')
        assert result.returncode == 0, result.stderr
        document = json.loads(result.stdout)
        return [row.get('name', 'file') for row in document['results' if noun == 'ast' else 'files']]
    absent, present, everything = listed(f'!{field}'), listed(field), listed()
    assert listed(f'{field}=null') == listed(f'{field}==NULL') == absent
    assert listed(f'{field}!=null') == present
    assert sorted(absent + present) == sorted(everything)
    if field in ('complexity', 'nesting_depth') and noun == 'ast':
        assert (absent, present) == (['C'], ['f'])
        assert sorted(listed(f'{field}=null|0|1')) == ['C', 'f'] and listed(f'{field}!=null|0|1') == []


@pytest.mark.parametrize('term', ['=nul', '=none', '>null', '<=null', '=null..5', '=1..null', '!=1..null', '!=nul', '=null|x'])
def test_a_number_field_still_refuses_what_is_no_number_and_an_order_by_null(answer, term):
    assert answer('ast', f'complexity{term}') == 2
    if '|' not in term:
        assert answer('metrics', f'complexity{term}') == 2


BOOL_FIELDS = sorted({'has_annotations', *(name for name, held in get_type_hints(ASTElement).items() if held is bool)})  # ast alone declares any


@pytest.fixture
def flagged(tmp_path):
    """``flagged(term)``: the elements of an ast answer that meet the term, or the error text of a refused one."""
    argv, _ = _ast(tmp_path)

    def ask(term):
        result = run(*argv, '--where', term, '--format', 'json')
        if result.returncode == 2:
            return result.stderr
        assert result.returncode == 0, result.stderr
        return [row['name'] for row in json.loads(result.stdout)['results']]
    return ask


@pytest.mark.parametrize('term', ['=maybe', '==maybe', '!=maybe', '=2', '!=2', '=', '!=', '=true|maybe', '!=true|maybe', '=maybe,no',
                                  '=on', '!=nul', '=0..1', '!=0..1', '=maybe..x'])
@pytest.mark.parametrize('field', BOOL_FIELDS)
def test_a_bool_field_refuses_a_value_that_is_no_true_or_false_word(flagged, field, term):
    """``has_annotations!=maybe`` listed every element and ``=maybe`` none, exit 0 (ruled 2026-12-28, BACK-3519)."""
    refused = flagged(field + term)
    assert isinstance(refused, str) and f"'{field}'" in refused
    assert all(word in refused for word in ('true', 'yes', '1', 'false', 'no', '0')) and "'true'" not in refused  # what it takes


@pytest.mark.parametrize('term', ['=true', '=TRUE', '!=yes', '=1', '=false', '!=No', '=0', '=true|false', '!=yes,no', '=null', '!=null',
                                  '==NULL', '=null|true', '~=maybe', '!~maybe', '=may*', '!=may*', '>0', '<=1'])
@pytest.mark.parametrize('field', BOOL_FIELDS)
def test_a_bool_field_takes_its_words_null_and_every_text_operator(flagged, field, term):
    assert isinstance(flagged(field + term), list)


@pytest.mark.parametrize('field', BOOL_FIELDS)
def test_a_bool_field_equal_to_null_is_absent(flagged, field):
    assert flagged(f'{field}=null') == flagged(f'!{field}') and flagged(f'{field}!=null') == flagged(field)


@pytest.mark.parametrize('field', BOOL_FIELDS)
def test_the_answer_repeats_a_bool_as_a_bool(tmp_path, field):
    argv, _ = _ast(tmp_path)
    result = run(*argv, '--where', f'{field}=yes', '--format', 'json')
    assert json.loads(result.stdout)['query'] == {field: {'op': '==', 'value': True}} and _unknown_fields(result) == []


DECLARED_DATES = [('git', field) for field, kind in git_params._FIELD_KINDS.items() if kind == DATE]  # no other noun declares one


@pytest.mark.parametrize('noun, field', DECLARED_DATES)
def test_a_date_field_takes_null(answer, noun, field):
    """``date=null`` exited 2 (``'null' is not``) where ``timestamp=null`` and ``!date`` answer (ruled 2026-12-28, BACK-3519)."""
    assert answer(noun, f'{field}=null') == answer(noun, f'{field}==NULL') == answer(noun, f'!{field}') == []
    assert answer(noun, f'{field}!=null') == answer(noun, f'{field}!=NULL') == answer(noun, field) == sorted(NAMES)


@pytest.mark.parametrize('term', ['=nul', '!=nul', '>null', '<null', '>=null', '<=null', '=null..2026', '=2026..null', '!=null..2026',
                                  '=null..'])
@pytest.mark.parametrize('noun, field', DECLARED_DATES)
def test_a_date_field_still_refuses_what_is_no_date_and_an_order_by_null(answer, noun, field, term):
    assert answer(noun, field + term) == 2


def test_the_ast_text_shows_a_presence_term_as_it_is_typed(tmp_path):
    argv, _ = _ast(tmp_path)
    result = run(*argv, '--where', '!owner', '--where', 'name')
    assert result.returncode == 0 and 'Filter: !owner AND name\n' in result.stdout


# --- the law: a negated operator answers exactly the rows the positive one leaves out ------------------------------

LAW_VALUES = ('alice', 'yes', 'null', '2', 'true', str(NOONS['alice']), 'x', 'absent', '123', 'al*', '*', '1*', '1..3',
              'a..n', 'n..', '..n', '../x', 'wait...', '2026-01', '2026-03-01', '2026-01..2026-02', '2026-03..', '..2025')


AST_FIELDS = ('decorator', 'param_type', 'return_type', 'kind', 'nesting_depth')  # read by ast, not held under the name
AST_VALUES = ('alice|Royal', 'alice,x', 'al*|Royal', 'null|S*', '1|2', '2|3*', 'cache', '*cache*', '@cache', 'cache|route',
              'cache,app.route', 'route("/x")', 'int', 'int|str', 'in*', 'List', 'List[int]', 'List*|bool', 'function',
              'method', 'class|function', 'class,method', 'func*', 'Dict[str, int]', 'List[int]|bool', 'int | None', 'List[int, *')  # a|b and a,b are alternatives on ast alone (ruling S7)


@pytest.mark.parametrize('noun, field', [(noun, fields[kind]) for noun, fields in NOUNS.items() for kind in KINDS
                                         if fields[kind]] + [('ast', field) for field in AST_FIELDS] + [('git', 'hash')])
def test_a_negated_operator_answers_exactly_the_other_rows(answer, noun, field):
    for positive, negative in (('=', '!='), ('~=', '!~')):
        for value in LAW_VALUES + (AST_VALUES if noun == 'ast' else ()):
            held, rest = answer(noun, f'{field}{positive}{value}'), answer(noun, f'{field}{negative}{value}')
            assert rest == (2 if held == 2 else but(*held)), f'{field}{negative}{value}'


@pytest.mark.parametrize('term, names', [
    ('name=alice|Royal', ['Royal', 'alice']), ('name!=alice|Royal', ['no', 'true', 'yes']), ('name!=alice,Royal', ['no', 'true', 'yes']),
    ('name!=al*|Royal', ['no', 'true', 'yes']), ('kind=function', sorted(NAMES)), ('kind!=function', []),
    ('kind!=class|import', sorted(NAMES)), ('kind=method', ['no', 'true']), ('kind!=method', ['Royal', 'alice', 'yes']),
    ('kind!=class|method', ['Royal', 'alice', 'yes']), ('decorator!~x', ['alice', 'no', 'true', 'yes']),
    ('decorator!~cache', but('alice')), ('decorator!=cache|route', ['no', 'true', 'yes']),
    ('decorator=null', ['no', 'true', 'yes']), ('decorator!=null', ['Royal', 'alice']),
    ('param_type!=int', but('alice')), ('param_type!~in', but('alice')), ('param_type!=str', sorted(NAMES)),
    ('return_type!=List', but('alice')), ('return_type!=List*', but('alice')), ('return_type!=bool', sorted(NAMES)),
    ('return_type!~int', but('alice')), ('return_type=null', but('alice')), ('return_type=bool|List', ['alice']),
    ('param_type=int|str', ['alice']), ('lines!=2|3', [])])
def test_ast_reads_the_same_values_under_a_negated_operator(answer, term, names):
    """``!=`` kept every element where ``=`` read alternatives, and answered none on a type field (BACK-3225)."""
    assert answer('ast', term) == names


# --- a type is found as it is written, its commas and bars included (BACK-3515) ------------------------------------

RETURNS = {'pair': 'Dict[str, int]', 'nested': 'Callable[[int, str], Dict[str, int]]', 'inner': 'Tuple[int | str, bytes]',
           'maybe': 'str | None', 'tight': 'int|bytes', 'both': 'Dict[str, int] | None', 'text': 'str', 'number': 'int',
           'flag': 'bool', 'none': 'None'}


@pytest.fixture
def typed(tmp_path):
    """``typed(term)``: the functions of a file, one for each type of ``RETURNS``, that meet the term."""
    (tmp_path / 'mod.py').write_text(''.join(f'def {name}() -> {returned}:\n    pass\n\n\n' for name, returned in RETURNS.items()),
                                     encoding='utf-8')

    def ask(term):
        result = run('ast', (tmp_path / 'mod.py').as_posix(), '--where', term, '--format', 'json')
        assert result.returncode == 0, result.stderr
        return {row['name'] for row in json.loads(result.stdout)['results']}
    return ask


@pytest.mark.parametrize('name', RETURNS)
def test_a_return_type_is_found_as_it_is_written(typed, name):
    """``Dict[str, int]`` was read as ``Dict[str`` or ``int]``: ``=`` listed nothing, and ``!=`` every element."""
    held = typed(f'return_type={RETURNS[name]}')
    assert name in held
    assert typed(f'return_type=={RETURNS[name]}') == held and typed(f'return_type!={RETURNS[name]}') == set(RETURNS) - held
    assert held == ({'tight', 'number'} if name == 'tight' else {name})  # only int|bytes, no spaces, is two alternatives too


@pytest.mark.parametrize('value, held', [
    ('str|bool', {'text', 'flag'}), ('str,bool', {'text', 'flag'}), ('Dict[str, int]|bool', {'pair', 'flag'}),
    ('Dict[str, int], bool', {'pair', 'flag'}), ('Tuple[int | str, bytes],None', {'inner', 'none'}),
    ('Dict[str, *]', {'pair'}), ('Tuple[*|*]', {'inner'}), ('Dict', {'pair', 'both'}),
    ('str| None', {'text', 'none'}), ('str |None', {'text', 'none'}),  # a space on one side only
    ('str | None|int', {'maybe', 'number'}), ('int|str | None', {'maybe', 'number'}), ('str | None, int', {'maybe', 'number'}),
    ('Dict[str, int]|Dict[str, int] | None', {'pair', 'both'})])
def test_a_separator_outside_the_brackets_still_gives_alternatives(typed, value, held):
    assert typed(f'return_type={value}') == held
    assert typed(f'return_type!={value}') == set(RETURNS) - held


@pytest.mark.parametrize('value, held', [
    ('str | None', {'maybe'}), ('Dict[str, int] | None', {'both'}), ('str | *', {'maybe'}), ('* | None', {'maybe', 'both'}),
    ('None | str', set()), ('bool | str', set())])  # as it is written, and in that order
def test_a_bar_with_a_space_on_each_side_is_part_of_the_type(typed, value, held):
    """``return_type=str | None`` listed every ``-> str`` and ``-> None`` too (ruled 2026-12-28, BACK-3519)."""
    assert typed(f'return_type={value}') == held
    assert typed(f'return_type!={value}') == set(RETURNS) - held


@pytest.mark.parametrize('field, spaced, tight', [
    ('return_type', [], ['alice']), ('param_type', [], ['alice']),  # alice(x: int) -> List[int]
    ('name', ['Royal', 'alice'], ['Royal', 'alice']), ('kind', sorted(NAMES), sorted(NAMES)), ('decorator', ['Royal', 'alice'], ['Royal', 'alice']),
    ('owner', sorted(OPT), sorted(OPT)), ('lines', sorted(NAMES), sorted(NAMES))])
def test_only_a_type_field_keeps_a_spaced_bar(answer, field, spaced, tight):
    one, other = {'return_type': ('List', 'bool'), 'param_type': ('int', 'str'), 'name': ('alice', 'Royal'), 'kind': ('function', 'class'),
                  'decorator': ('cache', 'route'), 'owner': ('x', 'y'), 'lines': ('2', '3')}[field]
    assert answer('ast', f'{field}={one} | {other}') == spaced and answer('ast', f'{field}!={one} | {other}') == but(*spaced)
    assert answer('ast', f'{field}={one}|{other}') == tight and answer('ast', f'{field}!={one}|{other}') == but(*tight)


def test_the_answer_repeats_a_union_as_one_type(tmp_path):
    argv, _ = _ast(tmp_path)
    for field in ('return_type', 'param_type'):
        for value, held in (('str | None', {'op': '==', 'value': 'str | None'}), ('str | *', {'op': 'glob', 'value': 'str | *'}),
                            ('str | None|int', {'op': 'in', 'value': ['str | None', 'int']}), ('int|str', {'op': 'in', 'value': ['int', 'str']})):
            result = run(*argv, '--where', f'{field}={value}', '--format', 'json')
            assert json.loads(result.stdout)['query'] == {field: held}
    assert f'Filter: {field}==str | None\n' in run(*argv, '--where', f'{field}=str | None').stdout


def test_a_parameter_type_and_a_decorator_are_found_as_they_are_written(tmp_path):
    (tmp_path / 'mod.py').write_text('@route("/x", methods=("GET", "PUT"))\n@flags(1 | 2)\ndef f(x: Dict[str, int]):\n    pass\n\n\n'
                                     'def g(x: int):\n    pass\n', encoding='utf-8')
    (tmp_path / 'lib.swift').write_text('func r() -> Dictionary<String, Int> { }\nfunc s() -> String { }\n', encoding='utf-8')

    def listed(file, term):
        result = run('ast', (tmp_path / file).as_posix(), '--where', term, '--format', 'json')
        assert result.returncode == 0, result.stderr
        document = json.loads(result.stdout)
        return [row['name'] for row in document['results']], next(iter(document['query'].values()))
    for field, value in (('param_type', 'Dict[str, int]'), ('decorator', 'route("/x", methods=("GET", "PUT"))'), ('decorator', 'flags(1 | 2)')):
        assert listed('mod.py', f'{field}={value}') == (['f'], {'op': '==', 'value': value})  # one value, echoed as typed
        assert listed('mod.py', f'{field}!={value}')[0] == ['g']
    assert listed('lib.swift', 'return_type=Dictionary<String, Int>')[0] == ['r']
    assert listed('lib.swift', 'return_type=Dictionary<String, Int>|String')[0] == ['r', 's']


@pytest.mark.parametrize('value, alternatives', [
    ('alice|Royal', ['alice', 'Royal']), ('str | None', ['str', 'None']), ('operator<|operator>', ['operator<', 'operator>']),
    ('operator<<|operator>>', ['operator<<', 'operator>>']), ('a[|b', ['a[', 'b']), ('a)|b', ['a)', 'b']),
    ('f() -> int|g', ['f() -> int', 'g'])])
def test_the_echo_holds_the_alternatives(tmp_path, value, alternatives):
    argv, _ = _ast(tmp_path)
    result = run(*argv, '--where', f'name={value}', '--format', 'json')
    assert json.loads(result.stdout)['query'] == {'name': {'op': 'in', 'value': alternatives}}


# --- a kind that no element has is named under every operator (BACK-3516) -------------------------------------------

@pytest.fixture
def named_kinds(tmp_path):
    """``named_kinds(*argv)``: the ``unknown_type_value`` messages of ast's answer over three functions and two classes."""
    argv, _ = _ast(tmp_path)

    def ask(*more):
        result = run(*argv, *more, '--format', 'json')
        assert result.returncode == 0, result.stderr
        warnings = json.loads(result.stdout)['meta']['warnings']
        return [warning['message'] for warning in warnings if warning['type'] == 'unknown_type_value']
    return ask


@pytest.mark.parametrize('term', ['=functoin', '==functoin', '!=functoin', '~=functoin', '!~functoin', '=functoin*', '!=functoin*',
                                  '=function|functoin', '!=function|functoin', '=functoin,class', '=functoin..functoio',
                                  '!=functoin..functoio'])
def test_a_kind_no_element_has_is_named_under_every_operator(named_kinds, term):
    """``kind!=functoin`` listed every element and said nothing; the warning was asked on an empty answer only."""
    message, = named_kinds('--where', f'kind{term}')
    assert "'functoin" in message and "'function'" not in message and "'class'" not in message
    assert 'classes, functions, methods' in message  # the kinds that are there


def test_a_misspelled_kind_is_named_beside_any_other_condition(named_kinds):
    for more in (('--kind', 'functoin'), ('--kind', 'function|functoin'), ('--where', 'kind!=class', '--where', 'kind!=functoin'),
                 ('--where', 'kind!=functoin', '--where', 'name=alice'), ('--where', 'kind!=functoin', '--where', 'name=zzz')):
        message, = named_kinds(*more)
        assert "'functoin'" in message, more


@pytest.mark.parametrize('term', ['=function', '!=function', '!=class|method', '~=^func', '!~^func', '=func*', '!=func*', '!=null',
                                  '=null', '!=FUNCTION', '=a..g', 'kind', '!kind',
                                  '!=struct', '!=import', '!=trait|class', '!~^struct', '!=interf*'])  # ast's own, not in this file
def test_a_kind_ast_has_is_not_named(named_kinds, term):
    assert named_kinds('--where', term if 'kind' in term else f'kind{term}') == []


def test_an_empty_scan_names_no_kind(tmp_path):
    (tmp_path / 'empty').mkdir()
    result = run('ast', (tmp_path / 'empty').as_posix(), '--where', 'kind!=functoin', '--format', 'json')
    assert result.returncode == 0
    assert 'unknown_type_value' not in [warning['type'] for warning in json.loads(result.stdout)['meta']['warnings']]


@pytest.mark.parametrize('noun', [noun for noun in NOUNS if noun != 'ast'])
def test_alternatives_are_read_on_ast_alone(answer, noun):
    field, suffix = NOUNS[noun]['text'], NOUNS[noun].get('suffix', '')
    assert answer(noun, f'{field}=alice{suffix}|Royal{suffix}') == []
    assert answer(noun, f'{field}!=alice{suffix},Royal{suffix}') == sorted(NAMES)


# --- git hash= is a prefix of the full id (BACK-3255, ruling S5) ----------------------------------------------------

def _commit_ids(root):
    """The full id of each commit, by its message."""
    import pygit2
    repo = pygit2.Repository(str(root))
    return {commit.message: str(commit.id) for commit in repo.walk(repo.head.target)}


def test_a_hash_is_a_prefix_of_the_full_id_of_any_length_from_four(answer, tmp_path):
    """Only exactly 7 characters matched: not the 9 that ``git log --oneline`` prints here, nor the full id."""
    answer('git', 'author=alice')  # builds the repository
    ids = _commit_ids(tmp_path)
    for length in (4, 6, 7, 8, 9, 39, 40):
        prefix = ids['alice'][:length]
        held = sorted(name for name, full in ids.items() if full.startswith(prefix))
        assert 'alice' in held and answer('git', f'hash={prefix}') == held, length
        assert answer('git', f'hash={prefix.upper()}') == held, length
        assert answer('git', f'hash!={prefix}') == but(*held), length
    assert answer('git', f"hash={ids['alice'][1:9]}") == []


@pytest.mark.parametrize('value', ['zzzz', '245fa2g', 'HEAD', 'main~1', '0x1234', '12 34', 'abcd|1234', '0' * 41, '0' * 64])
def test_a_hash_no_commit_can_have_is_refused(answer, value):
    """``hash=zzzz`` answered that no commit matches, exit 0, and ``hash!=zzzz`` every commit, where ``hash=abc`` exits 2."""
    for operator in ('=', '==', '!='):
        assert answer('git', f'hash{operator}{value}') == 2, operator
        assert answer('git', f"hash{operator}{'0' * 40}") == ([] if operator != '!=' else sorted(NAMES))
        assert answer('git', f'hash{operator}null') == ([] if operator != '!=' else sorted(NAMES))  # a value of every field


def test_a_search_of_the_hash_takes_any_text(answer):
    """``~=`` and a wildcard read the id as text, and text that is in no id is in no commit."""
    for text in ('zzzz', '0' * 41, 'z'):
        assert answer('git', f'hash~={text}') == answer('git', f'hash={text}*') == [], text
        assert answer('git', f'hash!~{text}') == answer('git', f'hash!={text}*') == sorted(NAMES), text


@pytest.mark.parametrize('value', ['abc', 'a', ''])
@pytest.mark.parametrize('operator', ['=', '==', '!='])
def test_a_hash_shorter_than_four_is_refused(answer, operator, value):
    assert answer('git', f'hash{operator}{value}') == 2


def test_a_refused_hash_says_what_to_type(tmp_path):
    argv, _ = _git(tmp_path)
    for value, wrong in (('abc', "'abc' is shorter"), ('245fa2g', "'245fa2g' is not hexadecimal"), ('a' * 41, 'is longer')):
        result = run(*argv, '--where', f'hash={value}')
        assert result.returncode == 2 and 'the first 4 or more characters of one, and ' in result.stderr and wrong in result.stderr


def test_a_wildcard_reads_the_full_hash(answer, tmp_path):
    answer('git', 'author=alice')
    full = _commit_ids(tmp_path)['alice']
    assert answer('git', f'hash={full[:7]}*') == answer('git', f'hash=*{full[7:]}') == ['alice']


@pytest.mark.parametrize('part', [slice(0, 3), slice(0, 7), slice(0, 9), slice(0, 40), slice(7, 40), slice(20, 30)])
def test_a_regex_searches_the_full_hash(answer, tmp_path, part):
    """``hash~=^`` with 9 characters found nothing: only the 7 the answer shows were searched (BACK-3514)."""
    answer('git', 'author=alice')
    ids = _commit_ids(tmp_path)
    text = ids['alice'][part]
    for pattern, held in ((text, [name for name, full in ids.items() if text in full]),
                          (f'^{text}', [name for name, full in ids.items() if full.startswith(text)]),
                          (f'{text}$', [name for name, full in ids.items() if full.endswith(text)])):
        assert answer('git', f'hash~={pattern}') == sorted(held), pattern
        assert answer('git', f'hash!~{pattern}') == but(*held), pattern


# --- the same answer through the Python API and MCP ---------------------------------------------------------------

@pytest.fixture
def through(tmp_path):
    argv, names = _json(tmp_path)

    def api(term):
        from reveal import api as reveal_api
        return names(reveal_api.query(f'json://{argv[1]}', where=[term]))

    def mcp(term):
        from reveal.mcp_server import reveal_run
        return names(json.loads(reveal_run([*argv, '--where', term, '--format', 'json'])))
    return {'api': api, 'mcp': mcp}


@pytest.mark.parametrize('transport', ['api', 'mcp'])
@pytest.mark.parametrize('term, expected', [('name=alice', ['alice']), ('name=yes', ['yes']),
                                            (f'big={BIG + 1}', ['Royal']), ('opt!=null', ['no', 'true']), ('code=123', ['Royal']),
                                            ('name=al*', ['alice']), ('when>=2026-03', ['alice', 'yes']),
                                            ('name=t..', ['yes', 'true'])])
def test_api_and_mcp_answer_as_the_cli_does(through, transport, term, expected):
    if transport == 'mcp':
        pytest.importorskip('mcp')
    assert through[transport](term) == expected


def test_api_and_mcp_refuse_a_bound_as_the_cli_does(through):
    with pytest.raises(ValueError, match="'m'"):
        through['api']('name>m')
    pytest.importorskip('mcp')
    with pytest.raises(ValueError):  # the answer is the error text, not a document
        through['mcp']('name>m')
