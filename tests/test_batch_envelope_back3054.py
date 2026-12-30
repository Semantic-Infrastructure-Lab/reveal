"""``reveal --stdin --format json`` answers any list as one ``batch`` envelope document (BACK-3054).

Every line is answered as its direct request, and the document carries the five envelope fields every other JSON
answer has (D13/D16: the envelope freezes at 1.0). ``overall_exit`` is the exit of the command, as ``health``'s is;
``check --stdin`` is the precedent for ``source`` and ``source_type``. The transports table walks every stdin
transport so the next outlier fails here. ``--batch``, which asked for this document before, is retired.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import reveal

ENVELOPE = ('contract_version', 'type', 'source', 'source_type', 'meta')
VAR = 'REVEAL_BACK3054_VAR'
LINES = f'env://{VAR}\nnope://x\ncheck bad.py\n'


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    """One file with a finding, outside the checkout: a rule about the whole project reads one file, not all of reveal."""
    (tmp_path / 'bad.py').write_text('def f(a):\n    try:\n        return a\n    except:\n        return None\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)


def _run(*argv, stdin=LINES):
    proc = subprocess.run([sys.executable, '-m', 'reveal', *argv], input=stdin, capture_output=True, text=True,
                          encoding='utf-8', timeout=120, env={**os.environ, VAR: 'x', 'PYTHONPATH': str(Path(reveal.__file__).parents[1])})
    return proc.returncode, proc.stdout, proc.stderr


def _doc(*argv, stdin=LINES):
    code, out, _ = _run(*argv, '--format', 'json', stdin=stdin)
    return code, json.loads(out)


def test_the_document_is_typed_batch_and_carries_the_envelope():
    code, doc = _doc('--stdin')
    assert doc['type'] == 'batch', doc['type']
    assert [k for k in ENVELOPE if k not in doc] == []
    assert doc['source'] == 'stdin' and doc['source_type'] == 'stdin'
    assert doc['overall_exit'] == code == 2          # the process exit and the document agree
    assert doc['summary'] == {'total': 3, 'by_exit': {'0': 1, '1': 1, '2': 1, '3': 0}}


def test_each_entry_is_the_direct_request_with_one_outcome_word():
    _, doc = _doc('--stdin')
    assert [(e['request'], e['exit_code'], e['outcome']) for e in doc['results']] == [
        (f'env://{VAR}', 0, 'ok'), ('nope://x', 2, 'failed'), ('check bad.py', 1, 'ok')]
    assert [e['data']['type'] for e in doc['results']] == ['env_variable', 'invalid_request', 'check']


def test_one_line_is_still_a_batch_document():
    """The shape never depends on how many lines the list has."""
    code, doc = _doc('--stdin', stdin=f'env://{VAR}\n')
    assert doc['type'] == 'batch' and code == 0 and len(doc['results']) == 1


def test_summary_and_only_failures_shape_the_document():
    _, doc = _doc('--stdin', '--summary')
    assert 'results' not in doc and doc['summary']['total'] == 3
    _, doc = _doc('--stdin', '--only-failures')
    assert [e['request'] for e in doc['results']] == ['nope://x', 'check bad.py']


def test_the_retired_flag_exits_2_naming_the_document():
    code, out, err = _run('--stdin', '--batch', '--format', 'json')
    assert code == 2 and out == '' and '--stdin --format json' in err, (code, err)


@pytest.mark.parametrize('argv,stdin', [
    (('--stdin',), LINES),
    (('health', '--stdin'), 'ssl://localhost:1\n'),
    (('check', '--stdin'), 'bad.py\n'),
])
def test_every_stdin_document_carries_the_envelope(argv, stdin):
    _, doc = _doc(*argv, stdin=stdin)
    assert [k for k in ENVELOPE if k not in doc] == [], argv
