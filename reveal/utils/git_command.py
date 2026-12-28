"""The one spelling of a git command line reveal runs (BACK-3239).

A repository's own ``.git/config`` can name programs that plain read commands start: ``core.fsmonitor`` on every
``ls-files``, a ``post-index-change`` hook and the ``clean`` filters on ``status`` and ``diff``. A clone does not carry
that file, but a copied or unpacked folder does, so ``reveal DIR`` in one ran whatever it named. Every git call goes
through :func:`git_argv`; tests/test_git_command_back3239.py fails on one that does not.
"""
import os
import subprocess
from typing import List, Optional

# No file monitor, no hooks, no signature program, and no index rewrite (which is what calls the hook).
_NO_PROGRAMS = ('-c', 'core.fsmonitor=false', '-c', f'core.hooksPath={os.devnull}', '-c', 'log.showSignature=false',
                '--no-optional-locks')
_FILTER_KEYS = r'^filter\..*\.(clean|process|required)$'


def git_argv(*args: str) -> List[str]:
    """``git *args`` with the programs a repository's config can name for a read switched off."""
    return ['git', *_NO_PROGRAMS, *args]


def worktree_git_argv(*args: str, cwd: Optional[str] = None) -> List[str]:
    """:func:`git_argv` for a command that compares files on disk (``status``, ``diff REF``), which runs their ``clean``
    filter: the filters the repository itself defines are off too. Yours (git-lfs in ``~/.gitconfig``) stay, or every
    file they manage would read as changed."""
    overrides: List[str] = []
    for key in _repository_filters(cwd):
        overrides += ['-c', f'{key}=' + ('false' if key.endswith('.required') else '')]
    return ['git', *_NO_PROGRAMS, *overrides, *args]


def _repository_filters(cwd: Optional[str]) -> List[str]:
    """The filter settings from the repository's own config files, in order, each once."""
    try:
        done = subprocess.run(git_argv('config', '--includes', '--show-scope', '-z', '--get-regexp', _FILTER_KEYS),
                              cwd=cwd, capture_output=True, text=True, timeout=10, encoding='utf-8',
                              errors='surrogateescape', check=False)
    except (OSError, subprocess.SubprocessError):
        return []  # the command this is for fails the same way, and its caller says so
    fields = (done.stdout or '').split('\0')
    return list(dict.fromkeys(entry.split('\n', 1)[0] for scope, entry in zip(fields[::2], fields[1::2])
                              if scope in ('local', 'worktree')))
