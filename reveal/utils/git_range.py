"""Git ranges for the rule pass: validate one, and list the files it changed.

Shared by ``reveal check --changed RANGE`` and ``reveal review`` (BACK-2068 slice 3b), so a range
is validated and expanded in one place.
"""
import subprocess
from pathlib import Path
from typing import List, Optional

from ..errors import AnalysisFailedError
from .git_command import git_argv, worktree_git_argv
from .path_utils import failure_of


SHALLOW_HINT = (" (this is a shallow clone, so the older history is not here; "
                "`git fetch --unshallow` or `git fetch --depth N` brings it)")


def shallow_hint(repo: object = None, cwd: Optional[str] = None) -> str:
    """The sentence naming a shallow clone as the likely cause of an unresolved ref, or ''. *repo* is a
    pygit2 repository (its ``is_shallow``); with none, ask git in *cwd* (BACK-2158)."""
    if repo is not None:
        return SHALLOW_HINT if getattr(repo, 'is_shallow', False) else ''
    try:
        done = subprocess.run(git_argv('rev-parse', '--is-shallow-repository'), capture_output=True, text=True,
                              timeout=10, encoding='utf-8', errors='replace', check=False, cwd=cwd)
    except (OSError, subprocess.SubprocessError):
        return ''
    return SHALLOW_HINT if done.returncode == 0 and done.stdout.strip() == 'true' else ''


def git_range_error(git_range: str) -> Optional[str]:
    """Why `git_range` can't be reviewed, or None. Without this an unknown
    ref or a cwd outside any repo produced an empty diff and a passing review."""
    def git(*cmd: str) -> subprocess.CompletedProcess:
        return subprocess.run(git_argv(*cmd), capture_output=True, text=True, timeout=10,
                              encoding='utf-8', errors='replace', check=False)
    try:
        if git('rev-parse', '--show-toplevel').returncode != 0:
            return f"not inside a git repository (cwd: {Path.cwd()})"
        sep = '...' if '...' in git_range else '..'
        for rev in git_range.split(sep, 1):
            # An empty side means HEAD, as in git itself (`main..`).
            rev = rev or 'HEAD'
            if git('rev-parse', '--verify', '--quiet', '--end-of-options',
                   f'{rev}^{{commit}}').returncode != 0:
                return f"unknown revision: {rev!r}{shallow_hint()}"
    except (OSError, subprocess.SubprocessError) as e:
        return f"could not run git: {failure_of(e).cause}"
    return None


def _git_output(what: str, *cmd: str) -> str:
    """git's stdout; a git that is absent, slow or fails is lost analysis, never an empty answer (BACK-3157)."""
    try:
        # surrogateescape, as os.fsdecode does: a non-UTF-8 name decodes to the str the walk produces for that file.
        done = subprocess.run(worktree_git_argv(*cmd), capture_output=True, text=True, timeout=10,
                              encoding='utf-8', errors='surrogateescape')
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        raise AnalysisFailedError(f'{what} failed: {failure_of(error).cause}') from error
    if done.returncode != 0:
        reason = done.stderr.strip().split('\n')[0] or f'exit {done.returncode}'
        raise AnalysisFailedError(f"{what} failed: {reason.encode('utf-8', 'replace').decode('utf-8')}")
    return done.stdout


def changed_files(git_range: str) -> List[Path]:
    """Absolute paths of files changed in a git range that still exist on disk.

    Deleted files are omitted (nothing to quality-check). Names are resolved
    against the git top-level so `review` works from any subdirectory. Replaces
    the old whole-tree `_detect_source_root()` walk (BACK-538). Raises
    ``AnalysisFailedError`` when git cannot say what changed (BACK-3157).
    """
    # --end-of-options: git_range is caller-controlled, and one starting with '-' is an option without it.
    # -z: unquoted and NUL-terminated; git quotes a non-ASCII name otherwise, and the quoted name is no file.
    names = _git_output(f'git diff {git_range}', 'diff', '--name-only', '-z', '--end-of-options', git_range)
    root = Path(_git_output('git rev-parse --show-toplevel', 'rev-parse', '--show-toplevel').rstrip('\n'))
    return [(root / name).resolve() for name in names.split('\0') if name and (root / name).is_file()]
