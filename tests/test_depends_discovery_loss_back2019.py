"""Depends must retain required discovery loss without replacing observed results."""
import json
import os
from pathlib import Path

import pytest

from conftest import _run_reveal_direct as run
from reveal.analyzers.imports.resolution import ProjectResolver
from reveal.utils.exclusions import exclusion_scope

pytestmark = pytest.mark.component


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')
    return path


def project(root, *, survivor=False):
    write(root / 'pyproject.toml', '[project]\nname="depends-loss"\n')
    target = write(root / 'target.py', 'VALUE=1\n')
    child = root / 'included_child'
    write(child / 'consumer.py', 'import target\n')
    if survivor:
        write(root / 'visible.py', 'import target\n')
    return target, child


def deny(monkeypatch, children, *, unknown=False):
    real = os.scandir
    attempts = []

    def scandir(path):
        if Path(path) in children:
            attempts.append(Path(path))
            if unknown:
                raise PermissionError('controlled Depends unlocated enumeration loss')
            raise PermissionError(13, 'controlled Depends discovery loss', str(path))
        return real(path)

    monkeypatch.setattr(os, 'scandir', scandir)
    return attempts


def warning(result):
    entries = result.get('meta', {}).get('warnings', [])
    return next((entry for entry in entries if entry.get('type') == 'analysis_incomplete'), None)


@pytest.mark.parametrize('view', ['file', 'summary', 'top', 'dot', 'json'])
def test_importers_cli_views_disclose_loss_once(tmp_path, monkeypatch, view):
    root = tmp_path / 'affected'; target, child = project(root, survivor=True)
    deny(monkeypatch, {child})
    argv = ['imports', root, '--importers', *([target] if view in {'file', 'json'} else [])]
    if view == 'top':  # the fan-in ranking is the capped form of the summary
        argv = ['imports', root, '--sort=-fan-in', '--limit', '1']
    flags = {'dot': ['--format', 'dot'], 'json': ['--format', 'json']}.get(view, [])
    result = run(*argv, *flags)
    assert result.returncode == 3  # imports is a declared noun: known loss is incomplete analysis
    if view == 'json':
        assert warning(json.loads(result.stdout))['count'] == 1
        return
    text = result.stdout + result.stderr
    assert text.count('identified directory enumeration(s) failed') == 1
    assert 'PermissionError' in text
    if view == 'dot':
        assert result.stdout.startswith('digraph modules {\n')
        assert '"visible.py" -> "target.py";' in result.stdout
    else:
        assert 'Required analysis is incomplete' in text


def test_empty_importers_text_and_decorated_mcp_disclose_the_loss(tmp_path, monkeypatch):
    pytest.importorskip('mcp')
    from reveal.mcp_server import reveal_run
    root = tmp_path / 'affected'; target, child = project(root)
    deny(monkeypatch, {child})
    argv = ['imports', str(root), '--importers', str(target)]
    cli = run(*argv)
    assert cli.returncode == 3
    plain = reveal_run(argv)
    for text in (cli.stdout + cli.stderr, plain):
        assert 'nothing imports this module' not in text
        assert 'Required analysis is incomplete' in text
        assert text.count('identified directory enumeration(s) failed') == 1
    provenance = json.loads(reveal_run(argv + ['--format', 'json', '--provenance']))
    assert warning(provenance)['count'] == 1
    assert provenance['execution']['command'].startswith('reveal imports ')


