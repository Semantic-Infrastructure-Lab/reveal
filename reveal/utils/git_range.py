"""Git ranges: validate one, and list the files it changed.

Shared by ``reveal check --changed RANGE`` and ``reveal pack --against REF``, so a range is validated
and expanded in one place (BACK-2068 slice 3b, BACK-3157).
"""
import stat
import subprocess
from functools import partial
from pathlib import Path
from typing import Callable, List, Optional

from ..errors import AnalysisFailedError
from .git_command import git_argv, worktree_git_argv
from .path_utils import failure_of


SHALLOW_HINT = (" (this is a shallow clone, so the older history is not here; "
                "`git fetch --unshallow` or `git fetch --depth N` brings it)")


def _run_git(*cmd: str, cwd: Optional[str] = None,
             argv: Callable[..., List[str]] = git_argv) -> 'subprocess.CompletedProcess[str]':
    """One short git command, whatever its exit. A git that is absent or slow is lost analysis
    (``AnalysisFailedError``), never an answer."""
    # surrogateescape, as os.fsdecode does: a non-UTF-8 name decodes to the str the walk produces for that file, so it
    # is found; errors='replace' turned it into U+FFFD, which no file is (BACK-1763).
    try:
        return subprocess.run(argv(*cmd), capture_output=True, text=True, timeout=10, encoding='utf-8',
                              errors='surrogateescape', check=False, cwd=cwd)
    except FileNotFoundError as error:
        raise AnalysisFailedError('git not found') from error
    except subprocess.TimeoutExpired as error:
        raise AnalysisFailedError(f'git {cmd[0]} timed out') from error
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        raise AnalysisFailedError(f'could not run git: {failure_of(error).cause}') from error


def shallow_hint(repo: object = None, cwd: Optional[str] = None) -> str:
    """The sentence naming a shallow clone as the likely cause of an unresolved ref, or ''. *repo* is a
    pygit2 repository (its ``is_shallow``); with none, ask git in *cwd* (BACK-2158)."""
    if repo is not None:
        return SHALLOW_HINT if getattr(repo, 'is_shallow', False) else ''
    try:
        done = _run_git('rev-parse', '--is-shallow-repository', cwd=cwd)
    except AnalysisFailedError:
        return ''
    return SHALLOW_HINT if done.returncode == 0 and done.stdout.strip() == 'true' else ''


def git_toplevel(cwd: Optional[str] = None) -> Optional[Path]:
    """The top folder of the repository holding *cwd* (default: the current directory), or None outside one."""
    done = _run_git('rev-parse', '--show-toplevel', cwd=cwd)
    return Path(done.stdout.rstrip('\n')) if done.returncode == 0 else None


def names_commit(rev: str, cwd: Optional[str] = None) -> bool:
    """Whether *rev* resolves to a commit."""
    return _run_git('rev-parse', '--verify', '--quiet', '--end-of-options', f'{rev}^{{commit}}', cwd=cwd).returncode == 0


def git_range_error(git_range: str) -> Optional[str]:
    """Why `git_range` can't be read, or None. Without this an unknown
    ref or a cwd outside any repo produced an empty diff and a passing check.
    A git that is absent or slow says nothing about the range: ``AnalysisFailedError``."""
    if git_toplevel() is None:
        return f"not inside a git repository (cwd: {Path.cwd()})"
    sep = '...' if '...' in git_range else '..'
    for rev in git_range.split(sep, 1):
        # An empty side means HEAD, as in git itself (`main..`).
        rev = rev or 'HEAD'
        if not names_commit(rev):
            return f"unknown revision: {rev!r}{shallow_hint()}"
    return None


def changed_paths(git_range: str, top: Path) -> List[Path]:
    """Absolute paths of the files *git_range* changed in the repository at *top*, deleted ones included. A git that is
    absent, slow or fails is lost analysis (``AnalysisFailedError``), never an empty answer (BACK-2857, BACK-3157)."""
    # From the top folder: with diff.relative set, git names files relative to where it runs and drops those outside it.
    # --end-of-options: git_range is caller-controlled, and one starting with '-' is an option without it
    # ('--output=/path' writes a file).
    # -z: NUL-terminated and unquoted; git quotes a non-ASCII name otherwise, and the quoted name is no file (BACK-1731).
    # --no-renames: a renamed file is its old name and its new one, whatever diff.renames says. Pairing them only lost the old
    # name, and it reads both files' text, which a partial clone may lack: the whole list failed (BACK-3239).
    done = _run_git('diff', '--name-only', '--no-renames', '-z', '--end-of-options', git_range, cwd=str(top),
                    argv=partial(worktree_git_argv, cwd=str(top)))
    if done.returncode != 0:
        reason = done.stderr.strip().split('\n')[0] or f'exit {done.returncode}'
        reason = reason.encode('utf-8', 'replace').decode('utf-8')  # a message, not a path: printable
        raise AnalysisFailedError(f'git diff {git_range} failed: {reason}')
    return [(top / name).resolve() for name in done.stdout.split('\0') if name]


def _may_be_a_file(path: Path) -> bool:
    """Whether *path* is a file, or is where this user may not look: that loss is the walk's to report, and the
    file is counted (``Path.is_file`` raises there, and from Python 3.14 answers False; BACK-3572)."""
    try:
        return stat.S_ISREG(path.stat().st_mode)
    except PermissionError:
        return True
    except (OSError, ValueError):  # gone, a loop of links, a name this system cannot hold
        return False


def changed_files(git_range: str) -> List[Path]:
    """The files a git range changed in the current directory's repository that still exist on disk, wherever in it
    the command runs. Deleted files are omitted (nothing to quality-check). Replaces the old whole-tree
    `_detect_source_root()` walk (BACK-538). Raises ``AnalysisFailedError`` when git cannot say what changed."""
    top = git_toplevel()
    if top is None:
        raise AnalysisFailedError(f'git diff {git_range} failed: not inside a git repository')
    return [path for path in changed_paths(git_range, top) if _may_be_a_file(path)]
