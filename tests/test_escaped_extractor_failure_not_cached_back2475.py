"""An exception escaping an imports extractor is never stored as if the file's content caused it (BACK-2475).

Fault injection (no natural trigger was found): a RuntimeError or MemoryError from ``extract_imports`` was

1. kept in the outline as ``_imports_failed`` but not marked uncacheable, so the structure disk cache served
   "0 imports, failed" for the unchanged file in later processes;
2. added to I007's ``skipped`` without ``on_transient``, so the project scan was kept across host requests and a
   used dependency kept reading as unused.

A failure the content did not prove (reveal's machinery, memory) is returned and disclosed, never stored.
"""
from pathlib import Path

import pytest

from reveal.analyzers.imports import base as imports_base
from reveal.rules.imports import _dep_reconciliation as dep

pytestmark = [pytest.mark.unit]


class _Exploding:
    analysis = None
    parse_failed = False

    def extract_imports(self, path):
        raise RuntimeError('injected')


@pytest.fixture
def exploding(monkeypatch):
    monkeypatch.setattr(imports_base, 'get_extractor', lambda path: _Exploding())
    monkeypatch.setattr(dep, 'get_extractor', lambda path: _Exploding(), raising=False)


def test_the_outline_marks_an_escaped_failure_uncacheable(tmp_path, exploding):
    from reveal.registry import get_analyzer
    path = tmp_path / 'm.py'
    path.write_text('import os\n\ndef f():\n    return os.sep\n', encoding='utf-8')
    analyzer = get_analyzer(str(path))(str(path))
    assert analyzer._imports_from_extractor() == []
    assert analyzer._imports_failure  # disclosed in the outline
    assert analyzer._imports_uncacheable  # and never stored as the file's answer


def test_the_dependency_scan_reports_an_escaped_failure_as_transient(tmp_path, exploding):
    (tmp_path / 'm.py').write_text('import requests\n', encoding='utf-8')
    transient = []
    scan = dep._scan_project_imports_uncached(Path(tmp_path), frozenset({'.py'}), str.lower, '.',
                                              on_transient=transient.append)
    assert scan.skipped == (str(tmp_path / 'm.py'),)
    assert transient == [str(tmp_path / 'm.py')]
