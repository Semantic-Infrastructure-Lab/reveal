"""The retired-names ratchet reads every help://schemas description (BACK-2995).

Schema descriptions are what an agent reads to learn an answer and how to ask for it; one taught `?rank=callers` after
the cut. The surface scans each description as its own unit, with a bare `?key` read as the page's own noun's.
"""
from scripts import check_retired_names as ratchet


class _Fake:
    @staticmethod
    def get_schema():
        return {'output_types': [
            {'type': 'calls_ranking', 'description': 'Ranked by callers (?rank=callers)'},
            {'type': 'calls_module_graph', 'description': 'The retired ?modules graph'},
        ]}


def test_the_surface_flags_a_bare_retired_key_in_one_description(monkeypatch):
    import reveal.adapters.base as base
    monkeypatch.setattr(base, 'list_supported_schemes', lambda: ['calls'])
    monkeypatch.setattr(base, 'get_adapter_class', lambda scheme: _Fake)
    text = ratchet._schema_descriptions()
    assert 'calls://?rank=callers' in text
    keys = [key for _, key, _ in ratchet.scan(text)]
    assert keys == ['param:calls.rank']  # the 'retired' description excuses only itself


def test_the_surface_is_registered_and_clean():
    assert 'help://schemas descriptions' in ratchet.SURFACES
    assert ratchet.surface_hits('help://schemas descriptions') == []
