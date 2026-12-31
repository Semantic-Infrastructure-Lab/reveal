"""``reveal.query(NOUN, TARGET, **controls)`` takes its noun or URI and its target by position only (BACK-3494).

They were ``uri`` and ``element_name``, so ``query(uri='ast', element_name='src')`` worked, naming a noun ``uri`` and a
directory ``element_name``, and no control of any noun could ever have either word. 1.0 freezes keyword names.
"""

import inspect

import pytest

from reveal import api
from reveal.adapters.base import ResourceAdapter
from reveal.adapters.registry import _ADAPTER_REGISTRY


@pytest.fixture
def project(tmp_path, monkeypatch):
    (tmp_path / 'proj').mkdir()
    (tmp_path / 'proj' / 'app.py').write_text('def main():\n    return 1\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)


@pytest.fixture
def plugin(monkeypatch):
    """An undeclared adapter: ``query`` forwards every keyword to its own methods, which answer what they were given."""
    class Plugin(ResourceAdapter):
        def __init__(self, resource=''):
            self.resource = resource

        def get_structure(self, **kwargs):
            return {'whole': self.resource, **kwargs}

        def get_element(self, element_name, **kwargs):
            return {'name': element_name, **kwargs}

        @staticmethod
        def get_help():
            return None

    monkeypatch.setitem(_ADAPTER_REGISTRY, 'positional-plugin', Plugin)
    return 'positional-plugin://x'


def test_the_noun_or_uri_and_the_target_have_no_keyword():
    """The rule: whatever the two are called inside, a caller can only give them by position."""
    first, second, *rest = inspect.signature(api.query).parameters.values()
    assert [first.kind, second.kind] == [inspect.Parameter.POSITIONAL_ONLY] * 2
    assert [one.kind for one in rest] == [inspect.Parameter.VAR_KEYWORD]


@pytest.mark.parametrize('keywords', [{'uri': 'ast', 'element_name': 'proj'}, {'uri': 'ast'}, {'uri': 'help://quick'}])
def test_a_request_without_a_positional_noun_is_a_type_error(project, keywords):
    with pytest.raises(TypeError):
        api.query(**keywords)


@pytest.mark.parametrize('first', ['ast', 'json://proj/data.json', 'positional-plugin://x', 'git://proj/app.py'])
def test_the_old_target_keyword_is_refused_naming_the_position(project, plugin, first):
    """An adapter that ignores a keyword it does not know would answer the whole resource for the element asked."""
    with pytest.raises(TypeError, match='second positional argument'):
        api.query(first, element_name='x')


def test_the_freed_words_reach_the_noun(plugin):
    """``uri`` and ``target`` are ordinary controls now."""
    assert api.query(plugin, uri='u', target='t') == {'whole': 'x', 'uri': 'u', 'target': 't'}
    assert api.query(plugin, 'el', uri='u', target='t') == {'name': 'el', 'uri': 'u', 'target': 't'}


# --- controls: the documented forms answer as before -------------------------------------------------------------

def test_the_positional_forms_answer(project, plugin):
    assert [row['name'] for row in api.query('ast', 'proj', kind='function')['results']] == ['main']
    assert api.query('help://quick')['type'] == 'help_quick'
    assert api.query(plugin, 'el') == {'name': 'el'}
    assert api.query(plugin, None, depth=0) == {'whole': 'x', 'depth': 0}
