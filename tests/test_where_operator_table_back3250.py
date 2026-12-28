"""One operator table for ``--where``: an operator means the same on every noun that takes field filters (BACK-3250).

The nouns come from the registry: each one that declares a filter-expression control has rows here, or a line in
``CLOSED`` saying why its terms are not field comparisons, so a new noun fails ``test_every_where_noun_is_covered``
until it is added. The rows are the same everywhere, spelled for each noun; an answer is the names of the rows it lists.

What is asserted: a term is the text that was typed, read by the kind of the field's value. ``author=yes`` finds the
author ``yes`` (it was turned into a bool first, and found the text ``true`` instead), and integers compare exactly
(json compared them as floats, so an id above 2**53 answered another record; BACK-3507). On a list, ``!=`` and ``!~``
answer the rows ``=`` and ``~=`` leave out: a row that holds the value beside another one was kept (BACK-3251).
"""
import json
from pathlib import PureWindowsPath

import pytest

from conftest import _run_reveal_direct as run
from reveal.adapters.registry import BUILTIN_SCHEMES, get_adapter_class

NAMES = ('alice', 'Royal', 'yes', 'no', 'true')
ALICE_N = 1  # the number the word "yes" was compared as
BIG = 2 ** 53  # the first integer a float shares with its neighbour
TAGS = {'alice': ['python', 'code'], 'Royal': ['go'], 'yes': [], 'no': ['Python'], 'true': ['rust', None]}

# A noun whose where has a grammar of its own: any other field or operator is refused. (request, why)
CLOSED = {
    'claude': (['claude', '--where', 'session=x'], 'session~=TEXT and tool==NAME only'),
    'codex': (['codex', '--where', 'session=x'], 'session~=TEXT only'),
    'help': (['help', 'adapters', '--where', 'internal=maybe'], 'internal=true or internal=false only'),
    'patches': (['patches', '.', '--where', 'patches=5'], 'patches>=N and categories>=N only'),
}


def _rows():
    return [{'name': name, 'n': ALICE_N + index, 'flag': name == 'alice', 'big': BIG + index, 'tags': TAGS[name],
             'note': None if name == 'alice' else name}
            for index, name in enumerate(NAMES)]


def _json(root):
    (root / 'rows.json').write_text(json.dumps(_rows()), encoding='utf-8')
    return ['json', (root / 'rows.json').as_posix()], lambda doc: [row['name'] for row in doc['value']]


def _markdown(root):
    for row in _rows():
        fields = '\n'.join(f'{key}: {json.dumps(value)}' for key, value in row.items())
        (root / f"{row['name']}.md").write_text(f'---\n{fields}\n---\n# T\n', encoding='utf-8')
    return ['markdown', root.as_posix()], lambda doc: [_stem(row['path']) for row in doc['results']]


def _ast(root):
    body = '\n\n'.join(f"def {name}({'x: int' if name == 'alice' else ''}):\n    return 1" for name in NAMES)
    (root / 'mod.py').write_text(body + '\n', encoding='utf-8')
    return ['ast', (root / 'mod.py').as_posix()], lambda doc: [row['name'] for row in doc['results']]


def _git(root):
    pygit2 = pytest.importorskip('pygit2')
    repo, parents = pygit2.init_repository(str(root)), []
    for index, name in enumerate(NAMES):
        (root / 'f.txt').write_text(name, encoding='utf-8')
        repo.index.add('f.txt')
        repo.index.write()
        who = pygit2.Signature(name, 'a@example.com', 1700000000 + index, 0)
        parents = [repo.create_commit('HEAD', who, who, name, repo.index.write_tree(), parents)]
    return ['git', root.as_posix(), '--view', 'history'], lambda doc: [row['message'] for row in doc['history']]


def _metrics(root):
    for name in NAMES:
        (root / f'{name}.py').write_text('x = 1\n', encoding='utf-8')
    return ['metrics', root.as_posix()], lambda doc: [_stem(row['file']) for row in doc['files']]


def _stem(path):
    return PureWindowsPath(path).stem  # reads both separators


# noun -> its rows and the field that holds each kind of value (None: the noun has no such field).
NOUNS = {
    'json': dict(build=_json, text='name', number='n', flag='flag', big='big', list='tags', null='note'),
    'markdown': dict(build=_markdown, text='name', number='n', flag='flag', big='big', list='tags', null='note'),
    'ast': dict(build=_ast, text='name', number='lines', flag='has_annotations', big=None,  # numbers are counts
                list=None, null=None),  # decorator has a comparer of its own (BACK-3225); no element field is null
    'git': dict(build=_git, text='author', number='timestamp', flag=None, big=None,  # epoch seconds
                list=None, null=None),
    'metrics': dict(build=_metrics, text='file', suffix='.py', number='lines', flag=None, big=None,  # counts
                    list=None, null=None),
}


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


# --- integers compare exactly (BACK-3507) -------------------------------------------------------------------------

@pytest.mark.parametrize('noun', with_field('big'))
def test_integers_of_any_size_compare_exactly(answer, noun):
    second = BIG + 1  # Royal's; as a float it is alice's
    assert answer(noun, f'big={second}') == ['Royal']
    assert answer(noun, f'big!={second}') == but('Royal')
    assert answer(noun, f'big>{BIG}') == but('alice')
    assert answer(noun, f'big<={second}') == ['Royal', 'alice']
    assert answer(noun, f'big={second}..{second}') == ['Royal']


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
                                            (f'big={BIG + 1}', ['Royal'])])
def test_api_and_mcp_answer_as_the_cli_does(through, transport, term, expected):
    if transport == 'mcp':
        pytest.importorskip('mcp')
    assert through[transport](term) == expected
