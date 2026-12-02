"""BACK-2766: an empty XDG base-directory variable falls back to its default, as the XDG spec says.

``XDG_DATA_HOME=`` was read as the path '' (the current directory), so reveal wrote reveal/seen_breadcrumb_hint into
whatever directory it ran in (the package directory, under the empty-HOME gate recipe). ``XDG_CACHE_HOME`` had the
same reading.
"""
from pathlib import Path

import pytest

from reveal.config import get_cache_path, get_data_path


@pytest.fixture
def home(tmp_path, monkeypatch):
    home = tmp_path / 'home'
    home.mkdir()
    cwd = tmp_path / 'cwd'
    cwd.mkdir()
    monkeypatch.setenv('HOME', str(home))
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: home))
    monkeypatch.chdir(cwd)
    return home, cwd


@pytest.mark.parametrize('variable, function, default', [
    ('XDG_DATA_HOME', get_data_path, ('.local', 'share')),
    ('XDG_CACHE_HOME', get_cache_path, ('.cache',)),
])
def test_an_empty_variable_is_the_default(home, monkeypatch, variable, function, default):
    home_dir, cwd = home
    monkeypatch.setenv(variable, '')
    assert function('hint') == home_dir.joinpath(*default, 'reveal', 'hint')
    assert not (cwd / 'reveal').exists()


@pytest.mark.parametrize('variable, function', [('XDG_DATA_HOME', get_data_path), ('XDG_CACHE_HOME', get_cache_path)])
def test_a_set_variable_is_used(home, tmp_path, monkeypatch, variable, function):
    """The positive control: a non-empty value still names the base directory."""
    base = tmp_path / 'xdg'
    monkeypatch.setenv(variable, str(base))
    assert function('hint') == base / 'reveal' / 'hint'
