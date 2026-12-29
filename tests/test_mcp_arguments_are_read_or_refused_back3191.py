"""Every argument an MCP tool declares is read or refused, and one it does not declare is refused (BACK-3191, R12; BACK-3247).

``reveal_structure(FILE, ext='md')`` dropped ``ext``, ``exclude`` and ``files`` without a word where ``reveal FILE --ext md``
exits 2, and ``reveal_health`` offered a ``select`` no target reads. The arguments come from the tools' own declarations, so
a new one without a sample value here fails, and so does one that a file or a directory answer drops.
"""
import asyncio
import subprocess

import pytest

pytest.importorskip('mcp')
from mcp.server.mcpserver.exceptions import ToolError

from reveal import mcp_server

pytestmark = [pytest.mark.mcp, pytest.mark.component]

CODE = ('import os\nimport sys\n\n\ndef go(n):\n    total = 0\n    for i in range(n):\n        try:\n            total += i\n'
        '        except:\n            pass\n    if total > 3:\n        print(total)\n        return total\n    return helper(total)\n'
        '\n\ndef helper(x):\n    return os.getcwd()\n')
TARGETS = {'file': 'proj/app.py', 'directory': 'proj'}
# What a call needs besides its target, and a value for each other argument that changes the answer where it is read.
NEEDED = {'reveal_element': {'element': 'go'}, 'reveal_nav': {'element': 'go'}, 'reveal_grep': {'pattern': 'GO'}}
SAMPLES = {
    'reveal_structure': {'depth': 1, 'ext': 'md', 'exclude': '*.md', 'files': True},
    'reveal_element': {},
    'reveal_nav': {'flag': 'inputs', 'flag_value': 'total', 'view': 'flow', 'kind': ['if'], 'transitive': True,
                   'nesting_depth': 1, 'depth': 2, 'range': '1-8', 'mode': 'loops'},
    'reveal_pack': {'budget': 50, 'since': 'HEAD', 'content': False, 'focus': 'notes', 'architecture': True},
    'reveal_check': {'severity': 'high', 'select': 'I', 'ignore': 'I'},
    'reveal_grep': {'ignore_case': True},
}
# Documented as "directories only": its default cannot be told from a given 3, so a file takes it (R12).
DOCUMENTED = {('reveal_structure', 'file', 'depth')}


def _declared():
    """tool name -> the names of the arguments its published schema holds."""
    return {tool.name: list(tool.input_schema['properties']) for tool in asyncio.run(mcp_server.mcp.list_tools())}


PATH_TOOLS = {name: [arg for arg in args if arg != 'path'] for name, args in _declared().items() if 'path' in args}


@pytest.fixture(scope='module')
def tree(tmp_path_factory):
    root = tmp_path_factory.mktemp('mcp-arguments')
    deep = root / 'proj' / 'pkg' / 'deep' / 'er'
    deep.mkdir(parents=True)
    (deep / 'far.py').write_text(CODE, encoding='utf-8')
    (root / 'proj' / 'app.py').write_text(CODE, encoding='utf-8')
    (root / 'proj' / 'notes.md').write_text('# Notes\n\ngo GO\n', encoding='utf-8')
    for words in (['init', '-q'], ['add', '.'], ['commit', '-qm', 'a']):
        subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.com', '-c', 'core.autocrlf=false', *words],
                       cwd=root / 'proj', check=True, capture_output=True, timeout=60)
    (root / 'proj' / 'app.py').write_text(CODE + '\nGO = 1\n', encoding='utf-8')
    return root


def _call(tool, **arguments):
    """(refused, text) of a call as a client makes it."""
    try:
        result = asyncio.run(mcp_server.mcp.call_tool(tool, arguments))
    except ToolError as error:
        return True, str(error)
    return False, '\n'.join(item.text for item in result.content)


@pytest.mark.parametrize('kind', TARGETS)
@pytest.mark.parametrize('tool', PATH_TOOLS)
def test_a_path_tool_reads_or_refuses_every_argument(tree, monkeypatch, tool, kind):
    monkeypatch.chdir(tree)
    needed = NEEDED.get(tool, {})
    assert set(PATH_TOOLS[tool]) == set(needed) | set(SAMPLES[tool]), 'an argument with no sample value'
    plain = _call(tool, path=TARGETS[kind], **needed)
    assert plain[0] == (kind == 'directory' and 'element' in needed), plain  # an element is a file's: the target is refused
    dropped = {} if plain[0] else {
        name: value for name, value in SAMPLES[tool].items()
        if _call(tool, path=TARGETS[kind], **needed, **{name: value}) == plain and (tool, kind, name) not in DOCUMENTED}
    assert dropped == {}


@pytest.mark.parametrize('given,option', [({'ext': 'md'}, '--ext'), ({'exclude': '*.md'}, '--exclude'), ({'files': True}, '--files')], ids=str)
def test_structure_of_a_file_names_what_reads_the_argument(tree, monkeypatch, given, option):
    monkeypatch.chdir(tree)
    refused, text = _call('reveal_structure', path='proj/app.py', **given)
    assert refused and f'{option} is not read by the file view' in text and 'directory' in text
    assert not _call('reveal_structure', path='proj', **given)[0]
