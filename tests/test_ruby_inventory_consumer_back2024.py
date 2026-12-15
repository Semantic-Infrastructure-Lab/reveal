"""Cached Ruby classification loss replays once into each Depends consumer."""
import json
import os
from pathlib import Path

import pytest

from reveal.analyzers.imports import build_cache

from conftest import _run_reveal_direct as run
from reveal.adapters import depends
from reveal.adapters.imports import ImportsAdapter
from reveal.analyzers.imports import generic, service
from reveal.analyzers.imports.resolution import ProjectResolver

pytestmark = pytest.mark.component


@pytest.fixture(autouse=True)
def _cold_build(monkeypatch):
    """The loss is injected between two builds of one tree; a disk-cached clean graph would hide it.
    ci-local.sh runs the cache off and CI on (BACK-2056), and depends builds through the engine's
    disk graph cache since BACK-1054 S6."""
    monkeypatch.setenv('REVEAL_DISK_CACHE', '0')


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')
    return path


def ruby(root, *, roots=1):
    (root / '.git').mkdir(parents=True)
    write(root / 'Gemfile.lock', 'GEM\n  specs:\n    external_gem (1.0.0)\n')
    write(root / 'lib' / 'known_local.rb', 'module KnownLocal\nend\n')
    cores = []
    for index in range(roots):
        core = root / ('core' if roots == 1 else f'core{index}')
        write(core / (core.name + '.gemspec'), '# filename inventory, not parsed Ruby DSL\n')
        write(core / 'lib' / f'spree{index}' / 'existing.rb', 'module Existing\nend\n')
        cores.append(core)
    consumer = write(root / 'api' / 'consumer.rb',
                     'require "spree0/missing"\nrequire "external_gem"\n'
                     'require "another_unknown"\nrequire "known_local/missing"\nrequire_relative "local"\n')
    local = write(root / 'api' / 'local.rb', 'module Local\nend\n')
    return consumer, local, cores


def fault(monkeypatch, root, cores, mode, *, unknown=False):
    state = {'manifest': False, 'events': [], 'main': [], 'loads': []}
    real_manifests = generic.load_path_manifests
    real_scandir = os.scandir
    real_iterdir = Path.iterdir
    real_discover = service.discover
    real_load = ProjectResolver._build_load_path_roots

    def manifests(*args, **kwargs):
        previous = state['manifest']; state['manifest'] = True
        try:
            return real_manifests(*args, **kwargs)
        finally:
            state['manifest'] = previous

    def fail(path):
        state['events'].append(str(path))
        if unknown:
            raise PermissionError('controlled unlocated Ruby inventory consumer loss')
        raise PermissionError(13, 'controlled Ruby inventory consumer loss', str(path))

    def scandir(path):
        if mode == 'manifest' and state['manifest'] and Path(path) in cores:
            fail(path)
        return real_scandir(path)

    def iterdir(path):
        if mode == 'lib' and path in {core / 'lib' for core in cores}:
            fail(path)
        return real_iterdir(path)

    def discover(scope):
        files = real_discover(scope)
        state['main'].append(files)
        return files

    def load(*args, **kwargs):
        roots = real_load(*args, **kwargs); state['loads'].append(roots)
        return roots

    monkeypatch.setattr(generic, 'load_path_manifests', manifests)
    monkeypatch.setattr(os, 'scandir', scandir)
    monkeypatch.setattr(Path, 'iterdir', iterdir)
    monkeypatch.setattr(service, 'discover', discover)
    monkeypatch.setattr(ProjectResolver, '_build_load_path_roots', staticmethod(load))
    return state


def warning(result):
    entries = [entry for entry in result.get('meta', {}).get('warnings', [])
               if entry.get('type') == 'analysis_incomplete' and entry.get('unit') == 'directories']
    assert len(entries) == 1
    return entries[0]


# imports --importers is the current route; depends:// answers until the cut (differences accepted in BACK-2944:
# exit 3 on a partial scan, no _meta.confidence or undercount_possible, a dot answer's warning on stderr).
ROUTES = ['imports', pytest.param('depends', marks=pytest.mark.until_cut)]


