"""C/C++ outlines say they list definitions only (BACK-1414)."""
import json
import subprocess
import sys

import pytest

pytestmark = pytest.mark.cli
HEADER = 'class IFile { public: virtual int read(char*,int)=0; virtual void close()=0; virtual bool ok() const {return true;} int size() const; };\n'


def _reveal(cwd, *argv):
    return subprocess.run([sys.executable, '-m', 'reveal', *argv], capture_output=True, text=True,
                          encoding='utf-8', cwd=cwd, timeout=120).stdout


def test_header_outline_names_the_limit_in_text_and_json(tmp_path):
    (tmp_path / 'h.hpp').write_text(HEADER, encoding='utf-8')
    assert 'definitions only' in _reveal(tmp_path, 'h.hpp')
    limits = json.loads(_reveal(tmp_path, 'h.hpp', '--format', 'json'))['meta']['known_limits']
    assert len(limits) == 1 and 'declared without a body' in limits[0]


def test_python_outline_carries_no_such_limit(tmp_path):
    (tmp_path / 'a.py').write_text('def f():\n    pass\n', encoding='utf-8')
    assert 'known_limits' not in json.loads(_reveal(tmp_path, 'a.py', '--format', 'json'))['meta']
    assert 'definitions only' not in _reveal(tmp_path, 'a.py')
