"""A markdown query over a document whose front matter does not parse says so, names it and exits 3 (BACK-3388).

Its fields all read as absent: a positive filter missed it and ``--where '!field'`` listed it, with no warning and exit 0,
while ``--view lint`` named it.
"""
import json
from pathlib import Path

import pytest

from conftest import _run_reveal_in

BAD = '---\ntitle: Bad\nstatus: a, b (x: y)\nbeth_topics:\n  - one\n  - two\n---\n# Bad\n\nbanana\n'
DOCS = {'good.md': '---\ntitle: Good\nstatus: done\nbeth_topics:\n  - one\n---\n# Good\n\napple\n', 'plain.md': '# Plain\n\napple\n'}
REASON = 'mapping values are not allowed here'
ALL = ['bad.md', 'good.md', 'plain.md']

# request -> (the documents it lists, or the aggregate's rows)
LISTINGS = {
    (): ALL,
    ('--where', 'beth_topics~=one'): ['good.md'],
    ('--where', '!beth_topics'): ['bad.md', 'plain.md'],
    ('--where', 'status!=done'): ['bad.md', 'plain.md'],
    ('--columns', 'beth_topics'): ALL,
    ('--sort', 'title'): ['good.md', 'bad.md', 'plain.md'],
    ('--match', 'banana'): ['bad.md'],
    ('--limit', '1'): ['bad.md'],
}
AGGREGATES = {
    ('--view', 'aggregate', '--field', 'beth_topics'): [('one', 1)],
    ('--view', 'aggregate', '--field', 'beth_topics', '--where', '!status'): [],
}
REQUESTS = [*LISTINGS, *AGGREGATES]


@pytest.fixture
def tree(tmp_path):
    (tmp_path / 'docs').mkdir()
    for name, text in {**DOCS, 'bad.md': BAD}.items():
        (tmp_path / 'docs' / name).write_text(text, encoding='utf-8')
    return tmp_path


def _asked(tree, *request, fmt='json'):
    return _run_reveal_in(tree, 'markdown', 'docs', *request, '--format', fmt)


def _rows(document):
    if document['type'] == 'markdown_aggregate':
        return [(row['value'], row['count']) for row in document['aggregate']]
    return [Path(row['path']).name for row in document['results']]


@pytest.mark.parametrize('request_', REQUESTS, ids=' '.join)
def test_the_answer_names_the_document_and_exits_3(tree, request_):
    run = _asked(tree, *request_)
    document = json.loads(run.stdout)
    assert _rows(document) == {**LISTINGS, **AGGREGATES}[request_]
    warning, = [w for w in document['meta']['warnings'] if w['type'] == 'analysis_failed']
    assert (warning['count'], warning['files']) == (1, ['bad.md'])
    failure, = warning['failures']
    assert (failure['path'], failure['cause']) == ('bad.md', 'malformed_yaml') and REASON in failure['reason']
    assert 'bad.md' in warning['message'] and 'front matter' in warning['message']
    assert [(e['code'], e['type']) for e in document['meta']['errors']] == [('analysis', 'analysis_failed')]
    assert run.returncode == 3


@pytest.mark.parametrize('request_', REQUESTS, ids=' '.join)
def test_the_text_answer_says_it_too(tree, request_):
    run = _asked(tree, *request_, fmt='text')
    assert run.returncode == 3
    assert (run.stdout + run.stderr).count('front matter that does not parse') == 1


@pytest.mark.parametrize('request_', REQUESTS, ids=' '.join)
def test_without_the_document_the_answer_is_complete(tree, request_):
    """The control: a document with no front matter at all is no loss."""
    (tree / 'docs' / 'bad.md').unlink()
    run = _asked(tree, *request_)
    document = json.loads(run.stdout)
    assert (run.returncode, document['meta']['errors']) == (0, [])
    assert not [w for w in document['meta']['warnings'] if w['type'] == 'analysis_failed']


def test_a_text_search_that_the_document_does_not_meet_lost_nothing(tree):
    """Its body decides: no front matter would have put it in this answer."""
    run = _asked(tree, '--match', 'apple', '--where', '!beth_topics')
    assert (run.returncode, _rows(json.loads(run.stdout))) == (0, ['plain.md'])


def test_lint_names_the_same_document_for_the_same_reason(tree):
    """The view that lists the problem is complete, exit 0, as before."""
    run = _asked(tree, '--view', 'lint')
    row, = [row for row in json.loads(run.stdout)['issues'] if row['file'] == 'bad.md']
    assert run.returncode == 0 and row['issue'] == 'malformed_yaml' and REASON in row['detail']


@pytest.mark.parametrize('text, malformed', [
    ('----------------\nCHANGELOG\n----------------\n\ntext\n', False),  # a rule above and below a title, no front matter
    ('---\ntitle: never closed\n', True), ('---\n- a\n- list\n---\n# H\n', True), ('---\ndate: 2001-02-30\n---\n# H\n', True),
    ('---\n---\n# H\n', False), ('---\ntitle: t\n---\n# H\n', False)], ids=['rule', 'unclosed', 'list', 'bad date', 'empty', 'parsed'])
def test_what_counts_as_front_matter_that_does_not_parse(tree, text, malformed):
    (tree / 'docs' / 'bad.md').write_text(text, encoding='utf-8')
    assert _asked(tree).returncode == (3 if malformed else 0)
    issues = {row['file']: row['issue'] for row in json.loads(_asked(tree, '--view', 'lint').stdout)['issues']}
    assert (issues.get('bad.md') == 'malformed_yaml') is malformed


def test_a_tree_of_one_such_document_is_still_an_answer(tree):
    """The document was read: it is listed, and the answer is incomplete, not failed."""
    for name in DOCS:
        (tree / 'docs' / name).unlink()
    run = _asked(tree)
    document = json.loads(run.stdout)
    assert (run.returncode, _rows(document), 'error' in document) == (3, ['bad.md'], False)
