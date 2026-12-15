"""BACK-2146 slice 1: `reveal metrics PATH` and `metrics://PATH` are two spellings of one answer.

metrics is a declared noun (PARAM_SPECS on MetricsAdapter, an entry in COMMANDS), so both spellings run
the one declared execution owner: equal parsed JSON, the same exit code, and provenance that differs
only in ``execution.command`` (surface program section 9). The legacy ``stats://`` spelling keeps
answering through the legacy URI route and must still equal the new one.

At the cut ``metrics://PATH`` is a retiring request and the old flags (``--hotspots``, ``--top``, ``--min-lines``...)
retire too, so the two-spelling comparisons are checked until the cut; ``CURRENT`` holds what each current spelling
answers on the fixture, established by running it, which the comparison alone never pinned (BACK-2938).
"""
import json

import pytest

from conftest import _run_reveal_direct as run
from conftest import subcommand_twin, twin_stderr, without_covered_notes, without_request_notes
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


def equal_answers(noun_spelling, left, right):
    """Only the command spelling may differ; a changed count or a dropped diagnostic must not pass."""
    a, b = subcommand_twin(left, right), without_request_notes(right)  # the URI request's own note (BACK-2716)
    if 'execution' in a:
        assert a['execution']['command'].startswith('reveal metrics ')
        assert b['execution']['command'].startswith('reveal metrics://')
        del a['execution']['command'], b['execution']['command']
    assert a == b, noun_spelling


# (argv after `metrics proj`, query after `metrics://proj`)
CASES = [
    ([], ''),
    (['--hotspots'], '?hotspots=true'),
    (['--hotspots', '--top', '1'], '?hotspots=true&top=1'),
    (['--hotspots', '--top', '0'], '?hotspots=true&top=0'),
    # --no-churn is retired (BACK-2621): its URI twin is the legacy no_churn, and --churn off is churn=off.
    (['--hotspots', '--no-churn'], '?hotspots=true&no_churn=true'),
    (['--hotspots', '--churn', 'off'], '?hotspots=true&churn=off'),
    (['--min-lines', '5'], '?min_lines=5'),
    (['--max-lines', '30'], '?max_lines=30'),
    (['--min-complexity', '5.5'], '?min_complexity=5.5'),
    (['--max-complexity', '20'], '?max_complexity=20'),
    (['--min-functions', '1'], '?min_functions=1'),
    (['--code-only'], '?code_only=true'),
    (['--summary-only'], '?summary_only=true'),
    (['--sort=-lines'], '?sort=-lines'),
    (['--sort', 'lines', '--limit', '2'], '?sort=lines&limit=2'),
    (['--sort', 'lines', '--limit', '1', '--offset', '1'], '?sort=lines&limit=1&offset=1'),
    (['--view', 'provenance'], '?view=provenance'),
]
IDS = [' '.join(cli) or 'default' for cli, _ in CASES]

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


@pytest.mark.until_cut
@pytest.mark.parametrize('provenance', [False, True])
@pytest.mark.parametrize('cli,query', CASES, ids=IDS)
def test_json_answers_match(project, cli, query, provenance):
    flags = ['--format', 'json', '--no-gitignore'] + (['--provenance'] if provenance else [])
    a = run('metrics', 'proj', *cli, *flags)
    b = run(f'metrics://proj{query}', *flags)
    assert a.returncode == b.returncode == 0, (a.stderr, b.stderr)
    left, right = json.loads(a.stdout), json.loads(b.stdout)
    assert left.get('type') and (left.get('files') or left.get('summary')), 'an empty answer compares equal vacuously'
    if provenance:
        assert left['execution']['command'].startswith('reveal metrics ')
        assert right['execution']['command'].startswith('reveal metrics://')
    equal_answers(query, left, right)
    assert twin_stderr(a.stderr) == twin_stderr(b.stderr)


@pytest.mark.until_cut
@pytest.mark.parametrize('cli,query', CASES, ids=IDS)
def test_text_output_matches(project, cli, query):
    a = run('metrics', 'proj', *cli, '--no-gitignore')
    b = run(f'metrics://proj{query}', '--no-gitignore')
    assert a.returncode == b.returncode == 0, (a.stderr, b.stderr)
    assert a.stdout.strip() and a.stdout == b.stdout
    assert twin_stderr(a.stderr) == twin_stderr(b.stderr)


@pytest.mark.parametrize('cli,field', [([], 'files'), (['--view', 'hotspots'], 'hotspots')])
def test_a_file_target_answers(project, cli, field):
    a = run('metrics', 'proj/pkg/busy.py', *cli, '--format', 'json')
    assert a.returncode == 0, a.stderr
    doc = json.loads(a.stdout)
    assert doc['type'] == 'metrics_file' and not _retired(doc)
    assert [row['file'] for row in doc[field]] == ['busy.py']
    assert (doc['summary']['total_lines'], doc['summary']['avg_complexity']) == (30, 15.0)


@pytest.mark.until_cut
@pytest.mark.parametrize('cli,query', [([], ''), (['--hotspots'], '?hotspots=true')])
def test_a_file_target_answers_alike(project, cli, query):
    a = run('metrics', 'proj/pkg/busy.py', *cli, '--format', 'json')
    b = run(f'metrics://proj/pkg/busy.py{query}', '--format', 'json')
    assert a.returncode == b.returncode == 0, (a.stderr, b.stderr)
    left, right = json.loads(a.stdout), json.loads(b.stdout)
    assert left['type'] == 'metrics_file'
    assert left == without_request_notes(right)


