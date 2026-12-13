"""Negative controls for computed clean defaults retired by BACK-1638."""
from pathlib import Path
import importlib
import pytest


@pytest.mark.parametrize('module_name', ['reveal.adapters.codex.handlers.system',
                                        'reveal.adapters.claude.handlers.system'])
def test_unreadable_directory_is_unknown_not_empty(module_name, tmp_path, monkeypatch):
    module = importlib.import_module(module_name)
    def unreadable(self):
        raise PermissionError('recorded permission denied')
    monkeypatch.setattr(Path, 'iterdir', unreadable)
    result = module._path_info(tmp_path)
    assert result['count'] is None
    assert 'permission denied' in result['error']
