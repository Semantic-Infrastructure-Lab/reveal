"""Contracts retains actual required traversal loss before rendering and projection."""
import copy
import json
import os
from pathlib import Path

import pytest

from conftest import _run_reveal_direct
from reveal.adapters import contracts
from reveal.adapters.ast import analysis
from reveal.mcp_server import _ToolFailure, reveal_run
from reveal.utils.results import AnalysisCompleteness


SOURCES = {
    'py': ('from abc import ABC\nclass Hidden(ABC):\n    pass\n', 'VALUE = 1\n'),
    'go': ('package p\ntype Hidden interface { Go() }\n', 'package p\ntype Plain struct { Value int }\n'),
    'rs': ('trait Hidden { fn go(&self); }\n', 'struct Plain;\n'),
}


def make_tree(root, extension='py', survives=True, *, mixed=False, child='included_child'):
    hidden = root / child
    hidden.mkdir(parents=True)
    source, plain = SOURCES[extension]
    (hidden / ('hidden.' + extension)).write_text(source, encoding='utf-8')
    visible = source.replace('Hidden', 'Visible') if survives else plain
    if extension == 'rs' and survives:
        visible = 'struct Visible;\nimpl External for Visible { fn go(&self) {} }\n'
    (root / ('visible.' + extension)).write_text(visible, encoding='utf-8')
    if mixed:
        (root / 'constant.py').write_text('VALUE = 1\n', encoding='utf-8')
    return hidden


def lose_child(monkeypatch, root, mode, *, unknown=False, child='included_child'):
    active = []
    attempts = []
    real_scandir = os.scandir
    real_shared = analysis._walk_code_files
    real_native = contracts._collect_files
    real_activation = contracts._has_files

    def shared(*args, **kwargs):
        active.append('shared')
        try:
            yield from real_shared(*args, **kwargs)
        finally:
            active.pop()

    def native(*args, **kwargs):
        active.append('native')
        try:
            return real_native(*args, **kwargs)
        finally:
            active.pop()

    def activation(*args, **kwargs):
        active.append('activation')
        try:
            return real_activation(*args, **kwargs)
        finally:
            active.pop()

    def scandir(path):
        # 'all' covers all source populations; the independent coverage census stays healthy.
        if active and (mode == 'all' or active[-1] == mode) and Path(path).resolve() == (root / child).resolve():
            attempts.append((str(path), active[-1] if active else 'other'))
            if unknown:
                raise PermissionError('controlled Contracts unknown directory loss')
            raise PermissionError(13, 'controlled Contracts directory loss', str(path))
        return real_scandir(path)

    monkeypatch.setattr(analysis, '_walk_code_files', shared)
    monkeypatch.setattr(contracts, '_collect_files', native)
    monkeypatch.setattr(contracts, '_has_files', activation)
    monkeypatch.setattr(os, 'scandir', scandir)
    return attempts


def directory_warning(result):
    warnings = [w for w in result['meta']['warnings'] if w.get('type') == 'analysis_incomplete']
    assert len(warnings) == 1
    return warnings[0]


@pytest.mark.parametrize('extension,mode', [('py', 'shared'), ('py', 'activation'), ('py', 'all'), ('go', 'native'), ('rs', 'native')])
@pytest.mark.parametrize('survives', [False, True])
def test_actual_owned_loss_classifies_domain_rows_and_same_owner_repairs(tmp_path, monkeypatch, extension, mode, survives):
    root = tmp_path / 'root'
    make_tree(root, extension, survives)
    owner = contracts.ContractsAdapter(str(root))
    clean = owner.get_structure()
    with monkeypatch.context() as context:
        attempts = lose_child(context, root, mode)
        lost = owner.get_structure()
    assert attempts
    if mode == 'all':
        assert lost['coverage']['total_code_files'] == 2
    # Activation can lose language discovery while the later Python collection recovers Hidden.
    recovered_observation = mode == 'activation'
    # The visible file is analyzed input whether or not it holds a contract, so the loss is incomplete, never failed
    # (COMMAND_MODEL 'Total loss', Scott 2026-12-16, BACK-3019).
    assert owner.execution_facts(lost).completeness is AnalysisCompleteness.INCOMPLETE
    if recovered_observation and not survives:
        assert lost['abstract_classes'][0]['name'] == 'Hidden'
    warning = directory_warning(lost)
    assert warning['count'] == 1 and warning['unit'] == 'directories'
    assert warning['directories'] == ['included_child']
    assert 'missing file population is unknown' in warning['message']
    assert 'confidence' not in lost['meta']
    assert lost['meta']['parse_mode'] == clean['meta']['parse_mode'] == 'ast+tree_sitter'
    assert not any(key.startswith('_traversal') for key in lost)
    assert owner.get_structure() == clean
    assert clean['meta']['confidence'] == 0.7
    if extension == 'rs' and survives:
        assert lost['total_contracts'] == 0
        assert lost['implementers'][0]['name'] == 'Visible'


