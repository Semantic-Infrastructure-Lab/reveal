"""depends:// is a retired spelling over the one imports:// engine (BACK-1054 slice S6, Q8).

The graph depends answers from is the imports:// engine's build (``ImportsAdapter``: its walk,
per-file extraction, cascade and caches), under depends' own scan root, file cap and extension
family, and the answer keeps depends' shapes, warnings and exit code. The exit code
contract itself (0 where imports exits 3, BACK-2181) is pinned in
tests/test_dd_call_exit_contract_back2181.py.
"""
import json
import os
import shutil
import subprocess
from pathlib import Path, PureWindowsPath

import pytest

from reveal.analyzers.imports import service as import_service

from reveal.analyzers.imports import extraction as import_extraction

from conftest import _run_reveal_direct
from reveal.adapters.imports import ImportsAdapter
from reveal.analyzers.imports.resolution import ProjectResolution
from reveal.analyzers.imports.types import ImportAnalysis, ImportExtraction, ImportGraph, ImportStatement
from reveal.utils import path_utils

pytestmark = [pytest.mark.component]


def _write(root: Path, files: dict) -> Path:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
    return root


# A Python package with two importers of core.py, one of them inside a function, plus JavaScript
# beside it (another extension family: a .py target's walk leaves it out, BACK-525 layer 4).
MIXED = {
    'pyproject.toml': '[project]\nname = "fx"\n',
    'pkg/__init__.py': '',
    'pkg/core.py': 'VALUE = 1\n',
    'pkg/a.py': 'from pkg import core\n',
    'pkg/b.py': 'def f():\n    from pkg.core import VALUE\n    return VALUE\n',
    'web/one.js': "import { x } from './two';\n",
    'web/two.js': 'export const x = 1;\n',
    'web/three.js': "import { x } from './two';\n",
    'web/four.js': "import { x } from './two';\n",
}


@pytest.fixture
def mixed(tmp_path):
    return _write(tmp_path / 'mixed', MIXED)


@pytest.fixture
def builds(monkeypatch):
    """Every imports:// engine build: (target, parse_extensions) per ``_build_graph`` call."""
    calls = []
    real = import_service.analyze

    def counting(scope, *args, **kwargs):
        calls.append((scope.focus or scope.root, scope.extensions))
        return real(scope, *args, **kwargs)

    monkeypatch.setattr(import_service, 'analyze', counting)
    return calls


def test_imports_prints_no_depends_note(mixed):
    """Negative control: the replacement spelling is not retired."""
    result = _run_reveal_direct('imports', str(mixed), '--importers', 'pkg/core.py')
    assert result.returncode == 0, result.stderr
    assert 'deprecated' not in result.stderr


class _WindowsPath(PureWindowsPath):
    """A Windows spelling the shared serializer (path_utils.to_relative_display) can resolve on any
    OS: Linux cannot produce a backslash-separated path from a real tree (BACK-2188)."""

    def expanduser(self):
        return self

    def resolve(self):
        return self

    def is_file(self):
        return False


