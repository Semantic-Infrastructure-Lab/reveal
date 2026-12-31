"""BACK-1591: element results and the directory view carry the Output Contract envelope.

`env://HOME`, every python:// element (removed since, BACK-2225) and `reveal <dir> --format json` answered bare
data with no `type` or `contract_version`, while every structure result had both. The
contract harness only ran base URIs, so it never saw an element. The router now wraps
every element result (the adapter's own fields win; the type defaults to the adapter's
ELEMENT_RESULT_TYPE, else `<scheme>_element`), and the directory/file-list views build it.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

import reveal
from conftest import _run_reveal_direct
from reveal.adapters.base import ResourceAdapter
from reveal.adapters.registry import _ADAPTER_REGISTRY, _RENDERER_REGISTRY
from reveal.reveal_types import CONTRACT_VERSION

ADAPTER_SOURCE = str(Path(reveal.__file__).parent / 'adapters' / 'reveal' / 'adapter.py')


def _json(*argv):
    out = subprocess.run([sys.executable, '-m', 'reveal', *argv, '--format', 'json'],
                         capture_output=True, text=True, encoding='utf-8', timeout=120)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


@pytest.mark.parametrize('argv, expected_type', [
    (('env://PATH',), 'env_variable'),
    ((ADAPTER_SOURCE, 'get_element'), 'code_element'),
])
def test_element_results_carry_the_envelope(argv, expected_type):
    payload = _json(*argv)
    assert payload['type'] == expected_type
    assert payload['contract_version']


def test_directory_and_file_list_views_carry_the_envelope(tmp_path):
    (tmp_path / 'a.py').write_text('x = 1\n', encoding='utf-8')
    tree = _json(str(tmp_path))
    assert (tree['type'], bool(tree['contract_version'])) == ('directory_tree', True)
    files = _json(str(tmp_path), '--files')
    assert (files['type'], bool(files['contract_version'])) == ('file_list', True)


def test_router_keeps_an_adapters_own_type():
    """The envelope fills gaps; it never renames a type the adapter set."""
    from reveal.cli.routing.uri import _element_envelope

    class Plain:
        pass

    assert _element_envelope(Plain(), {'type': 'mine', 'x': 1}, 'demo', 'r')['type'] == 'mine'
    assert _element_envelope(Plain(), {'x': 1}, 'demo', 'r')['type'] == 'demo_element'


@pytest.fixture
def plugin(monkeypatch):
    """An adapter from outside reveal whose elements are plain dicts, one per name."""
    elements = {
        'bare': {'value': 1},
        'warned': {'value': 1, 'meta': {'warnings': [{'type': 'stale', 'message': 'old'}], 'confidence': 0.5}},
        'enveloped': {'contract_version': '1.0', 'type': 'mine', 'source': 'x', 'source_type': 'file', 'value': 1},
    }

    class Renderer:
        @staticmethod
        def render_element(result, format='text'):
            print(json.dumps(result))

    class Plugin(ResourceAdapter):
        LEGACY_INIT = False

        def __init__(self, resource='', query=None, **kwargs):
            self.resource = resource

        def get_structure(self, **kwargs):
            return {}

        def get_element(self, element_name, **kwargs):
            return elements.get(element_name)

        @staticmethod
        def get_help():
            return None

    monkeypatch.setitem(_ADAPTER_REGISTRY, 'element-plugin', Plugin)
    monkeypatch.setitem(_RENDERER_REGISTRY, 'element-plugin', Renderer)


@pytest.mark.parametrize('name, meta', [
    ('bare', {'warnings': [], 'errors': []}),
    ('warned', {'warnings': [{'type': 'stale', 'message': 'old'}], 'errors': [], 'confidence': 0.5}),
])
def test_a_plugins_bare_element_gets_the_whole_envelope(plugin, name, meta):
    """The envelope says 1.1, which promises both diagnostic lists; what the adapter put in ``meta`` stays (BACK-3493)."""
    run = _run_reveal_direct('element-plugin://x', name, '--format', 'json')
    assert run.returncode == 0, run.stderr
    payload = json.loads(run.stdout)
    assert (payload['contract_version'], payload['type'], payload['value']) == (CONTRACT_VERSION, 'element-plugin_element', 1)
    assert payload['meta'] == meta


def test_a_plugins_own_envelope_is_left_as_it_is(plugin):
    """Control: an element that names its contract version is the adapter's own document."""
    run = _run_reveal_direct('element-plugin://x', 'enveloped', '--format', 'json')
    payload = json.loads(run.stdout)
    assert (run.returncode, payload['contract_version'], payload['type'], 'meta' in payload) == (0, '1.0', 'mine', False)
