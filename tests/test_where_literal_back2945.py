"""A ``--where`` value is one literal predicate on every noun (BACK-2945).

Before 1.0 the nouns re-joined their ``--where`` terms with ``&`` and split them again, so a
value holding ``&`` became two ANDed predicates, and git percent-decoded every value (``%20``
read as a space). Query strings are retired, so nothing needs the URI codec any more: a value
is the text the user typed. Repeating ``--where`` still ANDs.
"""
import json

import pytest

from conftest import _run_reveal_direct as run


def answer(*args):
    result = run(*args, '--format', 'json')
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


@pytest.fixture
def git_repo(tmp_path):
    pygit2 = pytest.importorskip('pygit2')
    repo = pygit2.init_repository(str(tmp_path))
    parents = []
    for index, message in enumerate(['a&b=c', 'literal %20 here', 'plain']):
        (tmp_path / 'f.py').write_text(f'v = {index}\n', encoding='utf-8')
        repo.index.add('f.py')
        signature = pygit2.Signature('Jane Doe', 'jane@example.com', 1700000000 + index, 0)
        parents = [repo.create_commit('HEAD', signature, signature, message, repo.index.write_tree(), parents)]
    return tmp_path


def git_messages(root, *terms):
    where = [word for term in terms for word in ('--where', term)]
    return [row['message'] for row in answer('git', root, '--view', 'history', *where)['history']]


def test_git_value_with_ampersand_is_one_predicate(git_repo):
    assert git_messages(git_repo, 'message=a&b=c') == ['a&b=c']


def test_git_percent_sequence_is_literal_text(git_repo):
    assert git_messages(git_repo, 'message~=literal %20') == ['literal %20 here']
    assert git_messages(git_repo, 'message~=%2520') == []


def test_git_repeated_where_still_ands(git_repo):
    assert git_messages(git_repo, 'author=Jane Doe', 'message~=^pla') == ['plain']


def test_json_array_value_with_ampersand(tmp_path):
    target = tmp_path / 'rows.json'
    target.write_text('[{"n": "a&b"}, {"n": "x"}]', encoding='utf-8')
    assert answer('json', target, '--where', 'n=a&b')['value'] == [{'n': 'a&b'}]


def test_markdown_front_matter_value_with_ampersand(tmp_path):
    (tmp_path / 'doc.md').write_text('---\ntitle: R&D\n---\n# H\n', encoding='utf-8')
    (tmp_path / 'other.md').write_text('---\ntitle: R\n---\n# H\n', encoding='utf-8')
    result = answer('markdown', tmp_path, '--where', 'title=R&D')
    assert result['matched_files'] == 1


def test_ast_value_with_ampersand_is_not_a_second_condition(tmp_path):
    (tmp_path / 'a.py').write_text('def local():\n    return 1\n', encoding='utf-8')
    result = answer('ast', tmp_path / 'a.py', '--where', 'name=local&kind=class')
    assert list(result['query']) == ['name']
    assert result['query']['name']['value'] == 'local&kind=class'