@pytest.mark.parametrize('survives', [False, True])
def test_public_text_json_and_mcp_share_required_loss_policy(tmp_path, monkeypatch, survives):
    root = tmp_path / 'root'
    _check_public_loss_policy(tmp_path, monkeypatch, ['contracts', str(root)],
                              lambda: reveal_run(['contracts', root.as_posix()]), survives)


def _check_public_loss_policy(tmp_path, monkeypatch, argv, call_tool, survives):
    root = tmp_path / 'root'
    make_tree(root, 'go', survives)
    attempts = lose_child(monkeypatch, root, 'native')
    machine = _run_reveal_direct(*argv, '--format', 'json', '--provenance')
    result = json.loads(machine.stdout)
    assert machine.returncode == 3
    assert directory_warning(result)['count'] == 1
    assert 'confidence' not in result['meta']
    text = _run_reveal_direct(*argv)
    assert text.returncode == 3
    combined = text.stdout + text.stderr
    assert combined.count('missing file population is unknown') == 1
    assert 'included_child' in combined
    # A visible file was analyzed, contract or not: an incomplete answer on every transport (BACK-3019).
    response = call_tool()
    assert isinstance(response, str) and not isinstance(response, _ToolFailure)
    assert response.count('missing file population is unknown') == 1
    if survives:
        assert 'Visible' in response
    assert attempts


def test_activation_loss_without_any_active_scanner_is_not_clean_zero(tmp_path, monkeypatch):
    root = tmp_path / 'root'
    hidden = root / 'included_child'
    hidden.mkdir(parents=True)
    (hidden / 'hidden.py').write_text(SOURCES['py'][0], encoding='utf-8')
    attempts = lose_child(monkeypatch, root, 'activation')
    result = contracts.ContractsAdapter(str(root)).get_structure()
    assert attempts and result['total_contracts'] == 0
    assert contracts.ContractsAdapter.execution_facts(result).completeness is AnalysisCompleteness.FAILED
    # The owner records nothing-analyzed in meta.errors; the shared seam writes the answer's one error (BACK-3019).
    assert [e['code'] for e in result['meta']['errors']] == ['E_CONTRACTS_DISCOVERY']
    assert directory_warning(result)['count'] == 1


@pytest.mark.parametrize('survives', [False, True])
def test_unknown_directory_event_with_zero_identified_paths_still_loses_confidence(tmp_path, monkeypatch, survives):
    root = tmp_path / 'root'
    make_tree(root, 'py', survives)
    attempts = lose_child(monkeypatch, root, 'shared', unknown=True)
    result = contracts.ContractsAdapter(str(root)).get_structure()
    assert attempts
    warning = directory_warning(result)
    assert warning['count'] == 0 and warning['directories'] == []
    assert warning['unknown_directory_events'] == 1
    assert 'confidence' not in result['meta']
    # The visible file is analyzed input either way (BACK-3019).
    assert contracts.ContractsAdapter.execution_facts(result).completeness is AnalysisCompleteness.INCOMPLETE


@pytest.mark.parametrize('query', ['abstract_only=true', 'implementations=false'])
def test_filtered_out_rust_implementation_is_still_analyzed_input(tmp_path, monkeypatch, query):
    root = tmp_path / 'root'
    make_tree(root, 'rs', True)
    attempts = lose_child(monkeypatch, root, 'native')
    result = contracts.ContractsAdapter(str(root), query).get_structure()
    assert attempts and result['implementers'] == [] and result['total_contracts'] == 0
    # The filter selects no row, but the Rust file was read: analyzed input, so incomplete (BACK-3019).
    assert contracts.ContractsAdapter.execution_facts(result).completeness is AnalysisCompleteness.INCOMPLETE


