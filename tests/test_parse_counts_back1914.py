"""A cold serial count gate must reject incomplete or misleading evidence."""
from copy import deepcopy
from dataclasses import asdict
import json
import os
import platform
import sys

import pytest

from reveal.utils.parse_audit import capture_parses, parse_attempt, parse_request
from scripts.check_parse_counts import (
    audit_snapshot, compare_snapshots, load_audit, qualify_snapshots,
    validate_command_output,
)


def _metadata(capture):
    return {**capture.metadata, 'serial_observer': {
        'enabled': True, 'complete': True, 'launches': []}, 'runtime': {
        'platform': sys.platform, 'implementation': platform.python_implementation()}}


@pytest.fixture
def ledger(tmp_path):
    source = 'x = 1\n'
    path = tmp_path / 'config.py'
    path.write_text(source, encoding='utf-8')
    with capture_parses(tmp_path, targets=['config.py']) as capture:
        with parse_request('python.ast', source, path, 'fullsource'):
            with parse_attempt(source, 'original'):
                pass
    request = capture.events[0]
    targets = {'config.py': {'parsers': ['python.ast'], 'sha256': request.source_hash,
                              'bytes': request.source_length}}
    audit = {'schema_version': 1, 'complete': True, 'exit_code': 0,
             'metadata': _metadata(capture), 'events': [asdict(e) for e in capture.events]}
    return audit, tmp_path, targets


def snapshot(ledger):
    audit, root, targets = ledger
    return audit_snapshot(audit, os.getpid(), root, targets)


def test_valid_audit_retains_separate_requests_attempts_and_artifacts(ledger):
    report = snapshot(ledger)
    assert report['totals'] == {'request': 1, 'attempt': 1, 'artifact': 1,
                                'failure': 0, 'outcome': 1}
    assert report['coverage'] == ['config.py']
    assert compare_snapshots(report, deepcopy(report)) == []


def test_duplicate_physical_build_is_a_regression(ledger):
    baseline = snapshot(ledger)
    audit = ledger[0]
    attempt, artifact = deepcopy(audit['events'][1:3])
    attempt['attempt_id'] = artifact['attempt_id'] = 2
    audit['events'][3:3] = [attempt, artifact]
    current = snapshot(ledger)
    regressions = compare_snapshots(baseline, current)
    assert len(regressions) == 2
    assert any('artifact' in error for error in regressions)
    assert any('attempt' in error for error in regressions)


@pytest.mark.parametrize('fault', ['incomplete', 'worker', 'missing_outcome', 'unknown_target',
                                   'wrong_hash', 'wrong_parser', 'missing_target', 'failed_outcome'])
def test_unqualified_evidence_is_rejected(ledger, fault):
    audit, root, targets = ledger
    if fault == 'incomplete':
        audit['complete'] = False
    elif fault == 'worker':
        for event in audit['events']:
            event['pid'] += 1
    elif fault == 'missing_outcome':
        audit['events'].pop()
    elif fault == 'unknown_target':
        for event in audit['events']:
            event.update(filename=None, scope='unattributed')
    elif fault == 'wrong_hash':
        for event in audit['events']:
            event['source_hash'] = '0' * 64
    elif fault == 'wrong_parser':
        for event in audit['events']:
            event['parser'] = 'treesitter:javascript'
    elif fault == 'missing_target':
        targets['unseen.py'] = deepcopy(targets['config.py'])
    elif fault == 'failed_outcome':
        audit['events'][-1]['outcome'] = 'failed'
    with pytest.raises(ValueError):
        snapshot(ledger)


def test_missing_audit_cannot_look_like_zero_parses(tmp_path):
    with pytest.raises(ValueError, match='audit'):
        load_audit(tmp_path / 'absent.json')


def test_command_failure_or_empty_json_cannot_pass():
    spec = {'exit_code': 0, 'type': 'check'}
    valid = {'type': 'check', 'summary': {'files_checked': 3, 'total_issues': 0,
             'files_errored': 0, 'files_degraded': 0, 'exit_code': 0}}
    assert validate_command_output(0, json.dumps(valid), spec, 3)['files_checked'] == 3
    with pytest.raises(ValueError, match='exit'):
        validate_command_output(1, json.dumps(valid), spec, 3)
    with pytest.raises(ValueError):
        validate_command_output(0, '{}', spec, 3)
    valid['summary']['files_checked'] = 0
    with pytest.raises(ValueError, match='files_checked'):
        validate_command_output(0, json.dumps(valid), spec, 3)


