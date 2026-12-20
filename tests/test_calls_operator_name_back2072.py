"""Asking calls for an operator token says it is not indexed; the standing limit names it (BACK-2072)."""
import json
import subprocess
import sys

import pytest

pytestmark = pytest.mark.cli

RB = 'class V\n  def [](i); i; end\n  def +(o); o; end\nend\nv = V.new\nv[1]\nv + v\n'


def _calls(tmp_path, *argv):
    out = subprocess.run([sys.executable, '-m', 'reveal', 'calls', '.', *argv, '--format', 'json'],
                         capture_output=True, text=True, encoding='utf-8', cwd=tmp_path, timeout=120)
    return json.loads(out.stdout)


@pytest.mark.parametrize('name', ['[]', '+', '=~'])
def test_operator_token_gets_a_warning(tmp_path, name):
    (tmp_path / 'a.rb').write_text(RB, encoding='utf-8')
    doc = _calls(tmp_path, '--callers', name)
    assert 'operator_not_indexed' in [w['type'] for w in doc['meta']['warnings']]


def test_ordinary_name_gets_no_operator_warning_and_limit_is_standing(tmp_path):
    (tmp_path / 'a.rb').write_text(RB + 'def helper; end\nhelper\n', encoding='utf-8')
    doc = _calls(tmp_path, '--callers', 'helper')
    assert 'operator_not_indexed' not in [w['type'] for w in doc['meta']['warnings']]
    assert any('Operator and subscript uses' in line for line in doc['meta']['known_limits'])
