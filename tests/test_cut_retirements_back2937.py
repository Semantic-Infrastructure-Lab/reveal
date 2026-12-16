"""Every retired spelling, at the error stage the cut puts it in (BACK-2937).

Each RETIREMENTS row is typed as a user would type it, with every row and the request note forced to
``error``: the answer is exit 2 naming a replacement. Before BACK-2937 a ``trace://`` URI printed its
parser's usage instead, and a retired scheme's help pages still answered and taught its URIs.
"""

import dataclasses
import re

import pytest

from conftest import _run_reveal_direct, said_row
from reveal.cli import invocation

pytestmark = pytest.mark.expects_refusal  # every test here is about the refusal

REFUSALS = ('is deprecated; use', 'was removed; use')
ROWS = dict(invocation.RETIREMENTS)

FILE = 'proj/a.py'
# What a value-taking flag is given: the refusal must not depend on the value being usable.
VALUES = {'--head': '1', '--tail': '1', '--range': '1-2', '--type': 'x', '--name': 'x', '--search': 'x',
          '--language-info': 'python', '--explain': 'B001', '--explain-file': FILE, '--capabilities': FILE,
          '--also-json': 'out.json', '--config': 'x.yaml', '--schema': 'v1.0'}
# Global flags of the parsers, each on a request that reads it (the default is a file's element view).
FLAG_REQUESTS = {
    '--verbose': ['calls', 'proj', '--callers', 'helper'], '--no-gitignore': ['overview', 'proj'], '--also-json': [FILE],
    '--check': [FILE], '--search': [FILE], '--no-breadcrumbs': [FILE], '--no-fallback': [FILE], '--no-group': ['check', FILE],
    '--no-snippets': ['check', FILE], **{flag: [] for flag in (
        '--adapters', '--discover', '--languages', '--list-supported', '--language-info', '--rules', '--explain',
        '--profiles', '--schema', '--list-schemas', '--explain-file', '--capabilities', '--help-all')},
}
TARGET_REQUESTS = {
    'target:rules.all': ['--rules', '--all'], 'target:adapters.all': ['--adapters', '--all'],
    'target:discover.all': ['--discover', '--all'], 'target:nav.outline': [FILE, 'serve', '--outline'],
    'target:health.code': ['health', 'proj'], 'target:help.element': ['help://', 'ast'],
    'target:help.search-term': ['help://search/ast'], 'target:reveal.element': ['reveal://adapters/help.py', 'HelpAdapter'],
    'target:diff.element': ['diff://proj/a.py:proj/a.py', 'serve'],
}
MCP_TOOLS = {'mcp:reveal_query': 'reveal_query', 'mcp:reveal_trace': 'reveal_trace', 'mcp:reveal_review': 'reveal_review'}
PYTHON_KEYS = {'python:element.element_type'}


