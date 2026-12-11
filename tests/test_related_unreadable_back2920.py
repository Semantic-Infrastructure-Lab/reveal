"""BACK-2920: ``reveal DOC.md --related`` with a related document that exists but cannot be read.

The entry's ``error`` was ``str(OSError)``, ``[Errno 13] Permission denied: '/abs/host/path/b.md'``, in JSON and
in the text listing: the host path the path-as-typed rule keeps out of answers (BACK-2249, ``failure_of``). And the
answer exited 0 although a document it had to read was lost: an answer built from partial input is incomplete, exit
3, as a directory listing, ``--grep`` and a bare path on an unreadable file are (D6; BACK-2520, BACK-2527).

A related document that does not exist is a recorded fact of the answer (``exists: false``), not a lost read, and
keeps exit 0.
"""
import json
import os

import pytest

from conftest import _run_reveal_direct

pytestmark = pytest.mark.skipif(
    os.name == 'nt' or (hasattr(os, 'geteuid') and os.geteuid() == 0),
    reason='chmod 000 does not deny reads on Windows or for root')


def _doc(tmp_path, related):
    doc = tmp_path / 'a.md'
    entries = ''.join(f'  - {name}\n' for name in related)
    doc.write_text(f'---\nrelated:\n{entries}---\n# A\n', encoding='utf-8')
    return doc


@pytest.fixture
def locked_tree(tmp_path):
    (tmp_path / 'ok.md').write_text('# OK\n', encoding='utf-8')
    locked = tmp_path / 'b.md'
    locked.write_text('# B\n', encoding='utf-8')
    locked.chmod(0)
    yield tmp_path
    locked.chmod(0o644)


def _entries(data):
    return {entry['path']: entry for entry in data['structure']['related']}


def test_unreadable_related_doc_json_names_the_cause_without_the_host_path_and_exits_3(locked_tree):
    doc = _doc(locked_tree, ['b.md', 'ok.md'])
    run = _run_reveal_direct(str(doc), '--related', '--format', 'json')
    assert run.returncode == 3, (run.returncode, run.stderr)
    data = json.loads(run.stdout)
    entry = _entries(data)['b.md']
    assert entry['error'] == 'PermissionError: Permission denied', entry
    assert str(locked_tree) not in entry['error']
    assert 'error' not in _entries(data)['ok.md']  # the readable one is still answered


def test_unreadable_related_doc_text_keeps_the_host_path_out_and_exits_3(locked_tree):
    doc = _doc(locked_tree, ['b.md'])
    run = _run_reveal_direct(str(doc), '--related')
    assert run.returncode == 3, (run.returncode, run.stderr)
    assert 'Permission denied' in run.stdout
    assert str(locked_tree) not in run.stdout


# --- controls: these must not move -------------------------------------------------

def test_control_readable_related_doc_exits_0(locked_tree):
    run = _run_reveal_direct(str(_doc(locked_tree, ['ok.md'])), '--related', '--format', 'json')
    assert run.returncode == 0, (run.returncode, run.stderr)
    assert 'error' not in _entries(json.loads(run.stdout))['ok.md']


def test_control_missing_related_doc_is_a_fact_and_exits_0(locked_tree):
    run = _run_reveal_direct(str(_doc(locked_tree, ['gone.md'])), '--related', '--format', 'json')
    assert run.returncode == 0, (run.returncode, run.stderr)
    assert _entries(json.loads(run.stdout))['gone.md']['exists'] is False


def test_control_plain_read_without_related_exits_0(locked_tree):
    assert _run_reveal_direct(str(_doc(locked_tree, ['b.md']))).returncode == 0
