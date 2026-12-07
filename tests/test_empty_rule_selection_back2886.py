"""An empty --select is refused, never read as "every rule" (BACK-2886)."""

import pytest

from conftest import _run_reveal_direct
from reveal import mcp_server

_CODE = 'import os\n\ndef f():\n    try:\n        pass\n    except:\n        pass\n'


@pytest.fixture
def source(tmp_path):
    path = tmp_path / 'm.py'
    path.write_text(_CODE, encoding='utf-8')
    return str(path)


@pytest.mark.parametrize('value', [',', '', ' , '])
@pytest.mark.parametrize('form', [('check', '{path}'), ('{path}', '--check'), ('health', '{path}')])
def test_empty_select_exits_2(source, form, value):
    result = _run_reveal_direct(*[part.format(path=source) for part in form], f'--select={value}')
    assert result.returncode == 2, result.stdout
    assert 'names no rule' in result.stderr


def test_empty_ignore_still_ignores_nothing(source):
    plain = _run_reveal_direct('check', source)
    empty = _run_reveal_direct('check', source, '--ignore=')
    assert (empty.returncode, empty.stdout) == (plain.returncode, plain.stdout)
    assert 'B001' in empty.stdout


def test_a_real_selection_still_runs(source):
    result = _run_reveal_direct('check', source, '--select', 'B,')
    assert result.returncode == 1 and 'B001' in result.stdout and 'I001' not in result.stdout


def test_mcp_refuses_a_selection_of_nothing_and_keeps_its_default(source):
    refused = str(mcp_server.reveal_check(source, select=','))
    assert 'names no rule' in refused and 'B001' not in refused
    assert 'B001' in mcp_server.reveal_check(source)