@pytest.fixture
def cut(monkeypatch, tmp_path):
    """The retirement table as the cut leaves it, in a small project."""
    for key, row in ROWS.items():
        monkeypatch.setitem(invocation.RETIREMENTS, key, dataclasses.replace(row, stage='error'))
    monkeypatch.setattr(invocation, 'REQUEST_STAGE', 'error')
    generated = invocation._shared_name_retirement

    def at_error(key):
        row = generated(key)
        return row and dataclasses.replace(row, stage='error')
    monkeypatch.setattr(invocation, '_shared_name_retirement', at_error)
    proj = tmp_path / 'proj'
    proj.mkdir()
    (proj / 'a.py').write_text('def helper():\n    pass\n\ndef serve():\n    helper()\n', encoding='utf-8')
    (proj / 'data.json').write_text('{"a": 1}\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)


def _requests(key):
    """The ways a user types the row *key*; each must be refused."""
    kind, _, rest = key.partition(':')
    if kind == 'subcommand':
        return [[rest], [rest, 'proj']]
    if kind == 'scheme':
        return [[f'{rest}://'], [f'{rest}://proj'], [f'{rest}://proj?zz=1'],
                [f'help://{rest}'], [f'help://schemas/{rest}']]
    if kind in ('param', 'value'):
        noun, _, pair = rest.partition('.')
        return [[f'{noun}://proj?{pair if "=" in pair else pair + "=1"}']]
    if kind == 'target':
        return [TARGET_REQUESTS[key]] if key in TARGET_REQUESTS else []
    if kind != 'flag':
        return []
    if rest == '--format=typed':
        return [[FILE, '--format', 'typed']]
    if rest == '--output=typed':
        return [[FILE, '--output', 'typed=out.json']]
    if rest.startswith('--'):
        noun_request, flag = FLAG_REQUESTS.get(rest, [FILE, 'serve']), rest
    else:
        noun, _, flag = rest.partition('.')
        # reveal:// has no subcommand: its flag rows are typed after the URI (BACK-2963).
        noun_request = ['reveal://'] if noun == 'reveal' else [noun, 'proj']
    return [[*noun_request, flag, *([VALUES[flag]] if flag in VALUES else [])]]


@pytest.mark.parametrize('key', [key for key in ROWS if _requests(key)])
def test_a_retired_spelling_is_refused_naming_its_replacement(cut, key):
    for argv in _requests(key):
        result = _run_reveal_direct(*argv)
        said = result.stderr + result.stdout
        assert result.returncode == 2 and any(words in said for words in REFUSALS), (argv, result.returncode, said[:400])
        # The row's own refusal, not a neighbour's. A query key is answered by the one request note instead.
        if key.startswith(('subcommand:', 'scheme:', 'flag:', 'target:')):
            noun = key.partition(':')[2].partition('.')[0]
            # A retired noun's own row answers before any flag of it is read.
            own = f'subcommand:{noun}' if key.startswith('flag:') and f'subcommand:{noun}' in ROWS else key
            row = invocation.RETIREMENTS[own]
            assert said_row(row, said) or (key.startswith('scheme:') and ROWS[f'scheme:{key[7:]}'].replacement in said), (
                argv, row.text, said[:400])


def _transport_keys():
    """Rows a Python or MCP caller can spell: a URI (scheme, query key or value) or a command word."""
    return [key for key in ROWS if key.startswith(('subcommand:', 'scheme:', 'param:', 'value:'))]


@pytest.mark.parametrize('key', _transport_keys())
def test_mcp_reveal_run_refuses_what_the_cli_refuses(cut, key):
    from reveal import mcp_server
    for argv in _requests(key):
        said = str(mcp_server.reveal_run(argv))
        assert 'error:' in said and any(words in said for words in REFUSALS), (argv, said[:400])


@pytest.mark.parametrize('key', [key for key in _transport_keys() if not key.startswith('subcommand:')])
def test_the_python_api_refuses_a_retired_uri(cut, key):
    from reveal import api
    from reveal.errors import RequestValidationError
    for argv in _requests(key):
        with pytest.raises(RequestValidationError, match='is deprecated; use|was removed; use'):
            api.query(argv[0])


def test_every_row_has_a_request():
    """A new row needs a way to type it here, or nothing checks that the cut refuses it."""
    covered = {key for key in ROWS if _requests(key)} | set(MCP_TOOLS) | PYTHON_KEYS
    assert set(ROWS) == covered, sorted(set(ROWS) ^ covered)


@pytest.mark.parametrize('key', list(MCP_TOOLS))
def test_a_removed_mcp_tool_is_not_served_and_its_row_names_reveal_run(cut, key):
    from reveal import mcp_server
    tool = MCP_TOOLS[key]
    assert tool not in mcp_server.mcp._tool_manager._tools and not hasattr(mcp_server, tool)
    assert 'reveal_run(' in invocation.RETIREMENTS[key].text and 'was removed; use' in invocation.RETIREMENTS[key].text


def test_the_python_element_kind_keyword_is_refused(cut):
    from reveal import api
    from reveal.errors import UnsupportedOverrideError
    with pytest.raises(UnsupportedOverrideError, match='was removed; use'):
        api.element('proj/a.py', 'serve', element_type='function')


def _retired_nouns():
    return {key.partition(':')[2] for key in ROWS if key.startswith(('subcommand:', 'scheme:'))}


@pytest.mark.parametrize('key', list(ROWS))
def test_no_replacement_names_a_retired_noun(key):
    replacement = ROWS[key].replacement
    named = set(re.findall(r'\breveal (\w+)', replacement)) | set(re.findall(r'\b(\w+)://', replacement))
    assert not named & _retired_nouns(), replacement
