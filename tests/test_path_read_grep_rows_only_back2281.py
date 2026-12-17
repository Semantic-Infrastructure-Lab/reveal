"""``reveal FILE --format grep`` prints only ``path:line:name`` rows (BACK-2281 F47).

The file outline in grep format printed ``File: ...``, ``Functions (n):`` and blank lines between its rows, so
piping it to a ``path:line`` consumer broke; ``reveal ast FILE --format grep`` already printed rows only.
"""
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from conftest import _run_reveal_direct as run  # noqa: E402

pytestmark = [pytest.mark.unit]

_ROW = re.compile(r'^.+:\d+:.+$')  # the path may hold a drive colon (C:/...)


@pytest.mark.parametrize('name,source', [
    ('g.py', 'import os\n\nclass K:\n    def m(self):\n        pass\n\ndef f():\n    return 1\n'),
    ('h.md', '# T\n\n## Sub\ntext\n'),
])
def test_every_line_is_a_grep_row(tmp_path, name, source):
    (tmp_path / name).write_text(source, encoding='utf-8')
    result = run((tmp_path / name).as_posix(), '--format', 'grep')
    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    assert lines and all(_ROW.match(line) for line in lines), result.stdout
