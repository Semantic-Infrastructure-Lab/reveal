"""``--max-items N`` cuts overview's map sections and surface's categories in text (BACK-2669).

Both printed every row and "Note: --max-items has no effect". Each section states how many it shows of its own total,
so the cut must move that figure too, not print a second, contradictory one.
"""
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from conftest import _run_reveal_direct as run  # noqa: E402

pytestmark = [pytest.mark.unit]


@pytest.fixture
def tree(tmp_path):
    for n in range(8):
        (tmp_path / f'm{n}.py').write_text(
            f"import os\nimport m{(n + 1) % 8}\nimport requests\nX = os.environ['A{n}']\n", encoding='utf-8')
    return tmp_path.as_posix()


def test_overview_sections_show_n_of_their_own_total(tree):
    result = run('overview', tree, '--max-items', '2')
    assert result.returncode == 0, result.stderr
    assert 'Most imported files  (showing 2 of 8 observed)' in result.stdout
    assert len(re.findall(r'^  m\d\.py  fan-in', result.stdout, re.M)) == 2
    assert 'map.fan_in.rows: showing 2 of 8' in result.stdout and 'raise --max-items' in result.stdout
    assert 'no effect' not in result.stdout + result.stderr


def test_surface_categories_keep_their_uncut_count(tree):
    result = run('surface', tree, '--max-items', '3')
    assert result.returncode == 0, result.stderr
    assert 'Environment variables (8):' in result.stdout
    assert len(re.findall(r'^  A\d  ', result.stdout, re.M)) == 3
    assert 'showing 3 of 8' in result.stdout and 'raise --max-items' in result.stdout
    assert 'no effect' not in result.stdout + result.stderr


def test_surface_directory_rollup(tmp_path):
    for n in range(4):
        (tmp_path / f'd{n}').mkdir()
        (tmp_path / f'd{n}' / 'a.py').write_text("import os\nX = os.environ['A']\n", encoding='utf-8')
    result = run('surface', tmp_path.as_posix(), '--view', 'dir', '--max-items', '1')
    assert 'By directory (4):' in result.stdout and 'showing 1 of 4' in result.stdout
    assert len(re.findall(r'^  d\d ', result.stdout, re.M)) == 1


@pytest.mark.parametrize('noun,rows', [('overview', lambda d: d['map']['fan_in']), ('surface', lambda d: d['surfaces']['env'])])
def test_json_is_unchanged(tree, noun, rows):
    plain, capped = (rows(json.loads(run(noun, tree, *extra, '--format', 'json').stdout))
                     for extra in ((), ('--max-items', '1')))
    assert plain == capped


@pytest.mark.parametrize('noun', ['overview', 'surface'])
def test_control_without_the_flag_nothing_is_cut(tree, noun):
    assert 'max-items' not in run(noun, tree).stdout
