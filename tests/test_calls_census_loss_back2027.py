"""BACK-2027, BACK-3002: a directory the calls walk cannot list is named once and withholds the confidence.

The language census that weights the confidence was a second walk of the tree, so a directory could be lost to the
census alone, with the answer's own evidence whole, or to both and be counted twice. The collection's walk counts the
languages now: one walk, one event. A file target counts its own file, which no directory error reaches.
"""
import json
import os
from pathlib import Path

import pytest

from conftest import _run_reveal_direct as run
from reveal.adapters.calls import CallsAdapter, confidence
from reveal.analyzers._capability_table import calls_extraction_confidence
from reveal.utils.exclusions import exclusion_scope
from reveal.utils.path_utils import census_for_path

pytestmark = pytest.mark.component
# ?modules answers from imports ?importers and runs no calls census (BACK-1054 slice S5): its directory
# loss is the import walk's, pinned in tests/test_calls_modules_shim_back1054.py and test_calls_loss_back2011.py.
MODES = ['target=target', 'callees=caller', 'root=caller', 'rank=callers&top=1']


def _write(path, source):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding='utf-8')


def _project(root, children=1):
    (root / '.git').mkdir(parents=True)
    _write(root / 'visible.py', 'def target():\n    return 1\n\ndef caller():\n    return target()\n')
    paths = []
    for number in range(children):
        child = root / f'ruby_{number}'
        _write(child / 'domain.rb', f'def unrelated_{number}\n  1\nend\n')
        paths.append(child)
    return paths


def _deny(monkeypatch, denied, *, unknown=False):
    real, events = os.scandir, []

    def scandir(path='.'):
        if Path(path) in denied:
            events.append(Path(path))
            if unknown:
                raise PermissionError('unlocated directory denial')
            raise PermissionError(13, 'directory denial', str(path))
        return real(path)

    monkeypatch.setattr(os, 'scandir', scandir)
    return events


def _warning(data):
    warnings = [entry for entry in data['meta']['warnings'] if entry.get('unit') == 'directories']
    assert len(warnings) == 1, data['meta']
    assert 'confidence' not in data['meta']
    assert data['meta']['parse_mode'] == 'tree_sitter_partial'
    assert 'missing file population is unknown' in warnings[0]['message']
    return warnings[0]


@pytest.mark.parametrize('query', MODES)
@pytest.mark.parametrize('unknown', [False, True])
def test_a_lost_directory_is_one_event_in_every_mode(tmp_path, monkeypatch, query, unknown):
    children = _project(tmp_path)
    clean = CallsAdapter(str(tmp_path), query).get_structure()
    assert clean['meta']['confidence'] == round(
        (calls_extraction_confidence('python') + calls_extraction_confidence('ruby')) / 2, 4)
    with monkeypatch.context() as patch:
        _deny(patch, set(children), unknown=unknown)
        lost = CallsAdapter(str(tmp_path), query).get_structure()
    warning = _warning(lost)
    assert (warning['count'], warning.get('unknown_directory_events', 0)) == ((0, 1) if unknown else (1, 0))
    assert 'analysis_census' not in lost and 'analysis_traversal_failures' not in lost
    assert CallsAdapter(str(tmp_path), query).get_structure() == clean


@pytest.mark.parametrize('unknown', [False, True])
def test_many_lost_directories_are_bounded_in_display(tmp_path, monkeypatch, unknown):
    children = _project(tmp_path, children=7)
    _deny(monkeypatch, set(children), unknown=unknown)
    warning = _warning(CallsAdapter(str(tmp_path), 'target=target').get_structure())
    assert warning['count'] == (0 if unknown else 7)
    assert len(warning['directories']) == (0 if unknown else 5)
    if unknown:
        assert warning['unknown_directory_events'] == 7
    else:
        assert 'and 2 more' in warning['message']


