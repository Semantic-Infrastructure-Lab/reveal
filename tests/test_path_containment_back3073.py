"""The import graph's containment test answers as ``Path.relative_to`` does, without building a path per parent
(BACK-3073: ``overview`` spent half of a 223 s run in it)."""
from itertools import product
from pathlib import Path

import pytest

from reveal.analyzers.imports import resolution
from reveal.analyzers.imports.types import ImportGraph, is_under

pytestmark = pytest.mark.unit

ROOT = Path.cwd().anchor
PATHS = [Path(p) for p in ('.', 'a', 'a/b', 'a/b/c', 'ab', 'ab/c', 'A/b', '..', '../a', ROOT, f'{ROOT}a', f'{ROOT}a/b',
                           f'{ROOT}ab')]


def _by_relative_to(path, directory):
    try:
        path.relative_to(directory)
        return True
    except ValueError:
        return False


@pytest.mark.parametrize('path,directory', list(product(PATHS, PATHS)), ids=str)
def test_containment_agrees_with_relative_to(path, directory):
    assert is_under(path, directory) is _by_relative_to(path, directory)
    assert resolution.path_is_under(path, directory) is _by_relative_to(path, directory)


def test_the_outside_count_is_computed_once_per_root(monkeypatch):
    graph = ImportGraph(dependencies={Path('r/a'): {Path('r/b'), Path('s/c')}})
    assert graph.outside_root_edges(Path('r')) == 1
    monkeypatch.setattr('reveal.analyzers.imports.types.is_under', lambda *a: pytest.fail('recounted'))
    assert graph.outside_root_edges(Path('r')) == 1
