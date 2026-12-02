"""``Module.function`` addresses an Elixir definition, on the read and on the views (BACK-2862).

``reveal x.ex Shop.process_order`` exited 2 although the outline's next-step hint teaches that form, and the
ambiguity note for a bare name called both definitions ``def``.
"""
import json

import pytest

from conftest import _run_reveal_direct as run

pytestmark = pytest.mark.component

SOURCE = '''defmodule App.Shop do
  defmodule Line do
    def total(l), do: l
  end

  def total(order) do
    order
  end

  def valid?(o) when is_map(o), do: true

  defmacro __using__(_) do
    quote do
      def injected, do: 1
    end
  end
end

defmodule Other do
  def total(x), do: x

  defimpl String.Chars, for: Other do
    def to_string(_), do: "o"
  end
end
'''


@pytest.fixture(scope='module')
def module(tmp_path_factory):
    path = tmp_path_factory.mktemp('ex') / 'x.ex'
    path.write_text(SOURCE, encoding='utf-8')
    return path


def _span(module, *argv):
    result = run(str(module), *argv, '--format', 'json')
    assert result.returncode == 0, result.stderr
    document = json.loads(result.stdout)
    meta = document.get('meta') or {}
    source = meta if 'from_line' in meta else document
    return source.get('from_line', source.get('line_start')), source.get('to_line', source.get('line_end'))


@pytest.mark.parametrize('address,span', [
    ('App.Shop.total', (6, 8)), ('Shop.total', (6, 8)), ('Other.total', (20, 20)),
    ('App.Shop.Line.total', (3, 3)), ('Line.total', (3, 3)), ('Shop.valid?', (10, 10)),
    ('App.Shop', (1, 17)), ('App.Shop.Line', (2, 4)),
])
def test_a_module_qualified_name_reads_that_definition(module, address, span):
    assert _span(module, address) == span


@pytest.mark.parametrize('view', ['effects', 'flow', 'boundary', 'exits'])
def test_a_view_takes_the_same_address(module, view):
    assert _span(module, 'Other.total', '--view', view) == (20, 20)


@pytest.mark.parametrize('address', ['Other.valid?', 'App.total', 'Shop.injected', 'Other.to_string', 'Nope.total'])
def test_a_name_the_module_does_not_define_exits_2(module, address):
    result = run(str(module), address)
    assert result.returncode == 2, result.stdout


@pytest.mark.parametrize('address,span', [('User.valid?', (2, 4)), ('User.save!', (5, 6))])
def test_a_ruby_predicate_or_bang_method_is_addressed_the_same_way(tmp_path, address, span):
    path = tmp_path / 'u.rb'
    path.write_text('class User\n  def valid?\n    true\n  end\n  def save!\n  end\nend\n', encoding='utf-8')
    assert _span(path, address) == span


def test_the_ambiguity_note_names_each_definition_by_its_module(module):
    result = run(str(module), 'total', '--format', 'json')
    assert result.returncode == 0, result.stderr
    candidates = json.loads(result.stdout)['candidates']
    assert [c['name'] for c in candidates] == ['App.Shop.Line.total', 'App.Shop.total', 'Other.total']
    assert [c['address'] for c in candidates] == ['App.Shop.Line.total', 'App.Shop.total', 'Other.total']
