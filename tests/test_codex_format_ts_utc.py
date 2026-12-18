"""codex session timestamps are formatted in UTC without the deprecated naive-UTC datetime API (removed in a future
Python; 3.12 warns on every call)."""
import warnings

from reveal.adapters.codex.handlers.sessions import _format_ts


def test_format_ts_is_utc_and_uses_no_deprecated_api():
    with warnings.catch_warnings():
        warnings.simplefilter('error', DeprecationWarning)
        assert _format_ts(0) == '1970-01-01T00:00:00Z'
        assert _format_ts(1766000000) == '2025-12-17T19:33:20Z'


def test_format_ts_keeps_failure_and_empty_answers():
    seen = []
    assert _format_ts(None) == ''
    assert _format_ts(10 ** 20, on_failure=seen.append) == str(10 ** 20)
    assert len(seen) == 1
