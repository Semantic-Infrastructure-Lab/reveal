"""BACK-2217: scripts/check_file_size.py, the ratchet on Python files over M101's 1,000 lines."""

import importlib.util
import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.component

_spec = importlib.util.spec_from_file_location(
    'check_file_size', Path(__file__).resolve().parent.parent / 'scripts' / 'check_file_size.py')
ratchet = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ratchet)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A checkout whose reveal/big.py has 1,210 lines, frozen at 1,250."""
    (tmp_path / 'reveal').mkdir()
    (tmp_path / 'scripts').mkdir()
    monkeypatch.setattr(ratchet, 'ROOT', tmp_path)
    monkeypatch.setattr(ratchet, 'BASELINE', tmp_path / 'scripts' / 'file_size_baseline.json')
    monkeypatch.setattr(ratchet, 'sizes', lambda root=tmp_path, real=ratchet.sizes: real(root))

    def write(name, lines):
        (tmp_path / 'reveal' / name).write_text('x = 1\n' * lines, encoding='utf-8')
    write('big.py', 1210)
    write('small.py', 1000)
    assert ratchet.main(['--update-baseline']) == 0
    return write


def _baseline():
    return json.loads(ratchet.BASELINE.read_text(encoding='utf-8'))


def test_a_fix_fits_under_the_ceiling_and_a_feature_does_not(repo, capsys):
    assert _baseline() == {'reveal/big.py': 1250}
    repo('big.py', 1250)
    assert ratchet.main([]) == 0
    repo('big.py', 1251)
    assert ratchet.main([]) == 1
    assert 'reveal/big.py: 1251 lines, ceiling 1250' in capsys.readouterr().out
    assert ratchet.main(['--update-baseline']) == 1 and _baseline() == {'reveal/big.py': 1250}


def test_no_new_file_crosses_the_line(repo, capsys):
    repo('small.py', 1001)
    assert ratchet.main([]) == 1
    assert 'reveal/small.py: 1001 lines, new over 1000' in capsys.readouterr().out
    assert ratchet.main(['--update-baseline']) == 1


def test_a_smaller_file_must_be_locked_in(repo):
    repo('big.py', 1150)
    assert ratchet.main([]) == 1
    assert ratchet.main(['--update-baseline']) == 0 and _baseline() == {'reveal/big.py': 1150}
    repo('big.py', 900)
    assert ratchet.main(['--update-baseline']) == 0 and _baseline() == {}


def test_a_moved_file_is_accepted(repo, tmp_path):
    (tmp_path / 'reveal' / 'big.py').rename(tmp_path / 'reveal' / 'renamed.py')
    assert ratchet.main([]) == 1
    assert ratchet.main(['--update-baseline']) == 0 and _baseline() == {'reveal/renamed.py': 1250}
