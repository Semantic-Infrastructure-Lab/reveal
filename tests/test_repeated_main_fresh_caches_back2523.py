"""A second ``main()`` in one process answers from the edited tree, not the first run's memo (BACK-2523, BACK-2054).

``check DIR --select I002`` twice in one process kept the first run's import graph after an edit (the cycle was still
reported), while MCP and a fresh process answered from the edit: the rule's per-root graph memo is invocation-local
but nothing ended the invocation, because only a host request (MCP, ``reveal.api``) resets the owner-registered
caches. ``main()`` is now an invocation boundary: caches built outside a host request are dropped when it starts
(MAINTAINER_WORKFLOW: a caller outside a host request always computes); inside a host request it leaves them alone.
"""
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from conftest import _run_reveal_direct as run  # noqa: E402

pytestmark = [pytest.mark.unit]


def _cycles(directory: Path) -> int:
    result = run('check', directory.as_posix(), '--select', 'I002', '--format', 'json')
    document = json.loads(result.stdout)
    return sum(1 for entry in document['files'] for detection in entry['detections'] if detection['rule_code'] == 'I002')


def test_a_second_main_reads_the_edit(tmp_path):
    a, b = tmp_path / 'a.lua', tmp_path / 'b.lua'
    a.write_text("local b = require('b')\nreturn {}\n", encoding='utf-8')
    b.write_text("local a = require('a')\nreturn {}\n", encoding='utf-8')
    assert _cycles(tmp_path) == 2  # one finding per file in the cycle
    b.write_text("return {}\n", encoding='utf-8')  # the cycle is gone
    later = b.stat().st_mtime + 5
    os.utime(b, (later, later))
    assert _cycles(tmp_path) == 0