def test_five_fresh_runs_must_have_exact_vectors(ledger):
    report = snapshot(ledger)
    assert qualify_snapshots([deepcopy(report) for _ in range(5)]) == report
    with pytest.raises(ValueError, match='five'):
        qualify_snapshots([report] * 4)
    changed = deepcopy(report)
    changed['totals']['request'] += 1
    with pytest.raises(ValueError, match='repeat'):
        qualify_snapshots([report] * 4 + [changed])


def test_equal_content_target_requests_can_share_one_ts_artifact(tmp_path):
    source = 'const x = 1;\n'
    for name in ('first.ts', 'second.ts'):
        (tmp_path / name).write_text(source, encoding='utf-8')
    with capture_parses(tmp_path, targets=['first.ts', 'second.ts']) as capture:
        with parse_request('treesitter:typescript', source, tmp_path / 'first.ts', 'fullsource'):
            with parse_attempt(source, 'native'):
                pass
        with parse_request('treesitter:typescript', source, tmp_path / 'second.ts', 'fullsource'):
            pass
    request = capture.events[0]
    targets = {name: {'parsers': ['treesitter:typescript'], 'sha256': request.source_hash,
                      'bytes': request.source_length} for name in ('first.ts', 'second.ts')}
    audit = {'schema_version': 1, 'complete': True, 'exit_code': 0,
             'metadata': _metadata(capture), 'events': [asdict(e) for e in capture.events]}
    report = audit_snapshot(audit, os.getpid(), tmp_path, targets)
    assert report['totals'] == {'request': 2, 'attempt': 1, 'artifact': 1,
                                'failure': 0, 'outcome': 2}
    assert report['coverage'] == ['first.ts', 'second.ts']


@pytest.mark.parametrize('operation', ['drop-two-LF', 'drop-one-LF', 'strip'])
def test_only_declared_source_transform_is_accepted(tmp_path, operation):
    from scripts.check_parse_counts import _source_identity
    canonical = 'x = 1  \n\n'
    source = {'drop-two-LF': canonical[:-2], 'drop-one-LF': canonical[:-1],
              'strip': canonical.strip()}[operation]
    path = tmp_path / 'config.py'
    path.write_text(canonical, encoding='utf-8')
    identity = _source_identity(canonical)
    targets = {'config.py': {**identity, 'parsers': ['python.ast'], 'variants': {
        'canonical': identity, 'analyzer-content': _source_identity(canonical[:-1])}}}
    with capture_parses(tmp_path, targets=['config.py']) as capture:
        with parse_request('python.ast', source, path, 'fullsource'):
            with parse_attempt(source, 'original'):
                pass
    audit = {'schema_version': 1, 'complete': True, 'exit_code': 0,
             'metadata': _metadata(capture), 'events': [asdict(e) for e in capture.events]}
    if source == canonical[:-1]:
        report = audit_snapshot(audit, os.getpid(), tmp_path, targets)
        assert {json.loads(key)['source_variant'] for key in report['counts']} == {'analyzer-content'}
        assert {json.loads(key)['original_source_hash'] for key in report['counts']} == {identity['sha256']}
    else:
        with pytest.raises(ValueError, match='declared variants'):
            audit_snapshot(audit, os.getpid(), tmp_path, targets)


def test_manifest_hashes_and_variants_must_match_real_text(ledger):
    from scripts.check_parse_counts import _verify_corpus
    _, root, targets = ledger
    _verify_corpus(root, targets)
    targets['config.py']['sha256'] = '0' * 64
    with pytest.raises(ValueError, match='sha256'):
        _verify_corpus(root, targets)


