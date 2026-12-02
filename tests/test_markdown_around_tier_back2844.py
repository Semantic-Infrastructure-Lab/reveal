"""``:N --around`` on markdown is a plain line window, not untested code navigation (BACK-2844)."""
import pytest

from conftest import _run_reveal_direct as run

pytestmark = pytest.mark.component


def test_a_markdown_line_window_carries_no_code_navigation_warning(tmp_path):
    path = tmp_path / 'guide.md'
    path.write_text('# Guide\n\n## Retry\n\nWe retry.\n', encoding='utf-8')
    answer = run(str(path), ':3', '--around')
    assert answer.returncode == 0, answer.stderr
    assert 'We retry.' in answer.stdout
    assert 'untested' not in answer.stdout + answer.stderr
