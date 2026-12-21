"""A value that selects nothing says so in the spelling the user typed (found by the release sweep, BACK-2934)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from conftest import _run_reveal_direct as run  # noqa: E402

pytestmark = [pytest.mark.unit]


@pytest.fixture
def tree(tmp_path):
    (tmp_path / 'a.py').write_text('import b\n', encoding='utf-8')
    (tmp_path / 'b.py').write_text('X = 1\n', encoding='utf-8')
    return tmp_path.as_posix()


def test_a_focus_that_matches_no_file_is_not_a_ranked_answer(tree):
    result = run('pack', tree, '--focus', 'zzz_nothing')
    assert result.returncode == 0, result.stderr
    assert "--focus 'zzz_nothing' matches no file path here" in result.stderr  # where pack prints its notices
    document = json.loads(run('pack', tree, '--focus', 'zzz_nothing', '--format', 'json').stdout)
    assert 'matches no file path' in document['meta']['relevance_warning']


@pytest.mark.parametrize('extra', [('--focus', 'B'), ()])
def test_control_a_focus_that_matches_or_none_says_nothing_of_it(tree, extra):
    result = run('pack', tree, *extra)
    assert 'matches no file path' not in result.stdout + result.stderr


def test_a_refused_root_is_named_by_its_flag(tree):
    result = run('imports', tree, '--root', 'zzz_nothing')
    assert '--root zzz_nothing is not an existing directory' in result.stdout + result.stderr
    assert '?root=' not in result.stdout + result.stderr