@pytest.mark.parametrize('kind', ['overview', 'hotspots', 'hotspots_scan', 'metrics_summary'])
@pytest.mark.parametrize('failure', ['parse_recovered', 'check_rules_failed', 'analysis_failed', 'truncated'])
def test_partial_command_results_cannot_qualify(kind, failure):
    result = {'type': kind, 'summary': {'total_files': 3, 'excluded': 0},
              'stats': {'summary': {'total_files': 3, 'excluded': 0}},
              'scope': {'total_code_files': 3},
              'meta': {'warnings': [{'type': failure, 'message': 'partial analysis'}]}}
    with pytest.raises(ValueError, match='warning'):
        validate_command_output(0, json.dumps(result), {'type': kind, 'exit_code': 0}, 3)


def test_nested_child_errors_and_unexpected_rule_exclusions_reject():
    result = {'type': 'overview', 'stats': {'summary': {'total_files': 3},
              'meta': {'errors': [{'message': 'child scan failed'}]}}, 'meta': {}}
    with pytest.raises(ValueError, match='errors'):
        validate_command_output(0, json.dumps(result), {'type': 'overview', 'exit_code': 0}, 3)
    result = {'type': 'check', 'summary': {'files_checked': 3, 'total_issues': 0,
              'files_errored': 0, 'files_degraded': 0, 'exit_code': 0,
              'scan_disclosures': ['rule unavailable']}}
    with pytest.raises(ValueError, match='scan_disclosures'):
        validate_command_output(0, json.dumps(result), {'type': 'check', 'exit_code': 0}, 3)


def test_unknown_non_target_domain_is_not_silently_excluded(ledger):
    audit, root, _ = ledger
    added = deepcopy(audit['events'])
    for event in added:
        event.update(request_id=2, scope='external', domain='mystery',
                     filename=(root.parent / 'outside.py').as_posix())
    audit['events'].extend(added)
    with pytest.raises(ValueError, match='domain'):
        snapshot(ledger)


def test_subprocess_failure_preserves_stderr(ledger, monkeypatch):
    from scripts import check_parse_counts as gate
    _, root, targets = ledger
    run = root / 'run'
    run.mkdir()

    class FailedProcess:
        returncode = 1
        pid = os.getpid()

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def communicate(self, timeout):
            return '{}', 'original failure'

    monkeypatch.setattr(gate.subprocess, 'Popen', lambda *args, **kwargs: FailedProcess())
    with pytest.raises(ValueError, match='original failure'):
        gate.run_once({'args': ['check', '{corpus}'], 'type': 'check', 'exit_code': 0},
                      root, targets, run)


def test_capture_environment_overrides_user_scan_controls(tmp_path, monkeypatch):
    from scripts.check_parse_counts import _environment
    monkeypatch.setenv('REVEAL_IGNORE', '*.py')
    monkeypatch.setenv('REVEAL_MAX_WORKERS', '8')
    monkeypatch.setenv('REVEAL_DISK_CACHE', '1')
    environment = _environment(tmp_path)
    assert environment['REVEAL_MAX_WORKERS'] == '1'
    assert environment['REVEAL_DISK_CACHE'] == '0'
    assert environment['XDG_CONFIG_HOME'] == str(tmp_path)
    assert 'REVEAL_IGNORE' not in environment


def test_historical_runtime_versions_are_provenance_not_count_ceilings(ledger):
    current = snapshot(ledger)
    historical = deepcopy(current)
    historical['parser_versions']['python.ast'] = '3.12.1'
    historical['runtime'] = {'platform': 'another-platform', 'implementation': 'another-python'}
    assert compare_snapshots(historical, current) == []
    with pytest.raises(ValueError, match='repeat'):
        qualify_snapshots([current] * 4 + [historical])


@pytest.mark.parametrize('field', ['runtime', 'parser_versions'])
def test_missing_child_runtime_metadata_rejects(ledger, field):
    ledger[0]['metadata'].pop(field)
    with pytest.raises(ValueError, match='metadata'):
        snapshot(ledger)


