"""BACK-2440: `imports PATH --external` and `--unused` read PATH's own files, not the whole project.

Both answer from the statements of the files under the path, yet built and resolved the project's
whole import graph (28 s for 115 VS Code files) and reported facts about files outside it. They now
use the focused build (BACK-2565) and say nothing about the rest: no ``has_cycles``, which needs the
whole graph, and every count is of the path's files.
"""
import json

import pytest

from reveal.adapters.imports import ImportsAdapter
from reveal.analyzers.imports import service

from conftest import _run_reveal_direct

VIEWS = ('external', 'unused')
WHOLE_SCAN_KEYS = {'has_cycles', 'cycles_lazy', 'files_failed_outside_target_count'}


@pytest.fixture
def project(tmp_path):
    """pkg/sub imports a sibling module, a third-party package and an unused one; outside it are a
    cycle, a file that does not parse, a shell script and a language with no unused detection."""
    files = {
        'pyproject.toml': '[project]\nname = "pkg"\n',
        'pkg/__init__.py': '',
        'pkg/a.py': 'import pkg.b\nX = pkg.b\n',
        'pkg/b.py': 'import pkg.a\nY = pkg.a\n',
        'pkg/broken.py': 'def (:\nimport os\n',
        'pkg/run.sh': '#!/bin/sh\necho hi\n',
        'pkg/lib.c': '#include "x.h"\nint f(void) { return 1; }\n',
        'pkg/sub/__init__.py': '',
        'pkg/sub/m.py': 'import json\nimport requests\nfrom pkg import a\nprint(requests, a)\n',
        'pkg/sub/tool.sh': '#!/bin/sh\necho hi\n',
    }
    for rel, text in files.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
    return tmp_path.resolve()


def _answer(path, view):
    return json.loads(json.dumps(ImportsAdapter(str(path), view).get_structure()))


@pytest.fixture
def extracted(monkeypatch):
    """Names of the files each build extracted."""
    names = []
    real = service._process_extracted_files

    def spy(analysis, collected, candidates, *rest):
        names.append(sorted(p.name for p in candidates))
        return real(analysis, collected, candidates, *rest)
    monkeypatch.setattr(service, '_process_extracted_files', spy)
    return names


@pytest.mark.component
@pytest.mark.parametrize('view', VIEWS)
def test_only_the_paths_files_are_read(project, extracted, view):
    _answer(project / 'pkg' / 'sub', view)
    assert extracted == [['__init__.py', 'm.py', 'tool.sh']]


@pytest.mark.component
def test_the_default_listing_still_reads_the_whole_project(project, extracted):
    answer = _answer(project / 'pkg' / 'sub', '')
    assert 'broken.py' in extracted[0]
    assert answer['meta']['has_cycles'] is None  # not determined: broken.py could hide a cycle (BACK-2439)


@pytest.mark.component
def test_rows_still_resolve_against_the_whole_project(project):
    external = _answer(project / 'pkg' / 'sub', 'external')
    assert [row['package'] for row in external['external_packages']] == ['requests']
    assert external['internal_imports'] == 1  # `from pkg import a` reaches a file above the path
    unused = _answer(project / 'pkg' / 'sub', 'unused')
    assert [row['unused_names'] for row in unused['unused']] == [['json']]


@pytest.mark.component
@pytest.mark.parametrize('view', VIEWS)
def test_metadata_is_about_the_path(project, view):
    meta = _answer(project / 'pkg' / 'sub', view)['meta']
    assert not WHOLE_SCAN_KEYS & set(meta)
    assert meta['scanned_files'] == 2
    assert meta['unsupported_extensions'] == {'.sh': 1}
    assert meta['unused_not_checked_extensions'] == {}
    assert meta['extraction_diagnostics'] == {} and meta['files_failed_count'] == 0
    assert set(meta['capability_tier']['by_language']) == {'python'}


@pytest.mark.component
@pytest.mark.parametrize('view', VIEWS)
def test_a_failure_under_the_path_is_still_disclosed(project, view):
    meta = _answer(project / 'pkg', view)['meta']
    assert meta['files_failed_count'] == 1
    assert 'parse_recovered' in {w['type'] for w in meta['warnings']}


@pytest.mark.component
@pytest.mark.disk_cache
@pytest.mark.parametrize('view', VIEWS)
def test_a_cached_whole_build_gives_the_same_answer(project, tmp_path_factory, monkeypatch, view):
    """A stored whole-project build answers a focused request; its wider facts must not show."""
    monkeypatch.setenv('REVEAL_CACHE_DIR', str(tmp_path_factory.mktemp('cache')))
    alone = _answer(project / 'pkg' / 'sub', view)
    monkeypatch.setenv('REVEAL_CACHE_DIR', str(tmp_path_factory.mktemp('cache')))
    ImportsAdapter(str(project / 'pkg' / 'sub'), '').get_structure()
    assert _answer(project / 'pkg' / 'sub', view) == alone


@pytest.mark.component
def test_a_path_only_build_serves_no_graph_view(project):
    adapter = ImportsAdapter(str(project / 'pkg' / 'sub'), 'external')
    adapter.get_structure()
    assert adapter.get_view('unused')['count'] == 1
    with pytest.raises(ValueError, match='whole graph'):
        adapter.get_view('circular')


@pytest.mark.component
def test_the_cli_answers_the_same_path_only_metadata(project):
    run = _run_reveal_direct('imports', str(project / 'pkg' / 'sub'), '--external', '--format', 'json')
    assert run.returncode == 0, run.stderr
    assert not WHOLE_SCAN_KEYS & set(json.loads(run.stdout)['meta'])


@pytest.mark.component
@pytest.mark.parametrize('view', VIEWS)
def test_a_flag_about_edges_is_refused_where_none_are_counted(project, view):
    run = _run_reveal_direct('imports', str(project / 'pkg' / 'sub'), f'--{view}', '--lazy', 'only')
    assert run.returncode == 2 and "'lazy' is not read by this answer" in run.stderr
    assert _run_reveal_direct('imports', str(project / 'pkg' / 'sub'), '--lazy', 'only').returncode in (0, 3)
