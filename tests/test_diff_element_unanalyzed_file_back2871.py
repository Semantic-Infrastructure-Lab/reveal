"""An element diff across two directories discloses a file a side could not analyze and exits 3, as the whole
comparison does (BACK-2871, BACK-2680): the element answered may not be the only definition of that name."""
import json

import pytest

from conftest import _run_reveal_direct

_BROKEN = b'\xff\xfe\x00bad'


def _sides(tmp_path, broken):
    left, right = tmp_path / 'd1', tmp_path / 'd2'
    for side, value in ((left, 1), (right, 2)):
        side.mkdir()
        (side / 'm.py').write_text(f'def c():\n    return {value}\n', encoding='utf-8')
        if broken:
            (side / 'broken.xlsx').write_bytes(_BROKEN)
    return left, right


def _element(left, right, *extra):
    return _run_reveal_direct('diff', left.as_posix(), f'{right.as_posix()}/c', *extra)


def test_json_names_the_file_and_exits_3(tmp_path):
    run = _element(*_sides(tmp_path, broken=True), '--format', 'json')
    assert run.returncode == 3, (run.returncode, run.stdout[-800:], run.stderr[-400:])
    document = json.loads(run.stdout)
    assert document['type'] == 'diff_element' and document['change'] == 'modified'
    failed = [w for w in document['meta']['warnings'] if w['type'] == 'analysis_failed']
    assert sorted(w['field'] for w in failed) == ['left', 'right']
    assert all(w['files'] == ['broken.xlsx'] for w in failed)


def test_text_names_the_file_and_exits_3(tmp_path):
    run = _element(*_sides(tmp_path, broken=True))
    assert run.returncode == 3, (run.returncode, run.stdout[-800:])
    assert 'broken.xlsx' in run.stdout + run.stderr


def test_directories_that_analyze_whole_still_exit_0(tmp_path):
    run = _element(*_sides(tmp_path, broken=False), '--format', 'json')
    assert run.returncode == 0, run.stderr[-400:]
    assert json.loads(run.stdout)['change'] == 'modified'
