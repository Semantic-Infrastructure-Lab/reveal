"""The one spelling of a git command line reveal runs (BACK-3239).

A repository's own ``.git/config`` can name programs that plain read commands start: ``core.fsmonitor`` on every
``ls-files``, a ``post-index-change`` hook, the ``clean`` filters on ``status`` and ``diff``, the same in a submodule,
and the ssh program when an object is missing. A clone does not carry
that file, but a copied or unpacked folder does, so ``reveal DIR`` in one ran whatever it named. Every git call goes
through :func:`git_argv`; tests/test_git_command_back3239.py fails on one that does not.
"""
import os
import subprocess
from typing import List, Optional

# git's own transports. A setting for one of them in the repository's config outranks ``protocol.allow``, so each is named.
_TRANSPORTS = ('file', 'git', 'ssh', 'http', 'https', 'ftp', 'ftps', 'ext', 'fd')

# No file monitor, no hooks, no signature program, no second git inside a submodule to show its diff, no fetch of an
# object a partial clone lacks (it starts the repository's ssh or upload program), and no index rewrite (which is what
# calls the hook).
_NO_PROGRAMS = ('-c', 'core.fsmonitor=false', '-c', f'core.hooksPath={os.devnull}', '-c', 'log.showSignature=false',
                '-c', 'diff.submodule=short', '-c', 'protocol.allow=never',
                *(word for name in _TRANSPORTS for word in ('-c', f'protocol.{name}.allow=never')), '--no-optional-locks')
_FILTER_KEYS = r'^filter\..*\.(clean|process|required)$'
_LOOKUP_TIMEOUT_S = 10


def git_argv(*args: str) -> List[str]:
    """``git *args`` with the programs a repository's config can name for a read switched off."""
    return ['git', *_NO_PROGRAMS, *args]


def worktree_git_argv(command: str, *args: str, cwd: Optional[str] = None) -> List[str]:
    """:func:`git_argv` for a *command* that compares files on disk (``status``, ``diff REF``), which runs their ``clean``
    filter: the filters the repository itself defines are off too. Yours (git-lfs in ``~/.gitconfig``) stay, or every
    file they manage would read as changed.

    A submodule has a config and filters of its own, so its files are not compared: it counts as changed when its commit
    is, not for an uncommitted edit inside it. Raises ``subprocess.SubprocessError`` when the filters cannot be read or
    switched off."""
    overrides: List[str] = []
    for key in _repository_filters(cwd):
        overrides += ['-c', f'{key}=' + ('false' if key.endswith('.required') else '')]
    in_submodules = ['--ignore-submodules=dirty'] if command in ('status', 'diff') else []
    return ['git', *_NO_PROGRAMS, *overrides, command, *in_submodules, *args]


def _repository_filters(cwd: Optional[str]) -> List[str]:
    """The filter settings from the repository's own config files, in order, each once."""
    done = subprocess.run(git_argv('config', '--includes', '--show-scope', '-z', '--get-regexp', _FILTER_KEYS),
                          cwd=cwd, capture_output=True, text=True, timeout=_LOOKUP_TIMEOUT_S, encoding='utf-8',
                          errors='surrogateescape', check=False)
    if done.returncode not in (0, 1):  # 1: no such setting
        raise subprocess.SubprocessError("git could not list the filters this repository's config defines "
                                         f'(exit {done.returncode}; reveal needs git 2.26 or later here)')
    fields = done.stdout.split('\0')
    keys = list(dict.fromkeys(entry.split('\n', 1)[0] for scope, entry in zip(fields[::2], fields[1::2])
                              if scope in ('local', 'worktree')))
    for key in keys:
        if '=' in key:  # git reads -c NAME=VALUE up to the first '=', so this one would stay on
            name = key.split('.', 1)[1].rpartition('.')[0]
            raise subprocess.SubprocessError(f"this repository's config defines a filter named {name!r}, which cannot be "
                                             'switched off, so its files were not compared')
    return keys