@pytest.mark.parametrize('view', ['text', 'json', 'dot', 'projection', 'artifact'])
def test_every_public_output_discloses_the_loss_once(tmp_path, monkeypatch, view):
    root = tmp_path / 'project'
    _deny(monkeypatch, set(_project(root)))
    artifact = tmp_path / 'answer.json'
    flags = {'text': [], 'json': ['--format', 'json'], 'dot': ['--format', 'dot'],
             'projection': ['--format', 'json', '--fields', 'levels,total_callers', '--max-items', '0', '--provenance'],
             'artifact': ['--output', f'json={artifact}']}[view]
    result = run('calls', root.as_posix(), '--callers', 'target', *flags)
    assert result.returncode == 3, result.stderr  # D6: known loss is incomplete analysis
    if view in ('text', 'dot'):
        assert (result.stdout + result.stderr).count('missing file population is unknown') == 1
        if view == 'dot':
            assert result.stdout.startswith('digraph ') and 'PermissionError' not in result.stdout
        return
    data = json.loads(artifact.read_text(encoding='utf-8') if view == 'artifact' else result.stdout)
    assert data['total_callers'] == 1
    _warning(data)
    if view == 'projection':
        assert data['levels'] == [] and data['execution']['command'].startswith('reveal calls ')


@pytest.mark.parametrize('provenance', [False, True])
def test_a_warm_host_names_the_loss_and_heals(tmp_path, monkeypatch, provenance):
    pytest.importorskip('mcp')
    from reveal.mcp_server import _ToolFailure, reveal_run
    root, sibling = tmp_path / 'project', tmp_path / 'sibling'
    children = _project(root)
    _project(sibling)

    def query(target):
        response = reveal_run(['calls', target.as_posix(), '--callers', 'target', '--format', 'json',
                               *(['--provenance'] if provenance else [])])
        assert type(response) is str and not isinstance(response, _ToolFailure)
        # execution.git.dirty reads the process checkout, which other workers write to (BACK-2059)
        return {key: value for key, value in json.loads(response).items() if key != 'execution'}

    clean, sibling_clean = query(root), query(sibling)
    assert query(root) == clean
    with monkeypatch.context() as patch:
        _deny(patch, set(children))
        _warning(query(root))
        assert query(sibling) == sibling_clean
    assert query(root) == clean


def test_empty_unmeasured_and_single_file_shapes_stay_clean(tmp_path):
    empty = tmp_path / 'empty'
    empty.mkdir()
    unknown = tmp_path / 'unknown'
    _write(unknown / 'notes.txt', 'No supported source in this scope.\n')
    for root in (empty, unknown):
        result = CallsAdapter(str(root), 'target=target').get_structure()
        # No file counted: the confidence is withheld, not the 0.85 default (BACK-2106).
        assert 'confidence' not in result['meta']
        assert result['meta']['parse_mode'] == 'tree_sitter_full'
        assert not any(entry.get('unit') == 'directories' for entry in result['meta']['warnings'])
        assert confidence.language_census(str(root)) == {}
    source = tmp_path / 'single.py'
    _write(source, 'VALUE = 1\n')
    assert census_for_path(source, [], True).per_language == {'python': 1}
    assert confidence.language_census(str(source)) == {'python': 1}
    assert confidence.language_census(str(tmp_path / 'missing')) == {}


def test_a_file_that_cannot_be_counted_is_no_lost_directory(tmp_path, monkeypatch):
    source = tmp_path / 'single.py'
    _write(source, 'VALUE = 1\n')

    def fail(*args, **kwargs):
        raise PermissionError(13, 'controlled non-enumeration file/stat/config failure', str(source))
    monkeypatch.setattr(confidence, 'census_for_path', fail)
    assert confidence.language_census(str(source)) == {}
    result = confidence.build_meta(str(source))
    # The fallback census is empty, so no figure is measured for this scope (BACK-2106).
    assert result['confidence'] is None and result['parse_mode'] == 'tree_sitter_full'
    assert not any(entry.get('unit') == 'directories' for entry in result['warnings'])


def test_an_excluded_or_noise_directory_is_no_loss(tmp_path, monkeypatch):
    root = tmp_path / 'project'
    children = _project(root)
    noise = root / 'node_modules'
    _write(noise / 'hidden.py', 'VALUE = 1\n')
    with exclusion_scope(root, ['ruby_0']):
        clean = CallsAdapter(str(root), 'target=target').get_structure()
        events = _deny(monkeypatch, {*children, noise})
        assert CallsAdapter(str(root), 'target=target').get_structure() == clean
        assert not events
