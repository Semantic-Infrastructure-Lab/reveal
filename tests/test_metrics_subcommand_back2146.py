"""BACK-2146 slice 1: `reveal metrics PATH`, a declared noun (PARAM_SPECS on MetricsAdapter, an entry in COMMANDS).

``metrics://PATH``, ``stats://`` and the old flags (``--hotspots``, ``--top``, ``--min-lines``...) are refused (BACK-2938).
``CURRENT`` holds what each current spelling answers on the fixture, established by running it.
"""
import json

import pytest

from conftest import _run_reveal_direct as run
from reveal.cli.invocation import COMMANDS
from reveal.cli.routing.declared import declared_adapter_class

pytestmark = pytest.mark.component

BUSY = 'def busy(x):\n' + ''.join(f'    if x == {n}:\n        x += {n}\n' for n in range(14)) + '    return x\n'


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    root = tmp_path / 'proj'
    (root / 'pkg').mkdir(parents=True)
    (root / 'app.py').write_text('def add(a, b):\n    return a + b\n', encoding='utf-8')
    (root / 'pkg' / 'busy.py').write_text(BUSY, encoding='utf-8')
    (root / 'pkg' / 'small.py').write_text('X = 1\n\n\ndef one():\n    return X\n', encoding='utf-8')
    return root

EVERY = ['app.py', 'pkg/busy.py', 'pkg/small.py']
# (argv after `metrics proj`, answer type, row list, its rows, (total_files, total_lines) or None)
CURRENT = [
    ([], 'metrics_summary', 'files', EVERY, (3, 37)),
    (['--view', 'hotspots'], 'metrics_summary', 'hotspots', ['pkg/busy.py'], (3, 37)),
    (['--view', 'hotspots', '--limit', '1'], 'metrics_summary', 'hotspots', ['pkg/busy.py'], (3, 37)),
    (['--view', 'hotspots', '--limit', '0'], 'metrics_summary', 'hotspots', ['pkg/busy.py'], (3, 37)),
    (['--view', 'hotspots', '--churn', 'off'], 'metrics_summary', 'hotspots', ['pkg/busy.py'], (3, 37)),
    (['--where', 'lines>=5'], 'metrics_summary', 'files', ['pkg/busy.py', 'pkg/small.py'], (2, 35)),
    (['--where', 'lines<=30'], 'metrics_summary', 'files', EVERY, (3, 37)),
    (['--where', 'avg_complexity>=5.5'], 'metrics_summary', 'files', ['pkg/busy.py'], (1, 30)),
    (['--where', 'avg_complexity<=20'], 'metrics_summary', 'files', EVERY, (3, 37)),
    (['--where', 'functions>=1'], 'metrics_summary', 'files', EVERY, (3, 37)),
    (['--code-only'], 'metrics_summary', 'files', EVERY, (3, 37)),
    (['--detail', 'summary'], 'metrics_summary', 'files', None, (3, 37)),
    (['--sort=-lines'], 'metrics_summary', 'files', ['pkg/busy.py', 'pkg/small.py', 'app.py'], (3, 37)),
    (['--sort', 'lines', '--limit', '2'], 'metrics_summary', 'files', ['app.py', 'pkg/small.py'], (3, 37)),
    (['--sort', 'lines', '--limit', '1', '--offset', '1'], 'metrics_summary', 'files', ['pkg/small.py'], (3, 37)),
    (['--view', 'provenance'], 'metrics_provenance', 'files', EVERY, None),
]
CURRENT_IDS = [' '.join(case[0]) or 'default' for case in CURRENT]


def _retired(doc):
    return [w for w in doc.get('meta', {}).get('warnings', []) if w.get('code') == 'retired_spelling']


@pytest.mark.parametrize('provenance', [False, True])
@pytest.mark.parametrize('cli,kind,field,rows,totals', CURRENT, ids=CURRENT_IDS)
def test_current_spelling_answers(project, cli, kind, field, rows, totals, provenance):
    flags = ['--format', 'json', '--respect-gitignore=off'] + (['--provenance'] if provenance else [])
    a = run('metrics', 'proj', *cli, *flags)
    assert a.returncode == 0, a.stderr
    doc = json.loads(a.stdout)
    assert doc['type'] == kind and not _retired(doc)
    assert ([row['file'] for row in doc[field]] if field in doc else None) == rows
    if totals:
        assert (doc['summary']['total_files'], doc['summary']['total_lines']) == totals
    if provenance:
        assert doc.pop('execution')['command'].startswith('reveal metrics ')
        assert doc == json.loads(run('metrics', 'proj', *cli, *flags[:-1]).stdout)


