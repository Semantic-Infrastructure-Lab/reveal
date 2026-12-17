"""``check`` text says how many files it did not analyze, as JSON's ``scope.skipped_no_analyzer`` does (BACK-3014)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from conftest import _run_reveal_direct as run  # noqa: E402

pytestmark = [pytest.mark.unit]


def test_the_summary_counts_the_files_no_analyzer_reads(tmp_path):
    (tmp_path / 'a.py').write_text('def f():\n    return 1\n', encoding='utf-8')
    (tmp_path / 'n.xyz').write_text('hello\n', encoding='utf-8')
    (tmp_path / 'm.foo').write_text('x\n', encoding='utf-8')
    text = run('check', tmp_path.as_posix())
    assert 'Checked 1 files; 2 other files not analyzed (no analyzer reads them)' in text.stdout, text.stdout
    document = json.loads(run('check', tmp_path.as_posix(), '--format', 'json').stdout)
    assert document['scope']['skipped_no_analyzer'] == 2


def test_nothing_skipped_says_nothing_more(tmp_path):
    (tmp_path / 'a.py').write_text('def f():\n    return 1\n', encoding='utf-8')
    text = run('check', tmp_path.as_posix())
    assert 'Checked 1 files\n' in text.stdout and 'not analyzed' not in text.stdout
