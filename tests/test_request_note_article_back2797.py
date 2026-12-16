"""A retiring URI request's note takes the article its scheme is spoken with (BACK-2797).

``reveal 'ast://proj?limit=1'`` noted ``a ast:// request is deprecated ...``: the one generated note text
(``request_note``) put ``a`` before every scheme. The note says ``an`` before a scheme spoken with a vowel sound
(``an ast://``, ``an imports://``, ``an overview://``) and ``a`` before the others (``a markdown://``), in the one wording
every transport shows: CLI stderr, the JSON warning (``message`` and ``old``), ``api.query`` and MCP.
"""

import pytest

from conftest import _run_reveal_direct, invalid_request_document
from reveal import api, mcp_server
from reveal.cli import invocation
from reveal.errors import RequestValidationError

pytestmark = pytest.mark.mcp

# (scheme, the note's opening words)
CASES = [('ast', 'an ast:// request'), ('imports', 'an imports:// request'),
         ('overview', 'an overview:// request'), ('markdown', 'a markdown:// request')]


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = tmp_path / 'proj'
    root.mkdir()
    (root / 'a.py').write_text('def f():\n    return 1\n', encoding='utf-8')
    (root / 'guide.md').write_text('# Guide\n\nBody.\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return 'proj'


@pytest.fixture
def at_the_cut(monkeypatch):
    """The request stage as the cut leaves it, set by the test so it holds on and off the cut-pending list."""
    monkeypatch.setattr(invocation, 'REQUEST_STAGE', 'error')


@pytest.mark.expects_refusal
@pytest.mark.parametrize('scheme, opening', CASES)
def test_the_refusal_takes_the_schemes_article_on_every_transport(project, at_the_cut, scheme, opening):
    run = _run_reveal_direct(f'{scheme}://{project}')
    assert run.returncode == 2 and run.stderr.startswith(f'error: {opening} is deprecated'), run.stderr
    document = invalid_request_document(_run_reveal_direct(f'{scheme}://{project}', '--format', 'json'))
    assert document['error'].startswith(f'{opening} is deprecated')
    with pytest.raises(RequestValidationError, match=f'^{opening} is deprecated'):
        api.query(f'{scheme}://{project}')
    assert mcp_server.reveal_run([f'{scheme}://{project}']).startswith(f'[reveal error: {opening} is deprecated')


@pytest.mark.expects_refusal
@pytest.mark.parametrize('scheme, article', [
    ('ast', 'an'), ('imports', 'an'), ('overview', 'an'), ('env', 'an'), ('architecture', 'an'),
    ('xlsx', 'an'),  # x before a consonant is said "ex"
    ('markdown', 'a'), ('json', 'a'), ('sqlite', 'a'), ('help', 'a'), ('metrics', 'a'),
])
def test_the_generated_note_text_takes_the_article(at_the_cut, scheme, article):
    """The one generator, ``request_note``: its entry's ``old`` and its text open with the article. At the cut it
    raises with that entry, so the refusal says what the note said."""
    with pytest.raises(invocation.RetiredSpellingError) as refused:
        invocation.request_note(scheme, lambda form: f'reveal {scheme} proj')
    entry = refused.value.entry
    assert entry.old == f'{article} {scheme}:// request'
    assert entry.text.startswith(f'{article} {scheme}:// request is deprecated')