def test_cold_cached_requests_require_prior_observed_artifact(tmp_path):
    source = 'x = 1\n'
    path = tmp_path / 'config.py'
    path.write_text(source, encoding='utf-8')
    with capture_parses(tmp_path, targets=['config.py']) as capture:
        with parse_request('python.ast', source, path, 'fullsource'):
            with parse_attempt(source, 'original'):
                pass
        for _ in range(3):
            with parse_request('python.ast', source, path, 'fullsource'):
                pass
    request = capture.events[0]
    targets = {'config.py': {'parsers': ['python.ast'], 'sha256': request.source_hash,
                              'bytes': request.source_length}}
    audit = {'schema_version': 1, 'complete': True, 'exit_code': 0,
             'metadata': _metadata(capture), 'events': [asdict(e) for e in capture.events]}
    baseline = audit_snapshot(audit, os.getpid(), tmp_path, targets)
    # A genuine reduction may remove a complete cached request while retaining
    # the physical artifact that backs remaining warm requests.
    reduced = deepcopy(audit)
    reduced['events'] = reduced['events'][:-2]
    assert compare_snapshots(baseline, audit_snapshot(reduced, os.getpid(), tmp_path, targets)) == []
    audit['events'] = audit['events'][4:]
    with pytest.raises(ValueError, match='cached'):
        audit_snapshot(audit, os.getpid(), tmp_path, targets)


def test_unqualified_physical_input_hash_cannot_hide_behind_request_identity(ledger):
    for event in ledger[0]['events']:
        if event['event'] in ('attempt', 'artifact'):
            event['parsed_hash'] = '0' * 64
    with pytest.raises(ValueError, match='physical'):
        snapshot(ledger)


def test_full_command_result_changes_cannot_hide_behind_equal_totals(ledger):
    spec = {'type': 'surface', 'exit_code': 0}
    result = {'type': 'surface', 'scope': {'total_code_files': 1}, 'total': 1,
              'surfaces': {'env': [{'name': 'CORRECT'}]}}
    first = validate_command_output(0, json.dumps(result), spec, 1)
    result['surfaces']['env'][0]['name'] = 'WRONG'
    second = validate_command_output(0, json.dumps(result), spec, 1)
    assert first != second
    report = snapshot(ledger)
    report['command_outcome'] = first
    changed = deepcopy(report)
    changed['command_outcome'] = second
    with pytest.raises(ValueError, match='repeat'):
        qualify_snapshots([report] * 4 + [changed])


@pytest.mark.parametrize('parser', ['python.ast', 'tree-sitter-language-pack'])
def test_parser_versions_must_be_nonempty_strings(ledger, parser):
    ledger[0]['metadata']['parser_versions'][parser] = None
    with pytest.raises(ValueError, match='metadata'):
        snapshot(ledger)


def test_bundled_tree_sitter_distribution_absence_is_explicit(ledger):
    ledger[0]['metadata']['parser_versions']['tree-sitter'] = None
    assert snapshot(ledger)['parser_versions']['tree-sitter'] is None
    ledger[0]['metadata']['parser_versions'].pop('tree-sitter')
    with pytest.raises(ValueError, match='metadata'):
        snapshot(ledger)


@pytest.mark.parametrize('field,value', [('platform', None), ('implementation', 42)])
def test_child_runtime_fields_require_nonempty_strings(ledger, field, value):
    ledger[0]['metadata']['runtime'][field] = value
    with pytest.raises(ValueError, match='metadata'):
        snapshot(ledger)


def test_only_exact_corpus_path_prefix_is_normalized(tmp_path):
    from scripts.check_parse_counts import _normalize_result
    corpus = tmp_path / 'corpus'
    source = {'source': str(corpus), 'file': (corpus / 'first.ts').as_posix(),
              'outside': str(corpus) + '-outside', 'order': ['second.ts', 'first.ts']}
    assert _normalize_result(source, corpus) == {
        'source': '<corpus>', 'file': '<corpus>/first.ts',
        'outside': str(corpus) + '-outside', 'order': ['second.ts', 'first.ts']}


