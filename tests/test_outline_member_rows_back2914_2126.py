"""Protobuf rpc rows print the name once (BACK-2914); Zig functions carry called_by (BACK-2126)."""
import json
import subprocess
import sys

import pytest

pytestmark = pytest.mark.cli


def _reveal(*argv, cwd):
    return subprocess.run([sys.executable, '-m', 'reveal', *argv], capture_output=True, text=True,
                          encoding='utf-8', cwd=cwd, timeout=120)


def test_protobuf_rpc_row_and_signature_do_not_repeat_the_name(tmp_path):
    (tmp_path / 's.proto').write_text(
        'syntax = "proto3";\nmessage Order {}\nservice S {\n  rpc GetOrder(Order) returns (Order);\n'
        '  rpc Watch(Order) returns (stream Order);\n}\n', encoding='utf-8')
    text = _reveal('s.proto', cwd=tmp_path).stdout
    assert 'GetOrder(Order) returns (Order)' in text and 'GetOrderGetOrder' not in text
    rpcs = json.loads(_reveal('s.proto', '--format', 'json', cwd=tmp_path).stdout)['structure']['rpcs']
    assert {r['name']: r['signature'] for r in rpcs} == {
        'GetOrder': '(Order) returns (Order)', 'Watch': '(Order) returns (stream Order)'}


def test_zig_functions_report_called_by_and_match_callers_filter(tmp_path):
    (tmp_path / 'a.zig').write_text(
        'fn helper() void {}\npub fn caller() void { helper(); }\npub fn main() void { helper(); caller(); }\n',
        encoding='utf-8')
    funcs = json.loads(_reveal('a.zig', '--format', 'json', cwd=tmp_path).stdout)['structure']['functions']
    assert {f['name']: sorted(f['called_by']) for f in funcs} == {
        'helper': ['caller', 'main'], 'caller': ['main'], 'main': []}
    out = _reveal('ast', '.', '--where', 'callers>0', cwd=tmp_path).stdout
    assert 'helper' in out and 'caller' in out


PS1 = '''function Get-Top {
  param($x)
  return $x
}

class Widget {
    [string]$Name
    Widget([string]$n) { $this.Name = $n }
    [string] Describe() { return "W " + $this.Name }
    static [int] Count() { return 1 }
}
'''


def test_powershell_classes_and_methods_are_outlined_and_resolvable(tmp_path):
    (tmp_path / 's.ps1').write_text(PS1, encoding='utf-8')
    text = _reveal('s.ps1', cwd=tmp_path).stdout
    for row in (':6      Widget', 'Widget.Widget([string]$n)', 'Widget.Describe()', 'Widget.Count()', 'Get-Top'):
        assert row in text, row
    extracted = _reveal('s.ps1', 'Widget.Describe', cwd=tmp_path)
    assert extracted.returncode == 0 and 'Describe() { return' in extracted.stdout
    ctor = _reveal('s.ps1', 'Widget.Widget', cwd=tmp_path)
    assert ctor.returncode == 0 and '$this.Name = $n' in ctor.stdout and 'Describe' not in ctor.stdout


@pytest.mark.parametrize('name, source, rows', [
    ('s.zig', 'const A = struct {\n    x: i32,\n    pub fn m(self: A) i32 { return self.x; }\n};\npub fn top() void {}\n',
     ['A.m(self)', ':5      top']),
    ('s.ex', 'defmodule App.Shop do\n  def total(x), do: x\n  defmodule Inner do\n    def h, do: 2\n  end\nend\n'
             'defimpl P, for: X do\n  def p(_), do: 1\nend\n',
     ['App.Shop.total(x)', 'App.Shop.Inner.h', ':8      p(_)']),
])
def test_zig_and_elixir_member_rows_are_qualified_like_python(tmp_path, name, source, rows):
    (tmp_path / name).write_text(source, encoding='utf-8')
    text = _reveal(name, cwd=tmp_path).stdout
    for row in rows:
        assert row in text, (row, text)
