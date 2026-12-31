"""Element views find the Elixir function the outline and the element read find (BACK-2747).

``reveal x.ex process_order`` read the function, ``--view effects`` on the same name exited 2 "could not find
function or method": the views resolve by node kind and every Elixir definition is a macro ``call`` node.
"""
import json

import pytest

from conftest import _run_reveal_direct as run

pytestmark = pytest.mark.component

SOURCE = '''defmodule Shop do
  def process_order(order) do
    total = order.price
    helper(total)
  end

  defp helper(t), do: t

  def kind(0), do: :zero
  def kind(_), do: :other
end
'''


@pytest.fixture
def module(tmp_path):
    path = tmp_path / 'x.ex'
    path.write_text(SOURCE, encoding='utf-8')
    return path


@pytest.mark.parametrize('view', ['boundary', 'effects', 'flow', 'exits'])
@pytest.mark.parametrize('name,span', [('process_order', (2, 5)), ('helper', (7, 7))])
def test_a_view_by_name_selects_the_span_the_element_read_prints(module, view, name, span):
    read = run(str(module), name, '--format', 'json')
    assert read.returncode == 0, read.stderr
    assert (json.loads(read.stdout)['line_start'], json.loads(read.stdout)['line_end']) == span
    answer = run(str(module), name, '--view', view, '--format', 'json')
    assert answer.returncode == 0, answer.stderr
    meta = json.loads(answer.stdout)['meta']
    assert (meta['line_start'], meta['line_end']) == span
    assert 'navigation_untested' in [warning.get('code') for warning in meta['warnings']]  # the tier is still named


def test_a_multi_clause_name_discloses_its_other_clause(module):
    answer = run(str(module), 'kind', '--view', 'flow')
    assert answer.returncode == 0, answer.stderr
    assert 'matches 2 definitions' in answer.stderr


def test_a_name_that_is_not_there_still_exits_2(module):
    answer = run(str(module), 'nope', '--view', 'effects')
    assert answer.returncode == 2, answer.stdout
    assert 'could not find function or method' in answer.stderr