def test_a_directory_and_a_provenance_view_keep_their_own_result_types(project):
    types = {tuple(argv): json.loads(run(*argv, '--format', 'json').stdout)['type'] for argv in (
        ('metrics', 'proj'), ('metrics', 'proj', '--view', 'provenance'))}
    assert types == {('metrics', 'proj'): 'metrics_summary',
                     ('metrics', 'proj', '--view', 'provenance'): 'metrics_provenance'}


@pytest.mark.until_cut
def test_the_uri_keeps_the_directory_result_type(project):
    assert json.loads(run('metrics://proj', '--format', 'json').stdout)['type'] == 'metrics_summary'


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


@pytest.mark.until_cut
@pytest.mark.parametrize('flags,message', [
    (['--top', '-1'], 'top'),
    (['--min-lines', 'abc'], 'min_lines'),
    (['--view', 'everything'], 'view'),
    (['--limit', '-1'], 'limit'),
])
def test_a_bad_value_is_rejected_alike(project, flags, message):
    query = '?' + '&'.join(f"{flag[2:].replace('-', '_')}={value}"
                           for flag, value in zip(flags[::2], flags[1::2]))
    a = run('metrics', 'proj', *flags, '--format', 'json')
    b = run(f'metrics://proj{query}', '--format', 'json')
    assert a.returncode == b.returncode == 2, (a.stderr, b.stderr)
    assert without_covered_notes(json.loads(a.stdout)) == without_request_notes(json.loads(b.stdout))
    assert message in a.stdout + a.stderr


def test_a_missing_path_is_rejected(project):
    a = run('metrics', 'absent', '--format', 'json')
    assert a.returncode == 2, a.stderr
    assert json.loads(a.stdout)['error'] == 'Path not found: absent'


@pytest.mark.until_cut
def test_a_missing_path_is_rejected_alike(project):
    a = run('metrics', 'absent', '--format', 'json')
    b = run('metrics://absent', '--format', 'json')
    assert a.returncode == b.returncode == 2, (a.stderr, b.stderr)
    assert without_covered_notes(json.loads(a.stdout)) == without_request_notes(json.loads(b.stdout))
    assert twin_stderr(a.stderr) == twin_stderr(b.stderr)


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


@pytest.mark.until_cut
def test_the_findings_gate_belongs_to_the_hotspots_view_alike(project):
    """--fail-on findings gates the hotspots ranking (BACK-2149; the full expected-answer set is
    tests/test_metrics_findings_gate_back2149.py). The default view has nothing to gate: the policy is
    refused with exit 2 in both spellings, naming the view that gates (BACK-2528), and pkg/busy.py
    (complexity 15) is no finding either."""
    a = run('metrics', 'proj', '--fail-on', 'findings')
    b = run('metrics://proj', '--fail-on', 'findings')
    assert a.returncode == b.returncode == 2, (a.stderr, b.stderr)
    assert twin_stderr(a.stderr) == twin_stderr(b.stderr) and 'metrics gates the hotspot ranking' in a.stderr  # names --view hotspots, BACK-2621
    assert 'add --view hotspots' in a.stderr
    a = run('metrics', 'proj', '--hotspots', '--fail-on', 'findings', '--format', 'json')
    b = run('metrics://proj?hotspots=true', '--fail-on', 'findings', '--format', 'json')
    assert a.returncode == b.returncode == 0, (a.stderr, b.stderr)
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


@pytest.mark.until_cut
def test_operator_filters_still_answer_on_the_uri(project):
    """Positive control: `lines>N` is URI-only; declaring the named parameters must not drop it."""
    every = json.loads(run('metrics://proj', '--format', 'json', '--no-gitignore').stdout)
    lines = {row['file']: row['lines']['total'] for row in every['files']}
    assert len(set(lines.values())) > 1, 'the fixture needs files of different sizes'
    cut = sorted(lines.values())[0]
    kept = json.loads(run(f'metrics://proj?lines>{cut}', '--format', 'json', '--no-gitignore').stdout)
    assert sorted(row['file'] for row in kept['files']) == sorted(f for f, n in lines.items() if n > cut)


@pytest.mark.until_cut
@pytest.mark.parametrize('query', ['', '?hotspots=true', '?view=provenance', '?min_lines=5&sort=-lines'])
def test_the_retired_stats_scheme_still_equals_metrics(project, query):
    new = run(f'metrics://proj{query}', '--format', 'json', '--no-gitignore')
    old = run(f'stats://proj{query}', '--format', 'json', '--no-gitignore')
    assert new.returncode == old.returncode == 0, (new.stderr, old.stderr)
    left, right = json.loads(new.stdout), json.loads(old.stdout)
    for doc in (left, right):
        doc.pop('source', None)
        meta = doc.setdefault('meta', {})
        warnings = [w for w in meta.get('warnings', []) if w.get('code') != 'retired_spelling']
        if warnings:
            meta['warnings'] = warnings
        else:
            meta.pop('warnings', None)
        if not meta:
            doc.pop('meta')
    assert left == right
