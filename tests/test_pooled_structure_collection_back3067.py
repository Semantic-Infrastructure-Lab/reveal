"""BACK-3067: a cold directory scan builds its structures in a process pool; the answer does not change.

``collect_structures`` (calls, ast, contracts, testability) parsed every file in one process. It now
starts serially and hands the rest to a pool once enough files had to be parsed. Pinned here: the
same rows in the same order, a dead worker's files disclosed, a platform with no pool still answered,
and no pool for a warm or a small tree.
"""
import logging

import pytest

from reveal import treesitter as ts_mod
from reveal.adapters.ast import analysis

from test_pool_lost_files_back1726 import _BreaksOnSubmit, _CannotStart, _Healthy

pytestmark = pytest.mark.component

N_FILES = analysis._POOL_AFTER_PARSES + analysis._POOL_MIN_REMAINING + 10


class _Counting(_Healthy):
    started = 0

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        type(self).started += 1


def _write(root, n):
    root.mkdir()
    for i in range(n):
        (root / f'm{i:03}.py').write_text(f'def f{i}(x):\n    return g(x)\n\n\nf{i}({i})\n', encoding='utf-8')
    return root


def _scan(root):
    ts_mod._get_parse_cache().clear()
    return analysis.collect_structures(str(root), warn=False)


@pytest.fixture
def tree(tmp_path, monkeypatch):
    monkeypatch.setenv('REVEAL_DISK_CACHE', '0')
    return _write(tmp_path / 'tree', N_FILES)


@pytest.fixture
def serial(tree, monkeypatch):
    """What one process answers for the tree: the control every pooled run is compared with."""
    monkeypatch.setenv('REVEAL_MAX_WORKERS', '1')
    monkeypatch.setattr('concurrent.futures.ProcessPoolExecutor', _CannotStart)
    found = _scan(tree)
    assert len(found) == found.walked == found.scanned == N_FILES
    monkeypatch.setenv('REVEAL_MAX_WORKERS', '2')
    return found


def test_a_pooled_scan_answers_as_the_serial_one_in_the_same_order(tree, serial, monkeypatch):
    monkeypatch.setattr('concurrent.futures.ProcessPoolExecutor', _Counting)
    _Counting.started = 0
    pooled = _scan(tree)
    assert _Counting.started == 1
    assert list(pooled) == list(serial)
    assert (pooled.walked, pooled.scanned, pooled.skipped) == (serial.walked, serial.scanned, [])


def test_files_lost_with_a_worker_are_skipped_with_the_cause(tree, serial, monkeypatch):
    monkeypatch.setattr('concurrent.futures.ProcessPoolExecutor', _BreaksOnSubmit)
    found = _scan(tree)
    lost = dict(found.skipped)
    assert lost and len(found) + len(lost) == N_FILES == found.walked
    assert found.scanned == len(found)
    assert list(found) == [s for s in serial if s['file'] not in lost]
    # No stat-validated cache may keep an answer that lost files this way.
    assert all(analysis.environmental_failure(cause) for cause in lost.values())


def test_a_platform_that_cannot_start_a_pool_scans_serially_and_says_so(tree, serial, monkeypatch, caplog):
    monkeypatch.setattr('concurrent.futures.ProcessPoolExecutor', _CannotStart)
    with caplog.at_level(logging.WARNING, logger='reveal'):
        found = _scan(tree)
    assert list(found) == list(serial) and found.skipped == []
    assert 'parallel structure extraction failed (OSError' in caplog.text


@pytest.mark.disk_cache
def test_a_warm_scan_starts_no_pool(tmp_path, monkeypatch):
    monkeypatch.setenv('REVEAL_CACHE_DIR', str(tmp_path / 'cache'))
    monkeypatch.setenv('REVEAL_MAX_WORKERS', '2')
    monkeypatch.setattr('concurrent.futures.ProcessPoolExecutor', _Counting)
    root = _write(tmp_path / 'tree', N_FILES)
    _Counting.started = 0
    cold = _scan(root)
    assert _Counting.started == 1
    assert list(_scan(root)) == list(cold)
    assert _Counting.started == 1


def test_a_small_tree_starts_no_pool(tmp_path, monkeypatch):
    monkeypatch.setenv('REVEAL_DISK_CACHE', '0')
    monkeypatch.setenv('REVEAL_MAX_WORKERS', '2')
    monkeypatch.setattr('concurrent.futures.ProcessPoolExecutor', _Counting)
    _Counting.started = 0
    small = analysis._POOL_AFTER_PARSES + analysis._POOL_MIN_REMAINING - 1
    assert len(_scan(_write(tmp_path / 'tree', small))) == small
    assert _Counting.started == 0


@pytest.mark.real_worker_pool
def test_real_worker_processes_give_the_same_answer(tree, monkeypatch):
    """No fakes: the job and its answer survive pickling under this platform's start method."""
    (tree / 'broken.py').write_text('def (:\n    pass\n', encoding='utf-8')
    monkeypatch.setenv('REVEAL_MAX_WORKERS', '1')
    serial = _scan(tree)
    monkeypatch.setenv('REVEAL_MAX_WORKERS', '2')
    pooled = _scan(tree)
    assert list(pooled) == list(serial)
    assert (pooled.walked, pooled.scanned, pooled.skipped) == (serial.walked, serial.scanned, serial.skipped)
