"""A callee label past 80 characters prints its outermost argument lists as ``(...)`` in text (BACK-3003).

A call on an anonymous-class receiver (``new Thread(new Runnable() { ... }).start()``) printed the receiver's whole
collapsed body as its callee label; definition names never did. JSON keeps the exact text the call index matches on.
"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from conftest import _run_reveal_direct as run  # noqa: E402

from reveal.adapters.calls.renderer import short_callee  # noqa: E402

pytestmark = [pytest.mark.unit]

_JAVA = ('class A {\n    void go() {\n        new Thread(new Runnable() { public void run() { System.out.println('
         '"hello world from an anonymous class body that is long"); } }).start();\n        helper();\n    }\n'
         '    void helper() {}\n}\n')


def test_the_text_label_collapses_the_receiver_arguments(tmp_path):
    (tmp_path / 'A.java').write_text(_JAVA, encoding='utf-8')
    text = run('calls', tmp_path.as_posix(), '--callees', 'go')
    assert '→ new Thread(...).start [line 3]' in text.stdout, text.stdout
    assert 'System.out' not in text.stdout
    document = json.loads(run('calls', tmp_path.as_posix(), '--callees', 'go', '--format', 'json').stdout)
    assert 'System.out.println' in json.dumps(document)  # JSON keeps the exact callee text


def test_a_short_label_is_unchanged():
    assert short_callee('a.b(x).c') == 'a.b(x).c'
    assert short_callee('f(' + 'x' * 90 + ')(y).g') == 'f(...)(...).g'
