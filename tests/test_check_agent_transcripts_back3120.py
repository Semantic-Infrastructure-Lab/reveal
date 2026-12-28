"""scripts/check_agent_transcripts.py names a record type the adapters do not know, and exits 1 (BACK-3120)."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from claude_transcript_builder import assistant, prompt

pytestmark = pytest.mark.component
SCRIPT = Path(__file__).resolve().parent.parent / 'scripts' / 'check_agent_transcripts.py'


def _run(tmp_path, claude=(), codex=()):
    for client, lines in (('claude', claude), ('codex', codex)):
        folder = tmp_path / client / 'proj'
        folder.mkdir(parents=True)
        if lines:
            (folder / 't.jsonl').write_text(''.join(json.dumps(line) + '\n' for line in lines), encoding='utf-8')
    return subprocess.run([sys.executable, str(SCRIPT), '--claude', str(tmp_path / 'claude'), '--codex', str(tmp_path / 'codex')],
                          capture_output=True, text=True, encoding='utf-8', timeout=120)


def test_known_types_exit_0_and_an_unknown_one_exits_1_by_name(tmp_path):
    session = [prompt(0, 'secret words'), assistant(1, [{'type': 'text', 'text': 'ok'}], 'm1')]
    rollout = [{'type': 'session_meta', 'payload': {'id': 'x'}}]
    clean = _run(tmp_path / 'a', session, rollout)
    assert clean.returncode == 0, clean.stdout + clean.stderr
    assert 'sessions without a prompt: 0' in clean.stdout and 'secret words' not in clean.stdout
    drifted = _run(tmp_path / 'b', [*session, {'type': 'brand-new'}], [*rollout, {'type': 'response_item', 'payload': {'type': 'telepathy'}}])
    assert drifted.returncode == 1
    assert 'UNKNOWN record brand-new: 1' in drifted.stdout and 'UNKNOWN response_item telepathy: 1' in drifted.stdout


def test_no_transcripts_is_not_a_pass(tmp_path):
    assert _run(tmp_path).returncode == 2


def test_a_transcript_the_reader_crashes_on_is_not_a_pass(tmp_path):
    # A record whose shape changed is what the script looks for; it printed NOT READ and exited 0 (BACK-3483).
    crashed = _run(tmp_path, claude=[{'type': 'assistant', 'message': [1, 2]}, {'type': 'zz_new_type', 'message': 'x'}])
    assert crashed.returncode == 1, crashed.stdout + crashed.stderr
    assert 'NOT READ' in crashed.stdout and '1 transcript(s) could not be read' in crashed.stdout
