"""BACK-2841: a Lua function literal bound to one name reads from its binding.

`reveal f.lua documented` on `local documented = function(x)` printed `function(x)`: the element
node is the literal, so the line it cited lost its binding (JS/TS had the same bug, BACK-2837).
The literal widens to its assignment (or `local` declaration) when that binds one name, and to
its table field; an assignment that binds several names keeps the literal.
"""
import json

import pytest

from conftest import _run_reveal_direct

pytestmark = pytest.mark.component

SOURCE = (
    'local M = {}\n'                                   # 1
    '\n'                                               # 2
    'local single = function(x)\n'                     # 3
    '  return x\n'                                     # 4
    'end\n'                                            # 5
    '\n'                                               # 6
    'M.member = function(x)\n'                         # 7
    '  return x\n'                                     # 8
    'end\n'                                            # 9
    '\n'                                               # 10
    'local T = {\n'                                    # 11
    '  field = function() return 1 end,\n'             # 12
    '}\n'                                              # 13
    '\n'                                               # 14
    'local a, b = function() return 1 end, function() return 2 end\n'  # 15
)


@pytest.mark.parametrize('element,first_line,line_start', [
    ('single', 'local single = function(x)', 3),
    ('M.member', 'M.member = function(x)', 7),
    ('field', '  field = function() return 1 end', 12),
    ('a', 'function() return 1 end', 15),  # several names: the literal alone
])
def test_bound_lua_function_reads_from_its_binding(tmp_path, monkeypatch, element, first_line, line_start):
    (tmp_path / 'm.lua').write_text(SOURCE, encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    result = _run_reveal_direct('m.lua', element, '--format', 'json')
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data['content'].split('\n')[0] == first_line
    assert data['line_start'] == line_start


def test_line_route_names_the_bound_function(tmp_path, monkeypatch):
    (tmp_path / 'm.lua').write_text(SOURCE, encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    data = json.loads(_run_reveal_direct('m.lua', ':4', '--format', 'json').stdout)
    assert (data['name'], data['line_start'], data['line_end']) == ('single', 3, 5)
