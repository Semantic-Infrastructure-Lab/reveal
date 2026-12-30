"""Which config file makes its folder the project root: the one reading of ``root: true``, and the folder that stands
for the root when nothing says where the project starts.

``path_utils.resolve_project_root`` climbs with it, and the config loader's walk upward stops where it says so.
"""

import functools
import os
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any, BinaryIO, Iterator, Optional

from .env_settings import env_on, env_text

# The files a directory can declare its settings in, in the order the config loader reads them.
PROJECT_CONFIG_FILES = ('.reveal.yaml', 'pyproject.toml')


# The directory the running scan was asked about, resolved. A pool worker is told it with each task (``utils.parallel``).
_SCANNED: ContextVar[Optional[Path]] = ContextVar('reveal_scanned_directory', default=None)


@contextmanager
def scanning(directory: Optional[Path]) -> Iterator[None]:
    """The answer inside is about the files below *directory*."""
    token = _SCANNED.set(None if directory is None else Path(os.path.realpath(directory)))
    try:
        yield
    finally:
        _SCANNED.reset(token)


def scanned_directory() -> Optional[Path]:
    return _SCANNED.get()


def folder_asked_about(folder: Path) -> Path:
    """Where the patterns and layers for a file in *folder* (resolved) are read from when no root, no git and no config
    file on the way up says: the directory being scanned, else the working directory, whichever holds the file; else
    *folder* (BACK-3262)."""
    scanned = _SCANNED.get()
    if scanned is not None and folder.is_relative_to(scanned):
        return scanned
    try:
        here = Path(os.path.realpath(os.getcwd()))
    except OSError:  # the working directory is gone
        return folder
    return here if folder.is_relative_to(here) else folder


def config_file_is_root(config_file: Path) -> bool:
    """True if *config_file* declares ``root: true``: a ``.reveal.yaml``, a ``pyproject.toml``
    (``[tool.reveal] root = true``) or the YAML file ``REVEAL_CONFIG`` names (BACK-3262).

    Standalone (no ``RevealConfig`` dependency), so the project-root resolver
    (``path_utils``) and ``config.py`` both call it without an import cycle (BACK-612). This is the single
    definition of what ``root: true`` means across reveal: the config loader's walk
    stops where it says so. Only the boolean counts; another value is a schema
    failure, which fails the answer that reads the config.

    Memoized on (path, mtime, size): project-root resolution runs once per
    checked file for every project-scoped rule, and re-parsing the same YAML
    each time was ~20ms a file -- most of `check --select D005` on a
    500-file tree. An edited file gets a new key, so the cache can't go stale.
    """
    try:
        stat = os.stat(config_file)
    except OSError:
        return False
    return _root_flag(str(config_file), stat.st_mtime_ns, stat.st_size)


@functools.lru_cache(maxsize=256)
def _root_flag(config_file: str, mtime_ns: int, size: int) -> bool:
    try:
        with open(config_file, 'rb') as f:
            settings = _read_settings(os.path.basename(config_file), f)
    except (OSError, ValueError):  # unreadable, or not UTF-8, TOML or YAML: the loader discloses it
        return False
    return isinstance(settings, dict) and settings.get('root') is True


def _read_settings(name: str, file: BinaryIO) -> Any:
    """The reveal settings in an open config file; ValueError when it does not parse."""
    if name == 'pyproject.toml':
        import tomllib
        tool = tomllib.load(file).get('tool')
        return tool.get('reveal') if isinstance(tool, dict) else None
    try:
        import yaml
    except ImportError:
        return None
    try:
        return yaml.safe_load(file.read().decode('utf-8'))
    except yaml.YAMLError as exc:
        raise ValueError('not YAML') from exc


def project_config_read() -> bool:
    """Whether the config files in a project's folders are read: not when ``REVEAL_CONFIG`` names the one file to read,
    nor under ``REVEAL_NO_CONFIG``. A ``root: true`` in a file that is not read declares nothing (BACK-3510)."""
    return env_text('REVEAL_CONFIG') is None and not env_on('REVEAL_NO_CONFIG')


def selected_config_root() -> Optional[Path]:
    """The folder of the file ``REVEAL_CONFIG`` names, when that file is read and declares ``root: true``.
    It is a project's root only for a target below it."""
    selected = env_text('REVEAL_CONFIG')
    if selected is None or env_on('REVEAL_NO_CONFIG'):
        return None
    config_file = Path(os.path.abspath(selected))
    return config_file.parent if config_file_is_root(config_file) else None
