"""The B006 ratchet trusts a count only from a complete scan (BACK-3483).

The gate in test.yml and ci-local.sh read a failed scan (exit 3) and a crashed reveal as
"0 issues" and passed. Both now call scripts/check_b006_ratchet.py.
"""
import importlib.util
import json
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location('check_b006_ratchet', REPO / 'scripts' / 'check_b006_ratchet.py')
gate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gate)


def _doc(total, **extra):
    return json.dumps({'summary': {'total_issues': total, **extra}})


@pytest.mark.parametrize('returncode, total', [(0, 0), (1, 3), (1, 5)])
def test_a_complete_scan_at_or_under_the_baseline_passes(returncode, total):
    ok, message = gate.verdict(returncode, _doc(total), baseline=5)
    assert ok, message
    assert f'B006 issues: {total}' in message


def test_a_count_over_the_baseline_fails():
    ok, message = gate.verdict(1, _doc(6), baseline=5)
    assert not ok and '5 -> 6' in message


def test_an_incomplete_scan_is_not_zero_issues():
    # What the old pipeline did: exit 3 with total_issues 0 printed "B006 issues: 0" and passed.
    ok, message = gate.verdict(3, _doc(0, files_errored=634), baseline=0)
    assert not ok and 'exited 3' in message


@pytest.mark.parametrize('lost', ['files_errored', 'files_degraded'])
def test_lost_files_fail_even_when_the_exit_code_looks_complete(lost):
    ok, message = gate.verdict(1, _doc(0, **{lost: 1}), baseline=0)
    assert not ok and lost in message


@pytest.mark.parametrize('stdout', ['', 'Traceback (most recent call last):', '{}', '{"summary": {}}', '[1]'])
def test_a_crashed_reveal_is_not_a_pass(stdout):
    # ci-local.sh: an empty count made `[[ "" -le 0 ]]` true.
    ok, message = gate.verdict(0, stdout, baseline=0)
    assert not ok and 'no usable JSON' in message


def test_both_callers_use_the_one_owner():
    for caller in ('.github/workflows/test.yml', 'scripts/ci-local.sh'):
        text = (REPO / caller).read_text(encoding='utf-8')
        assert 'check_b006_ratchet.py' in text, caller
        assert "['summary']['total_issues']" not in text, f'{caller} still parses the count itself'
