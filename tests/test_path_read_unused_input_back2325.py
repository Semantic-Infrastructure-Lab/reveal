"""A path read's JSON carries the flag ledger's unused-input facts in ``meta.warnings``; it prints no note on stderr
(BACK-2325, ruling STOP 2 (a)).

(``--links`` is refused now, BACK-3046; the facts that remain are answer selectors that lose to another.)
``reveal ok.py --links --format json`` printed ``Note: --links has no effect on the file view ...`` on stderr and an empty
``meta.warnings``, and ``api.analyze('ok.py', links=True)`` printed that CLI note on the caller's stderr. A declared noun's
JSON carries the fact as a structured warning (``unused_flag``, the flag in ``fields``) and says nothing on stderr; the
path read now does the same, on the CLI and through the API (whose document equals the CLI's). Text output keeps its
stderr note.
"""
import json

import pytest

from conftest import _run_reveal_direct
from reveal import api

OK_PY = 'import os\n\n\ndef foo():\n    return 1\n'

# Two flags that each select the answer are refused, naming both (BACK-3047); a path read has no losing selector left to note.
PAIRS = [
    (['ok.py', '--grep', 'foo', '--meta'], '--meta and --grep'),
    (['d', '--files', '--meta'], '--meta and --files'),
    (['d', '--grep', 'foo', '--meta'], '--meta and --grep'),
    (['d', '--meta', '--grep', 'foo'], '--meta and --grep'),
]
API = [('d', {'files': True, 'grep': 'foo'}, '--grep and --files')]


@pytest.fixture
def fx(tmp_path, monkeypatch):
    (tmp_path / 'ok.py').write_text(OK_PY, encoding='utf-8')
    (tmp_path / 'd').mkdir()
    (tmp_path / 'd' / 'a.py').write_text(OK_PY, encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _unused(document):
    return [w for w in document['meta']['warnings'] if w.get('code') == 'unused_flag']


@pytest.mark.parametrize('argv, said', PAIRS, ids=[' '.join(r[0]) for r in PAIRS])
@pytest.mark.parametrize('fmt', ['text', 'json'])
def test_a_losing_selector_is_refused_in_every_format(fx, argv, said, fmt):
    run = _run_reveal_direct(*argv, '--format', fmt)
    assert run.returncode == 2 and 'has no effect' not in run.stderr, run.stderr
    assert said in run.stderr and 'each select the answer' in run.stderr


@pytest.mark.parametrize('path, keywords, said', API, ids=[f'{p} {sorted(k)}' for p, k, _ in API])
def test_the_api_raises_the_refusal_the_cli_exits_2_on_for_a_pair(fx, capsys, path, keywords, said):
    from reveal.errors import RequestValidationError
    with pytest.raises(RequestValidationError, match=said):
        api.analyze(path, **keywords)
    assert capsys.readouterr().err == ''


def test_control_a_read_flag_draws_no_fact(fx, capsys):
    run = _run_reveal_direct('ok.py', '--head', '1', '--format', 'json')
    assert _unused(json.loads(run.stdout)) == [] and 'has no effect' not in run.stderr
    assert _unused(api.analyze('ok.py', head=1)) == [] and capsys.readouterr().err == ''


def test_a_flag_no_view_reads_is_refused_not_noted(fx):
    run = _run_reveal_direct('ok.py', '--links', '--format', 'json')
    assert run.returncode == 2 and 'has no effect' not in run.stderr


def test_the_api_raises_the_refusal_the_cli_exits_2_on(fx):
    # A control the path read never reads is refused, not noted (BACK-3041): the API raises as the CLI exits 2 (D21).
    from reveal.errors import RequestValidationError
    with pytest.raises(RequestValidationError, match='--since is not read by the file view'):
        api.analyze('ok.py', since='HEAD')
