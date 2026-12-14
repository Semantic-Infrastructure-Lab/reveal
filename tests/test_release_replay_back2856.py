"""BACK-2856: scripts/release_replay.py judges each replayed command by its verdict rules.

The end-to-end run (two exported trees, the doc fixture, unshare) is a by-hand release step; these tests pin
the pure parts it decides with: which rows are regressions, which commands it skips and why, and what output a
row lost. The control's own contract is pinned too: an unknown flag on the candidate side must read now-fails.
"""
import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / 'scripts' / 'release_replay.py'


@pytest.fixture(scope='module')
def replay():
    spec = importlib.util.spec_from_file_location('release_replay', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _side(rc, out='', err=''):
    return {'rc': rc, 'out': out, 'err': err}


@pytest.mark.parametrize('old,new,expected', [
    (_side(0, 'x' * 300), _side(0, 'x' * 300), 'ok'),
    (_side(0, 'answer'), _side(2, '', 'error: unrecognized'), 'now-fails'),
    (_side(0, 'answer'), _side('timeout'), 'now-fails'),
    (_side(0, 'answer'), _side(1, 'answer'), 'exit-0-1-changed'),
    (_side(0, 'answer'), _side(0, ''), 'output-gone'),
    (_side(0, 'x' * 300), _side(0, 'x' * 100), 'output-shrank'),
    (_side(2, '', 'error'), _side(0, 'answer'), 'tag-did-not-work'),
    (_side(1, '', 'Error: Path not found'), _side(2, ''), 'tag-did-not-work'),
])
def test_verdict(replay, old, new, expected):
    assert replay.verdict(old, new) == expected


def test_regressions_are_the_exit_one_verdicts(replay):
    assert set(replay.REGRESSIONS) == {'now-fails', 'exit-0-1-changed', 'output-gone'}


@pytest.mark.parametrize('command,reason', [
    ('reveal src/app.py', None),
    ('reveal ssl://example.com', 'needs a live host'),
    ('reveal src/app.py > out.txt', 'shell syntax'),
    ('reveal <path> --view flow', 'placeholder'),
    ('reveal check src --fix', 'writes, downloads or reads stdin'),
    ('reveal src/*.py', 'shell glob'),
])
def test_skip_reason(replay, command, reason):
    assert replay.skip_reason(command.split())[0] == reason


def test_lost_reports_json_key_paths_and_text_lines(replay):
    old, new = json.dumps({'a': 1, 'rows': [{'b': 1, 'c': 2}]}), json.dumps({'a': 1, 'rows': [{'b': 1}]})
    assert replay.lost(old, new) == ('json', ['rows.[].c'])
    assert replay.lost('one\ntwo\nnote: a caveat\n', 'one\n') == ('text', ['two'])


def test_control_breaks_only_the_candidate_side(replay):
    """The control appends one unknown flag on the candidate side; argparse exits 2 on it, so a working
    harness reports now-fails, and a run whose control reads anything else proves nothing (exit 2)."""
    assert replay.CONTROL_BREAK.startswith('--') and replay.CONTROL_BREAK not in replay.CONTROL_ARGS
    assert '--version' not in replay.CONTROL_ARGS  # exits 0 before argparse reads the unknown flag
    assert replay.verdict(_side(0, 'reveal 1.0'), _side(2, '', 'unrecognized arguments')) == 'now-fails'