@pytest.mark.parametrize('cli,kind,field,rows,totals', CURRENT, ids=CURRENT_IDS)
def test_current_spelling_text(project, cli, kind, field, rows, totals):
    a = run('metrics', 'proj', *cli, '--respect-gitignore=off')
    assert a.returncode == 0 and a.stdout.strip(), a.stderr
    assert 'deprecated' not in a.stderr
    for name in rows or ():
        assert name in a.stdout, (name, a.stdout)


def test_metrics_is_a_declared_noun():
    from reveal.adapters.stats import MetricsAdapter
    assert COMMANDS['metrics'].declared_adapter == 'metrics'
    assert declared_adapter_class('metrics') is MetricsAdapter


@pytest.mark.parametrize('cli,field', [([], 'files'), (['--view', 'hotspots'], 'hotspots')])
def test_a_file_target_answers(project, cli, field):
    a = run('metrics', 'proj/pkg/busy.py', *cli, '--format', 'json')
    assert a.returncode == 0, a.stderr
    doc = json.loads(a.stdout)
    assert doc['type'] == 'metrics_file' and not _retired(doc)
    assert [row['file'] for row in doc[field]] == ['busy.py']
    assert (doc['summary']['total_lines'], doc['summary']['avg_complexity']) == (30, 15.0)


def test_a_directory_and_a_provenance_view_keep_their_own_result_types(project):
    types = {tuple(argv): json.loads(run(*argv, '--format', 'json').stdout)['type'] for argv in (
        ('metrics', 'proj'), ('metrics', 'proj', '--view', 'provenance'))}
    assert types == {('metrics', 'proj'): 'metrics_summary',
                     ('metrics', 'proj', '--view', 'provenance'): 'metrics_provenance'}


@pytest.mark.parametrize('flags,message', [
    (['--view', 'hotspots', '--limit', '-1'], 'limit must be >= 0'),
    (['--where', 'lines>=abc'], "filter on 'lines'"),
    (['--view', 'everything'], "view must be one of provenance, hotspots, got 'everything'"),
    (['--limit', '-1'], 'limit must be >= 0'),
])
def test_a_bad_value_is_rejected(project, flags, message):
    a = run('metrics', 'proj', *flags, '--format', 'json')
    assert a.returncode == 2, a.stderr
    assert json.loads(a.stdout)['error'].startswith(message) and message in a.stderr


def test_a_missing_path_is_rejected(project):
    a = run('metrics', 'absent', '--format', 'json')
    assert a.returncode == 2, a.stderr
    assert json.loads(a.stdout)['error'] == 'Path not found: absent'


def test_the_findings_gate_belongs_to_the_hotspots_view(project):
    """--fail-on findings gates the hotspots ranking (BACK-2149; the full expected-answer set is
    tests/test_metrics_findings_gate_back2149.py). The default view has nothing to gate: the policy is
    refused with exit 2, naming the view that gates (BACK-2528), and pkg/busy.py (complexity 15) is no finding
    either."""
    a = run('metrics', 'proj', '--fail-on', 'findings')
    assert a.returncode == 2, a.stderr
    assert 'metrics gates the hotspot ranking' in a.stderr and 'add --view hotspots' in a.stderr
    a = run('metrics', 'proj', '--view', 'hotspots', '--fail-on', 'findings', '--format', 'json')
    assert a.returncode == 0, a.stderr
    assert json.loads(a.stdout)['summary']['has_findings'] is False


def test_operator_filters_answer_as_where_terms(project):
    """`lines>N` was URI-only; it is a --where term now, and declaring the named parameters must not drop it."""
    every = json.loads(run('metrics', 'proj', '--format', 'json', '--respect-gitignore=off').stdout)
    lines = {row['file']: row['lines']['total'] for row in every['files']}
    assert len(set(lines.values())) > 1, 'the fixture needs files of different sizes'
    cut = sorted(lines.values())[0]
    kept = json.loads(run('metrics', 'proj', '--where', f'lines>{cut}', '--format', 'json',
                          '--respect-gitignore=off').stdout)
    assert sorted(row['file'] for row in kept['files']) == sorted(f for f, n in lines.items() if n > cut)
    assert sorted(row['file'] for row in kept['files']) == ['pkg/busy.py', 'pkg/small.py']
