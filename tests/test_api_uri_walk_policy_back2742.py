"""``api.query``'s URI form says a ``?respect_gitignore=`` the answer never read, as the CLI's URI JSON does (BACK-2742).

``reveal 'metrics://proj/app.py?respect_gitignore=off' --format json`` carries ``unused_query_param`` for it (one file:
nothing walks, BACK-2721), and since BACK-2742 the noun form ``api.query('metrics', 'proj/app.py',
respect_gitignore='off')`` carries the CLI noun's ``unused_flag``. ``api.query`` of the URI returned neither: its route
has no flag ledger, so the URI and the call its note recommends answered differently (BACK-2654 vocabulary conformance,
``metrics x 24``).
"""
import json

import pytest

from conftest import _run_reveal_direct
from reveal import api


@pytest.fixture
def proj(tmp_path, monkeypatch):
    (tmp_path / 'proj').mkdir()
    (tmp_path / 'proj' / 'app.py').write_text('def f():\n    return 1\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _unused(document):
    return [w for w in document['meta']['warnings'] if w.get('code') in ('unused_query_param', 'unused_flag')]


def test_the_api_noun_form_says_the_unread_policy_as_the_cli_does(proj, capsys):
    document = api.query('metrics', 'proj/app.py', respect_gitignore='off')
    assert capsys.readouterr().err == ''
    cli = json.loads(_run_reveal_direct('metrics', 'proj/app.py', '--respect-gitignore', 'off', '--format', 'json').stdout)
    assert _unused(document) == _unused(cli)
    assert [w['fields'] for w in _unused(document)] == [['--respect-gitignore']]


@pytest.mark.parametrize('path,keywords', [('proj', {'respect_gitignore': 'off'}), ('proj/app.py', {})])
def test_control_a_noun_walk_or_no_policy_draws_no_fact(proj, capsys, path, keywords):
    document = api.query('metrics', path, **keywords)
    assert capsys.readouterr().err == ''
    assert _unused(document) == []
    flags = ['--respect-gitignore', 'off'] if keywords else []
    assert _unused(json.loads(_run_reveal_direct('metrics', path, *flags, '--format', 'json').stdout)) == []