def test_real_subprocess_duplicate_build_fails_without_changing_answer(tmp_path, monkeypatch):
    import shutil
    from scripts import check_parse_counts as gate
    manifest = json.loads(gate.MANIFEST.read_text(encoding='utf-8'))
    corpus = tmp_path / 'corpus'
    shutil.copytree(gate.ROOT / manifest['corpus'], corpus)
    first_run, second_run = tmp_path / 'clean', tmp_path / 'duplicate'
    first_run.mkdir()
    second_run.mkdir()
    spec = manifest['commands']['surface']
    clean = gate.run_once(spec, corpus, manifest['targets'], first_run)
    injection = '''    from reveal.core import treesitter_parse as tp
    original = tp._parse_recent
    injected = False
    def duplicate(language, source):
        global injected
        tree = original(language, source)
        if not injected:
            injected = True
            original.__wrapped__(language, source)
        return tree
    duplicate.cache_clear = original.cache_clear
    tp._parse_recent = duplicate
'''
    bootstrap = gate._BOOTSTRAP.replace('    from reveal.main import main\n',
                                        injection + '    from reveal.main import main\n')
    monkeypatch.setattr(gate, '_BOOTSTRAP', bootstrap)
    duplicate = gate.run_once(spec, corpus, manifest['targets'], second_run)
    assert duplicate['command_outcome'] == clean['command_outcome']
    assert duplicate['totals']['artifact'] == clean['totals']['artifact'] + 1
    assert duplicate['totals']['attempt'] == clean['totals']['attempt'] + 1
    errors = gate.compare_snapshots(clean, duplicate)
    assert len(errors) == 2
    assert any('artifact' in error for error in errors)
    assert any('attempt' in error for error in errors)


def test_more_shared_reuse_can_lower_builds_without_outcome_ceiling(ledger):
    audit, root, targets = ledger
    second = root / 'second.py'
    second.write_text('x = 1\n', encoding='utf-8')
    targets['second.py'] = deepcopy(targets['config.py'])
    other = deepcopy(audit['events'])
    for event in other:
        event.update(request_id=2, filename=second.resolve().as_posix())
    audit['events'].extend(other)
    baseline = snapshot(ledger)
    current_audit = deepcopy(audit)
    current_audit['events'] = current_audit['events'][:5] + current_audit['events'][-1:]
    current_audit['events'][-1]['outcome'] = 'cached'
    current = audit_snapshot(current_audit, os.getpid(), root, targets)
    assert current['totals']['artifact'] == baseline['totals']['artifact'] - 1
    assert compare_snapshots(baseline, current) == []


def test_new_failed_attempt_cannot_hide_behind_fewer_success_artifacts(ledger):
    audit = ledger[0]
    attempt, artifact = deepcopy(audit['events'][1:3])
    attempt['attempt_id'] = artifact['attempt_id'] = 2
    audit['events'][3:3] = [attempt, artifact]
    baseline = snapshot(ledger)
    audit['events'][2].update(event='failure', error='SyntaxError')
    current = snapshot(ledger)
    assert current['totals']['attempt'] == baseline['totals']['attempt']
    assert current['totals']['artifact'] == baseline['totals']['artifact'] - 1
    assert current['totals']['failure'] == 1
    errors = compare_snapshots(baseline, current)
    assert len(errors) == 1 and 'failure' in errors[0]


@pytest.mark.parametrize('field,value', [('enabled', False), ('complete', False),
                                        ('launches', [{'event': 'worker.start'}])])
def test_serial_observer_must_be_complete_and_have_no_launches(ledger, field, value):
    ledger[0]['metadata']['serial_observer'][field] = value
    with pytest.raises(ValueError, match='serial observer'):
        snapshot(ledger)


def test_missing_serial_observer_cannot_mean_no_workers(ledger):
    ledger[0]['metadata'].pop('serial_observer')
    with pytest.raises(ValueError, match='serial observer'):
        snapshot(ledger)


