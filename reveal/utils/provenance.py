"""Execution provenance metadata for reveal's JSON output (BACK-881).

Answers "which reveal version, repo state, and config produced this result" --
useful for a DD/agent consumer deciding whether a JSON result is reproducible
or trustworthy for a given engagement. Purely additive: attached only when a
caller opts in (the global --provenance flag), never on by default.
"""

import hashlib
import platform
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, Optional

from reveal.version import __version__
from .git_command import git_argv, worktree_git_argv
from .secrets import mask_url_passwords


def _git_state(cwd: Path) -> Optional[Dict[str, Any]]:
    """Best-effort commit/dirty state of the git repo containing cwd.

    Shells out to git rather than depending on pygit2 here -- this runs on
    every --provenance invocation regardless of target, so it should stay a
    lightweight, best-effort lookup (same subprocess+timeout pattern already
    used by pack.py for git root detection).
    """
    try:
        commit = subprocess.run(
            git_argv('rev-parse', 'HEAD'),
            cwd=cwd, capture_output=True, text=True, timeout=5, encoding='utf-8', errors='replace',
        )
        if commit.returncode != 0:
            return None
    except (OSError, subprocess.SubprocessError):  # no git binary, or it timed out
        return None
    return {'commit': commit.stdout.strip()[:12], 'dirty': _is_dirty(cwd)}


def _is_dirty(cwd: Path) -> Optional[bool]:
    """Whether the work tree differs from its commit; None when git could not compare them."""
    try:
        status = subprocess.run(
            worktree_git_argv('status', '--porcelain', cwd=str(cwd)),
            cwd=cwd, capture_output=True, text=True, timeout=5, encoding='utf-8', errors='replace',
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return bool(status.stdout.strip()) if status.returncode == 0 else None


def _config_digest(cwd: Path) -> Optional[str]:
    """Short digest of the active merged .reveal.yaml config.

    No try/except: RevealConfig.get already reports and skips a config file it
    can't load, and a None here would record "no config" in a chain-of-custody
    record when the digest step itself failed (BACK-1614).
    """
    from reveal.config import RevealConfig
    config = RevealConfig.get(cwd)
    return hashlib.sha256(config.dump().encode('utf-8')).hexdigest()[:12]


def _command_line() -> str:
    """The reveal command that produced the result: the CLI's own invocation, or the CLI
    equivalent the MCP server published for its call (BACK-1058)."""
    from ..cli.invocation import current_invocation
    invocation = current_invocation()
    if invocation is not None:
        return mask_url_passwords(invocation.display)
    # boundary-ok: argv -- no reveal invocation (reveal used as a library): the host's command line
    return mask_url_passwords(' '.join(sys.argv))


def build_execution_provenance(cwd: Optional[Path] = None) -> Dict[str, Any]:
    """Build the 'execution' provenance block.

    Args:
        cwd: Directory to resolve repo/config state from. Defaults to the
            process's current working directory.

    Returns:
        Dict with reveal_version, command, platform, python_version, repo
        (commit/dirty or None outside a git repo), and config_digest.
    """
    cwd = cwd or Path.cwd()
    return {
        'reveal_version': __version__,
        'command': _command_line(),
        'platform': platform.platform(),
        'python_version': platform.python_version(),
        'repo': _git_state(cwd),
        'config_digest': _config_digest(cwd),
    }
