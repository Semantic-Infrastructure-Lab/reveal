"""A name read by a Python `case` pattern is used, and a name a pattern binds is not (BACK-3232).

`case Color.RED` reads `Color` and `case Point()` reads `Point` (removing the import is a NameError); `case os` binds
a new local `os` and reads nothing (Python reference, 8.6.4.4 and 8.6.4.5). Expected rows: `ruff --select F401`.
"""
import json

import pytest

from conftest import _run_reveal_direct

PATTERNS = {
    'value': 'Color.RED',
    'class': 'Color()',
    'dotted class': 'Color.Inner(x=1)',
    'inside a mapping': '{"k": Color.RED, **rest}',
    'inside a sequence': '[Color.RED, *rest]',
    'inside an or': '1 | Color.RED',
    'inside a class': 'Other(Color.RED)',
    'with an alias': 'Color() as c',
}


def _unused(tmp_path, pattern, view):
    (tmp_path / '.git').mkdir()
    path = tmp_path / 'm.py'
    path.write_text('from enums import Color\nimport sys\n\n\ndef f(v):\n    match v:\n'
                    f'        case {pattern}:\n            return 1\n', encoding='utf-8')
    if view == 'check':
        result = _run_reveal_direct('check', str(path), '--select', 'I001', '--format', 'json')
        return sorted(row['line'] for row in json.loads(result.stdout)['files'][0]['detections'])
    result = _run_reveal_direct('imports', str(tmp_path), '--unused', '--format', 'json')
    return sorted(row['line'] for row in json.loads(result.stdout)['unused'])


@pytest.mark.parametrize('view', ['imports', 'check'])
@pytest.mark.parametrize('pattern', PATTERNS.values(), ids=PATTERNS.keys())
def test_a_name_a_pattern_reads_is_used(tmp_path, pattern, view):
    assert _unused(tmp_path, pattern, view) == [2]  # `sys` only, the control


@pytest.mark.parametrize('pattern', ['Color', '[Color, 1]', '{"k": Color}'])
def test_a_name_a_pattern_binds_is_not_a_use(tmp_path, pattern):
    assert _unused(tmp_path, pattern, 'imports') == [1, 2]
