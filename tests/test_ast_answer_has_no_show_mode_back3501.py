"""BACK-3501: ``show_mode`` was in every ``ast`` listing and always null: the view that filled it retired to ``calls``."""

import json

import pytest

from conftest import _run_reveal_direct
from reveal.adapters.registry import get_adapter_class

LISTING = [[], ['--kind', 'function'], ['--where', 'name=nosuch'], ['--limit', '1']]


@pytest.mark.parametrize('controls', LISTING, ids=' '.join)
def test_the_listing_has_only_the_keys_its_schema_or_its_counts_name(tmp_path, monkeypatch, controls):
    (tmp_path / 'a.py').write_text('def f():\n    return g()\n\n\ndef g():\n    return 1\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    result = _run_reveal_direct('ast', 'a.py', *controls, '--format', 'json')
    assert result.returncode == 0, result.stderr
    [declared] = [entry['schema']['properties'] for entry in get_adapter_class('ast').get_schema()['output_types']
                  if entry['type'] == 'ast_query']
    assert set(json.loads(result.stdout)) - set(declared) == {'displayed_results', 'meta'}


def test_control_the_text_still_names_what_calls_what(tmp_path, monkeypatch):
    (tmp_path / 'a.py').write_text('def f():\n    return g()\n\n\ndef g():\n    return 1\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    text = _run_reveal_direct('ast', 'a.py').stdout
    assert 'calls:     g' in text and 'called by: f' in text
