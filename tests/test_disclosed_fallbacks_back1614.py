"""BACK-1614: fallbacks that used to be silent now say what they fell back from."""

import logging

from reveal import grep_handler, tree_view
from reveal.cli.commands import health


def test_tree_json_entry_carries_the_error(tmp_path, monkeypatch):
    f = tmp_path / 'x.py'
    f.write_text('x = 1\n', encoding='utf-8')

    class _Broken:
        def __init__(self, path):
            raise RuntimeError('analyzer bug')

    monkeypatch.setattr(tree_view, 'get_analyzer', lambda path: _Broken)
    entry = tree_view._file_entry_json(f, fast=False)
    assert entry == {'name': 'x.py', 'type': 'file', 'error': 'RuntimeError: analyzer bug'}


def test_grep_names_a_file_whose_structure_failed(tmp_path, monkeypatch, caplog):
    import reveal.registry as registry
    f = tmp_path / 'x.py'
    f.write_text('x = 1\n', encoding='utf-8')

    class _Broken:
        def __init__(self, path):
            raise RuntimeError('analyzer bug')

    monkeypatch.setattr(registry, 'get_analyzer', lambda path: _Broken)
    with caplog.at_level(logging.WARNING, logger='reveal.grep_handler'):
        assert grep_handler._get_structural_elements(str(f)) == []
    assert 'hits shown without their enclosing element' in caplog.text


def test_health_targets_of_the_wrong_shape_are_named(tmp_path, monkeypatch):
    """BACK-2681: invalid health: fails closed with ConfigValidationError naming the file and key."""
    import pytest
    from reveal.errors import ConfigValidationError
    (tmp_path / '.reveal.yaml').write_text('health: [not, a, mapping]\n', encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ConfigValidationError, match=r'health'):
        health._configured_targets()
