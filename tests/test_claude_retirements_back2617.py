"""Legacy Claude query names retain answers and disclose their canonical replacements."""
import json

import pytest

from conftest import _run_reveal_in
from reveal.cli.invocation import RETIREMENTS
from test_claude_source_evidence_back2617 import transcript


def test_turn_slice_notices_disclose_order_and_zero_differences():
    for name in ('tail', 'last'):
        text = RETIREMENTS['param:claude.' + name].replacement
        assert 'chronological' in text and 'latest-first' in text
        assert 'zero' in text and 'uncapped' in text


def test_canonical_controls_emit_no_retirement_notice(transcript):
    result = _run_reveal_in(transcript.parent, 'claude', 'session/my-session',
                            '--view', 'messages', '--sort=-message_index', '--limit', '1', '--format', 'json')
    assert result.returncode == 0 and result.stderr == ''
    assert not any(w.get('code') == 'retired_spelling' for w in json.loads(result.stdout)['meta']['warnings'])


@pytest.mark.mcp
@pytest.mark.component
def test_sdk_canonical_request_has_no_notice(transcript, monkeypatch):
    from test_mcp_expected_errors_back1992 import _run, _text
    monkeypatch.setenv('REVEAL_CLAUDE_DIR', str(transcript.parent.parent))
    async def scenario(session):
        canonical = await session.call_tool('reveal_run', {'args': [
            'claude', 'session/my-session', '--view', 'messages', '--sort=-message_index', '--limit', '1',
            '--format', 'json', '--provenance']})
        assert not canonical.is_error, _text(canonical)
        answer = json.loads(_text(canonical))
        assert answer['type'] == 'claude_messages' and len(answer['messages']) == 1
        assert not any(w.get('code') == 'retired_spelling' for w in answer['meta']['warnings'])
    _run(transcript.parent, scenario)
