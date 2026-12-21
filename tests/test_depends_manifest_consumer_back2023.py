"""Independent Depends manifest-only loss consumers preserve census ownership."""
import json
import os
from pathlib import Path

import pytest

from conftest import _run_reveal_direct as run
from reveal.analyzers.imports import resolution, service
from reveal.utils.exclusions import exclusion_scope
from reveal.utils.path_utils import to_posix

pytestmark = pytest.mark.component


@pytest.fixture(autouse=True)
def _cold_build(monkeypatch):
    """The loss is injected between two builds of one tree; a disk-cached clean graph would hide it.
    ci-local.sh runs the cache off and CI on (BACK-2056), and depends builds through the engine's
    disk graph cache since BACK-1054 S6."""
    monkeypatch.setenv('REVEAL_DISK_CACHE', '0')


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')
    return path


def ruby(root, *, positive=False):
    (root / '.git').mkdir(parents=True)
    write(root / 'core' / 'core.gemspec', '# sibling lib registration uses filename only\n')
    target = write(root / 'core' / 'lib' / 'spree' / 'testing_support' / 'helper.rb', 'module Spree\nend\n')
    write(root / 'api' / 'spec' / 'consumer.rb', 'require "spree/testing_support/helper"\n')
    if positive:
        write(root / 'api' / 'spec' / 'relative.rb', 'require_relative "../../core/lib/spree/testing_support/helper"\n')
    return target


def fault(monkeypatch, root, *, unknown=False, combined=False):
    state = {'manifest': False, 'events': [], 'discoveries': []}
    real_loader = resolution.load_path_manifests
    real_scandir = os.scandir
    real_discover = service.discover

    def loader(*args, **kwargs):
        previous = state['manifest']; state['manifest'] = True
        try:
            return real_loader(*args, **kwargs)
        finally:
            state['manifest'] = previous

    def scandir(path):
        manifest_loss = state['manifest'] and Path(path) == root / 'core'
        source_loss = combined and not state['manifest'] and Path(path) == root / 'api' / 'spec'
        if manifest_loss or source_loss:
            state['events'].append(('manifest' if manifest_loss else 'source', str(path)))
            if unknown:
                raise PermissionError('controlled unlocated required manifest consumer loss')
            raise PermissionError(13, 'controlled required manifest consumer loss', str(path))
        return real_scandir(path)

    def discover(scope):
        files = real_discover(scope)
        state['discoveries'].append(files)
        return files

    monkeypatch.setattr(resolution, 'load_path_manifests', loader)
    monkeypatch.setattr(os, 'scandir', scandir)
    monkeypatch.setattr(service, 'discover', discover)
    return state


def directory_warning(result):
    entries = [entry for entry in result.get('meta', {}).get('warnings', [])
               if entry.get('type') == 'analysis_incomplete' and entry.get('unit') == 'directories']
    assert len(entries) == 1
    return entries[0]


def healthy_census(state, count):
    """*count* .rb files, and core.gemspec, which is Ruby too (BACK-1300)."""
    assert state['discoveries']
    for files in state['discoveries']:
        assert len(files.candidates) == count + 1 and not files.traversal_failures
        assert 'core.gemspec' in files.index and 'helper.rb' in files.index


@pytest.mark.parametrize('fmt', ['text', 'json'])
@pytest.mark.parametrize('positive', [False, True])
def test_importers_view_discloses_manifest_loss(tmp_path, monkeypatch, positive, fmt):
    """``imports --importers`` is what ``depends://`` retires to; it reports the same lost manifest directory."""
    root = tmp_path / 'affected'; target = ruby(root, positive=positive)
    state = fault(monkeypatch, root)
    result = run('imports', str(root), '--importers', str(target), '--format', fmt)
    assert result.returncode == 3, result.stderr
    healthy_census(state, 2 + int(positive))
    if fmt == 'json':
        payload = json.loads(result.stdout)
        assert payload['count'] == int(positive)
        assert directory_warning(payload)['directories'] == ['core']
    else:
        assert result.stdout.count('identified directory enumeration(s) failed') == 1
        assert 'PermissionError' in result.stdout