def healthy_main(state, cores):
    assert state['main'] and all(not files.traversal_failures for files in state['main'])
    assert state['loads'] and all(set(core / 'lib' for core in cores) <= set(roots) for roots in state['loads'])


@pytest.mark.parametrize('prefill', ['pair_helper', 'imports'])
@pytest.mark.parametrize('mode', ['manifest', 'lib'])
def test_cached_inventory_failure_prefilled_by_another_consumer_reaches_depends(tmp_path, monkeypatch, prefill, mode):
    root = tmp_path / 'affected'; _, target, cores = ruby(root)
    state = fault(monkeypatch, root, cores, mode)
    if prefill == 'pair_helper':
        local, external = generic._ruby_gem_inventory(root)
        assert isinstance(local, frozenset) and isinstance(external, frozenset)
        assert 'external_gem' in external
    else:
        imports = ImportsAdapter(str(root)).get_structure()
        records = [row for rows in imports['files'].values() for row in rows]
        assert next(row for row in records if row['module'] == 'spree0/missing')['classification'] == 'unresolved'
    before = generic._ruby_gem_inventory.cache_info()
    actual_errors = len(state['events']); assert actual_errors == 1
    result = depends.DependsAdapter(str(target)).get_structure()
    after = generic._ruby_gem_inventory.cache_info()
    assert after.misses == before.misses and after.hits > before.hits
    assert len(state['events']) == actual_errors  # only cache hits during Depends classification
    assert result['count'] == 1  # observed relative edge survives
    assert warning(result)['count'] == 1
    assert result['undercount_possible'] and result['_meta']['confidence'] == 'reduced'
    assert result['metadata']['scan_budget']['exact'] is True
    healthy_main(state, cores)


def test_two_real_unknown_events_replay_once_per_root_across_statements_and_builds(tmp_path, monkeypatch):
    root = tmp_path / 'affected'; _, target, cores = ruby(root, roots=2)
    state = fault(monkeypatch, root, cores, 'manifest', unknown=True)
    generic._ruby_gem_inventory(root)
    assert len(state['events']) == 2
    first = depends.DependsAdapter(str(target))
    for owner in (first, first, depends.DependsAdapter(str(target))):
        result = owner.get_structure()
        assert len(state['events']) == 2
        entry = warning(result)
        assert entry['count'] == 0 and entry['unknown_directory_events'] == 2
        assert len(owner._graph.traversal_failures) == 2
        assert all(path is None for path, _ in owner._graph.traversal_failures)
        assert result['metadata']['scan_budget']['exact'] is True
    healthy_main(state, cores)


@pytest.mark.parametrize('route', ROUTES)
@pytest.mark.parametrize('view', ['text', 'json', 'dot', 'artifact', 'provenance'])
@pytest.mark.parametrize('mode', ['manifest', 'lib'])
def test_public_inventory_loss_views_retain_risk_and_healthy_source_budget(tmp_path, monkeypatch, view, mode, route):
    root = tmp_path / 'affected'; _, target, cores = ruby(root)
    state = fault(monkeypatch, root, cores, mode)
    artifact = tmp_path / 'inventory.json'
    resource = root if view == 'dot' else target
    flags = []
    if view in {'json', 'provenance'}:
        flags += ['--format', 'json']
    if view == 'provenance':
        flags += ['--provenance']
    if view == 'artifact':
        flags += ['--output', f'json={artifact}'] if route == 'imports' else ['--also-json', str(artifact)]
    if route == 'imports':
        argv = ['imports', resource, '--importers', *(['--format', 'dot'] if view == 'dot' else [])]
    else:
        argv = [f'depends://{resource}' + ('?format=dot' if view == 'dot' else '')]
    response = run(*argv, *flags)
    assert response.returncode == (3 if route == 'imports' else 0)
    healthy_main(state, cores)
    if view in {'json', 'provenance', 'artifact'}:
        result = json.loads(artifact.read_text(encoding='utf-8') if view == 'artifact' else response.stdout)
        assert warning(result)['count'] == 1
        if route == 'imports':
            assert result['meta']['scan_budget']['exact'] is True
        else:
            assert result['metadata']['scan_budget']['exact'] is True
            assert result['undercount_possible'] and result['_meta']['confidence'] == 'reduced'
        if view == 'provenance':
            assert result['execution']['command']
    else:
        said = response.stderr if (route, view) == ('imports', 'dot') else response.stdout
        assert said.count('identified directory enumeration(s) failed') == 1
        assert 'PermissionError' in said
        if view == 'dot':
            assert response.stdout.startswith('digraph modules {\n' if route == 'imports' else 'digraph depends {\n')
            if route == 'depends':
                assert any(line.lstrip().startswith('//') and 'PermissionError' in line for line in said.splitlines())
            else:
                assert '"api/consumer.rb" -> "api/local.rb";' in response.stdout
        elif route == 'imports':
            # The replacement does not call the count "observed": its warning stands above the count.
            assert response.stdout.index('directory enumeration') < response.stdout.index('Importers of local.rb: 1')
        else:
            assert 'observed' in response.stdout


