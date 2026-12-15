"""Actual MCP transport for Git's declared query bindings."""
import json
from urllib.parse import quote

import pytest

from test_git_declared_api_back2616 import repo_path
from test_declared_git_back2616 import commit_bytes
from test_mcp_expected_errors_back1992 import _run, _text

pytestmark = [pytest.mark.component, pytest.mark.mcp]


# reveal_query and its query string answer until the cut; reveal_run with flags is the current spelling.
@pytest.mark.parametrize('tool', ['reveal_run', pytest.param('reveal_query', marks=pytest.mark.until_cut)])
def test_sdk_canonical_controls_and_fresh_followup(repo_path, tool):
    def request(target, *controls, provenance=False):
        """One history request with *controls* as (name, value) pairs, spelled for *tool*."""
        if tool == 'reveal_run':
            flags = [word for name, value in controls for word in (f'--{name}', value)]
            proof = ['--format', 'json', '--provenance'] if provenance else []
            return {'args': [f'git://{target}', '--view', 'history', *flags, *proof]}
        query = ''.join(f'&{name}={quote(value, safe="")}' for name, value in controls)
        arguments = {'uri': f'git://{target}?view=history{query}'}
        return {**arguments, 'provenance': True} if provenance else arguments

    commit_bytes(repo_path, b'def answer():\n    return 2\n# \xff\n')
    async def scenario(session):
        result = await session.call_tool(tool, request(repo_path, ('where', 'message=change 1'), provenance=True))
        assert not result.is_error, _text(result)
        answer = json.loads(_text(result))
        assert answer['type'] == 'git_ref'
        assert [c['message'] for c in answer['history']] == ['change 1']
        invalid = await session.call_tool(tool, request(repo_path, ('where', 'message~=[')))
        assert invalid.is_error and 'regular expression' in _text(invalid)
        partial = await session.call_tool(
            tool, request(f'{repo_path}/code.py', ('where', 'content~=return'), provenance=True))
        assert not partial.is_error
        assert any(w.get('code') == 'analysis_incomplete' for w in json.loads(_text(partial))['meta']['warnings'])
        fresh = await session.call_tool(tool, request(repo_path, ('limit', '0'), provenance=True))
        assert not fresh.is_error and json.loads(_text(fresh))['history']  # limit=0: every row (Caps row, BACK-2654)
        assert not any(w.get('code') == 'analysis_incomplete' for w in json.loads(_text(fresh))['meta']['warnings'])
    _run(repo_path, scenario)
