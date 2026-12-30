"""BACK-3262: a pool worker matches from the directory being scanned too, with no git and no config file in the tree.

Nothing is patched, so whatever the start method (fork, forkserver, spawn), a worker is told the folder with its task. The rule and
its other routes: ``test_anchor_without_a_config_in_the_tree_back3262.py``.
"""
import json

import pytest

from reveal.utils.request_cache import reset_request_caches

from conftest import _run_reveal_direct

BARE_EXCEPT = 'def f():\n    try:\n        return 1\n    except:\n        return 2\n'


@pytest.fixture
def outer(tmp_path, monkeypatch):
    """``proj`` with 24 files under ``src/tests`` and one beside; the override is in a file kept elsewhere."""
    config = tmp_path / 'ci' / 'ci.yaml'
    tests = tmp_path / 'outer' / 'proj' / 'src' / 'tests'
    config.parent.mkdir()
    tests.mkdir(parents=True)
    config.write_text('overrides:\n  - files: "src/tests/**"\n    rules: {disable: [B001]}\n', encoding='utf-8')
    for path in (tests.parent / 'app.py', *(tests / f't{number}.py' for number in range(24))):
        path.write_text(BARE_EXCEPT, encoding='utf-8')
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'xdg'))
    monkeypatch.delenv('REVEAL_NO_CONFIG', raising=False)
    monkeypatch.setenv('REVEAL_CONFIG', str(config))
    monkeypatch.setenv('REVEAL_MAX_WORKERS', '2')
    monkeypatch.chdir(tmp_path / 'outer')
    reset_request_caches()
    yield
    reset_request_caches()


def _files(*argv):
    run = _run_reveal_direct(*argv, '--format', 'json')
    assert run.returncode in (0, 1), run.stderr[-600:]
    return json.loads(run.stdout)['files']


def test_check(outer):
    assert [part['file'] for part in _files('check', 'proj') if part['detections']] == ['proj/src/app.py']


def test_metrics(outer):
    counted = {row['file']: row['quality']['local_check_issues'] for row in _files('metrics', 'proj')}
    assert len(counted) == 25 and [name for name, found in counted.items() if found] == ['src/app.py'], counted
