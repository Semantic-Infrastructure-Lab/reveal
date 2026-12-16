"""metrics:// `field=a..b` is applied, so it must not warn "Unknown query param ... ignored" (BACK-2278).

The unknown-param check skipped only keys carrying an operator character (`lines>5`); a range keeps
its operator in the value, so `lines=1..5` was named "ignored" while the filter parser applied it.
A key the filter parser consumed is applied; a key nothing reads still warns.
"""
import json

import pytest

from conftest import _run_reveal_direct


@pytest.fixture()
def tree(tmp_path):
    (tmp_path / 'small.py').write_text('x = 1\n', encoding='utf-8')
    (tmp_path / 'big.py').write_text(''.join(f'x{i} = {i}\n' for i in range(20)), encoding='utf-8')
    return tmp_path


def _where(tree, monkeypatch, *terms):
    return _run(tree, monkeypatch, 'metrics', '.', *(word for term in terms for word in ('--where', term)))


def _run(tree, monkeypatch, *argv):
    monkeypatch.chdir(tree)
    result = _run_reveal_direct(*argv, '--format', 'json')
    assert result.returncode == 0, result.stderr
    names = sorted(f['file'].replace('\\', '/').rsplit('/', 1)[-1] for f in json.loads(result.stdout)['files'])
    return names, result.stderr, json.loads(result.stdout).get('meta', {}).get('warnings', [])


def test_range_filter_is_applied_without_an_ignored_warning(tree, monkeypatch):
    names, stderr, warnings = _where(tree, monkeypatch, 'lines=1..5')
    assert names == ['small.py']
    assert 'Unknown query param' not in stderr
    assert not [w for w in warnings if w['type'] == 'unknown_query_param']


def test_range_matches_the_bound_pair(tree, monkeypatch):
    assert _where(tree, monkeypatch, 'lines=10..30')[0] == _where(tree, monkeypatch, 'lines>=10', 'lines<=30')[0] == ['big.py']


def test_equality_filter_applied_beside_an_operator_does_not_warn(tree, monkeypatch):
    names, stderr, warnings = _where(tree, monkeypatch, 'lines=1', 'functions>=0')
    assert names == ['small.py']
    assert 'Unknown query param' not in stderr
    assert not [w for w in warnings if w['type'] == 'unknown_query_param']


def test_direct_adapter_construction_agrees(tree, capsys):
    from reveal.adapters.stats.adapter import MetricsAdapter
    MetricsAdapter(str(tree), 'complexity=0..15')
    assert 'Unknown query param' not in capsys.readouterr().err
