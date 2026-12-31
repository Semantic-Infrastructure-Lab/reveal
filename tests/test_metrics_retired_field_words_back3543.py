"""BACK-3543 point 29 (Scott 2026-12-30): a retired ``metrics`` field name exits 2 naming the new one, as every other
retired spelling does since the cut. The three answered with a ``deprecated_field`` warning, so a script kept a name that
its own JSON no longer had.
"""
import json

import pytest

from conftest import _run_reveal_direct
from reveal import api
from reveal.cli.invocation import RETIREMENTS

RENAMED = {
    'quality.check_issues': 'quality.local_check_issues',
    'quality.long_functions': 'quality.long_functions_count',
    'quality.deep_nesting': 'quality.deep_nesting_count',
}


@pytest.fixture(autouse=True)
def project(tmp_path, monkeypatch):
    (tmp_path / 'a.py').write_text('def f():\n    return 1\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)


def _requests(field):
    """Each way to spell *field* on the command line; a view that never reads --sort refuses the word too."""
    return {'where': ['.', '--where', f'{field}>0'], 'where-file': ['a.py', '--where', f'{field}=0'],
            'where-missing': ['.', '--where', f'!{field}'], 'sort': ['.', '--sort', field],
            'sort-descending': ['.', f'--sort=-{field}'], 'sort-file': ['a.py', f'--sort=-{field}']}


@pytest.mark.expects_refusal
@pytest.mark.parametrize('form', sorted(_requests('x')))
@pytest.mark.parametrize('old, new', sorted(RENAMED.items()))
def test_the_old_name_exits_2_naming_the_new_one(old, new, form):
    run = _run_reveal_direct('metrics', *_requests(old)[form], '--format', 'json')
    assert run.returncode == 2, run.stdout[:300]
    assert old in run.stderr and new in run.stderr and 'was removed' in run.stderr
    document = json.loads(run.stdout)
    assert new in document['error'] and 'files' not in document


@pytest.mark.parametrize('form', sorted(_requests('x')))
@pytest.mark.parametrize('new', sorted(RENAMED.values()))
def test_sibling_the_new_name_answers_with_no_warning(new, form):
    run = _run_reveal_direct('metrics', *_requests(new)[form], '--format', 'json')
    assert run.returncode == 0, run.stderr
    assert json.loads(run.stdout)['meta']['warnings'] == []


@pytest.mark.expects_refusal
@pytest.mark.parametrize('old, new', sorted(RENAMED.items()))
def test_the_python_api_raises_naming_the_new_name(old, new):
    for control in ({'where': [f'{old}>0']}, {'sort': f'-{old}'}):
        with pytest.raises(ValueError, match=new):
            api.query('metrics', '.', **control)


def test_the_migration_table_has_a_row_for_each():
    rows = {key: RETIREMENTS.get(f'param:metrics.{key}') for key in RENAMED}
    assert {key: row and new in row.replacement for (key, row), new in zip(rows.items(), RENAMED.values())} == \
        dict.fromkeys(RENAMED, True)
