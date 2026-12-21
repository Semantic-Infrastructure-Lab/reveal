"""BACK-2305: an Elixir element view lists the variables a function needs, not its keywords and pattern names."""

import json

import pytest

from conftest import _run_reveal_direct

pytestmark = pytest.mark.component

SOURCE = '''defmodule M do
  def run(x, %{k: v} = opts) when x > limit do
    y = helper(x)
    {:ok, z} = File.read(y)
    fun = fn a -> a + v end
    case z do
      {:err, w} when w > floor -> w
      ^pinned -> order.id
      _ -> fun.(outer)
    end
  end

  def flows(list, bin) do
    <<size::8, rest::binary>> = bin
    %{"a" => b, c: d} = Enum.map(list, &helper/1)
    [h | t] = for i <- list, i > lim, do: i
    with {:ok, got} <- fetch(h), do: got
    if @enabled, do: "#{shown}", else: t |> Enum.sort() |> finish
    {b, d, size, rest}
  end
end
'''


def _answer(tmp_path, element, *flags):
    path = tmp_path / 'm.ex'
    path.write_text(SOURCE, encoding='utf-8')
    out = _run_reveal_direct(str(path), element, *flags, '--format', 'json')
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)['findings']


@pytest.mark.parametrize('element, needed', [
    ('run', {'x', 'v', 'opts', 'limit', 'floor', 'pinned', 'order', 'outer'}),
    ('flows', {'list', 'bin', 'lim', 'shown'}),
])
def test_inputs_are_the_names_the_body_does_not_bind(tmp_path, element, needed):
    """No ``def``, ``case`` or function name, no ``.id`` or ``File.read`` member, no name a pattern binds."""
    assert {row['var'] for row in _answer(tmp_path, element, '--inputs')} == needed


def test_a_match_writes_its_pattern_and_reads_its_value(tmp_path):
    rows = [(row['kind'], row['line']) for row in _answer(tmp_path, 'run', '--varflow=z')]
    assert rows == [('WRITE', 4), ('READ', 6)]


def test_a_clause_binding_stays_in_its_clause(tmp_path):
    rows = [(row['kind'], row['line']) for row in _answer(tmp_path, 'run', '--varflow=w')]
    assert rows == [('WRITE', 7), ('READ', 7), ('READ', 7)]
