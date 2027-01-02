"""Calls and Imports applicability (COMMAND_MODEL "Applicability", BACK-2656 Step 2b).

Each control declares the answers that read it (``ParamSpec.answers``): on any other answer it is an invalid
request, refused before analysis with the one shared message, on the URI, the subcommand and ``api.query``. Calls'
own stderr notes for an unread ``limit``/``depth`` and its "detail applies to callees only" check, and Imports' unread
``limit``/``detail``/``format`` warnings (the flag ledger's), are what this replaces. Calls and Imports ``format``
declares its answers now, ahead of its retirement (Q4).
"""
import json

import pytest

from conftest import _run_reveal_direct
from reveal.errors import RequestValidationError

UNREAD_WARNINGS = ('unused_query_param', 'unused_flag', 'unknown_query_param')


@pytest.fixture
def proj(tmp_path, monkeypatch):
    (tmp_path / 'a.py').write_text('import b\n\n\ndef serve():\n    return helper()\n\n\ndef helper():\n    return len([])\n',
                                   encoding='utf-8')
    (tmp_path / 'b.py').write_text('X = 1\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _run(*argv):
    run = _run_reveal_direct(*argv, *(() if '--format' in argv else ('--format', 'json')))
    return run, (json.loads(run.stdout) if run.stdout.strip().startswith('{') else {})


def _unread(doc):
    return [w for w in (doc.get('meta') or {}).get('warnings') or [] if (w.get('code') or w.get('type'))
            in UNREAD_WARNINGS]


def _refused(argv, control, answer):
    run, _doc = _run(*argv)
    assert run.returncode == 2, (run.returncode, run.stdout[:300], run.stderr)
    assert f"control '{control}' is not read by this answer ({answer}" in run.stderr, run.stderr
    assert f'{control} is read by: ' in run.stderr and 'controls this answer reads: ' in run.stderr, run.stderr


# --- calls --------------------------------------------------------------------------------------------------------

def _words(*values):
    return [(tuple(line.split()), control, answer) for line, control, answer in values]


@pytest.mark.parametrize('argv,control,answer', _words(
    ('calls . --callers serve --builtins', 'builtins', 'calls_callers'),
    ('calls . --callers serve --detail full', 'detail', 'calls_callers'),
    ('calls . --callers serve --detail normal', 'detail', 'calls_callers'),       # given, though off
    ('calls . --callees serve --test-framework', 'test-framework', 'calls_callees'),
    ('calls . --sort=-callers --format dot', 'format', 'calls_ranking'),
    ('calls . --sort=-callers --depth 2', 'depth', 'calls_ranking'),
))
def test_calls_refuses_a_control_its_answer_does_not_read(proj, argv, control, answer):
    _refused(argv, control, answer)


def test_calls_api_refuses_the_same_request(proj):
    from reveal import api
    with pytest.raises(RequestValidationError, match=r"control 'builtins' is not read by this answer \(calls_callers"):
        api.query('calls', '.', callers='serve', builtins=True)
    with pytest.raises(RequestValidationError, match=r"control 'depth' is not read by this answer \(calls_ranking"):
        api.query('calls', '.', sort='-callers', depth=2)


@pytest.mark.parametrize('argv', [
    'calls . --callers serve --depth 2', 'calls . --callees serve --builtins --detail full --depth 2',
    'calls . --sort=-callers --limit 1 --builtins --test-framework',
    'calls . --callers serve --limit 1', 'calls . --callees serve --limit 2',  # refused before BACK-2986
])
def test_calls_answers_where_its_controls_are_read(proj, argv):
    run, doc = _run(*argv.split())
    assert run.returncode in (0, 3), (run.returncode, run.stderr)  # 3: an answer with a disclosed loss
    assert doc['type'].startswith('calls_') and not _unread(doc), doc.get('meta')
    assert 'ignored' not in run.stderr, run.stderr


# --- imports ------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize('argv,control,answer', _words(
    ('imports . --limit 1', 'limit', 'imports, default'),
    ('imports . --detail full', 'detail', 'imports, default'),
    ('imports . --components --detail full', 'detail', 'components'),
    ('imports . --sort=-fan-in --detail full', 'detail', 'fan_in_ranking'),
    ('imports . --format dot', 'format', 'imports, default'),
    ('imports . --circular --format dot', 'format', 'circular_dependencies'),
    ('imports . --entrypoints --detail full', 'detail', 'entrypoints'),
))
def test_imports_refuses_a_control_its_answer_does_not_read(proj, argv, control, answer):
    _refused(argv, control, answer)


def test_imports_api_refuses_the_same_request(proj):
    from reveal import api
    with pytest.raises(RequestValidationError, match=r"control 'detail' is not read by this answer \(imports"):
        api.query('imports', '.', detail='full')


@pytest.mark.parametrize('argv', [
    'imports . --sort=-fan-in --limit 1', 'imports . --circular --detail full', 'imports . --unused --detail full',
    'imports . --circular --limit 1', 'imports . --unused --limit 1',  # refused before BACK-2947
    'imports . --importers', 'imports . --importers b.py --detail full', 'imports . --external --detail full',
])
def test_imports_answers_where_its_controls_are_read(proj, argv):
    run, doc = _run(*argv.split())
    assert run.returncode == 0, (run.returncode, run.stderr)
    assert not _unread(doc), doc.get('meta')


@pytest.mark.parametrize('argv', ['imports . --importers --format dot'])
def test_imports_dot_still_draws_the_directory_importers(proj, argv):
    run = _run_reveal_direct(*argv.split())
    assert run.returncode == 0, run.stderr
    assert run.stdout.startswith('digraph modules {')


# --- a sibling noun on the same seam ------------------------------------------------------------------------------

def test_markdown_refuses_through_its_own_declaration(proj):
    """A sibling noun on the same seam (Markdown declares since group 2d)."""
    (proj / 'guide.md').write_text('# Guide\n\n[a](a.py)\n', encoding='utf-8')
    run, _doc = _run('markdown', '.', '--view', 'links', '--offset', '1')
    assert run.returncode == 2 and "control 'offset' is not read by this answer" in run.stderr, run.stderr
