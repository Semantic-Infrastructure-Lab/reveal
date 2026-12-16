"""Git --where values are literal text: delimiters and percent signs reach the comparison as typed.

BACK-2317 made percent-escapes the way to write ``&``, ``=`` and spaces in a git URI query. Query strings
are retired, and since BACK-2945 a ``--where`` value is one predicate whose value is the text after its
operator: ``message=a&b=c`` compares ``a&b=c``, and ``%20`` is three characters.
"""
import json

import pytest

from conftest import _run_reveal_direct as run
from reveal import api

pygit2 = pytest.importorskip('pygit2')
MESSAGES = ['hello world', 'a&b=c', 'a+b', 'a b', 'literal %20', '100%', '✓ value', 'regex [x].', ' padded ']


@pytest.fixture
def repo_root(tmp_path):
    repo = pygit2.init_repository(str(tmp_path))
    parents = []
    for index, message in enumerate(MESSAGES):
        (tmp_path / 'sample.py').write_text(f'value = {index}\n', encoding='utf-8')
        repo.index.add('sample.py')
        signature = pygit2.Signature('Jane Doe', 'jane@example.com', 1700000000 + index, 0)
        parents = [repo.create_commit('HEAD', signature, signature, message, repo.index.write_tree(), parents)]
    return tmp_path


def messages(root, terms, entry='cli'):
    """The history messages *terms* (each one ``--where`` value) select through one entry."""
    if entry == 'api':
        answer = api.query(f'git://{root}', view='history', where=list(terms))
    else:
        where = [word for term in terms for word in ('--where', term)]
        result = run('git', root, '--view', 'history', *where, '--format', 'json')
        assert result.returncode == 0, result.stderr
        answer = json.loads(result.stdout)
    return [row['message'] for row in answer['history']]


EXACT = [message for message in MESSAGES if message not in ('regex [x].', ' padded ')]


@pytest.mark.parametrize('message', EXACT)
@pytest.mark.parametrize('entry', ['api', 'cli'])
def test_literal_exact_values_match_source_messages(repo_root, message, entry):
    assert messages(repo_root, [f'message={message}'], entry) == [message]


def test_percent_escapes_are_not_decoded(repo_root):
    assert messages(repo_root, ['message=a%26b%3Dc']) == []
    assert messages(repo_root, ['message~=literal %20']) == ['literal %20']


def test_regex_value_is_literal_pattern(repo_root):
    assert messages(repo_root, [r'message~=^regex \[x\]\.$']) == ['regex [x].']
    result = run('git', repo_root, '--view', 'history', '--where', 'message~=[', '--format', 'json')
    assert result.returncode == 2


def test_glob_with_ampersand_and_repeated_filters(repo_root):
    assert messages(repo_root, ['message=*&*', 'message~==c']) == ['a&b=c']


def test_bare_operators_and_author_with_a_space(repo_root):
    assert messages(repo_root, ['timestamp>1700000005', 'timestamp<1700000007', 'author=Jane Doe']) == ['✓ value']


def test_literal_plus_stays_a_plus(repo_root):
    assert messages(repo_root, ['message=a+b']) == ['a+b']


def test_numeric_range_keeps_range_semantics(repo_root):
    assert messages(repo_root, ['timestamp=1700000000..1700000001']) == ['a&b=c', 'hello world']
