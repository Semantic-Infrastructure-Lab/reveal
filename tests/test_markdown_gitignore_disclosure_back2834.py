"""A markdown query whose whole population is gitignored says so (BACK-2834).

`reveal markdown ign/ --where type=x` under a gitignored parent answered "Matched: 0 of 0 files",
exit 0, with nothing naming the .gitignore: a false zero (the dothemeta recurrence queries over
the gitignored sessions tree read it as "no such documents" for months). The shared walk's
`HiddenTally` and `hidden_entries_warning` carry the disclosure the tree, grep and graph nouns
already give; markdown now uses them, on every markdown answer that walks the tree.
"""
import subprocess
from pathlib import Path

import pytest

from reveal import api
from reveal.adapters.markdown import operations

pytestmark = pytest.mark.component


@pytest.fixture
def ignored_docs(tmp_path, monkeypatch):
    monkeypatch.setenv('REVEAL_DISK_CACHE', '0')
    subprocess.run(['git', 'init', '-q', str(tmp_path)], check=True)
    (tmp_path / '.gitignore').write_text('ign/\n', encoding='utf-8')
    docs = tmp_path / 'ign'
    docs.mkdir()
    (docs / 'a.md').write_text('---\ntype: x\n---\n# A\n', encoding='utf-8')
    return docs


def _hidden(answer):
    return [w for w in answer.get('meta', {}).get('warnings', []) if w.get('type') == 'scope_hidden']


def test_query_over_a_gitignored_tree_discloses_the_hiding(ignored_docs):
    answer = api.query('markdown://' + ignored_docs.as_posix(), where='type=x')
    warnings = _hidden(answer)
    assert answer['total_files'] == 0
    assert warnings and warnings[0]['causes'] == ['gitignore']
    assert 'hidden by .gitignore' in warnings[0]['message']


def test_aggregate_link_graph_and_lint_disclose_it_too(ignored_docs):
    for answer in (operations.aggregate_field_values(ignored_docs, 'type', []),
                   operations.build_link_graph(ignored_docs),
                   operations.lint_frontmatter(ignored_docs)):
        assert [w['causes'] for w in _hidden(answer)] == [['gitignore']]


def test_an_exclude_the_caller_typed_is_not_disclosed(tmp_path, monkeypatch):
    """Control: --exclude/REVEAL_IGNORE are the caller's own and must answer alike (conformance rule 14)."""
    monkeypatch.setenv('REVEAL_DISK_CACHE', '0')
    (tmp_path / 'a.md').write_text('# A\n', encoding='utf-8')
    monkeypatch.setenv('REVEAL_IGNORE', 'a.md')
    answer = operations.lint_frontmatter(tmp_path)
    assert answer['total_files'] == 0 and not _hidden(answer)


def test_a_tree_that_kept_files_stays_quiet(tmp_path, monkeypatch):
    """Control: an ignored sibling next to real documents is the ordinary case, not a warning."""
    monkeypatch.setenv('REVEAL_DISK_CACHE', '0')
    subprocess.run(['git', 'init', '-q', str(tmp_path)], check=True)
    (tmp_path / '.gitignore').write_text('build/\n', encoding='utf-8')
    (tmp_path / 'build').mkdir()
    (tmp_path / 'build' / 'b.md').write_text('# B\n', encoding='utf-8')
    (tmp_path / 'a.md').write_text('# A\n', encoding='utf-8')
    answer = operations.lint_frontmatter(Path(tmp_path))
    assert answer['total_files'] == 1
    assert not _hidden(answer)