@pytest.mark.parametrize('kind', ['name', 'line', 'bases', 'abstract_methods', 'implementations'])
def test_malformed_required_row_dominates_valid_contract_and_failed_text_is_safe(tmp_path, monkeypatch, kind):
    root = tmp_path / 'root'
    make_tree(root, 'py', True)
    original = contracts._scan_contracts_python

    def malformed(*args, **kwargs):
        result = original(*args, **kwargs)
        broken = copy.deepcopy(result['abstract_classes'][0])
        broken.update({'name':'Broken', kind:{'name':' ', 'line':True, 'bases':[3], 'abstract_methods':[None],
                                           'implementations':[{'name':'Bad', 'file':'bad.py', 'line':False}]}[kind]})
        result['abstract_classes'].append(broken)
        result['total_contracts'] += 1
        return result

    monkeypatch.setattr(contracts, '_scan_contracts_python', malformed)
    attempts = lose_child(monkeypatch, root, 'shared')
    response = _run_reveal_direct('contracts', str(root))
    machine = _run_reveal_direct('contracts', str(root), '--format', 'json')
    result = json.loads(machine.stdout)
    assert attempts
    assert response.returncode == machine.returncode == 3
    assert result['error']
    assert contracts.ContractsAdapter.execution_facts(result).completeness is AnalysisCompleteness.FAILED
    assert 'missing file population is unknown' in response.stdout + response.stderr
    assert 'Traceback' not in response.stdout + response.stderr


@pytest.mark.parametrize('mixed', [False, True])
def test_native_enumeration_keeps_lazy_shared_collection_ownership(tmp_path, monkeypatch, mixed):
    root = tmp_path / 'root'
    make_tree(root, 'go', True)
    if mixed:
        (root / 'contract.py').write_text(SOURCES['py'][0], encoding='utf-8')
        (root / 'contract.ts').write_text('export interface Local { go():void; }\n', encoding='utf-8')
    shared_calls = []
    original = analysis.collect_structures

    def collect(*args, **kwargs):
        shared_calls.append(True)
        return original(*args, **kwargs)

    monkeypatch.setattr(analysis, 'collect_structures', collect)
    attempts = lose_child(monkeypatch, root, 'native')
    result = contracts.ContractsAdapter(str(root)).get_structure()
    assert attempts
    assert len(shared_calls) == int(mixed)
    assert directory_warning(result)['count'] == 1


@pytest.mark.parametrize('kind', ['zero', 'unsupported', 'excluded', 'noise', 'sibling'])
def test_exact_policy_and_sibling_controls_stay_clean(tmp_path, monkeypatch, kind):
    root = tmp_path / 'root'
    if kind in ('excluded', 'noise', 'sibling'):
        make_tree(root, child='.git' if kind == 'noise' else 'included_child')
    else:
        root.mkdir()
        (root / ('constant.lua' if kind == 'unsupported' else 'constant.py')).write_text(
            'local value = 1\n' if kind == 'unsupported' else 'VALUE = 1\n', encoding='utf-8')
    argv = ['contracts', str(root), '--format', 'json']
    if kind == 'excluded':
        argv += ['--exclude', 'included_child']
    clean = _run_reveal_direct(*argv)
    target = tmp_path / 'unrelated' if kind in ('zero', 'unsupported', 'sibling') else root
    attempts = lose_child(monkeypatch, target, 'all', child='.git' if kind == 'noise' else 'included_child')
    actual = _run_reveal_direct(*argv)
    assert not attempts
    assert (actual.returncode, actual.stdout, actual.stderr) == (clean.returncode, clean.stdout, clean.stderr)
    result = json.loads(actual.stdout)
    assert contracts.ContractsAdapter.execution_facts(result).completeness is AnalysisCompleteness.COMPLETE
    assert result['meta']['confidence'] == 0.7
