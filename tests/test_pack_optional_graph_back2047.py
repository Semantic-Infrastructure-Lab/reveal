"""Pack keeps a native incomplete optional graph and names the loss (BACK-2047, restated by BACK-2666).

BACK-2047 rejected it to the advisory name-heuristic fallback. COMMAND_MODEL "Degraded input" (2026-11-16):
partial input is disclosed as incomplete, never discarded, so Pack ranks by the files the graph read."""
import json
import os
from pathlib import Path

import pytest

from conftest import _run_reveal_direct as run
from reveal.adapters import pack
from reveal.analyzers.imports import service as import_service
from reveal.analyzers.imports.diagnostics import integrity_warnings

pytestmark = pytest.mark.component


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode('utf-8'))  # sizes below are LF byte counts on every platform
    return path


@pytest.fixture
def project(tmp_path):
    root = tmp_path / 'project'
    write(root / 'core' / 'worker.py', 'def execute():\n    return 1\n')
    write(root / 'included' / 'helper.py', 'from core import worker\n')
    return root


@pytest.fixture
def observed(monkeypatch):
    state = {'active': False, 'denied': None, 'unknown': False, 'builds': [], 'events': []}
    real_build, real_scan = import_service.analyze, os.scandir
    monkeypatch.setenv('REVEAL_DISK_CACHE', '0')
    monkeypatch.setenv('REVEAL_MAX_WORKERS', '1')

    def build(scope, *args, **kwargs):
        state['active'] = True
        try:
            result = real_build(scope, *args, **kwargs)
            state['builds'].append({'graph': result.analysis.graph, 'scanned': result.analysis.scanned_files,
                                    'warnings': integrity_warnings(result.analysis, scope.root),
                                    'failed': list(result.analysis.files_failed)})
            return result
        finally:
            state['active'] = False

    def scandir(path):
        if state['active'] and Path(path) == state['denied']:
            state['events'].append(Path(path))
            if state['unknown']:
                raise PermissionError('actual unlocated optional Pack graph source loss')
            raise PermissionError(13, 'actual optional Pack graph source loss', str(path))
        return real_scan(path)

    monkeypatch.setattr(import_service, 'analyze', build)
    monkeypatch.setattr(os, 'scandir', scandir)
    return state


def configure(root, observed, loss):
    if loss in ('child', 'named-root', 'unknown-root', 'combined-known', 'combined-unknown'):
        observed['denied'] = root if loss.endswith('root') else root / 'included'
    observed['unknown'] = loss in ('unknown-root', 'combined-unknown')
    if loss in ('parse', 'combined-known', 'combined-unknown'):
        write(root / 'bad.py', 'this is !!! invalid python\nimport os\n')


def assert_native_loss(observed, loss):
    assert len(observed['builds']) == 1
    native = observed['builds'][0]
    assert native['graph'] is not None and native['warnings']
    types = {warning['type'] for warning in native['warnings']}
    if loss in ('parse', 'combined-known', 'combined-unknown'):
        assert native['failed'] and 'parse_recovered' in types
    if loss != 'parse':
        assert observed['events'] == [observed['denied']]
        directory = next(w for w in native['warnings'] if w.get('unit') == 'directories')
        assert directory['count'] == (0 if observed['unknown'] else 1)
        if observed['unknown']:
            assert directory['unknown_directory_events'] == 1
    return native


@pytest.mark.parametrize('loss', ['child', 'named-root', 'unknown-root', 'parse', 'combined-known', 'combined-unknown'])
@pytest.mark.parametrize('with_sink', [False, True])
def test_existing_graph_pair_rejects_native_partial_input_without_new_protocol(project, observed, loss, with_sink):
    configure(project, observed, loss)
    failures, lost = [], []
    graph, scanned = pack._build_pack_import_graph(project, failures if with_sink else None,
                                                   losses=lost if with_sink else None)
    native = assert_native_loss(observed, loss)
    assert graph is native['graph'] and scanned is native['scanned'], 'the partial graph is kept (BACK-2666)'
    if with_sink:
        # The loss reaches the answer through the analysis it came from, not as relevance text.
        assert failures == [] and len(lost) == 1
        assert integrity_warnings(lost[0], project.resolve()) == native['warnings']


@pytest.mark.parametrize('helper', ['fan-in', 'relevance'])
def test_existing_numeric_helpers_fall_back_with_one_native_graph_build(project, observed, helper):
    configure(project, observed, 'child')
    failures, lost = [], []
    scores = (pack._fetch_fan_in(project, failures, losses=lost) if helper == 'fan-in'
              else pack._compute_graph_relevance(project, 'worker', failures, losses=lost))
    native = assert_native_loss(observed, 'child')
    # Scores come from the partial graph: core/worker.py, its importer under the lost 'included' unread.
    worker = str((project / 'core' / 'worker.py').resolve())
    assert set(scores) == {str(f) for f in native['scanned']} == {worker}
    assert scores[worker] == (0 if helper == 'fan-in' else 1.0)
    assert failures == [] and len(lost) == 1 and integrity_warnings(lost[0], project.resolve()) == native['warnings']


