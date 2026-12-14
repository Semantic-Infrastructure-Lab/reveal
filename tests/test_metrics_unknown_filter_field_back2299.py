"""BACK-2299: a metrics:// filter on a field no file has warns ``unknown_filter_field``.

``?complxity>5`` and ``?complxity=5..15`` parse as filters, compare None on every file and match
nothing, so the answer was 0 files with no warning: a typo read as a genuine zero. json:// says
so with an ``unknown_filter_field`` warning (BACK-1165); metrics:// now asks the same question
(``find_unknown_filter_fields``) of the files it scanned. BACK-2278 keeps a range on a real field
quiet; so does a real field that matches nothing.
"""
import json

import pytest

from conftest import _run_reveal_direct


@pytest.fixture()
def tree(tmp_path):
    (tmp_path / 'small.py').write_text('x = 1\n', encoding='utf-8')
    (tmp_path / 'big.py').write_text(''.join(f'x{i} = {i}\n' for i in range(20)), encoding='utf-8')
    return tmp_path


def _cli(tree, monkeypatch, *argv):
    monkeypatch.chdir(tree)
    return _run_reveal_direct(*argv)


def _where(*terms):
    return ('metrics', '.', *(word for term in terms for word in ('--where', term)))


def _run(tree, monkeypatch, argv):
    result = _cli(tree, monkeypatch, *argv, '--format', 'json')
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    unknown = [w for w in (data.get('meta') or {}).get('warnings', []) if w.get('type') == 'unknown_filter_field']
    return len(data['files']), unknown


# An undeclared field exits 2 naming the supported fields (BACK-2654 rule 3, note #15: Metrics declares file, the
# alias names and dotted paths under a record section). It used to answer zero files with a warning.
def _rejected(tree, monkeypatch, argv):
    result = _cli(tree, monkeypatch, *argv, '--format', 'json')
    # The retired stats:// refuses as metrics:// does, exit 2: a control its bound constructor refuses is the invalid
    # request (BACK-2767; it exited 1).
    assert result.returncode == 2, result.stdout[:300]
    return result.stderr


def _assert_typo_refused(stderr):
    assert "unsupported control 'complxity'" in stderr and 'avg_complexity' in stderr


TYPOS = ['complxity>5', 'complxity=5..15', 'complxity!=0']
# A field that exists does not warn, whether or not anything matched.
REAL_FIELDS = [
    ('lines=1..5', 1),            # BACK-2278's range on a real field
    ('lines=1000..2000', 0),      # a real field, a genuine zero
    ('lines>9999', 0),
    ('lines.total>9999', 0),      # a dotted path
    ('max_complexity>50', 0),     # an alias
    ('quality.check_issues>99', 0),  # a renamed field still answers (BACK-1884)
]


@pytest.mark.parametrize('term', TYPOS)
def test_a_filter_on_a_field_no_file_has_warns(tree, monkeypatch, term):
    _assert_typo_refused(_rejected(tree, monkeypatch, _where(term)))


def test_only_the_unknown_field_is_named(tree, monkeypatch):
    stderr = _rejected(tree, monkeypatch, _where('lines>1', 'complxity>1'))
    assert "'complxity'" in stderr and "'lines'" not in stderr


def test_the_human_output_shows_the_warning(tree, monkeypatch):
    result = _cli(tree, monkeypatch, *_where('complxity>5'))
    assert 'complxity' in result.stdout + result.stderr


# Negative controls.

@pytest.mark.parametrize('term, expected', REAL_FIELDS)
def test_a_field_that_exists_does_not_warn(tree, monkeypatch, term, expected):
    files, unknown = _run(tree, monkeypatch, _where(term))
    assert files == expected
    assert unknown == []


def test_a_query_that_matches_never_warns(tree, monkeypatch):
    # A file matched, so the filters all resolved somewhere: no disclosure.
    files, unknown = _run(tree, monkeypatch, _where('lines<5'))
    assert files == 1 and unknown == []


# The query-string spelling, until the cut.

@pytest.mark.until_cut
@pytest.mark.parametrize('scheme, query', [*(('metrics', query) for query in TYPOS), ('stats', 'complxity>5')])
def test_a_query_string_filter_on_a_field_no_file_has_is_refused(tree, monkeypatch, scheme, query):
    _assert_typo_refused(_rejected(tree, monkeypatch, (f'{scheme}://.?{query}',)))


@pytest.mark.until_cut
@pytest.mark.parametrize('query, expected', [*REAL_FIELDS, ('lines<5', 1)])
def test_a_query_string_field_that_exists_does_not_warn(tree, monkeypatch, query, expected):
    files, unknown = _run(tree, monkeypatch, (f'metrics://.?{query}',))
    assert files == expected
    assert unknown == []


@pytest.mark.until_cut
def test_only_the_unknown_query_string_field_is_named(tree, monkeypatch):
    stderr = _rejected(tree, monkeypatch, ('metrics://.?lines>1&complxity>1',))
    assert "'complxity'" in stderr and "'lines'" not in stderr
