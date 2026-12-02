"""The effects view classifies Elixir's I/O calls, and reads no declaration as a call (BACK-2863).

A function doing ``File.write!`` and ``System.get_env`` answered "No classified side effects": Elixir had no
taxonomy. Its ``def rename(a)`` head, a ``call`` node like every definition, was itself tagged a file effect.
"""
import json

import pytest

from conftest import _run_reveal_direct as run

pytestmark = pytest.mark.component

SOURCE = '''defmodule Shop do
  def process_order(order, db) do
    Logger.info("processing")
    File.write!("/tmp/o.txt", order.id)
    key = System.get_env("API_KEY")
    {:ok, resp} = HTTPoison.get("https://example.com")
    MyApp.Repo.insert(order)
    order |> Repo.update!()
    Process.sleep(5)
    Req.post!(key)
    :httpc.request(key)
    name = db.name
    file = order.file.read
    Application.get_env(:shop, :x)
    MyFile.write!(name)
    Enum.map(resp, &to_string/1)
  end

  def render(conn, path) do
    halt(conn)
    Modal.open(path)
    rename(path)
    log(conn)
    Logger.metadata(user: 1)
    System.halt(1)
  end

  def rename(a), do: a

  def napping(n) when Process.sleep(n) do
    :ok
  end

  def sleep(n) when n > 0 do
    :ok
  end
end
'''

EXPECTED = [(3, 'log'), (4, 'file'), (5, 'env'), (6, 'http'), (7, 'db'), (8, 'db'), (9, 'sleep'),
            (10, 'http'), (11, 'http')]


@pytest.fixture(scope='module')
def module(tmp_path_factory):
    path = tmp_path_factory.mktemp('ex') / 'x.ex'
    path.write_text(SOURCE, encoding='utf-8')
    return path


def _effects(module, element):
    result = run(str(module), element, '--view', 'effects', '--format', 'json')
    assert result.returncode == 0, result.stderr
    return [(row['line'], row['kind']) for row in json.loads(result.stdout)['findings'] if row['kind']]


def test_each_io_call_is_classified_and_nothing_else_is(module):
    assert _effects(module, 'process_order') == EXPECTED


def test_a_call_in_a_guard_is_still_a_call(module):
    assert [kind for _, kind in _effects(module, 'napping')] == ['sleep']


def test_a_local_name_that_merely_sounds_like_io_is_not_an_effect(module):
    assert [kind for _, kind in _effects(module, 'render')] == ['hard_stop']  # System.halt alone


@pytest.mark.parametrize('name', ['rename', 'sleep'])
def test_a_definition_named_like_an_effect_is_not_an_effect(module, name):
    assert _effects(module, name) == []
