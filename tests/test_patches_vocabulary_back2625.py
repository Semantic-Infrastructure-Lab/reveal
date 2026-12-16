"""BACK-2625: patches' vocabulary under D20.

The raw scan's grouping is a view (--view target|test|file; group its legacy word). --suppress on|off is the switch
(--no-suppress its legacy flag). --limit caps each pressure hotspot list as it caps the scan's groups (--top its legacy
word). The pressure view's two minimums are --where terms (patches>=N, categories>=N; --min-patches and
--min-categories their legacy words). Each old word answers as before with its note; two spellings that disagree exit 2.
"""
import json

import pytest
from conftest import _run_reveal_direct as run

from reveal import api

TARGETS = 6


@pytest.fixture
def proj(tmp_path, monkeypatch):
    """TARGETS production functions, each patched in three tests (the default minimum); only f0 is patched five times."""
    (tmp_path / 'app.py').write_text(
        'import os\n\n\n' + ''.join(f'def f{i}(x):\n    return os.getcwd() if x else 1\n\n\n' for i in range(TARGETS)),
        encoding='utf-8')
    (tmp_path / 'tests').mkdir()
    body = 'from unittest import mock\n\nimport app\n\n\n'
    for i in range(TARGETS):
        for case in range(5 if i == 0 else 3):
            body += f"def test_f{i}_{case}():\n    with mock.patch('app.f{i}'):\n        assert app.f{i}(1)\n\n\n"
    (tmp_path / 'tests' / 'test_app.py').write_text(body, encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _cli(*argv):
    done = run(*argv, '--format', 'json')
    return done.returncode, (json.loads(done.stdout) if done.stdout.strip().startswith('{') else None), done.stderr


def test_the_grouping_is_a_view(proj):
    code, new, _ = _cli('patches', 'tests', '--view', 'file')
    assert code == 0 and {g['group_by'] for g in new['groups']} == {'file'}
    assert {g['group_by'] for g in _cli('patches', 'tests')[1]['groups']} == {'target'}  # omitted is the target grouping, as it was


def _io_noise(proj):
    (proj / 'tests' / 'test_io.py').write_text(
        'from unittest import mock\n\n\ndef test_io():\n    with mock.patch("sys.stdout"):\n        pass\n',
        encoding='utf-8')


def test_suppress_is_a_switch(proj):
    _io_noise(proj)
    code, on, _ = _cli('patches', 'tests', '--suppress', 'on')
    assert code == 0
    code, off, _ = _cli('patches', 'tests', '--suppress', 'off')
    assert code == 0
    assert on != off  # off shows the stdlib noise the default hides
    assert _cli('patches', 'tests')[1] == on  # on is the default


def test_limit_caps_each_pressure_list(proj):
    code, whole, _ = _cli('patches', '.', '--view', 'pressure', '--limit', '0')
    assert code == 0
    code, two, _ = _cli('patches', '.', '--view', 'pressure', '--limit', '2')
    assert code == 0
    assert len(whole['patch_hotspots']) > 2 and len(two['patch_hotspots']) == 2


def test_the_two_minimums_are_where_terms(proj):
    base = ('patches', '.', '--view', 'pressure')
    code, default, _ = _cli(*base)
    assert code == 0
    code, strict, _ = _cli(*base, '--where', 'patches>=4')
    assert code == 0
    assert len(strict['patch_hotspots']) < len(default['patch_hotspots'])  # only f0 has 5 patches
    # the strictest of repeated terms is the same term
    code, repeated, _ = _cli(*base, '--where', 'patches>=2', '--where', 'patches>=4')
    assert code == 0 and repeated == strict


@pytest.mark.parametrize('argv', [
    ['--where', 'patches<=2'], ['--where', 'lines>=2'], ['--where', 'patches>=x']])
def test_where_on_the_pressure_view_takes_only_a_minimum_of_its_two_counts(proj, argv):
    code, _, err = _cli('patches', '.', '--view', 'pressure', *argv)
    assert code == 2 and ('patches>=N' in err or 'unsupported control' in err), err


def test_the_api_takes_the_canonical_words(proj):
    assert {g['group_by'] for g in api.query('patches', 'tests', view='file')['groups']} == {'file'}
    assert len(api.query('patches', '.', view='pressure', limit=1)['patch_hotspots']) == 1
    strict = api.query('patches', '.', view='pressure', where=['patches>=4'])
    assert len(strict['patch_hotspots']) < len(api.query('patches', '.', view='pressure')['patch_hotspots'])