@pytest.mark.parametrize('route', ROUTES)
@pytest.mark.parametrize('provenance', [False, True])
def test_normal_decorated_requests_repair_without_clears_and_keep_sibling_exact(tmp_path, monkeypatch, provenance,
                                                                               route):
    pytest.importorskip('mcp')
    from reveal.mcp_server import _ToolFailure, reveal_query, reveal_run
    root = tmp_path / 'affected'; _, target, cores = ruby(root)
    _, sibling, _ = ruby(tmp_path / 'sibling')
    def query(path):
        if route == 'depends':
            result = reveal_query(f'depends://{path}', provenance=provenance)
        else:
            flags = ['--format', 'json', '--provenance'] if provenance else []
            result = reveal_run(['imports', str(path), '--importers', *flags])
        assert type(result) is str and not isinstance(result, _ToolFailure)
        return result
    def stable(text):
        # execution.git.dirty reads the process checkout, which other workers write to (BACK-2059)
        if not provenance:
            return text
        return {key: value for key, value in json.loads(text).items() if key != 'execution'}
    clean = query(target); baseline_sibling = query(sibling)
    assert 'directory enumeration' not in clean and 'consumer.rb' in clean
    # depends answers from the imports engine (BACK-1054 S6), whose validated memo would serve the
    # clean build on an unchanged tree: the fault has to reach a cold build.
    build_cache._GRAPH_MEMO.clear()
    with monkeypatch.context() as context:
        fault(context, root, cores, 'manifest')
        lost = query(target)
        assert 'directory enumeration' in lost
        assert stable(query(sibling)) == stable(baseline_sibling)
    assert stable(query(target)) == stable(clean)


def test_imports_annotation_scope_stays_explicit_unresolved_without_graph_loss_adoption(tmp_path, monkeypatch):
    root = tmp_path / 'affected'; _, _, cores = ruby(root)
    fault(monkeypatch, root, cores, 'manifest')
    result = ImportsAdapter(str(root)).get_structure()
    records = [row for rows in result['files'].values() for row in rows]
    assert next(row for row in records if row['module'] == 'spree0/missing')['classification'] == 'unresolved'
    # BACK-1054: imports:// resolves through the cascade now, which reads the gem manifests for its
    # load-path roots as depends:// does, so the unreadable manifest is resolution loss it discloses.
    assert any(entry.get('unit') == 'directories' for entry in result.get('meta', {}).get('warnings', []))


def test_absent_marker_keeps_unknown_and_pair_facade_preserves_cache_controls(tmp_path):
    from reveal.analyzers.imports.types import ImportStatement
    root = tmp_path / 'unmarked'; root.mkdir()
    stmt = ImportStatement(root / 'consumer.rb', 1, 'unknown_name', [], False, 'require')
    assert generic.RubyImportExtractor().is_intra_project_import(stmt, root) is None
    pair = generic._ruby_gem_inventory(root)
    assert pair == (frozenset(), frozenset())
    assert pair[0] == frozenset() and pair[1] == frozenset()
    assert generic._ruby_gem_inventory.cache_parameters() == {'maxsize': None, 'typed': False}
    assert callable(generic._ruby_gem_inventory.cache_clear)
