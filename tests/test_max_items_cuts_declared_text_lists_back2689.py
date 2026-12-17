"""``--max-items N`` cuts each list a noun's text view declares (``text_row_caps``) to N rows (BACK-2689).

``reveal imports DIR --unused --max-items 1`` printed every unused import with "Note: --max-items has no effect": the
router dropped the noun's default text cap when the request named ``--max-items`` and expected the adapter to apply it,
which imports never did. The router now applies it through the declared text lists, names it in the cut's hint, and the
flag reads as used. JSON keeps every row, as it does for the default text cap.
"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from conftest import _run_reveal_direct as run  # noqa: E402

pytestmark = [pytest.mark.unit]


@pytest.fixture
def tree(tmp_path):
    for n in range(1, 5):
        (tmp_path / f'm{n}.py').write_text('import os\nimport sys\nimport json\n', encoding='utf-8')
    return tmp_path


def test_max_items_cuts_the_unused_list(tree):
    result = run('imports', tree.as_posix(), '--unused', '--max-items', '1')
    assert result.returncode == 0, result.stderr
    rows = [line for line in result.stdout.splitlines() if line.startswith('  m') and ' - ' in line]
    assert len(rows) == 1, result.stdout
    assert 'showing 1 of 12' in result.stdout and 'raise --max-items' in result.stdout
    assert 'has no effect' not in result.stdout + result.stderr


def test_json_keeps_every_row(tree):
    document = json.loads(run('imports', tree.as_posix(), '--unused', '--max-items', '1', '--format', 'json').stdout)
    assert len(document['unused']) == 12


def test_without_max_items_the_default_text_cap_stands(tree):
    result = run('imports', tree.as_posix(), '--unused')
    assert 'showing 10 of 12' in result.stdout and '--limit N sets the cap' in result.stdout
