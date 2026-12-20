"""--limit caps every answer that is a list of rows (BACK-2947, COMMAND_MODEL "Caps").

The help teaches --limit as an option of every noun; the imports views, contracts and markdown backlinks refused it.
Each list is cut to its first N, the counts stay the uncut ones, and the cut is disclosed in JSON and text.
"""
import json

import pytest

from conftest import _run_reveal_direct

N = 30  # more rows than any text view's own default (5 cycle groups, 10 unused, 20 packages)


@pytest.fixture
def tree(tmp_path, monkeypatch):
    root = tmp_path / 'pkg'
    root.mkdir()
    (root / '__init__.py').write_text('', encoding='utf-8')
    for i in range(N):
        sub = root / f's{i:02d}'
        sub.mkdir()
        (sub / '__init__.py').write_text('', encoding='utf-8')
        (sub / 'a.py').write_text(f'import third_{i:02d}\nfrom pkg.s{i:02d} import b\n\n\ndef f():\n    return b\n', encoding='utf-8')
        (sub / 'b.py').write_text(
            f'from pkg.s{i:02d} import a\nfrom typing import TypedDict\n\n\nclass T{i:02d}(TypedDict):\n    x: int\n', encoding='utf-8')
        (sub / 'main.py').write_text('', encoding='utf-8')
    docs = tmp_path / 'docs'
    docs.mkdir()
    (docs / 'hub.md').write_text('# Hub\n\n' + ''.join(f'- [d](d{i:02d}.md)\n' for i in range(N)), encoding='utf-8')
    for i in range(N):
        (docs / f'd{i:02d}.md').write_text('# D\n\n[hub](hub.md)\n', encoding='utf-8')
    (tmp_path / 'pyproject.toml').write_text('[project]\nname = "p"\n', encoding='utf-8')
    (tmp_path / '.reveal.yaml').write_text(
        'architecture:\n  layers:\n    - name: subs\n      paths: ["s"]\n      deny_imports: ['
        + ', '.join(f'"s{i:02d}"' for i in range(N)) + ']\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return tmp_path


# argv -> the lists --limit cuts, and the field holding the uncut count (None: the cut's own total says it)
ANSWERS = {
    'entrypoints': (['imports', 'pkg', '--entrypoints'], ['entries'], None),
    'components': (['imports', 'pkg', '--components'], ['components'], 'total'),
    'circular': (['imports', 'pkg', '--circular'], ['cycles', 'cycle_paths'], 'count'),
    'unused': (['imports', 'pkg', '--unused'], ['unused'], 'count'),
    'external': (['imports', 'pkg', '--external'], ['external_packages'], None),
    'violations': (['imports', 'pkg', '--violations'], ['violations'], 'count'),
    'contracts': (['contracts', 'pkg'], ['typed_dicts'], 'total_contracts'),
    'backlinks': (['markdown', 'docs', '--backlinks', 'hub.md'], ['linked_by', 'links_to'], None),
}


def _json(argv):
    run = _run_reveal_direct(*argv, '--format', 'json')
    assert run.returncode == 0, (argv, run.stderr)
    return json.loads(run.stdout)


def _cuts(document):
    return {w['field']: (w['shown'], w['total']) for w in document['meta']['warnings'] if w['type'] == 'truncated'}


@pytest.mark.parametrize('label', sorted(ANSWERS))
def test_limit_cuts_the_rows_and_keeps_the_count(tree, label):
    argv, fields, count = ANSWERS[label]
    whole, cut = _json(argv), _json([*argv, '--limit', '3'])
    assert not _cuts(whole)  # control: uncapped JSON holds every row
    for field in fields:
        assert len(whole[field]) >= N, (field, len(whole[field]))
        assert cut[field] == whole[field][:3]
        assert _cuts(cut)[field] == (3, len(whole[field]))
    if count:
        assert cut[count] == whole[count]


@pytest.mark.parametrize('label', sorted(ANSWERS))
def test_text_shows_the_rows_asked_for(tree, label):
    """An explicit cap replaces the view's own (5, 10 or 20 rows), is disclosed once, and the header keeps the total."""
    argv, fields, _count = ANSWERS[label]
    total = len(_json(argv)[fields[0]])
    sizes = {}
    for limit in (3, 25):
        run = _run_reveal_direct(*argv, '--limit', str(limit))
        assert run.returncode == 0, run.stderr
        assert run.stdout.count(f'showing {limit} of {total}') >= 1, run.stdout
        assert 'top_importers' not in run.stdout  # a list this view does not print is not reported cut
        assert '... and' not in run.stdout, run.stdout  # the view's own "and N more" would miscount a cut list
        sizes[limit] = len(run.stdout.splitlines())
    assert sizes[25] - sizes[3] >= 22
    assert 'Truncated' not in _run_reveal_direct(*argv, '--limit', '0').stdout


@pytest.mark.parametrize('label', sorted(ANSWERS))
def test_limit_zero_is_every_row(tree, label):
    argv, fields, _count = ANSWERS[label]
    whole, uncapped = _json(argv), _json([*argv, '--limit', '0'])
    assert [uncapped[field] for field in fields] == [whole[field] for field in fields]


def test_headers_count_every_row_of_a_cut_list(tree):
    assert f'Components: {N + 1}' in _run_reveal_direct('imports', 'pkg', '--components', '--limit', '3').stdout
    assert f'{N} unresolved package(s)' in _run_reveal_direct('imports', 'pkg', '--external', '--limit', '3').stdout
    assert f'TypedDicts ({N}):' in _run_reveal_direct('contracts', 'pkg', '--limit', '3').stdout
    assert f'Linked by ({N}):' in _run_reveal_direct('markdown', 'docs', '--backlinks', 'hub.md', '--limit', '3').stdout


def test_an_answer_with_no_rows_to_cap_still_refuses_limit(tree):
    """Control: the imports summary is a page of counts, so --limit has nothing to cap there."""
    run = _run_reveal_direct('imports', 'pkg', '--limit', '3')
    assert run.returncode == 2 and 'limit is read by: ' in run.stderr
