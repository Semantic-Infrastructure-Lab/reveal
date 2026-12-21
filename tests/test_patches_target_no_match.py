"""``patches --target`` that matches no patched target says so, instead of only listing nothing (BACK-3076)."""
import pytest

from conftest import _run_reveal_direct

pytestmark = pytest.mark.component


@pytest.fixture
def suite(tmp_path, monkeypatch):
    (tmp_path / 'tests').mkdir()
    (tmp_path / 'tests' / 'test_a.py').write_text(
        'from unittest.mock import patch\n\n\n@patch("src.a.f")\ndef test_a(m):\n    pass\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)


def test_a_pattern_that_matches_nothing_is_named(suite):
    run = _run_reveal_direct('patches', 'tests', '--target', 'zzz_bogus')
    assert run.returncode == 0, run.stderr
    assert "--target 'zzz_bogus' matches none of the 1 patched target(s)" in run.stdout + run.stderr


@pytest.mark.parametrize('options', [('--target', 'src.a'), ('--target', 'src.a', '--min', '5'), ()])
def test_control_a_match_and_other_filters_do_not_claim_it(suite, options):
    run = _run_reveal_direct('patches', 'tests', *options)
    assert 'matches none of' not in run.stdout + run.stderr
