"""An argument an MCP tool does not declare is refused, naming the ones it takes (BACK-3247).

``reveal_health(select=)`` was declared, passed on and refused by the command: no health target reads it. Undeclared, it
would be dropped: the MCP SDK answers a call and says nothing of an argument the tool's schema does not hold.
"""
import asyncio
import json

import pytest

pytest.importorskip('mcp')
from mcp.server.mcpserver.exceptions import ToolError

from conftest import _run_reveal_direct
from reveal import mcp_server

pytestmark = [pytest.mark.mcp, pytest.mark.component]

# A call each tool answers on the fixture.
ANSWERED = {
    'reveal_structure': {'path': 'a.py'}, 'reveal_element': {'path': 'a.py', 'element': 'go'},
    'reveal_nav': {'path': 'a.py', 'element': 'go', 'view': 'flow'}, 'reveal_run': {'args': ['a.py']},
    'reveal_pack': {'path': '.'}, 'reveal_check': {'path': 'a.py'}, 'reveal_health': {'target': 'x.conf'},
    'reveal_grep': {'path': 'a.py', 'pattern': 'go'},
}


def _tools():
    return {tool.name: list(tool.input_schema['properties']) for tool in asyncio.run(mcp_server.mcp.list_tools())}


@pytest.fixture
def folder(tmp_path, monkeypatch):
    (tmp_path / 'a.py').write_text('def go(n):\n    if n:\n        return 1\n', encoding='utf-8')
    (tmp_path / 'x.conf').write_text('server { listen 80; server_name x.com; }\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)


def test_health_declares_its_target_alone():
    assert _tools()['reveal_health'] == ['target']


@pytest.mark.parametrize('tool,undeclared', [('reveal_health', 'select'), *((tool, 'no_such_argument') for tool in _tools())])
def test_an_undeclared_argument_is_refused_naming_the_declared_ones(folder, tool, undeclared):
    assert asyncio.run(mcp_server.mcp.call_tool(tool, ANSWERED[tool])).content[0].text.strip()
    with pytest.raises(ToolError) as refused:
        asyncio.run(mcp_server.mcp.call_tool(tool, {**ANSWERED[tool], undeclared: 'B'}))
    assert f"{tool} has no parameter '{undeclared}'; its parameters: {', '.join(_tools()[tool])}" in str(refused.value)


def test_the_server_that_refuses_is_still_found_by_the_surface_scan():
    """``reveal surface`` knows an MCP server by its class's name; under another name it listed none of these tools."""
    found = _run_reveal_direct('surface', mcp_server.__file__, '--format', 'json')
    assert len(json.loads(found.stdout)['surfaces']['mcp']) == len(_tools())
