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
