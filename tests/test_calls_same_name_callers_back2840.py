"""BACK-2840: two callers that share a name in one file are two records.

`calls --callers` keyed a caller by (file, bare name), so Go's `func NewCounterVec` and the method
`Factory.NewCounterVec` (promauto/auto.go in client_golang, RT03's key site) became one record: the second
caller's call landed under the first's definition line and call expression, and an agent following the
answer excluded the one real package-level call. A caller is identified by its definition as well
(file, name, caller_def_line), the identity the walk's next hop already used.
"""
import json

import pytest

from conftest import _run_reveal_direct

pytestmark = pytest.mark.component

# (file, source, target, [(caller, caller_def_line, call_expr, call_lines), ...])
SHAPES = {
    'go-func-and-method': ('auto.go', (
        'package p\n'                                           # 1
        '\n'                                                    # 2
        'func NewCounterVec(o int) int {\n'                     # 3
        '\treturn With(1).NewCounterVec(o)\n'                   # 4
        '}\n'                                                   # 5
        '\n'                                                    # 6
        'type Factory struct{}\n'                               # 7
        '\n'                                                    # 8
        'func (f Factory) NewCounterVec(o int) int {\n'         # 9
        '\treturn prometheus.NewCounterVec(o)\n'                # 10
        '}\n'),                                                 # 11
        'NewCounterVec', [('NewCounterVec', 3, 'With(1).NewCounterVec', [4]),
                          ('NewCounterVec', 9, 'prometheus.NewCounterVec', [10])]),
    'python-function-and-method': ('m.py', (
        'def target(x):\n'                                       # 1
        '    return x\n'                                        # 2
        '\n'                                                    # 3
        'def run():\n'                                          # 4
        '    return target(1)\n'                                # 5
        '\n'                                                    # 6
        'class Box:\n'                                          # 7
        '    def run(self):\n'                                  # 8
        '        return target(2)\n'),                          # 9
        'target', [('run', 4, 'target', [5]), ('run', 8, 'target', [9])]),
    'java-overloads': ('A.java', (
        'class A {\n'                                           # 1
        '    int target(int x) { return x; }\n'                 # 2
        '    int run(int x) {\n'                                # 3
        '        return target(x);\n'                           # 4
        '    }\n'                                               # 5
        '    int run(String s) {\n'                             # 6
        '        return target(1);\n'                           # 7
        '    }\n'                                               # 8
        '}\n'),                                                 # 9
        'target', [('run', 3, 'target', [4]), ('run', 6, 'target', [7])]),
}


@pytest.mark.parametrize('shape', SHAPES)
def test_same_name_callers_in_one_file_are_separate_records(tmp_path, monkeypatch, shape):
    name, source, target, expected = SHAPES[shape]
    (tmp_path / name).write_text(source, encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    result = _run_reveal_direct('calls', '.', '--callers', target, '--format', 'json')
    assert result.returncode == 0, result.stderr
    records = [r for level in json.loads(result.stdout)['levels'] for r in level['callers']]
    got = sorted((r['caller'], r['caller_def_line'], r['call_expr'], r['call_lines']) for r in records)
    assert got == sorted(expected)


def test_one_caller_reached_through_two_spellings_is_still_one_record(tmp_path, monkeypatch):
    """BACK-2714's merge stays: the same definition, an alias and the name, is one record with both lines."""
    (tmp_path / 'm.py').write_text(
        'def target():\n    return 1\n\n\nt = target\n\n\ndef caller():\n    target()\n    t()\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    result = _run_reveal_direct('calls', '.', '--callers', 'target', '--format', 'json')
    records = [r for level in json.loads(result.stdout)['levels'] for r in level['callers']]
    assert [(r['caller'], r['caller_def_line']) for r in records] == [('caller', 8)]
