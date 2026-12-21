"""BACK-3065: check's default pool is one worker per CPU up to 8 (it was 4), never more than files.

Kept apart from test_check_worker_pool_back1436.py: that module starts real pools, where a patched
``cpu_count`` would reach forked workers only (V036). Nothing here starts one.
"""

import pytest

from reveal.cli import file_checker

pytestmark = pytest.mark.component


@pytest.mark.parametrize("cpus, files, expected", [
    (2, 100, 2), (4, 100, 4), (8, 100, 8), (12, 100, 8), (12, 5, 5), (None, 100, 4)])
def test_default_pool_size(monkeypatch, cpus, files, expected):
    monkeypatch.setattr(file_checker, "pool_worker_count", lambda default: default)
    monkeypatch.setattr(file_checker.os, "cpu_count", lambda: cpus)
    assert file_checker._pool_size(files) == expected