def _assert_public_pack_view(project, observed, view):
    configure(project, observed, 'child')
    if view == 'uri-json':
        args = ['pack://' + str(project) + '?architecture=true', '--format', 'json']
    else:
        args = ['pack', str(project), '--architecture']
        if view == 'cli-json':
            args += ['--format', 'json']
    response = run(*args)
    native = assert_native_loss(observed, 'child')
    # BACK-2666: the kept graph's loss is a named loss, so the answer is incomplete.
    assert response.returncode == 3, (response.stdout, response.stderr)
    if view.endswith('json'):
        data = json.loads(response.stdout)
        assert data['type'] == 'pack' and data['meta']['total_candidates'] == data['meta']['selected'] == 2
        assert sorted((row['size'], row['lines'], row['tokens_approx']) for row in data['files']) == [(24, 1, 6), (28, 2, 7)]
        # worker.py's only importer is under the lost directory; helper.py is not in the partial graph.
        assert all(row['fan_in'] == 0 and row['graph_relevance'] == 0 for row in data['files'])
        (loss,) = [w for w in data['meta']['warnings'] if w.get('unit') == 'directories']
        assert loss['type'] == 'analysis_incomplete' and loss['directories'] == ['included']
        assert 'relevance_warning' not in data['meta']
        warning = loss['message']
    else:
        assert 'Selected 2 of 2 files' in response.stdout
        warning = response.stdout
        assert 'not computed completely' not in response.stdout + response.stderr
    assert native['warnings'][0]['message'] in warning and 'Optional import graph is incomplete' in warning
    assert 'heuristics and recency' not in warning


@pytest.mark.parametrize('view', ['cli-json', 'cli-text'])
def test_public_pack_retains_healthy_primary_measurements_and_advisory_outcome(project, observed, view):
    _assert_public_pack_view(project, observed, view)


@pytest.mark.until_cut
def test_public_pack_uri_retains_healthy_primary_measurements_and_advisory_outcome(project, observed):
    _assert_public_pack_view(project, observed, 'uri-json')


def test_both_requested_signals_keep_existing_two_builds_and_deduplicate_original_causes(project, observed):
    configure(project, observed, 'combined-known')
    result = pack.PackAdapter(str(project), 'architecture=true&focus=worker').get_structure()
    assert len(observed['builds']) == 2 and observed['events'] == [project / 'included'] * 2
    assert all(len(native['warnings']) == 2 for native in observed['builds'])
    assert result['meta']['total_candidates'] == result['meta']['selected'] == 3
    # Both signals read the partial graph: the focus seed core/worker.py is relevant, nothing has an importer left.
    assert all(row['fan_in'] == 0 for row in result['files'])
    assert {row['relative']: row['graph_relevance'] for row in result['files']} == {
        'core/worker.py': 1.0, 'bad.py': 0.0, 'included/helper.py': 0.0}
    # Two builds, one loss each: named once. The recovered file is named in one parse_recovered warning.
    meta_warnings = result['meta']['warnings']
    messages = '\n'.join(w['message'] for w in meta_warnings)
    for entry in observed['builds'][0]['warnings']:
        if entry['type'] == 'parse_recovered':
            (recovered,) = [w for w in meta_warnings if w['type'] == 'parse_recovered']
            assert [Path(f).name for f in recovered['files']] == ['bad.py']
        else:
            assert messages.count(entry['message']) == 1
    assert 'relevance_warning' not in result['meta']


@pytest.mark.parametrize('empty_graph', [False, True])
def test_healthy_graph_and_scanned_objects_retain_exact_pair_identity(project, observed, empty_graph):
    if empty_graph:
        (project / 'included' / 'helper.py').write_text('VALUE=1\n', encoding='utf-8')
    failures = []
    graph, scanned = pack._build_pack_import_graph(project, failures)
    native, = observed['builds']
    assert graph is native['graph'] and scanned is native['scanned']
    assert len(scanned) == 2 and native['warnings'] == [] and failures == []
    assert (graph.get_import_count() == 0) is empty_graph


def test_no_seed_and_unrequested_focus_do_not_manufacture_failure(project, observed):
    failures = []
    assert pack._compute_graph_relevance(project, None, failures) == {} and observed['builds'] == []
    assert pack._compute_graph_relevance(project, 'no_matching_seed', failures) == {}
    assert len(observed['builds']) == 1 and failures == [] and observed['events'] == []


def test_existing_raised_construction_failure_keeps_typed_cause_and_pair(project, monkeypatch):
    def failed(*args, **kwargs):
        raise RuntimeError('controlled existing construction failure')
    monkeypatch.setattr(import_service, 'analyze', failed)
    failures = []
    assert pack._build_pack_import_graph(project, failures) == (None, set())
    assert failures == ['RuntimeError: controlled existing construction failure']
    result = pack.PackAdapter(str(project), 'architecture=true').get_structure()
    assert result['meta']['selected'] == 2 and failures[0] in result['meta']['relevance_warning']


def _assert_specialized_tool_and_text_share_the_signals(project, observed, request):
    pytest.importorskip('mcp')
    from reveal.mcp_server import reveal_pack
    configure(project, observed, 'child')
    specialized = reveal_pack(str(project), architecture=True, focus='worker', content=False)
    assert type(specialized) is str and 'Selected 2 of 2 files' in specialized
    # Binding (BACK-2045): the specialized tool builds the requested signals like the others
    # and names the optional loss; its text layout is otherwise unchanged.
    assert len(observed['builds']) == 2 and specialized.count('Optional import graph is incomplete') == 1
    observed['builds'].clear()
    observed['events'].clear()
    response = run(*request)
    assert len(observed['builds']) == 1 and observed['events'] == [project / 'included']
    # BACK-2666: the loss is a named warning of the answer (exit 3), printed once with the pack, not an advisory.
    assert response.returncode == 3 and 'Selected 2 of 2 files' in response.stdout
    assert response.stdout.count('directory enumeration') == 1 and 'directory enumeration' not in response.stderr


def test_specialized_mcp_and_cli_text_share_the_declared_signals(project, observed):
    _assert_specialized_tool_and_text_share_the_signals(project, observed, ['pack', str(project), '--architecture'])


@pytest.mark.until_cut
def test_specialized_mcp_and_uri_text_share_the_declared_signals(project, observed):
    _assert_specialized_tool_and_text_share_the_signals(project, observed,
                                                        ['pack://' + str(project) + '?architecture=true'])
