"""BACK-1561: ``--grep`` outlines the files it shows in a process pool; the answer does not change."""
import json
import logging

import pytest

from conftest import _run_reveal_direct
from reveal import treesitter as ts_mod
from reveal.utils import parallel

from test_pool_lost_files_back1726 import _BreaksOnSubmit, _CannotStart
from test_pooled_structure_collection_back3067 import _Counting

pytestmark = pytest.mark.component

N_FILES = parallel.POOL_AFTER_PARSES + parallel.POOL_MIN_REMAINING + 10


@pytest.fixture
def tree(tmp_path, monkeypatch):
    monkeypatch.setenv('REVEAL_DISK_CACHE', '0')
    monkeypatch.setenv('REVEAL_MAX_WORKERS', '1')
    root = tmp_path / 'tree'
    root.mkdir()
    for i in range(N_FILES):
        (root / f'm{i:03}.py').write_text(f'def f{i}(x):\n    return needle(x)\n', encoding='utf-8')
    return root


def _grep(root, *flags):
    ts_mod._get_parse_cache().clear()
    out = _run_reveal_direct(str(root), '--grep', 'needle', *(flags or ('--format', 'json')))
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)['files']


@pytest.fixture
def serial(tree, monkeypatch):
    files = _grep(tree)
    assert [f['groups'][0]['name'] for f in files] == [f'f{i}' for i in range(N_FILES)]
    monkeypatch.setenv('REVEAL_MAX_WORKERS', '2')
    return files


def test_a_pooled_search_answers_as_the_serial_one(tree, serial, monkeypatch):
    monkeypatch.setattr('concurrent.futures.ProcessPoolExecutor', _Counting)
    _Counting.started = 0
    assert _grep(tree) == serial
    assert _Counting.started == 1


def test_the_default_text_cut_starts_no_pool(tree, serial, monkeypatch):
    """Only the files shown are outlined, and the text view shows few."""
    monkeypatch.setattr('concurrent.futures.ProcessPoolExecutor', _Counting)
    _Counting.started = 0
    assert _run_reveal_direct(str(tree), '--grep', 'needle').returncode == 0
    assert _Counting.started == 0


def test_files_lost_with_a_worker_keep_their_hits(tree, serial, monkeypatch, caplog):
    monkeypatch.setattr('concurrent.futures.ProcessPoolExecutor', _BreaksOnSubmit)
    with caplog.at_level(logging.WARNING, logger='reveal'):
        files = _grep(tree)
    assert [(f['path'], f['hits']) for f in files] == [(f['path'], f['hits']) for f in serial]
    ungrouped = [f for f in files if f['groups'][0]['name'] is None]
    assert ungrouped and all(f['groups'][0]['hits'][0]['text'] == 'return needle(x)' for f in ungrouped)
    assert caplog.text.count('hits shown without their enclosing element') == len(ungrouped)


def test_a_platform_with_no_pool_searches_serially(tree, serial, monkeypatch):
    monkeypatch.setattr('concurrent.futures.ProcessPoolExecutor', _CannotStart)
    assert _grep(tree) == serial


@pytest.mark.real_worker_pool
def test_real_workers_give_the_same_answer(tree, serial):
    assert _grep(tree) == serial
