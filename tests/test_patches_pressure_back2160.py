"""patches:// absorbs testability:// as ``?view=pressure`` (BACK-2160, Phase 4 lane P4-B, Q-P4-2).

``patches://<src>?view=pressure`` is testability's report (patch hotspots joined with production boundary
fan-out) under the patches noun, the same answer as ``testability://<src>``. The default view is unchanged:
``patches://<tests>`` scans a test root. ``testability://`` keeps answering until the cut release and prints its
replacement (D5).
"""
import json

import pytest

from conftest import _run_reveal_direct as run
from reveal.cli.invocation import RETIREMENTS

PATCH = "from unittest import mock\n\n\ndef test_x():\n    with mock.patch('pkg.mod.target'):\n        pass\n"
BOUNDARY = (
    "import subprocess\nimport requests\n\n\n"
    "def target(url):\n"
    "    requests.get(url)\n"
    "    subprocess.run(['ls'])\n"
    "    open('/tmp/x', 'w').write('x')\n"
    "    return 1\n"
)
NOTE = f"note: {RETIREMENTS['scheme:testability'].text}"


def _w(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / 'repo'
    _w(root / 'pkg' / 'mod.py', BOUNDARY)
    for name in ('test_a.py', 'test_b.py', 'test_c.py'):
        _w(root / 't' / name, PATCH)
    return root


def _answer(doc):
    """The answer without the retirement fact and without the echoed source spelling."""
    doc = dict(doc)
    doc.pop('source', None)
    meta = dict(doc.get('meta') or {})
    warnings = [w for w in meta.get('warnings', []) if w.get('code') != 'retired_spelling']
    if warnings:
        meta['warnings'] = warnings
    else:
        meta.pop('warnings', None)
    execution = dict(meta.get('execution') or {})
    execution.pop('command', None)
    if execution:
        meta['execution'] = execution
    else:
        meta.pop('execution', None)
    if meta:
        doc['meta'] = meta
    else:
        doc.pop('meta', None)
    return doc


# Each testability query key, and the flags the pressure view spells it with now.
SPELLINGS = [
    ('', []),
    ('test-paths={repo}/t', ['--test-paths', '{repo}/t']),
    ('top=1', ['--limit', '1']),
    ('min_patches=1', ['--where', 'patches>=1']),
    ('include_unresolved=true', ['--include-unresolved']),
]
IDS = ['default', 'test-paths', 'top', 'min_patches', 'include_unresolved']


def _pressure(root, flags=()):
    return run('patches', str(root), '--view', 'pressure', *[flag.format(repo=root) for flag in flags],
               '--format', 'json')


@pytest.mark.parametrize('query,flags', SPELLINGS, ids=IDS)
def test_the_pressure_view_answers_the_report(repo, query, flags):
    done = _pressure(repo, flags)
    assert done.returncode == 0, done.stderr
    assert 'deprecated' not in done.stderr
    doc = json.loads(done.stdout)
    assert doc['type'] == 'patches_pressure'
    assert doc['summary']['total_patch_uses'] == 3  # the fixture really has patch pressure
    assert not [w for w in doc.get('meta', {}).get('warnings', []) if w['type'] == 'unused_query_param']


@pytest.mark.until_cut
@pytest.mark.parametrize('query,flags', SPELLINGS, ids=IDS)
def test_the_pressure_view_is_the_testability_report(repo, query, flags):
    query = query.format(repo=repo)
    old = run(f'testability://{repo}' + (f'?{query}' if query else ''), '--format', 'json')
    new = _pressure(repo, flags)
    assert old.returncode == new.returncode == 0, old.stderr + new.stderr
    old_doc, new_doc = json.loads(old.stdout), json.loads(new.stdout)
    assert new_doc['type'] == old_doc['type'] == 'patches_pressure'
    assert new_doc['summary']['total_patch_uses'] == 3
    assert _answer(old_doc) == _answer(new_doc)


@pytest.mark.until_cut
def test_testability_prints_its_replacement_once_and_the_new_spelling_prints_none(repo):
    old = run(f'testability://{repo}', '--format', 'json')
    new = _pressure(repo)
    assert old.returncode == new.returncode == 0, old.stderr + new.stderr
    assert old.stderr.count(NOTE) == 0  # the JSON carries it, below (BACK-2659)
    assert 'deprecated' not in new.stderr
    retirement = [w for w in json.loads(old.stdout)['meta']['warnings'] if w.get('code') == 'retired_spelling']
    assert [(w['old'], w['stage']) for w in retirement] == [('testability://', 'note')]
    assert run(f'testability://{repo}').stderr.count(NOTE) == 1


def test_the_default_view_still_scans_a_test_root(repo):
    """Negative control: adding a view did not move the default. patches <tests> is the raw scan."""
    done = run('patches', f'{repo}/t', '--format', 'json')
    assert done.returncode == 0, done.stderr
    doc = json.loads(done.stdout)
    assert doc['type'] == 'patches_scan' and doc['total_uses'] == 3


@pytest.mark.parametrize('output_format', ['text', 'json'])
def test_pressure_only_parameters_are_refused_by_the_default_view(repo, output_format):
    """test-paths means nothing to the patches scan (its path is the root): an invalid request naming where it is read
    (COMMAND_MODEL "Applicability", BACK-2656; it was an unused-input note, exit 0)."""
    done = run('patches', f'{repo}/t', '--test-paths', f'{repo}/t', '--format', output_format)
    assert done.returncode == 2, done.stderr
    assert "control 'test-paths' is not read by this answer (patches_scan, default)" in done.stderr
    assert 'test-paths is read by: patches_pressure' in done.stderr


def test_an_unknown_view_is_rejected(repo):
    done = run('patches', str(repo), '--view', 'everything', '--format', 'json')
    assert done.returncode == 2, (done.returncode, done.stdout, done.stderr)
    assert "view must be one of target, test, file, pressure, got 'everything'" in done.stderr
    assert json.loads(done.stdout)['error']


def test_a_missing_suite_is_not_applicable_and_names_the_test_paths_flag(tmp_path):
    root = tmp_path / 'bare'
    _w(root / 'pkg' / 'mod.py', BOUNDARY)  # production code, no tests anywhere
    done = _pressure(root)
    assert done.returncode == 0, done.stderr
    doc = json.loads(done.stdout)
    assert doc['type'] == 'patches_pressure' and doc['applicable'] is False
    assert [w['code'] for w in doc['meta']['warnings']] == ['not_applicable']
    assert doc['reason'].startswith('no test files found under ')
    assert doc['reason'].endswith('name the suite\'s roots with --view pressure --test-paths <path>')


@pytest.mark.until_cut
def test_a_missing_suite_is_the_same_failure_in_both_spellings(tmp_path):
    root = tmp_path / 'bare'
    _w(root / 'pkg' / 'mod.py', BOUNDARY)  # production code, no tests anywhere
    old = run(f'testability://{root}', '--format', 'json')
    new = _pressure(root)
    assert old.returncode == new.returncode
    assert _answer(json.loads(old.stdout)) == _answer(json.loads(new.stdout))


@pytest.mark.until_cut
def test_an_unknown_group_is_rejected_not_silently_target(repo):
    """patches used to answer any unknown group= as target; the grouping is a declared view now (a correction)."""
    done = run(f'patches://{repo}/t?group=everything', '--format', 'json')
    assert done.returncode == 2, (done.returncode, done.stderr)
    assert "view must be one of target, test, file, pressure, got 'everything'" in done.stderr
