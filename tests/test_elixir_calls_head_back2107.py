"""An Elixir definition's head and a field read are not calls (BACK-2107)."""
import json

import pytest

from conftest import _run_reveal_direct as run

pytestmark = pytest.mark.component

SOURCE = '''defmodule M do
  def run(x) do
    y = x.name
    helper(y)
    IO.puts(y)
  end

  def helper(v) when is_binary(v), do: v

  def loop(n), do: loop(n - 1)
end
'''


@pytest.fixture(scope='module')
def project(tmp_path_factory):
    root = tmp_path_factory.mktemp('exc')
    (root / 'm.ex').write_text(SOURCE, encoding='utf-8')
    return root


def _structure(project):
    result = run(str(project / 'm.ex'), '--format', 'json')
    assert result.returncode == 0, result.stderr
    return {f['name']: f['calls'] for f in json.loads(result.stdout)['structure']['functions']}


def test_a_function_calls_only_what_its_body_calls(project):
    calls = _structure(project)
    assert calls['run'] == ['helper', 'IO.puts']
    assert calls['helper'] == ['is_binary']


def test_a_real_recursive_call_stays(project):
    assert _structure(project)['loop'] == ['loop']


def test_callers_do_not_list_a_function_for_its_own_head(project):
    result = run('calls', str(project), '--callers', 'run', '--format', 'json')
    assert result.returncode == 0, result.stderr
    assert '"caller": "run"' not in result.stdout
