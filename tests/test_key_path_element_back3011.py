"""A dotted key path is an element of a JSON or YAML file (BACK-3011).

The help screen and COMMAND_MODEL section 1 teach ``ELEMENT = Name | Class.method | "Heading" | :N-M | key.path``,
but ``reveal config.json service.mode`` exited 2 ("Element 'service.mode' not found"): the data analyzers matched only
top-level keys. First-call Q23 asked for exactly this read and failed 3 of 3 at the cut head. The path read now walks
nested mappings, and a key that itself holds a dot is still read whole first.
"""
import json

import pytest

from conftest import _run_reveal_direct as run

CONFIG_JSON = '''{
  "name": "app",
  "service": {
    "mode": "test",
    "limits": {
      "cpu": 2
    }
  },
  "a.b": 1,
  "a": {"b": 2},
  "x.y": {"z": 3},
  "items": [1, 2]
}
'''

CONFIG_YAML = '''name: app
service:
  mode: test
  limits:
    cpu: 2
inline: {k: v, n: 1}
'''


def element(path, name):
    result = run(str(path), name, '--format', 'json')
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


@pytest.fixture
def config_json(tmp_path):
    path = tmp_path / 'config.json'
    path.write_text(CONFIG_JSON, encoding='utf-8')
    return path


@pytest.fixture
def config_yaml(tmp_path):
    path = tmp_path / 'config.yaml'
    path.write_text(CONFIG_YAML, encoding='utf-8')
    return path


def span(answer):
    return answer['line_start'], answer['line_end']


@pytest.mark.parametrize('name, lines, text', [
    ('service.mode', (4, 4), '"mode": "test"'),
    ('service.limits', (5, 7), '"cpu": 2'),
    ('service.limits.cpu', (6, 6), '"cpu": 2'),
])
def test_json_key_path(config_json, name, lines, text):
    answer = element(config_json, name)
    assert span(answer) == lines
    assert text in answer['content']


def test_json_a_key_holding_a_dot_is_read_whole_first(config_json):
    assert element(config_json, 'a.b')['content'].strip() == '"a.b": 1,'


def test_json_a_dotted_parent_key(config_json):
    assert element(config_json, 'x.y.z')['content'].strip() == '"x.y": {"z": 3},'


@pytest.mark.parametrize('name, lines, text', [
    ('service.mode', (3, 3), 'mode: test'),
    ('service.limits.cpu', (5, 5), 'cpu: 2'),
    ('inline.n', (6, 6), 'n: 1'),
])
def test_yaml_key_path(config_yaml, name, lines, text):
    answer = element(config_yaml, name)
    assert span(answer) == lines
    assert text in answer['content']


def test_control_top_level_key_unchanged(config_json):
    assert span(element(config_json, 'service')) == (3, 8)


@pytest.mark.parametrize('name', ['service.nope', 'name.x', 'items.0'])
def test_a_path_that_names_nothing_is_still_a_miss(config_json, name):
    result = run(str(config_json), name)
    assert result.returncode == 2, result.stdout
    assert 'not found' in result.stderr


PYPROJECT = '''title = "x"
site.url = "u"

[project]
name = "app"
version = "1.0"
urls = { home = "h" }

[tool.ruff.lint]
select = ["E"]
'''


@pytest.fixture
def pyproject(tmp_path):
    path = tmp_path / 'pyproject.toml'
    path.write_text(PYPROJECT, encoding='utf-8')
    return path


@pytest.mark.parametrize('name, lines, text', [
    ('project.version', (6, 6), 'version = "1.0"'),
    ('tool.ruff.lint.select', (10, 10), 'select = ["E"]'),
    ('project.urls.home', (7, 7), 'home = "h"'),
    ('site.url', (2, 2), 'site.url = "u"'),
])
def test_toml_key_path(pyproject, name, lines, text):
    answer = element(pyproject, name)
    assert span(answer) == lines
    assert text in answer['content']


@pytest.mark.parametrize('name, lines', [('project', (4, 7)), ('tool.ruff.lint', (9, 10)), ('title', (1, 1))])
def test_toml_control_tables_and_top_level_keys_unchanged(pyproject, name, lines):
    assert span(element(pyproject, name)) == lines


@pytest.mark.parametrize('name', ['project.nope', 'tool.ruff.select'])
def test_toml_a_path_that_names_nothing_is_still_a_miss(pyproject, name):
    result = run(str(pyproject), name)
    assert result.returncode == 2, result.stdout
