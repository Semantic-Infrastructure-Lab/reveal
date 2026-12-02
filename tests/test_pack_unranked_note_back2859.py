"""A pack that computed no graph signal says in its text how it ranked (BACK-2859).

BACK-2599 folded the standing notice into the ``Rules:`` pointer, leaving text readers with a JSON field name and no
word that the files were picked by name and recency only.
"""
import pytest

from conftest import _run_reveal_direct as run

pytestmark = pytest.mark.component

NOTE = 'Ranked by file name and recency only'


@pytest.fixture
def project(tmp_path):
    (tmp_path / 'module.py').write_text('def f():\n    return 1\n', encoding='utf-8')
    return tmp_path


def test_default_pack_text_says_how_it_ranked_and_how_to_do_better(project):
    answer = run('pack', str(project))
    assert answer.returncode == 0, answer.stderr
    line, = [line for line in answer.stdout.splitlines() if NOTE in line]
    assert '--architecture' in line and '--focus' in line


@pytest.mark.parametrize('flags', [('--architecture',), ('--focus', 'module')])
def test_a_computed_signal_carries_no_such_line(project, flags):
    answer = run('pack', str(project), *flags)
    assert answer.returncode == 0, answer.stderr
    assert NOTE not in answer.stdout
