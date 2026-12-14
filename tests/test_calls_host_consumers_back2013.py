"""Distinct host consumers and changed-snapshot joins for validated Calls LRUs."""

import json
import os
import time
from pathlib import Path

import pytest

from conftest import _run_reveal_direct as run
from reveal.adapters.calls import index
from reveal.mcp_server import reveal_run
from reveal.utils import request_cache

pytestmark = pytest.mark.component


def write(path, source, age=60):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding='utf-8')
    timestamp = time.time_ns() - age * 1_000_000_000
    os.utime(path, ns=(timestamp, timestamp))


def ranking_text(path):
    return reveal_run(['calls', str(path), '--sort=-callers'])


def ranking(path):
    """Every ranked name, as the provenance-bearing JSON answer."""
    return json.loads(reveal_run(['calls', str(path), '--sort=-callers', '--limit', '0',
                                  '--format', 'json', '--provenance']))


def request(*args):
    request_cache.reset_request_caches()
    started = request_cache.request_started_ns()
    try:
        return run(*args)
    finally:
        request_cache.seal_request_caches(started)


def test_relative_and_absolute_ranking_consumers_keep_spelling_and_follow_edit(tmp_path, monkeypatch):
    root = tmp_path / 'project'
    source = root / 'included' / 'deep' / 'caller.py'
    # The targets are defined: rank lists defined names only (BACK-2433).
    write(source, 'def target_old():\n    pass\n\ndef caller():\n    return target_old()\n')
    monkeypatch.chdir(tmp_path)
    assert {r['name'] for r in ranking('project')['entries']} == {'target_old'}
    assert {r['name'] for r in ranking(root.as_posix())['entries']} == {'target_old'}
    assert set(index._INDEX_CACHE) == {'project', str(root)}
    relative = index._INDEX_CACHE['project'][1]
    absolute = index._INDEX_CACHE[str(root)][1]
    ranking('project')
    assert index._INDEX_CACHE['project'][1] is relative
    assert index._INDEX_CACHE[str(root)][1] is absolute
    write(source, 'def target_new():\n    pass\n\ndef caller():\n    return target_new()\n', age=30)
    assert {r['name'] for r in ranking('project')['entries']} == {'target_new'}
    assert str(root) not in index._INDEX_CACHE
    assert {r['name'] for r in ranking(root.as_posix())['entries']} == {'target_new'}
    assert set(index._INDEX_CACHE) == {'project', str(root)}


def test_host_projection_keeps_known_loss_and_does_not_retain_lru(tmp_path, monkeypatch):
    root = tmp_path / 'project'; child = root / 'included_child'
    write(root / 'visible.py', 'def target():\n    return 1\n\ndef visible():\n    return target()\n')
    write(child / 'hidden.py', 'def hidden():\n    return target()\n')
    sibling = tmp_path / 'sibling'
    write(sibling / 'clean.py', 'def clean():\n    return 3\n\ndef run():\n    return clean()\n')
    clean_text = ranking_text(root)
    sibling_text = ranking_text(sibling)
    assert 'target' in clean_text and 'clean' in sibling_text
    sibling_index = index._INDEX_CACHE[str(sibling)][1]
    real = os.scandir

    def scandir(path):
        if Path(path) == child:
            raise PermissionError(13, 'independent Calls request loss', str(child))
        return real(path)

    with monkeypatch.context() as context:
        context.setattr(os, 'scandir', scandir)
        result = request('calls', str(root), '--sort=-callers', '--format', 'json',
                         '--fields', 'entries,total_unique_callees', '--max-items', '0')
        assert result.returncode == 3, result.stderr  # D6 since calls is declared (BACK-2066): known loss is incomplete analysis, 3
        payload = json.loads(result.stdout)
        assert payload['entries'] == [] and payload['total_unique_callees'] == 1
        warnings = [w for w in payload['meta']['warnings'] if w.get('type') == 'analysis_incomplete']
        assert len(warnings) == 1 and warnings[0]['count'] == 1
        assert str(root) not in index._INDEX_CACHE
        assert ranking_text(sibling) == sibling_text
        assert index._INDEX_CACHE[str(sibling)][1] is sibling_index
    assert ranking_text(root) == clean_text
