"""BACK-2930: shared disclosed integer env-var reader for REVEAL_* tuning knobs."""

import logging

import pytest

from reveal.utils.invocation_log import InvocationLog, _LOG, invocation_warnings, read_env_int


def test_read_env_int_valid_and_default(monkeypatch):
    monkeypatch.delenv('REVEAL_TEST_KNOB', raising=False)
    assert read_env_int('REVEAL_TEST_KNOB', 42) == 42
    monkeypatch.setenv('REVEAL_TEST_KNOB', '')
    assert read_env_int('REVEAL_TEST_KNOB', 42) == 42
    monkeypatch.setenv('REVEAL_TEST_KNOB', '17')
    assert read_env_int('REVEAL_TEST_KNOB', 42, minimum=1) == 17
    monkeypatch.setenv('REVEAL_TEST_KNOB', '0')
    assert read_env_int('REVEAL_TEST_KNOB', 42, clamp_min=1) == 1


def test_read_env_int_discloses_invalid_in_invocation_log(monkeypatch):
    monkeypatch.setenv('REVEAL_TEST_KNOB', 'bogus')
    log = InvocationLog(to_stderr=False)
    token = _LOG.set(log)
    try:
        assert read_env_int('REVEAL_TEST_KNOB', 10) == 10
        assert read_env_int('REVEAL_TEST_KNOB', 10) == 10  # deduplicated
        warnings = invocation_warnings()
        assert len(warnings) == 1
        assert warnings[0]['code'] == 'config_env_invalid'
        assert warnings[0]['source'] == 'REVEAL_TEST_KNOB'
        assert "'bogus'" in warnings[0]['message']
    finally:
        _LOG.reset(token)


def test_read_env_int_discloses_below_minimum(monkeypatch):
    monkeypatch.setenv('REVEAL_TEST_KNOB', '0')
    log = InvocationLog(to_stderr=False)
    token = _LOG.set(log)
    try:
        assert read_env_int('REVEAL_TEST_KNOB', 5000, minimum=1) == 5000
        warnings = invocation_warnings()
        assert len(warnings) == 1
        assert warnings[0]['code'] == 'config_env_invalid'
        assert '>= 1' in warnings[0]['message']
    finally:
        _LOG.reset(token)


def test_read_env_int_logs_warning_outside_invocation(monkeypatch, caplog):
    monkeypatch.setenv('REVEAL_TEST_KNOB', 'notanint')
    token = _LOG.set(None)
    try:
        with caplog.at_level(logging.WARNING, logger='reveal.utils.invocation_log'):
            assert read_env_int('REVEAL_TEST_KNOB', 8) == 8
        assert any('REVEAL_TEST_KNOB' in r.getMessage() for r in caplog.records)
    finally:
        _LOG.reset(token)


@pytest.mark.parametrize('env_var,reader', [
    ('REVEAL_MAX_WORKERS', lambda: __import__('reveal.utils.parallel', fromlist=['pool_worker_count']).pool_worker_count(4)),
    ('REVEAL_IMPORTS_CACHE_MAX_FILES', lambda: __import__('reveal.analyzers.imports.base', fromlist=['ImportsDiskCache']).ImportsDiskCache('t').max_files()),
    ('REVEAL_I002_MAX_FILES', lambda: __import__('reveal.rules.imports.I002', fromlist=['_max_graph_files'])._max_graph_files()),
    ('REVEAL_I002_CYCLE_LIMIT', lambda: __import__('reveal.rules.imports.I002', fromlist=['_cycle_detection_max_files'])._cycle_detection_max_files()),
    ('REVEAL_D005_MAX_FILES', lambda: __import__('reveal.rules.duplicates.D005', fromlist=['_max_project_files'])._max_project_files()),
    ('REVEAL_T006_MAX_FILES', lambda: __import__('reveal.rules.types.T006', fromlist=['_max_project_files'])._max_project_files()),
    ('REVEAL_STRUCTURE_CACHE_MAX_FILES', lambda: __import__('reveal.treesitter', fromlist=['_structure_cache_max_files'])._structure_cache_max_files()),
])
def test_all_six_tuning_knobs_disclose_bad_env_value(monkeypatch, env_var, reader):
    """BACK-2930: every migrated REVEAL_* integer reader records config_env_invalid on bad input."""
    monkeypatch.setenv(env_var, 'abc')
    log = InvocationLog(to_stderr=False)
    token = _LOG.set(log)
    try:
        val = reader()
        assert isinstance(val, int) and val > 0
        warnings = invocation_warnings()
        assert any(w['code'] == 'config_env_invalid' and w['source'] == env_var for w in warnings), warnings
    finally:
        _LOG.reset(token)