@pytest.mark.parametrize('launch', [
    pytest.param('fork', marks=pytest.mark.skipif(not hasattr(os, 'fork'), reason='POSIX fork proof')),
    'spawn',
])
def test_real_child_launch_cannot_hide_unreported_worker_parses(tmp_path, monkeypatch, launch):
    import shutil
    from scripts import check_parse_counts as gate
    manifest = json.loads(gate.MANIFEST.read_text(encoding='utf-8'))
    corpus = tmp_path / 'corpus'
    shutil.copytree(gate.ROOT / manifest['corpus'], corpus)
    run = tmp_path / 'run'
    run.mkdir()
    if launch == 'fork':
        injection = '''    import os
    try:
        child = os.fork()
    except RuntimeError:
        pass
    else:
        if child == 0:
            from reveal.core.treesitter_parse import get_tree
            target = Path(root) / 'first.ts'
            get_tree('typescript', target.read_text(encoding='utf-8'), filename=target)
            os._exit(0)
        _, status = os.waitpid(child, 0)
        if status:
            raise RuntimeError('regression child failed')
'''
    else:
        injection = '''    import os, multiprocessing
    worker = multiprocessing.get_context('spawn').Process(target=os.getpid)
    try:
        worker.start()
    except RuntimeError:
        pass
    else:
        worker.join(timeout=10)
        if worker.is_alive():
            worker.terminate()
            worker.join(timeout=10)
            raise RuntimeError('regression child timed out')
        if worker.exitcode != 0:
            raise RuntimeError('regression child failed')
'''
    bootstrap = gate._BOOTSTRAP.replace('    from reveal.main import main\n',
                                        injection + '    from reveal.main import main\n')
    monkeypatch.setattr(gate, '_BOOTSTRAP', bootstrap)
    with pytest.raises(ValueError, match='serial observer'):
        gate.run_once(manifest['commands']['surface'], corpus, manifest['targets'], run)


@pytest.mark.parametrize('kind', ['hotspots', 'hotspots_scan', 'metrics_summary'])  # metrics_summary: metrics --hotspots (BACK-2149)
def test_hotspots_identity_uses_owned_summary_coverage(kind):
    result = {'type': kind, 'summary': {'total_files': 3, 'excluded': 0}, 'meta': {}}
    spec = {'type': kind, 'exit_code': 0}
    observed = validate_command_output(0, json.dumps(result), spec, 3)
    assert observed['total_files'] == 3 and observed['excluded'] == 0
    result['summary']['total_files'] = 2
    with pytest.raises(ValueError, match='total_files'):
        validate_command_output(0, json.dumps(result), spec, 3)


def _compact_overview():
    return {'type': 'overview', 'scope': {'total_code_files': 3, 'complete': True},
            'map_status': 'complete', 'map': {'metadata': {
                'scanned_files': 3, 'files_failed_count': 0, 'files_lost_count': 0,
                'unsupported_extensions': {}, 'scan_budget': {
                    'scope': 'scan', 'total': 3, 'returned': 3, 'exact': True, 'capped': False}}}}


def test_overview_qualifies_census_and_graph_coverage_without_stats():
    result = _compact_overview()
    spec = {'type': 'overview', 'exit_code': 0}
    assert validate_command_output(0, json.dumps(result), spec, 3) == {
        'total_code_files': 3, 'scanned_files': 3, 'map_status': 'complete',
        'warnings': [], 'result': result}


@pytest.mark.parametrize('path,value', [
    (('scope', 'total_code_files'), 2), (('scope', 'complete'), False),
    (('scope', 'complete'), 1), (('map_status',), 'not_requested'),
    (('map', 'metadata', 'scanned_files'), 2),
    (('map', 'metadata', 'files_failed_count'), 1),
    (('map', 'metadata', 'files_lost_count'), 1),
    (('map', 'metadata', 'unsupported_extensions'), {'.lua': 1}),
    (('map', 'metadata', 'scan_budget', 'total'), 2),
    (('map', 'metadata', 'scan_budget', 'returned'), 2),
    (('map', 'metadata', 'scan_budget', 'exact'), False),
    (('map', 'metadata', 'scan_budget', 'exact'), 1),
    (('map', 'metadata', 'scan_budget', 'capped'), True),
])
def test_overview_coverage_loss_cannot_qualify_as_fewer_parses(path, value):
    result = _compact_overview()
    owner = result
    for key in path[:-1]:
        owner = owner[key]
    owner[path[-1]] = value
    with pytest.raises(ValueError):
        validate_command_output(0, json.dumps(result), {'type': 'overview', 'exit_code': 0}, 3)
