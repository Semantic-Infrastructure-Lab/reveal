"""A DOT graph of calls is valid whatever a call or a definition is called (BACK-3237).

``", ".join(xs)`` and ``require("x").go(1)`` keep their receiver text as the callee, and a C++ literal operator is
named ``operator"" _km``. Each name went between two double quotes as written, so Graphviz stopped at the second
one. In the DOT language a quoted ID holds a double quote as ``\\"``.
"""
import re

import pytest

from conftest import _run_reveal_direct as run

pytestmark = pytest.mark.component

# One statement of the graphs calls draws: a quoted ID, an optional edge to another, optional attributes. Inside a
# quoted ID a double quote is legal only after a backslash (the DOT grammar's ID production).
_ID = r'"(?:[^"\\]|\\.)*"'
_STATEMENT = re.compile(rf'  {_ID}(?: -> {_ID})?(?: \[(?:[a-z]+=(?:\w+|{_ID})[ ,]?)+\])?;')

FILES = {
    'm.py': 'def outer(xs):\n    return inner("\\n".join(xs))\n\n\ndef inner(s):\n    return s\n',
    'a.js': 'function main() { require("x").go(1); helper(); }\nfunction helper() {}\n',
    'k.cpp': 'int f(long double x) { return 1; }\nint operator"" _km(long double x) { return f(x); }\n',
}


@pytest.fixture
def root(tmp_path):
    for name, text in FILES.items():
        (tmp_path / name).write_text(text, encoding='utf-8')
    return tmp_path.as_posix()


def _statements(root, *flags):
    result = run('calls', root, *flags, '--format', 'dot')
    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    assert lines[0] == 'digraph calls {' and lines[-1] == '}'
    return [line for line in lines[1:-1] if line.lstrip().startswith('"')]


@pytest.mark.parametrize('flags, expected', [
    (['--callees', 'main', '--depth', '2'], r'  "main" -> "require(\"x\").go" [style=dashed color=gray];'),
    (['--callees', 'outer', '--depth', '2'], r'  "outer" -> "\"\\n\".join" [style=dashed color=gray];'),
    (['--callees', 'operator"" _km', '--depth', '2'], r'  "operator\"\" _km" [style=filled fillcolor=lightblue];'),
    (['--callers', 'f'], r'  "operator\"\" _km" -> "f";'),
], ids=['a string in the receiver', 'a backslash in the string', 'the root', 'a caller'])
def test_a_double_quote_in_a_name_is_escaped(root, flags, expected):
    statements = _statements(root, *flags)
    assert expected in statements
    assert [line for line in statements if not _STATEMENT.fullmatch(line)] == []


def test_a_plain_name_is_written_as_it_was(root):
    """The control: no name here needs an escape, and the graph is the one printed before."""
    assert _statements(root, '--callers', 'helper') == ['  "main" -> "helper";']
