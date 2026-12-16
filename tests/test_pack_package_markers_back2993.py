"""With no ranking signal, pack picks real modules before package markers (BACK-2993).

A substantial ``__init__.py`` (over 2000 bytes) got +0.5 so it would sit "below regular modules (0.5 vs 2.0)", but a
module scores 2.0 only under a key directory (``core``, ``src``, ...). Everywhere else modules score 0 and the
package markers led the pack: ``reveal pack reveal/cli`` chose ``routing/__init__.py`` and ``handlers/__init__.py``
first. Inside a key directory the marker scored 2.5 against its modules' 2.0. A package marker now gets no bonus and,
at an equal score, ranks after the modules beside it; recency still orders the rest.
"""
import json
import os

from conftest import _run_reveal_direct as run


def _write(root, rel, size, mtime):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('x = 1\n' * (size // 6), encoding='utf-8')
    os.utime(path, (mtime, mtime))


def ranked(root, *flags):
    result = run('pack', str(root), '--budget', '100000', *flags, '--format', 'json')
    assert result.returncode == 0, result.stderr
    return [entry['relative'] for entry in json.loads(result.stdout)['files']]


def test_modules_rank_before_their_package_markers(tmp_path):
    # The markers are the newest files: recency alone would put them first.
    _write(tmp_path, 'routing/engine.py', 3000, 1_700_000_000)
    _write(tmp_path, 'routing/__init__.py', 3000, 1_700_000_900)
    _write(tmp_path, 'handlers/files.py', 3000, 1_700_000_100)
    _write(tmp_path, 'handlers/__init__.py', 3000, 1_700_000_800)
    order = ranked(tmp_path)
    assert order[:2] == ['handlers/files.py', 'routing/engine.py'], order
    assert set(order[2:]) == {'routing/__init__.py', 'handlers/__init__.py'}, order


def test_inside_a_key_directory_too(tmp_path):
    _write(tmp_path, 'core/model.py', 3000, 1_700_000_000)
    _write(tmp_path, 'core/__init__.py', 3000, 1_700_000_900)
    assert ranked(tmp_path) == ['core/model.py', 'core/__init__.py']


def test_control_focus_still_lifts_a_marker(tmp_path):
    _write(tmp_path, 'routing/engine.py', 3000, 1_700_000_000)
    _write(tmp_path, 'routing/__init__.py', 3000, 1_700_000_900)
    assert ranked(tmp_path, '--focus', '__init__')[0] == 'routing/__init__.py'
